"""Tests for channel-aware ASMR DSP pipeline, compact HRIR asset, and routing."""

import base64
import io
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
import unittest
from unittest.mock import patch
import wave

import numpy as np

from astrbot_host.audio.asmr_dsp import (
    DEFAULT_HRIR_PATH,
    decode_audio_mono_f32,
    encode_stereo_mp3,
    encode_wav_int16,
    load_hrir_bank,
    process_asmr_audio,
    render_binaural_hrir_numpy,
    resolve_asmr_dsp_route,
)
from companion_v2.conversation.asmr_adapters import AsmrRuntimeConfig
from companion_v2.conversation.voice_markup import VoiceDeliveryCue
from companion_v2.conversation.voice_reply import AuthoredSpeech
from companion_v2.foundation.refs import ScopeKind


def _make_speech_signal(sr=48000, duration=3.0):
    rng = np.random.default_rng(7)
    n = int(sr * duration)
    t = np.arange(n, dtype=np.float64) / sr
    env = 0.55 + 0.45 * np.sin(2.0 * np.pi * 2.5 * t)
    sig = env * (
        0.24 * np.sin(2.0 * np.pi * 220.0 * t)
        + 0.20 * np.sin(2.0 * np.pi * 650.0 * t)
        + 0.14 * np.sin(2.0 * np.pi * 1700.0 * t)
        + 0.08 * np.sin(2.0 * np.pi * 3200.0 * t)
        + 0.04 * rng.standard_normal(n)
    )
    # 6.8 kHz sibilant burst at 0.6..1.1s
    s0, s1 = int(0.6 * sr), int(1.1 * sr)
    sig[s0:s1] += 0.42 * np.sin(2.0 * np.pi * 6800.0 * t[s0:s1])
    # Silent pause at 2.0..2.5s
    p0, p1 = int(2.0 * sr), int(2.5 * sr)
    sig[p0:p1] = 0.0
    return np.clip(sig, -0.95, 0.95).astype(np.float32)


def _decode_wav(wav_bytes: bytes):
    with wave.open(io.BytesIO(wav_bytes), "rb") as stream:
        ch = stream.getnchannels()
        sr = stream.getframerate()
        raw = stream.readframes(stream.getnframes())
    arr = np.frombuffer(raw, dtype="<i2").astype(np.float64) / 32768.0
    if ch == 2:
        arr = arr.reshape(-1, 2)
    return arr, sr, ch


def _band_peak_db(sig: np.ndarray, sr: int, t0: float, t1: float, f_lo: float, f_hi: float) -> float:
    seg = sig[int(t0 * sr) : int(t1 * sr)].astype(np.float64)
    freqs = np.fft.rfftfreq(len(seg), 1.0 / sr)
    mag = np.abs(np.fft.rfft(seg)) / max(len(seg), 1)
    band = mag[(freqs >= f_lo) & (freqs <= f_hi)]
    return float(20.0 * np.log10(np.max(band) + 1e-12))


class CompactHrirAssetAndNoticeTests(unittest.TestCase):
    def test_bundled_hrir_npz_is_under_100kb_and_has_valid_7_angles(self):
        self.assertTrue(DEFAULT_HRIR_PATH.is_file())
        size_bytes = DEFAULT_HRIR_PATH.stat().st_size
        self.assertLess(size_bytes, 100 * 1024)

        bank = load_hrir_bank()
        self.assertEqual(bank.sample_rate, 48000)
        np.testing.assert_allclose(bank.azimuths_deg, [-90, -45, -20, 0, 20, 45, 90])
        self.assertEqual(bank.hrir.shape, (7, 2, 256))
        self.assertEqual(bank.hrir.dtype, np.float32)
        # Exact left/right mirror symmetry between -90 and +90 deg
        np.testing.assert_allclose(bank.hrir[0, 0], bank.hrir[-1, 1], atol=1e-5)
        np.testing.assert_allclose(bank.hrir[0, 1], bank.hrir[-1, 0], atol=1e-5)
        # Center 0 deg is strictly L == R symmetric
        np.testing.assert_allclose(bank.hrir[3, 0], bank.hrir[3, 1], atol=1e-6)

    def test_custom_npz_override_and_corrupt_sofa_graceful_fallback(self):
        base = load_hrir_bank()
        with TemporaryDirectory(prefix="companion-hrir-override-") as tmp:
            custom_npz = Path(tmp) / "custom.npz"
            # Save minimal schema (without precomputed minphase/itd) to test on-load derivation.
            np.savez_compressed(
                custom_npz,
                azimuths_deg=base.azimuths_deg,
                sample_rate=np.int32(48000),
                hrir=base.hrir,
            )
            loaded = load_hrir_bank(custom_npz)
            self.assertEqual(loaded.source_path, str(custom_npz.resolve()))
            self.assertEqual(loaded.hrir_minphase.shape, (7, 2, 256))

            corrupt_sofa = Path(tmp) / "broken.sofa"
            corrupt_sofa.write_bytes(b"not-a-real-sofa-file")
            fallback = load_hrir_bank(corrupt_sofa)
            self.assertEqual(fallback.source_path, str(DEFAULT_HRIR_PATH.resolve()))

    def test_third_party_notices_documents_sadie2_cc_by_4_and_analytical_provenance(self):
        notices = (Path(__file__).resolve().parents[1] / "THIRD_PARTY_NOTICES.md").read_text(encoding="utf-8")
        self.assertIn("SADIE II", notices)
        self.assertIn("University of York", notices)
        self.assertIn("CC-BY-4.0", notices)
        self.assertIn("analytically synthesized", notices)


class ChannelAwareDspRoutingTests(unittest.TestCase):
    def test_channel_dispatch_rules_protect_qq_voice_bubble_from_binaural_comb_filtering(self):
        # QQ voice bubble ALWAYS downgrades binaural_ear -> Track A mono-safe.
        for qq_plat in ("aiocqhttp", "qq", "onebot", "qq_official", "napcat"):
            route = resolve_asmr_dsp_route(qq_plat, "binaural_ear", "voice_bubble_mono_safe")
            self.assertEqual(route.track, "track_a_mono")
            self.assertEqual(route.delivery_kind, "record")
            self.assertEqual(route.channels, 1)
            self.assertEqual(route.sample_rate, 24000)

            # QQ stereo_file explicitly enables Track B binaural 192 kbps MP3 file.
            file_route = resolve_asmr_dsp_route(qq_plat, "binaural_ear", "stereo_file")
            self.assertEqual(file_route.track, "track_b_binaural")
            self.assertEqual(file_route.delivery_kind, "stereo_file")
            self.assertEqual(file_route.output_format, "mp3")
            self.assertEqual(file_route.channels, 2)

        # Stereo channels (App / WebUI / Together / Live) run Track B directly.
        for stereo_plat in ("webui", "companion_android", "together", "live", "telegram"):
            route = resolve_asmr_dsp_route(stereo_plat, "binaural_ear", "voice_bubble_mono_safe")
            self.assertEqual(route.track, "track_b_binaural")
            self.assertEqual(route.delivery_kind, "record")
            self.assertEqual(route.channels, 2)
            self.assertEqual(route.sample_rate, 48000)

        # close_whisper always runs Track A mono-safe.
        cw = resolve_asmr_dsp_route("webui", "close_whisper", "stereo_file")
        self.assertEqual(cw.track, "track_a_mono")
        self.assertEqual(cw.channels, 1)

        # off bypasses DSP.
        off = resolve_asmr_dsp_route("webui", "off", "stereo_file")
        self.assertEqual(off.track, "off")


class AsmrDspAcousticsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sr = 48000
        cls.sig = _make_speech_signal(cls.sr, 3.0)
        cls.wav_in = encode_wav_int16(cls.sig, cls.sr)
        cls.in_sib_db = _band_peak_db(cls.sig, cls.sr, 0.65, 1.05, 6500.0, 7100.0)

    def test_track_a_mono_mastering_attenuates_sibilance_and_caps_peak_for_ffmpeg_and_numpy(self):
        cfg = AsmrRuntimeConfig(enabled=True, mode="auto", dsp_profile="close_whisper", platform="aiocqhttp")
        cue = VoiceDeliveryCue(mode="asmr", closeness="whisper")

        for prefer_ffmpeg in (True, False):
            with self.subTest(prefer_ffmpeg=prefer_ffmpeg):
                res = process_asmr_audio(self.wav_in, cue=cue, config=cfg, prefer_ffmpeg_track_a=prefer_ffmpeg)
                arr, sr, ch = _decode_wav(res.audio)
                self.assertEqual(ch, 1)
                self.assertEqual(sr, 24000)
                self.assertLessEqual(res.peak_dbfs, -1.5)
                out_sib_db = _band_peak_db(arr, sr, 0.65, 1.05, 6500.0, 7100.0)
                self.assertGreater(self.in_sib_db - out_sib_db, 5.0)

        # MP3 input round-trips cleanly through Track A too.
        mp3_in = encode_stereo_mp3(encode_wav_int16(np.stack([self.sig, self.sig], axis=1), self.sr))
        res_mp3 = process_asmr_audio(mp3_in, cue=cue, config=cfg)
        arr_mp3, sr_mp3, ch_mp3 = _decode_wav(res_mp3.audio)
        self.assertEqual((ch_mp3, sr_mp3), (1, 24000))
        self.assertLessEqual(res_mp3.peak_dbfs, -1.5)

    def test_track_b_binaural_ild_panning_room_tone_and_zero_clicks(self):
        cfg = AsmrRuntimeConfig(enabled=True, mode="auto", dsp_profile="binaural_ear", platform="webui")

        # Left (-70 deg): ipsilateral L ear louder by 6-12 dB
        res_l = process_asmr_audio(self.wav_in, cue=VoiceDeliveryCue(mode="asmr", ear="left"), config=cfg)
        st_l, sr_l, ch_l = _decode_wav(res_l.audio)
        self.assertEqual((ch_l, sr_l), (2, 48000))
        self.assertLessEqual(res_l.peak_dbfs, -1.5)
        act_l = st_l[int(0.1 * sr_l) : int(1.8 * sr_l)]
        ild_l = 20.0 * np.log10(np.sqrt(np.mean(act_l[:, 0] ** 2)) / np.sqrt(np.mean(act_l[:, 1] ** 2)))
        self.assertGreaterEqual(ild_l, 6.0)
        self.assertLessEqual(ild_l, 12.0)

        # Right (+70 deg): mirror ipsilateral R ear louder by 6-12 dB
        res_r = process_asmr_audio(self.wav_in, cue=VoiceDeliveryCue(mode="asmr", ear="right"), config=cfg)
        st_r, sr_r, _ = _decode_wav(res_r.audio)
        self.assertLessEqual(res_r.peak_dbfs, -1.5)
        act_r = st_r[int(0.1 * sr_r) : int(1.8 * sr_r)]
        ild_r = 20.0 * np.log10(np.sqrt(np.mean(act_r[:, 1] ** 2)) / np.sqrt(np.mean(act_r[:, 0] ** 2)))
        self.assertGreaterEqual(ild_r, 6.0)
        self.assertLessEqual(ild_r, 12.0)

        # Center (0 deg): balanced L == R
        res_c = process_asmr_audio(self.wav_in, cue=VoiceDeliveryCue(mode="asmr", ear="center"), config=cfg)
        st_c, sr_c, _ = _decode_wav(res_c.audio)
        act_c = st_c[int(0.1 * sr_c) : int(1.8 * sr_c)]
        ild_c = abs(20.0 * np.log10(np.sqrt(np.mean(act_c[:, 0] ** 2)) / np.sqrt(np.mean(act_c[:, 1] ** 2))))
        self.assertLess(ild_c, 0.1)

        # pan_lr: starts left (+ILD) -> ends right (-ILD) with zero click discontinuities on smooth tone
        res_pan = process_asmr_audio(self.wav_in, cue=VoiceDeliveryCue(mode="asmr", ear="pan_lr"), config=cfg)
        st_p, sr_p, _ = _decode_wav(res_pan.audio)
        self.assertLessEqual(res_pan.peak_dbfs, -1.5)
        seg0 = st_p[int(0.05 * sr_p) : int(0.45 * sr_p)]
        seg1 = st_p[int(2.55 * sr_p) : int(2.95 * sr_p)]
        ild_start = 20.0 * np.log10(np.sqrt(np.mean(seg0[:, 0] ** 2)) / np.sqrt(np.mean(seg0[:, 1] ** 2)))
        ild_end = 20.0 * np.log10(np.sqrt(np.mean(seg1[:, 0] ** 2)) / np.sqrt(np.mean(seg1[:, 1] ** 2)))
        self.assertGreater(ild_start, 5.0)
        self.assertLess(ild_end, -5.0)

        # Smooth 440 Hz tone verifies zero frame-boundary clicks during dynamic pan.
        tone_t = np.arange(self.sr * 2, dtype=np.float32) / self.sr
        tone = (0.35 * np.sin(2.0 * np.pi * 440.0 * tone_t)).astype(np.float32)
        st_tone = render_binaural_hrir_numpy(tone, ear="pan_lr")
        mid_tone = st_tone[int(0.1 * self.sr) : int(1.9 * self.sr)]
        self.assertLess(float(np.max(np.abs(np.diff(mid_tone, n=2, axis=0)))), 0.01)

        # Room tone night_quiet adds ~-52 dBFS noise floor during the 2.0..2.5s silent pause.
        cfg_room = AsmrRuntimeConfig(
            enabled=True, mode="auto", dsp_profile="binaural_ear", room_tone="night_quiet", platform="webui"
        )
        res_room = process_asmr_audio(self.wav_in, cue=VoiceDeliveryCue(mode="asmr", ear="left"), config=cfg_room)
        st_room, sr_room, _ = _decode_wav(res_room.audio)
        pause = st_room[int(2.1 * sr_room) : int(2.45 * sr_room)]
        pause_db = float(20.0 * np.log10(np.sqrt(np.mean(pause**2)) + 1e-12))
        self.assertGreaterEqual(pause_db, -54.5)
        self.assertLessEqual(pause_db, -49.5)

    def test_disabled_or_normal_cue_is_strict_zero_overhead_passthrough(self):
        cfg_off = AsmrRuntimeConfig(enabled=False, dsp_profile="binaural_ear", platform="webui")
        res_off = process_asmr_audio(self.wav_in, cue=VoiceDeliveryCue(mode="asmr", ear="left"), config=cfg_off)
        self.assertEqual(res_off.backend, "passthrough")
        self.assertIs(res_off.audio, self.wav_in)

        cfg_on = AsmrRuntimeConfig(enabled=True, dsp_profile="binaural_ear", platform="webui")
        res_norm = process_asmr_audio(self.wav_in, cue=VoiceDeliveryCue(mode="normal"), config=cfg_on)
        self.assertEqual(res_norm.backend, "passthrough")
        self.assertIs(res_norm.audio, self.wav_in)


class HostVoiceDspDispatchTests(unittest.IsolatedAsyncioTestCase):
    async def test_native_voice_reply_dispatches_qq_mono_safe_vs_qq_stereo_file_vs_webui_binaural(self):
        from tests import test_astrbot_staging_host as _host_import  # noqa: F401
        from astrbot_host.voice import NativeVoiceReply

        sig = _make_speech_signal(48000, 1.5)
        raw_wav = encode_wav_int16(sig, 48000)

        with TemporaryDirectory(prefix="companion-asmr-host-dsp-") as root:
            wav_path = Path(root) / "tts.wav"
            wav_path.write_bytes(raw_wav)

            class DummyTTS:
                def __init__(self, provider_config, provider_settings):
                    self.provider_config = dict(provider_config)
                    self.provider_settings = dict(provider_settings)

                async def get_audio(self, _text):
                    return str(wav_path)

            provider = DummyTTS({"id": "dummy", "type": "fishaudio_tts_api", "model": "drama-3"}, {})
            context = NS(get_provider_by_id=lambda _: provider, get_all_tts_providers=lambda: [provider])
            span = AuthoredSpeech("轻轻闭上眼睛。", lang="zh", cue=VoiceDeliveryCue(lang="zh", mode="asmr", ear="left"))

            with patch("astrbot_host.voice.get_astrbot_temp_path", return_value=root):
                # 1. QQ voice bubble -> auto-downgraded mono WAV record
                qq_task = NS(scope=NS(kind=ScopeKind.PRIVATE, platform="aiocqhttp", session_id="1001"))
                qq_mono_cfg = AsmrRuntimeConfig(
                    enabled=True, mode="auto", dsp_profile="binaural_ear",
                    qq_stereo_mode="voice_bubble_mono_safe", platform="aiocqhttp",
                )
                r_qq_mono = await NativeVoiceReply(context).render(qq_task, span, provider_id="dummy", asmr_config=qq_mono_cfg)
                self.assertEqual(r_qq_mono["type"], "record")
                mono_bytes = base64.b64decode(r_qq_mono["data"]["file"][len("base64://"):])
                _, sr_m, ch_m = _decode_wav(mono_bytes)
                self.assertEqual((ch_m, sr_m), (1, 24000))

                # 2. QQ stereo_file -> returns type="file" with stereo MP3 payload
                qq_file_cfg = AsmrRuntimeConfig(
                    enabled=True, mode="auto", dsp_profile="binaural_ear",
                    qq_stereo_mode="stereo_file", platform="aiocqhttp",
                )
                r_qq_file = await NativeVoiceReply(context).render(qq_task, span, provider_id="dummy", asmr_config=qq_file_cfg)
                self.assertEqual(r_qq_file["type"], "file")
                self.assertTrue(r_qq_file["data"]["asmr_stereo"])
                self.assertEqual(r_qq_file["data"]["name"], "asmr_binaural.mp3")
                mp3_bytes = base64.b64decode(r_qq_file["data"]["file"][len("base64://"):])
                self.assertGreater(len(mp3_bytes), 1000)

                # 3. WebUI -> returns stereo binaural WAV record with verified left-ear ILD
                web_task = NS(scope=NS(kind=ScopeKind.PRIVATE, platform="webui", session_id="w1"))
                web_cfg = AsmrRuntimeConfig(
                    enabled=True, mode="auto", dsp_profile="binaural_ear", platform="webui",
                )
                r_web = await NativeVoiceReply(context).render(web_task, span, provider_id="dummy", asmr_config=web_cfg)
                self.assertEqual(r_web["type"], "record")
                web_bytes = base64.b64decode(r_web["data"]["file"][len("base64://"):])
                st, sr_w, ch_w = _decode_wav(web_bytes)
                self.assertEqual((ch_w, sr_w), (2, 48000))
                act = st[int(0.1 * sr_w) : int(1.2 * sr_w)]
                ild = 20.0 * np.log10(np.sqrt(np.mean(act[:, 0] ** 2)) / np.sqrt(np.mean(act[:, 1] ** 2)))
                self.assertGreaterEqual(ild, 6.0)
                self.assertLessEqual(ild, 12.0)


if __name__ == "__main__":
    unittest.main()
