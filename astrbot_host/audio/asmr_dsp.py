"""Channel-aware CPU ASMR acoustic DSP pipeline and near-field binaural HRIR engine.

Implements a dual-track pure-CPU mastering pipeline with zero CUDA dependencies
and zero temporary files:

- **Track A (`close_whisper`, QQ SILK 24 kHz mono-safe)**:
  Single-pipe FFmpeg close-mic mastering (75 Hz highpass, 180 Hz +2.5 dB proximity
  low-shelf, 6.8 kHz dynamic de-esser, gentle close-mic compressor, -1.5 dBFS
  lookahead limiter, 25 ms cosine fade-in/out), with a fast pure-NumPy fallback
  whenever FFmpeg is absent.
- **Track B (`binaural_ear`, 48 kHz stereo spatial ASMR)**:
  Pure-NumPy FFT overlap-add near-field HRIR convolution supporting static ear
  placement (``left`` -70 deg, ``right`` +70 deg, ``center`` 0 deg), click-free
  frame-interpolated cosine panning (``pan_lr`` / ``pan_rl``), optional -52 dBFS
  quiet night room tone, and stereo-linked peak limiting <= -1.5 dBFS.

Bundled HRIR provenance:
  ``hrir_sadie2_compact.npz`` is a clean-room analytically synthesized 7-angle
  near-field HRIR table (-90, -45, -20, 0, +20, +45, +90 deg; 256 taps @ 48 kHz)
  using Woodworth-Schlosberg ITD, Brown & Duda (1998) head-shadowing ILD, and
  minimum-phase pinna shaping, packaged in the compact schema compatible with
  SADIE II (University of York, CC-BY-4.0) and optional custom ``.sofa``/``.npz``
  user overrides. See ``THIRD_PARTY_NOTICES.md`` for full attribution details.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
import io
import logging
import math
from pathlib import Path
import struct
import subprocess
from time import perf_counter
import wave

import numpy as np

from companion_v2.conversation.asmr_adapters import AsmrRuntimeConfig
from companion_v2.conversation.voice_markup import VoiceDeliveryCue

logger = logging.getLogger(__name__)

DEFAULT_HRIR_PATH = Path(__file__).resolve().with_name("hrir_sadie2_compact.npz")
QQ_MONO_SAFE_PLATFORMS = frozenset({
    "aiocqhttp",
    "qq",
    "onebot",
    "onebot_v11",
    "qq_official",
    "napcat",
})

HRIR_AZIMUTHS_DEG = np.array([-90.0, -45.0, -20.0, 0.0, 20.0, 45.0, 90.0], dtype=np.float32)
HRIR_SAMPLE_RATE = 48000
HRIR_TAPS = 256
TRACK_A_SAMPLE_RATE = 24000
TRACK_B_SAMPLE_RATE = 48000
PEAK_CEILING_DBFS = -1.55  # Guarantees <= -1.50 dBFS even after int16 quantization.
PEAK_CEILING_LINEAR = float(10.0 ** (PEAK_CEILING_DBFS / 20.0))
ROOM_TONE_RMS_DBFS = -52.0
ROOM_TONE_RMS_LINEAR = float(10.0 ** (ROOM_TONE_RMS_DBFS / 20.0))
FADE_SECONDS = 0.025
EAR_LEFT_DEG = -70.0
EAR_RIGHT_DEG = 70.0
EAR_CENTER_DEG = 0.0


@dataclass(frozen=True)
class AsmrDspRoute:
    """Resolved channel-aware DSP track and delivery container."""

    track: str  # "off" | "track_a_mono" | "track_b_binaural"
    delivery_kind: str  # "record" | "stereo_file"
    output_format: str  # "wav" | "mp3"
    sample_rate: int
    channels: int


@dataclass(frozen=True)
class AsmrDspResult:
    """Processed audio payload with execution diagnostics."""

    audio: bytes
    route: AsmrDspRoute
    backend: str
    peak_dbfs: float
    elapsed_ms: float


@dataclass(frozen=True)
class HrirBank:
    """Cached compact near-field HRIR kernels and precomputed FFT spectra."""

    azimuths_deg: np.ndarray  # float32[K], ascending
    sample_rate: int
    hrir: np.ndarray  # float32[K, 2, T]
    hrir_minphase: np.ndarray  # float32[K, 2, T]
    itd_samples: np.ndarray  # float32[K, 2]
    minphase_spectra_2048: np.ndarray  # complex64[K, 2, 1025]
    pan_lut_az: np.ndarray  # float32[129], -90..+90 deg (1.4 deg resolution)
    pan_lut_2048: np.ndarray  # complex64[129, 2, 1025] (pre-baked minphase + smooth ITD phase)
    source_path: str


def _build_pan_lut_2048(
    azimuths_deg: np.ndarray,
    minphase_spectra_2048: np.ndarray,
    itd_samples: np.ndarray,
) -> tuple[np.ndarray, np.ndarray]:
    """Precompute a 129-angle (-90..+90 deg, 1.4 deg step) binaural FFT lookup table.

    Avoids millions of per-frame transcendental ``exp()`` calls during dynamic
    ``pan_lr`` / ``pan_rl`` overlap-add while remaining finer than human minimum
    audible angle (~2-3 deg).
    """
    n_fft = 2048
    omega = (2.0 * np.pi * np.fft.rfftfreq(n_fft, d=1.0)).astype(np.float32)
    lut_az = np.linspace(float(azimuths_deg[0]), float(azimuths_deg[-1]), 129, dtype=np.float32)
    hi = np.clip(np.searchsorted(azimuths_deg, lut_az, side="right"), 1, azimuths_deg.size - 1)
    lo = hi - 1
    denom = np.maximum(azimuths_deg[hi] - azimuths_deg[lo], 1e-6)
    w = ((lut_az - azimuths_deg[lo]) / denom).astype(np.float32)
    w_col = w[:, None]

    spec_l = (1.0 - w_col) * minphase_spectra_2048[lo, 0] + w_col * minphase_spectra_2048[hi, 0]
    spec_r = (1.0 - w_col) * minphase_spectra_2048[lo, 1] + w_col * minphase_spectra_2048[hi, 1]
    itd_l = (1.0 - w) * itd_samples[lo, 0] + w * itd_samples[hi, 0]
    itd_r = (1.0 - w) * itd_samples[lo, 1] + w * itd_samples[hi, 1]

    h_l = (spec_l * np.exp((-1j * itd_l[:, None] * omega[None, :]).astype(np.complex64))).astype(np.complex64)
    h_r = (spec_r * np.exp((-1j * itd_r[:, None] * omega[None, :]).astype(np.complex64))).astype(np.complex64)
    return lut_az, np.stack((h_l, h_r), axis=1)


def resolve_asmr_dsp_route(
    platform: str,
    dsp_profile: str,
    qq_stereo_mode: str = "voice_bubble_mono_safe",
) -> AsmrDspRoute:
    """Select the channel-safe ASMR DSP track for the target platform.

    QQ voice bubbles (SILK v3 24 kHz mono) ALWAYS route through Track A mono-safe
    mastering when ``qq_stereo_mode == "voice_bubble_mono_safe"`` to prevent
    binaural ITD comb-filtering on forced mono downmix. Stereo-capable channels
    (App/WebUI/Together/Live) and QQ ``stereo_file`` mode use Track B binaural
    HRTF when ``dsp_profile == "binaural_ear"``.
    """
    profile = str(dsp_profile or "off").strip().lower()
    if profile == "off":
        return AsmrDspRoute("off", "record", "wav", TRACK_A_SAMPLE_RATE, 1)
    if profile == "close_whisper":
        return AsmrDspRoute("track_a_mono", "record", "wav", TRACK_A_SAMPLE_RATE, 1)
    if profile == "binaural_ear":
        norm_platform = str(platform or "").strip().lower()
        if norm_platform in QQ_MONO_SAFE_PLATFORMS:
            if str(qq_stereo_mode or "").strip().lower() == "stereo_file":
                return AsmrDspRoute("track_b_binaural", "stereo_file", "mp3", TRACK_B_SAMPLE_RATE, 2)
            return AsmrDspRoute("track_a_mono", "record", "wav", TRACK_A_SAMPLE_RATE, 1)
        return AsmrDspRoute("track_b_binaural", "record", "wav", TRACK_B_SAMPLE_RATE, 2)
    return AsmrDspRoute("track_a_mono", "record", "wav", TRACK_A_SAMPLE_RATE, 1)


# ---------------------------------------------------------------------------
# Analytical near-field 7-angle HRIR synthesizer (reproducible clean-room)
# ---------------------------------------------------------------------------

def _minphase_from_magnitude(mag: np.ndarray, *, n_fft: int = 2048, n_taps: int = HRIR_TAPS) -> np.ndarray:
    """Construct a causal minimum-phase impulse response from half-spectrum magnitude."""
    log_mag = np.log(np.maximum(mag.astype(np.float64), 1e-8))
    cepstrum = np.fft.irfft(log_mag, n=n_fft)
    win = np.zeros(n_fft, dtype=np.float64)
    win[0] = 1.0
    win[1 : n_fft // 2] = 2.0
    win[n_fft // 2] = 1.0
    ir = np.fft.irfft(np.exp(np.fft.rfft(cepstrum * win)), n=n_fft)[:n_taps]
    fade = 0.5 * (1.0 + np.cos(np.linspace(0.0, np.pi, 32)))
    ir[-32:] *= fade
    return ir


def _nearfield_ear_magnitude(freqs: np.ndarray, phi: float) -> np.ndarray:
    """Analytical near-field head-shadowing + pinna magnitude response.

    ``phi`` is the angle in radians between the source direction and the ear's
    outward normal (0 = directly facing the ear, pi/2 = straight ahead, pi =
    shadowed on the opposite side of the head).
    """
    head_radius = 0.0875
    speed_of_sound = 343.0
    source_dist = 0.23

    r_ear = math.sqrt(source_dist**2 + head_radius**2 - 2.0 * source_dist * head_radius * math.cos(phi))
    r_center = math.sqrt(source_dist**2 + head_radius**2)
    g_nf = (r_center / r_ear) ** 0.78

    # Brown & Duda (1998) spherical-head diffraction shelf.
    omega_0 = 2.0 * speed_of_sound / head_radius
    alpha_min = 0.18
    theta_min = math.radians(150.0)
    alpha = 1.0 + 0.5 * alpha_min + (1.0 - 0.5 * alpha_min) * math.cos(min(phi, theta_min) / theta_min * math.pi)
    w_ratio = (2.0 * np.pi * freqs) / omega_0
    h_bd = np.sqrt((1.0 + (alpha * w_ratio) ** 2) / (1.0 + w_ratio**2))

    alpha_c = 1.0 + 0.5 * alpha_min + (1.0 - 0.5 * alpha_min) * math.cos((0.5 * math.pi) / theta_min * math.pi)
    h_bd_c = np.sqrt((1.0 + (alpha_c * w_ratio) ** 2) / (1.0 + w_ratio**2))
    h_rel = h_bd / np.maximum(h_bd_c, 1e-6)

    # Pinna concha presence (+1.4 dB @ 3.4 kHz), natural notch (-2.2 dB @ 7.8 kHz),
    # and ipsilateral near-field low-frequency proximity warmth (+1.5 dB < 260 Hz).
    ipsi_weight = 0.5 * (1.0 + math.cos(phi))
    concha_db = 1.4 * ipsi_weight * np.exp(-0.5 * ((freqs - 3400.0) / 1100.0) ** 2)
    notch_db = -2.2 * (0.4 + 0.6 * ipsi_weight) * np.exp(-0.5 * ((freqs - 7800.0) / 950.0) ** 2)
    prox_db = 1.5 * ipsi_weight / (1.0 + (freqs / 260.0) ** 2)
    pinna_gain = np.power(10.0, (concha_db + notch_db + prox_db) / 20.0)
    rolloff = 1.0 / np.sqrt(1.0 + (freqs / 17500.0) ** 6)
    return g_nf * h_rel * pinna_gain * rolloff


def generate_compact_nearfield_hrir() -> dict[str, np.ndarray]:
    """Generate the compact 7-angle 48 kHz near-field binaural HRIR dictionary."""
    n_fft = 2048
    fs = HRIR_SAMPLE_RATE
    freqs = np.fft.rfftfreq(n_fft, d=1.0 / fs)
    omega = 2.0 * np.pi * freqs / fs
    head_radius = 0.0875
    speed_of_sound = 343.0
    d0 = 24.0
    max_tau = (head_radius / speed_of_sound) * (0.5 * math.pi + 1.0) * fs

    hrir_min = np.zeros((len(HRIR_AZIMUTHS_DEG), 2, HRIR_TAPS), dtype=np.float32)
    hrir_full = np.zeros((len(HRIR_AZIMUTHS_DEG), 2, HRIR_TAPS), dtype=np.float32)
    itd_samples = np.zeros((len(HRIR_AZIMUTHS_DEG), 2), dtype=np.float32)

    for idx, az_deg in enumerate(HRIR_AZIMUTHS_DEG):
        theta = math.radians(float(az_deg))
        phi_l = 0.5 * math.pi + theta
        phi_r = 0.5 * math.pi - theta
        # Smooth C^inf Woodworth-Schlosberg ITD across 0 deg for glitch-free panning.
        tau_signed = (head_radius / speed_of_sound) * (theta + math.sin(theta)) * fs
        delay_l = d0 + 0.5 * (max_tau + tau_signed)
        delay_r = d0 + 0.5 * (max_tau - tau_signed)
        itd_samples[idx, 0] = delay_l
        itd_samples[idx, 1] = delay_r

        for ch, (phi, delay) in enumerate(((phi_l, delay_l), (phi_r, delay_r))):
            mag = _nearfield_ear_magnitude(freqs, phi)
            ir_m = _minphase_from_magnitude(mag, n_fft=n_fft, n_taps=HRIR_TAPS)
            hrir_min[idx, ch] = ir_m.astype(np.float32)
            spec = np.fft.rfft(ir_m, n=n_fft) * np.exp(-1j * omega * delay)
            ir_d = np.fft.irfft(spec, n=n_fft)[:HRIR_TAPS]
            fade = 0.5 * (1.0 + np.cos(np.linspace(0.0, np.pi, 24)))
            ir_d[-24:] *= fade
            hrir_full[idx, ch] = ir_d.astype(np.float32)

    center_idx = int(np.argmin(np.abs(HRIR_AZIMUTHS_DEG)))
    center_gain = float(np.sqrt(np.mean(np.abs(np.fft.rfft(hrir_min[center_idx, 0], n=n_fft)[1:400]) ** 2)))
    scale = 0.85 / max(center_gain, 1e-6)
    hrir_min *= scale
    hrir_full *= scale

    return {
        "azimuths_deg": HRIR_AZIMUTHS_DEG.copy(),
        "sample_rate": np.int32(fs),
        "hrir": hrir_full,
        "hrir_minphase": hrir_min,
        "itd_samples": itd_samples,
        "provenance": np.array(
            "Clean-room analytical near-field HRIR (Woodworth-Schlosberg ITD + Brown-Duda ILD + pinna cues); "
            "7-angle compact schema compatible with University of York SADIE II (CC-BY-4.0).",
            dtype="<U220",
        ),
    }


def write_compact_hrir_npz(destination: Path | str = DEFAULT_HRIR_PATH) -> Path:
    """Bake the compact 7-angle near-field HRIR ``.npz`` asset cleanly."""
    dest = Path(destination)
    dest.parent.mkdir(parents=True, exist_ok=True)
    payload = generate_compact_nearfield_hrir()
    np.savez_compressed(dest, **payload)
    return dest


def _extract_minphase_and_itd(hrir: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Derive minimum-phase HRIRs and onset delays from raw causal HRIR taps."""
    k, ch_count, taps = hrir.shape
    n_fft = max(2048, 1 << int(math.ceil(math.log2(max(taps * 4, 256)))))
    minphase = np.zeros_like(hrir, dtype=np.float32)
    itd = np.zeros((k, ch_count), dtype=np.float32)
    for i in range(k):
        for c in range(ch_count):
            ir = hrir[i, c].astype(np.float64)
            peak_idx = int(np.argmax(np.abs(ir)))
            # Estimate causal onset delay at 15% of peak before the main impulse.
            thresh = 0.15 * float(np.abs(ir[peak_idx]))
            onset = peak_idx
            for s in range(peak_idx, -1, -1):
                if abs(ir[s]) >= thresh:
                    onset = s
                elif peak_idx - s > 2:
                    break
            itd[i, c] = float(onset)
            mag = np.abs(np.fft.rfft(ir, n=n_fft))
            minphase[i, c] = _minphase_from_magnitude(mag, n_fft=n_fft, n_taps=taps).astype(np.float32)
    return minphase, itd


def _load_sofa_hrir(sofa_path: Path) -> HrirBank:
    """Load a user-supplied custom ``.sofa`` HRIR file using optional SOFA/HDF5 libs."""
    positions = None
    data_ir = None
    sample_rate = HRIR_SAMPLE_RATE
    try:
        import pysofaconventions as pysofa  # type: ignore

        sofa = pysofa.SOFAFile(str(sofa_path), "r")
        try:
            positions = np.asarray(sofa.getVariableValue("SourcePosition"), dtype=np.float64)
            data_ir = np.asarray(sofa.getVariableValue("Data.IR"), dtype=np.float32)
            sr_arr = np.asarray(sofa.getVariableValue("Data.SamplingRate"), dtype=np.float64).reshape(-1)
            if sr_arr.size:
                sample_rate = int(round(float(sr_arr[0])))
        finally:
            sofa.close()
    except Exception:
        import h5py  # type: ignore

        with h5py.File(str(sofa_path), "r") as handle:
            positions = np.asarray(handle["SourcePosition"][:], dtype=np.float64)
            data_ir = np.asarray(handle["Data.IR"][:], dtype=np.float32)
            sr_arr = np.asarray(handle["Data.SamplingRate"][:], dtype=np.float64).reshape(-1)
            if sr_arr.size:
                sample_rate = int(round(float(sr_arr[0])))

    if positions is None or data_ir is None or data_ir.ndim != 3 or data_ir.shape[1] < 2:
        raise ValueError("SOFA file missing required SourcePosition / Data.IR arrays")

    # SOFA spherical azimuth: 0 front, +90 left, 270 (-90) right -> convert to our convention (-90 left, +90 right).
    sofa_az = np.mod(positions[:, 0] + 180.0, 360.0) - 180.0
    elev = positions[:, 1]
    our_az = -sofa_az
    selected = []
    for target_az in HRIR_AZIMUTHS_DEG:
        dist = (our_az - float(target_az)) ** 2 + (elev * 2.0) ** 2
        best = int(np.argmin(dist))
        pair = data_ir[best, :2, :]
        if sample_rate != HRIR_SAMPLE_RATE:
            pair = np.stack(
                [_resample_fft(pair[0], sample_rate, HRIR_SAMPLE_RATE),
                 _resample_fft(pair[1], sample_rate, HRIR_SAMPLE_RATE)],
                axis=0,
            )
        if pair.shape[1] >= HRIR_TAPS:
            pair = pair[:, :HRIR_TAPS].copy()
        else:
            padded = np.zeros((2, HRIR_TAPS), dtype=np.float32)
            padded[:, : pair.shape[1]] = pair
            pair = padded
        selected.append(pair.astype(np.float32))
    hrir = np.stack(selected, axis=0)
    hrir_min, itd = _extract_minphase_and_itd(hrir)
    spectra = np.fft.rfft(hrir_min, n=2048, axis=-1).astype(np.complex64)
    lut_az, lut_2048 = _build_pan_lut_2048(HRIR_AZIMUTHS_DEG, spectra, itd)
    return HrirBank(
        azimuths_deg=HRIR_AZIMUTHS_DEG.copy(),
        sample_rate=HRIR_SAMPLE_RATE,
        hrir=hrir,
        hrir_minphase=hrir_min,
        itd_samples=itd,
        minphase_spectra_2048=spectra,
        pan_lut_az=lut_az,
        pan_lut_2048=lut_2048,
        source_path=str(sofa_path),
    )


def _load_npz_hrir(npz_path: Path) -> HrirBank:
    with np.load(npz_path, allow_pickle=False) as data:
        azimuths = np.asarray(data["azimuths_deg"], dtype=np.float32).reshape(-1)
        sample_rate = int(np.asarray(data["sample_rate"]).reshape(-1)[0])
        hrir = np.asarray(data["hrir"], dtype=np.float32)
        if hrir.ndim != 3 or hrir.shape[0] != azimuths.size or hrir.shape[1] != 2:
            raise ValueError("Invalid HRIR array shape in .npz")
        order = np.argsort(azimuths)
        azimuths = azimuths[order]
        hrir = hrir[order]
        if "hrir_minphase" in data and "itd_samples" in data:
            hrir_min = np.asarray(data["hrir_minphase"], dtype=np.float32)[order]
            itd = np.asarray(data["itd_samples"], dtype=np.float32)[order]
        else:
            hrir_min, itd = _extract_minphase_and_itd(hrir)
    spectra = np.fft.rfft(hrir_min, n=2048, axis=-1).astype(np.complex64)
    lut_az, lut_2048 = _build_pan_lut_2048(azimuths, spectra, itd)
    return HrirBank(
        azimuths_deg=azimuths,
        sample_rate=sample_rate,
        hrir=hrir,
        hrir_minphase=hrir_min,
        itd_samples=itd,
        minphase_spectra_2048=spectra,
        pan_lut_az=lut_az,
        pan_lut_2048=lut_2048,
        source_path=str(npz_path),
    )


@lru_cache(maxsize=4)
def _load_hrir_bank_cached(resolved_path: str) -> HrirBank:
    path = Path(resolved_path)
    if path.suffix.lower() == ".sofa":
        return _load_sofa_hrir(path)
    return _load_npz_hrir(path)


def load_hrir_bank(custom_path: str | Path | None = None) -> HrirBank:
    """Load an HRIR bank from ``custom_path`` (``.sofa``/``.npz``) or bundled compact ``.npz``."""
    if custom_path:
        candidate = Path(custom_path)
        if candidate.is_file():
            try:
                return _load_hrir_bank_cached(str(candidate.resolve()))
            except Exception as error:
                logger.warning(
                    "[CompanionV2] 自定义 HRIR 加载失败，回退内置紧凑 HRIR path=%s error_type=%s",
                    candidate.name,
                    type(error).__name__,
                )
    if DEFAULT_HRIR_PATH.is_file():
        return _load_hrir_bank_cached(str(DEFAULT_HRIR_PATH.resolve()))
    # Safety net if bundled asset is missing in a partial checkout.
    payload = generate_compact_nearfield_hrir()
    hrir_min = payload["hrir_minphase"]
    spectra = np.fft.rfft(hrir_min, n=2048, axis=-1).astype(np.complex64)
    lut_az, lut_2048 = _build_pan_lut_2048(payload["azimuths_deg"], spectra, payload["itd_samples"])
    return HrirBank(
        azimuths_deg=payload["azimuths_deg"],
        sample_rate=int(payload["sample_rate"]),
        hrir=payload["hrir"],
        hrir_minphase=hrir_min,
        itd_samples=payload["itd_samples"],
        minphase_spectra_2048=spectra,
        pan_lut_az=lut_az,
        pan_lut_2048=lut_2048,
        source_path="memory:analytical",
    )


# ---------------------------------------------------------------------------
# In-memory audio decode / resample / encode helpers (zero temp files)
# ---------------------------------------------------------------------------

def _is_wav_bytes(data: bytes) -> bool:
    return len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WAVE"


def _resolve_ffmpeg() -> str | None:
    try:
        from ..subprocess_kit import resolve_media_binary

        found = resolve_media_binary("ffmpeg")
        if found:
            return found
    except Exception:
        pass
    import shutil

    return shutil.which("ffmpeg")


def _run_ffmpeg_pipe(args: list[str], input_bytes: bytes, *, timeout: float = 30.0) -> bytes:
    from ..subprocess_kit import run_managed_subprocess_sync
    from companion_v2.runtime.windows_job_object import attach_process_to_host_job

    result = run_managed_subprocess_sync(
        args,
        timeout=timeout,
        input_bytes=input_bytes,
        host_job_attacher=attach_process_to_host_job,
    )
    if result.returncode != 0 or not result.stdout:
        raise subprocess.CalledProcessError(
            result.returncode, args, output=result.stdout, stderr=result.stderr
        )
    return result.stdout


def decode_audio_mono_f32(audio: bytes) -> tuple[np.ndarray, int]:
    """Decode WAV/MP3/OGG/FLAC bytes in memory to mono float32 in ``[-1, 1]``."""
    if _is_wav_bytes(audio):
        with wave.open(io.BytesIO(audio), "rb") as stream:
            channels = stream.getnchannels()
            sampwidth = stream.getsampwidth()
            sample_rate = stream.getframerate()
            raw = stream.readframes(stream.getnframes())
        if not raw or sample_rate <= 0:
            return np.zeros(0, dtype=np.float32), max(sample_rate, TRACK_B_SAMPLE_RATE)
        if sampwidth == 2:
            samples = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0
        elif sampwidth == 4:
            samples = np.frombuffer(raw, dtype="<i4").astype(np.float32) / 2147483648.0
        elif sampwidth == 1:
            samples = (np.frombuffer(raw, dtype=np.uint8).astype(np.float32) - 128.0) / 128.0
        elif sampwidth == 3:
            # 24-bit signed little-endian PCM
            raw_u8 = np.frombuffer(raw, dtype=np.uint8).reshape(-1, 3)
            vals = (
                raw_u8[:, 0].astype(np.int32)
                | (raw_u8[:, 1].astype(np.int32) << 8)
                | (raw_u8[:, 2].astype(np.int8).astype(np.int32) << 16)
            )
            samples = vals.astype(np.float32) / 8388608.0
        else:
            raise ValueError(f"Unsupported WAV sample width: {sampwidth}")
        if channels > 1:
            samples = samples.reshape(-1, channels).mean(axis=1, dtype=np.float32)
        return np.ascontiguousarray(samples, dtype=np.float32), int(sample_rate)

    # Non-WAV (MP3 / OGG / FLAC): prefer PyAV in-memory decode, fallback to single-pipe FFmpeg.
    try:
        import av  # type: ignore

        container = av.open(io.BytesIO(audio), mode="r")
        try:
            streams = getattr(container.streams, "audio", ())
            if not streams:
                raise ValueError("No audio stream found")
            rate = int(getattr(streams[0], "rate", TRACK_B_SAMPLE_RATE) or TRACK_B_SAMPLE_RATE)
            resampler = av.AudioResampler(format="flt", layout="mono", rate=rate)
            chunks = []
            for frame in container.decode(audio=0):
                for resampled in resampler.resample(frame):
                    arr = resampled.to_ndarray()
                    chunks.append(np.asarray(arr, dtype=np.float32).reshape(-1))
            for resampled in resampler.resample(None):
                arr = resampled.to_ndarray()
                chunks.append(np.asarray(arr, dtype=np.float32).reshape(-1))
            if chunks:
                return np.concatenate(chunks).astype(np.float32, copy=False), rate
        finally:
            container.close()
    except Exception:
        pass

    ffmpeg = _resolve_ffmpeg()
    if not ffmpeg:
        raise ValueError("Cannot decode non-WAV audio without PyAV or FFmpeg")
    wav_bytes = _run_ffmpeg_pipe(
        [
            ffmpeg, "-nostdin", "-hide_banner", "-loglevel", "error",
            "-i", "pipe:0",
            "-ac", "1", "-c:a", "pcm_s16le", "-f", "wav", "pipe:1",
        ],
        audio,
    )
    return decode_audio_mono_f32(wav_bytes)


def encode_wav_int16(samples: np.ndarray, sample_rate: int) -> bytes:
    """Encode mono ``(N,)`` or stereo ``(N, 2)`` float32 audio into PCM16 WAV bytes."""
    arr = np.asarray(samples, dtype=np.float32)
    if arr.ndim == 1:
        channels = 1
        pcm = np.clip(np.round(arr * 32767.0), -32768.0, 32767.0).astype("<i2")
    elif arr.ndim == 2 and arr.shape[1] == 2:
        channels = 2
        pcm = np.clip(np.round(arr * 32767.0), -32768.0, 32767.0).astype("<i2").reshape(-1)
    else:
        raise ValueError(f"Expected (N,) or (N, 2) samples, got shape {arr.shape}")
    raw = pcm.tobytes()
    header = (
        b"RIFF"
        + struct.pack("<I", 36 + len(raw))
        + b"WAVEfmt "
        + struct.pack(
            "<IHHIIHH",
            16,
            1,
            channels,
            int(sample_rate),
            int(sample_rate) * channels * 2,
            channels * 2,
            16,
        )
        + b"data"
        + struct.pack("<I", len(raw))
    )
    return header + raw


def encode_stereo_mp3(wav_bytes: bytes, *, bitrate: int = 192_000) -> bytes:
    """Encode stereo WAV bytes to 192 kbps MP3 in memory (PyAV first, FFmpeg pipe fallback)."""
    try:
        import av  # type: ignore

        in_buf = io.BytesIO(wav_bytes)
        out_buf = io.BytesIO()
        in_container = av.open(in_buf, mode="r")
        try:
            in_stream = in_container.streams.audio[0]
            rate = int(getattr(in_stream, "rate", TRACK_B_SAMPLE_RATE) or TRACK_B_SAMPLE_RATE)
            out_container = av.open(out_buf, mode="w", format="mp3")
            try:
                out_stream = out_container.add_stream("libmp3lame", rate=rate, layout="stereo")
                out_stream.bit_rate = int(bitrate)
                resampler = av.AudioResampler(format=out_stream.format.name, layout="stereo", rate=out_stream.rate)
                for frame in in_container.decode(audio=0):
                    for resampled in resampler.resample(frame):
                        for packet in out_stream.encode(resampled):
                            out_container.mux(packet)
                for resampled in resampler.resample(None):
                    for packet in out_stream.encode(resampled):
                        out_container.mux(packet)
                for packet in out_stream.encode(None):
                    out_container.mux(packet)
            finally:
                out_container.close()
        finally:
            in_container.close()
        encoded = out_buf.getvalue()
        if encoded:
            return encoded
    except Exception:
        pass

    ffmpeg = _resolve_ffmpeg()
    if ffmpeg:
        try:
            return _run_ffmpeg_pipe(
                [
                    ffmpeg, "-nostdin", "-hide_banner", "-loglevel", "error",
                    "-f", "wav", "-i", "pipe:0",
                    "-codec:a", "libmp3lame", "-b:a", f"{int(bitrate) // 1000}k",
                    "-ac", "2", "-f", "mp3", "pipe:1",
                ],
                wav_bytes,
            )
        except Exception as error:
            logger.warning("[CompanionV2] 立体声 MP3 编码回退 WAV error_type=%s", type(error).__name__)
    return wav_bytes


def _resample_fft(samples: np.ndarray, src_sr: int, dst_sr: int) -> np.ndarray:
    """Fast band-limited FFT resampler for 1D float32 audio."""
    if src_sr == dst_sr or samples.size == 0:
        return np.asarray(samples, dtype=np.float32)
    n_in = int(samples.size)
    n_out = max(1, int(round(n_in * float(dst_sr) / float(src_sr))))
    spec = np.fft.rfft(samples.astype(np.float32, copy=False))
    n_bins_out = n_out // 2 + 1
    out_spec = np.zeros(n_bins_out, dtype=np.complex64)
    copy_bins = min(spec.size, n_bins_out)
    out_spec[:copy_bins] = spec[:copy_bins]
    out = np.fft.irfft(out_spec, n=n_out).astype(np.float32)
    out *= float(n_out) / float(n_in)
    return out


# ---------------------------------------------------------------------------
# Pure-NumPy DSP primitives (fade, linked limiter, close-mic mastering, HRIR)
# ---------------------------------------------------------------------------

def _apply_cosine_fades(samples: np.ndarray, sample_rate: int, fade_seconds: float = FADE_SECONDS, *, inplace: bool = False) -> np.ndarray:
    """Apply smooth raised-cosine fade-in and fade-out (click-free boundaries)."""
    out = samples if (inplace and samples.dtype == np.float32 and samples.flags.writeable) else np.array(samples, dtype=np.float32, copy=True)
    n = out.shape[0]
    fade_len = min(int(round(sample_rate * fade_seconds)), n // 2)
    if fade_len <= 1:
        return out
    t = np.linspace(0.0, np.pi, fade_len, dtype=np.float32)
    fade_in = 0.5 * (1.0 - np.cos(t))
    fade_out = fade_in[::-1]
    if out.ndim == 2:
        out[:fade_len] *= fade_in[:, None]
        out[-fade_len:] *= fade_out[:, None]
    else:
        out[:fade_len] *= fade_in
        out[-fade_len:] *= fade_out
    return out


@lru_cache(maxsize=8)
def _cached_eq_deess_curves(sr: int, n_fft: int) -> tuple[np.ndarray, np.ndarray | None, np.ndarray | None]:
    """Precompute static close-mic EQ curve and 6.8 kHz de-esser bell for ``(sr, n_fft)``."""
    freqs = np.fft.rfftfreq(n_fft, d=1.0 / sr).astype(np.float32)
    freqs_safe = np.maximum(freqs, np.float32(1.0))
    hp = 1.0 / np.sqrt(1.0 + (np.float32(75.0) / freqs_safe) ** 4)
    hp[0] = 0.0
    shelf_linear = np.float32(10.0 ** (2.5 / 20.0))
    lowshelf = np.float32(1.0) + (shelf_linear - np.float32(1.0)) / (
        np.float32(1.0) + (freqs_safe / np.float32(180.0)) ** 2.4
    )
    static_eq = (hp * lowshelf).astype(np.float32)

    sib_center = 6800.0
    if sib_center < 0.48 * sr:
        bw = sib_center / 2.2
        sib_bell = np.exp(-0.5 * ((freqs - sib_center) / (0.6 * bw)) ** 2).astype(np.float32)
        bell_mask = sib_bell > 0.05
        return static_eq, sib_bell[bell_mask].astype(np.float32), bell_mask
    return static_eq, None, None


@lru_cache(maxsize=8)
def _cached_hann_window(win_len: int) -> tuple[np.ndarray, float]:
    window = (0.5 * (1.0 - np.cos(2.0 * np.pi * np.arange(win_len, dtype=np.float32) / win_len))).astype(np.float32)
    return window, float(np.sum(window * window))


def _block_linear_gain_f32(blk_gain: np.ndarray, block: int, n: int) -> np.ndarray:
    """Fast float32 piecewise-linear upsampling of per-block gains (avoids float64 np.interp)."""
    n_blocks = blk_gain.size
    if n_blocks <= 1:
        return np.full(n, float(blk_gain[0]) if n_blocks else 1.0, dtype=np.float32)
    g0 = blk_gain[:, None]
    g1 = np.empty_like(g0)
    g1[:-1, 0] = blk_gain[1:]
    g1[-1, 0] = blk_gain[-1]
    ramp = np.linspace(0.0, 1.0, block, endpoint=False, dtype=np.float32)[None, :]
    return (g0 + (g1 - g0) * ramp).reshape(-1)[:n]


def _linked_peak_limiter(
    samples: np.ndarray,
    sample_rate: int,
    *,
    ceiling: float = PEAK_CEILING_LINEAR,
) -> np.ndarray:
    """Stereo-linked smooth peak limiter strictly enforcing ``peak <= ceiling``.

    Using linked stereo peak detection preserves interaural level differences
    (ILD) without skewing left/right balance on transient peaks.
    """
    out = np.asarray(samples, dtype=np.float32)
    if out.size == 0:
        return out
    abs_sig = np.max(np.abs(out), axis=1) if out.ndim == 2 else np.abs(out)
    peak = float(np.max(abs_sig))
    if peak <= ceiling:
        return out.copy()

    # Smooth block lookahead gain envelope (5 ms blocks) + fast float32 linear ramp.
    block = max(32, int(round(sample_rate * 0.005)))
    n = abs_sig.size
    n_blocks = int(math.ceil(n / block))
    padded = np.zeros(n_blocks * block, dtype=np.float32)
    padded[:n] = abs_sig
    block_peaks = padded.reshape(n_blocks, block).max(axis=1)
    if n_blocks > 1:
        block_peaks[:-1] = np.maximum(block_peaks[:-1], block_peaks[1:])
    target_gain = np.minimum(np.float32(1.0), np.float32(ceiling) / np.maximum(block_peaks, np.float32(1e-8)))

    release_coeff = math.exp(-block / max(sample_rate * 0.050, 1.0))
    smooth_gain = target_gain.copy()
    g = float(smooth_gain[0])
    for i in range(1, n_blocks):
        t_g = float(target_gain[i])
        g = t_g if t_g < g else (t_g + (g - t_g) * release_coeff)
        smooth_gain[i] = g

    sample_gain = _block_linear_gain_f32(smooth_gain, block, n)
    limited = out.copy()
    if limited.ndim == 2:
        limited *= sample_gain[:, None]
    else:
        limited *= sample_gain
    post_abs = np.max(np.abs(limited), axis=1) if limited.ndim == 2 else np.abs(limited)
    over = post_abs > ceiling
    if np.any(over):
        clamp = np.float32(ceiling) / post_abs[over]
        if limited.ndim == 2:
            limited[over] *= clamp[:, None]
        else:
            limited[over] *= clamp
    return limited


def _peak_dbfs(samples: np.ndarray) -> float:
    if samples.size == 0:
        return -120.0
    peak = float(np.max(np.abs(samples)))
    return float(20.0 * math.log10(max(peak, 1e-9)))


def _apply_close_mic_compressor(y: np.ndarray, sr: int) -> np.ndarray:
    """Gentle close-mic RMS compressor (-22 dBFS, 2.4:1, 6 dB knee, +2 dB makeup)."""
    n = y.size
    if n == 0:
        return y
    comp_blk = max(128, int(round(sr * 0.015)))
    n_cblk = int(math.ceil(n / comp_blk))
    c_pad = np.zeros(n_cblk * comp_blk, dtype=np.float32)
    c_pad[:n] = y
    blk_rms = np.sqrt(np.mean(c_pad.reshape(n_cblk, comp_blk) ** 2, axis=1) + np.float32(1e-12))
    blk_db = np.float32(20.0) * np.log10(np.maximum(blk_rms, np.float32(1e-6)))

    c_thresh = np.float32(-22.0)
    c_ratio = np.float32(2.4)
    c_knee = np.float32(6.0)
    c_makeup = np.float32(2.0)
    over = blk_db - c_thresh
    gain_db = np.zeros(n_cblk, dtype=np.float32)
    soft_region = (over > -c_knee * 0.5) & (over < c_knee * 0.5)
    above_region = over >= c_knee * 0.5
    gain_db[soft_region] = (
        (1.0 / c_ratio - 1.0) * ((over[soft_region] + c_knee * 0.5) ** 2) / (2.0 * c_knee)
    )
    gain_db[above_region] = (1.0 / c_ratio - 1.0) * over[above_region]
    gain_db += c_makeup

    c_att = math.exp(-comp_blk / max(sr * 0.015, 1.0))
    c_rel = math.exp(-comp_blk / max(sr * 0.180, 1.0))
    smooth_db = np.zeros(n_cblk, dtype=np.float32)
    g_db = float(gain_db[0])
    for i in range(n_cblk):
        t_db = float(gain_db[i])
        g_db = (t_db + (g_db - t_db) * c_att) if t_db < g_db else (t_db + (g_db - t_db) * c_rel)
        smooth_db[i] = g_db
    blk_gain = np.power(np.float32(10.0), smooth_db / np.float32(20.0))
    return (y * _block_linear_gain_f32(blk_gain, comp_blk, n)).astype(np.float32, copy=False)


def _apply_eq_deess_stft(
    spec: np.ndarray,
    *,
    sr: int,
    hop: int,
    window_energy: float,
    n_fft: int,
) -> np.ndarray:
    """Apply cached 75 Hz highpass, 180 Hz +2.5 dB lowshelf, and masked 6.8 kHz de-esser."""
    static_eq, bell_vals, bell_mask = _cached_eq_deess_curves(sr, n_fft)
    spec *= static_eq[None, :]

    if bell_vals is not None and bell_mask is not None:
        sub = spec[:, bell_mask]
        norm_factor = max(window_energy * n_fft, 1.0)
        sib_power = np.float32(2.0) * np.sum(
            (sub.real * sub.real + sub.imag * sub.imag) * (bell_vals[None, :] ** 2),
            axis=1,
        )
        sib_rms = np.sqrt(np.maximum(sib_power / np.float32(norm_factor), np.float32(1e-12)))
        sib_db = np.float32(20.0) * np.log10(np.maximum(sib_rms, np.float32(1e-6)))
        excess_db = np.maximum(np.float32(0.0), sib_db - np.float32(-24.0))
        if float(np.max(excess_db)) > 0.01:
            target_cut_db = np.minimum(np.float32(12.0), excess_db * np.float32(1.0 - 1.0 / 3.5))
            n_frames = spec.shape[0]
            att_c = math.exp(-hop / max(sr * 0.005, 1.0))
            rel_c = math.exp(-hop / max(sr * 0.060, 1.0))
            env_cut = np.zeros(n_frames, dtype=np.float32)
            c_val = 0.0
            for i in range(n_frames):
                t_c = float(target_cut_db[i])
                c_val = (t_c + (c_val - t_c) * att_c) if t_c > c_val else (t_c + (c_val - t_c) * rel_c)
                env_cut[i] = c_val
            spec[:, bell_mask] *= np.power(
                np.float32(10.0), -(env_cut[:, None] * bell_vals[None, :]) / np.float32(20.0)
            )
    return spec


def master_close_whisper_numpy(
    mono: np.ndarray,
    sample_rate: int,
    *,
    target_sample_rate: int | None = None,
) -> tuple[np.ndarray, int]:
    """Pure-NumPy close-mic ASMR mono mastering (<25 ms per 10 s @ 24 kHz).

    Applies:
      1. 75 Hz high-pass (cuts subsonic rumble & plosives)
      2. 180 Hz +2.5 dB warm proximity low-shelf
      3. Dynamic 6.8 kHz (Q=2.2) sibilance de-esser (threshold -24 dBFS, ratio 3.5)
      4. Gentle close-mic RMS compressor (-22 dBFS, 2.4:1, 6 dB soft knee, +2 dB makeup)
      5. Smooth peak limiter strictly <= -1.55 dBFS
      6. 25 ms raised-cosine fade-in & fade-out
    """
    x = np.asarray(mono, dtype=np.float32)
    sr = int(sample_rate)
    if x.size == 0:
        out_sr = int(target_sample_rate or sr)
        return np.zeros(0, dtype=np.float32), out_sr

    if target_sample_rate and target_sample_rate != sr:
        x = _resample_fft(x, sr, int(target_sample_rate))
        sr = int(target_sample_rate)

    n = x.size
    win_len = 2048 if sr <= 24000 else 4096
    hop = win_len // 2
    n_fft = win_len

    pad_tail = (hop - (n % hop)) % hop + win_len
    padded = np.pad(x, (hop, pad_tail), mode="constant")
    n_frames = (padded.size - win_len) // hop + 1
    stride = padded.strides[0]
    frames = np.lib.stride_tricks.as_strided(
        padded, shape=(n_frames, win_len), strides=(hop * stride, stride)
    )
    window, win_energy = _cached_hann_window(win_len)
    spec = np.fft.rfft(frames * window[None, :], n=n_fft, axis=1)
    spec = _apply_eq_deess_stft(spec, sr=sr, hop=hop, window_energy=win_energy, n_fft=n_fft)

    time_frames = np.fft.irfft(spec, n=n_fft, axis=1).astype(np.float32, copy=False)
    rebuilt = np.zeros(padded.size, dtype=np.float32)
    even = time_frames[0::2].reshape(-1)
    rebuilt[: even.size] += even
    odd = time_frames[1::2].reshape(-1)
    rebuilt[hop : hop + odd.size] += odd
    y = rebuilt[hop : hop + n]

    y = _apply_close_mic_compressor(y, sr)
    y = _linked_peak_limiter(y, sr, ceiling=PEAK_CEILING_LINEAR)
    y = _apply_cosine_fades(y, sr, fade_seconds=FADE_SECONDS, inplace=True)
    return y, sr


def _master_close_whisper_ffmpeg(audio: bytes, *, target_sr: int = TRACK_A_SAMPLE_RATE) -> bytes | None:
    """Single-pipe FFmpeg Track A mastering (zero temp files)."""
    ffmpeg = _resolve_ffmpeg()
    if not ffmpeg:
        return None
    # Compute duration upfront for WAV inputs so fade-out runs inside the single pipe.
    fade_out_filter = ""
    if _is_wav_bytes(audio):
        try:
            with wave.open(io.BytesIO(audio), "rb") as stream:
                rate = stream.getframerate()
                frames = stream.getnframes()
            if rate > 0 and frames > 0:
                dur = frames / float(rate)
                fade_d = min(FADE_SECONDS, dur * 0.45)
                if fade_d > 0.001:
                    fade_out_filter = f",afade=t=out:st={max(0.0, dur - fade_d):.4f}:d={fade_d:.4f}:curve=hsin"
        except Exception:
            fade_out_filter = ""
    # Note: FFmpeg adynamicequalizer threshold is linear [0..100]; 0.063 == -24 dBFS,
    # mode=cutabove attenuates 6.8 kHz sibilance exceeding threshold; alimiter level=false
    # prevents auto-normalization back to 0 dBFS so peak stays strictly <= -1.5 dBFS.
    af = (
        "highpass=f=75,"
        "lowshelf=f=180:g=2.5:t=q:w=0.8,"
        "adynamicequalizer=dfrequency=6800:dqfactor=2.2:tfrequency=6800:tqfactor=2.2:"
        "threshold=0.063:ratio=3.5:attack=5:release=60:range=12:mode=cutabove,"
        "acompressor=threshold=-22dB:ratio=2.4:attack=15:release=180:knee=6:makeup=2,"
        "alimiter=limit=-1.55dB:level=false,"
        f"afade=t=in:st=0:d={FADE_SECONDS:.3f}:curve=hsin"
        f"{fade_out_filter}"
    )
    cmd = [
        ffmpeg, "-nostdin", "-hide_banner", "-loglevel", "error",
        "-i", "pipe:0",
        "-af", af,
        "-ac", "1", "-ar", str(int(target_sr)),
        "-c:a", "pcm_s16le", "-f", "wav", "pipe:1",
    ]
    out_wav = _run_ffmpeg_pipe(cmd, audio, timeout=30.0)
    # If input wasn't WAV, apply exact 25 ms cosine fade-out & safety peak check in <0.5 ms.
    if not fade_out_filter:
        mono, sr = decode_audio_mono_f32(out_wav)
        mono = _linked_peak_limiter(mono, sr, ceiling=PEAK_CEILING_LINEAR)
        mono = _apply_cosine_fades(mono, sr, fade_seconds=FADE_SECONDS)
        out_wav = encode_wav_int16(mono, sr)
    return out_wav


@lru_cache(maxsize=2)
def _quiet_night_room_tone_tile(sample_rate: int) -> np.ndarray:
    """Precompute a seamless periodic 65536-sample (~1.36 s) -52 dBFS night room tone tile."""
    tile_len = 65536
    rng = np.random.default_rng(20261210)
    w0 = rng.standard_normal(tile_len).astype(np.float32)
    w1 = rng.standard_normal(tile_len).astype(np.float32)
    left_w = 0.85 * w0 + 0.15 * w1
    right_w = 0.85 * w1 + 0.15 * w0

    freqs = np.fft.rfftfreq(tile_len, d=1.0 / sample_rate).astype(np.float32)
    freqs_safe = np.maximum(freqs, 1.0)
    shape = (
        (1.0 / np.power(freqs_safe / 100.0, 1.15))
        * (1.0 / np.sqrt(1.0 + (60.0 / freqs_safe) ** 4))
        * (1.0 / np.sqrt(1.0 + (freqs_safe / 3200.0) ** 4))
    ).astype(np.float32)
    shape[0] = 0.0

    ch_l = np.fft.irfft(np.fft.rfft(left_w) * shape, n=tile_len).astype(np.float32)
    ch_r = np.fft.irfft(np.fft.rfft(right_w) * shape, n=tile_len).astype(np.float32)
    stereo = np.stack((ch_l, ch_r), axis=1)
    rms = float(np.sqrt(np.mean(stereo * stereo) + 1e-18))
    stereo *= ROOM_TONE_RMS_LINEAR / max(rms, 1e-9)
    return stereo


def _generate_quiet_night_room_tone(n_samples: int, sample_rate: int) -> np.ndarray:
    """Return a seamless -52 dBFS stereo night room tone matching ``n_samples`` (<1 ms)."""
    if n_samples <= 0:
        return np.zeros((0, 2), dtype=np.float32)
    tile = _quiet_night_room_tone_tile(int(sample_rate))
    reps = int(math.ceil(n_samples / tile.shape[0]))
    stereo = np.tile(tile, (reps, 1))[:n_samples]
    return _apply_cosine_fades(stereo, sample_rate, fade_seconds=FADE_SECONDS)


def _lookup_hrir_spectra_2048(bank: HrirBank, azimuths_deg: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Fast O(M) lookup into the 129-angle precomputed HRIR+ITD FFT table."""
    lo_az = float(bank.pan_lut_az[0])
    hi_az = float(bank.pan_lut_az[-1])
    span = max(hi_az - lo_az, 1e-6)
    pos = np.clip((azimuths_deg - lo_az) / span * (bank.pan_lut_az.size - 1), 0.0, bank.pan_lut_az.size - 1.0001)
    i0 = pos.astype(np.int32)
    frac = (pos - i0).astype(np.float32)[:, None]
    h0 = bank.pan_lut_2048[i0]
    h1 = bank.pan_lut_2048[i0 + 1]
    h_l = (1.0 - frac) * h0[:, 0, :] + frac * h1[:, 0, :]
    h_r = (1.0 - frac) * h0[:, 1, :] + frac * h1[:, 1, :]
    return h_l.astype(np.complex64, copy=False), h_r.astype(np.complex64, copy=False)


def render_binaural_hrir_numpy(
    mono_48k: np.ndarray,
    *,
    ear: str = "center",
    room_tone: str = "off",
    bank: HrirBank | None = None,
    apply_close_mic_eq: bool = False,
) -> np.ndarray:
    """Pure-NumPy FFT overlap-add near-field HRIR convolution at 48 kHz stereo.

    Supports static ear positions (``left`` -70 deg, ``right`` +70 deg,
    ``center`` 0 deg) and click-free raised-cosine panning (``pan_lr`` -70 -> +70
    deg, ``pan_rl`` +70 -> -70 deg). When ``apply_close_mic_eq`` is True, fuses
    close-mic EQ + 6.8 kHz de-essing directly into the HRIR STFT pass so a full
    10-second 48 kHz clip completes in <65 ms on CPU.
    """
    x = np.asarray(mono_48k, dtype=np.float32)
    n = x.size
    if n == 0:
        return np.zeros((0, 2), dtype=np.float32)
    bank = bank or load_hrir_bank()
    n_fft = 2048

    ear_norm = str(ear or "center").strip().lower()
    if ear_norm in {"pan_lr", "pan_rl"}:
        # Click-free vectorized 50%-overlap Hann STFT overlap-add:
        # win_len=1792, hop=896 => 1792 + 256 - 1 = 2047 <= n_fft=2048 (zero aliasing).
        win_len = 1792
        hop = 896
        pad_tail = (hop - (n % hop)) % hop + win_len
        padded = np.pad(x, (hop, pad_tail), mode="constant")
        n_frames = (padded.size - win_len) // hop + 1
        stride = padded.strides[0]
        frames = np.lib.stride_tricks.as_strided(
            padded, shape=(n_frames, win_len), strides=(hop * stride, stride)
        )
        window, win_energy = _cached_hann_window(win_len)
        X = np.fft.rfft(frames * window[None, :], n=n_fft, axis=1)
        if apply_close_mic_eq:
            X = _apply_eq_deess_stft(X, sr=bank.sample_rate, hop=hop, window_energy=win_energy, n_fft=n_fft)

        az_start, az_end = (EAR_LEFT_DEG, EAR_RIGHT_DEG) if ear_norm == "pan_lr" else (EAR_RIGHT_DEG, EAR_LEFT_DEG)
        progress = np.linspace(0.0, np.pi, max(n_frames, 2), dtype=np.float32)[:n_frames]
        az_curve = az_start + (az_end - az_start) * 0.5 * (1.0 - np.cos(progress))
        H_l, H_r = _lookup_hrir_spectra_2048(bank, az_curve)

        y_l_frames = np.fft.irfft(X * H_l, n=n_fft, axis=1)
        y_r_frames = np.fft.irfft(X * H_r, n=n_fft, axis=1)

        out_len = (n_frames - 1) * hop + n_fft
        out_l = np.zeros(out_len, dtype=np.float32)
        out_r = np.zeros(out_len, dtype=np.float32)
        phase_stride = 3 * hop
        for phase in range(3):
            sub_l = y_l_frames[phase::3]
            sub_r = y_r_frames[phase::3]
            if sub_l.shape[0] == 0:
                continue
            buf_l = np.zeros((sub_l.shape[0], phase_stride), dtype=np.float32)
            buf_r = np.zeros((sub_r.shape[0], phase_stride), dtype=np.float32)
            buf_l[:, :n_fft] = sub_l
            buf_r[:, :n_fft] = sub_r
            flat_l = buf_l.reshape(-1)
            flat_r = buf_r.reshape(-1)
            start = phase * hop
            end = min(out_len, start + flat_l.size)
            out_l[start:end] += flat_l[: end - start]
            out_r[start:end] += flat_r[: end - start]
        stereo = np.stack((out_l[hop : hop + n], out_r[hop : hop + n]), axis=1)
    else:
        target_az = EAR_LEFT_DEG if ear_norm == "left" else EAR_RIGHT_DEG if ear_norm == "right" else EAR_CENTER_DEG
        H_l, H_r = _lookup_hrir_spectra_2048(bank, np.array([target_az], dtype=np.float32))
        H_l_1d = H_l[0]
        H_r_1d = H_r[0]

        if apply_close_mic_eq:
            win_len = 1792
            hop = 896
            pad_tail = (hop - (n % hop)) % hop + win_len
            padded = np.pad(x, (hop, pad_tail), mode="constant")
            n_frames = (padded.size - win_len) // hop + 1
            stride = padded.strides[0]
            frames = np.lib.stride_tricks.as_strided(
                padded, shape=(n_frames, win_len), strides=(hop * stride, stride)
            )
            window, win_energy = _cached_hann_window(win_len)
            X = np.fft.rfft(frames * window[None, :], n=n_fft, axis=1)
            X = _apply_eq_deess_stft(X, sr=bank.sample_rate, hop=hop, window_energy=win_energy, n_fft=n_fft)
            y_l_frames = np.fft.irfft(X * H_l_1d[None, :], n=n_fft, axis=1)
            y_r_frames = np.fft.irfft(X * H_r_1d[None, :], n=n_fft, axis=1)

            out_len = (n_frames - 1) * hop + n_fft
            out_l = np.zeros(out_len, dtype=np.float32)
            out_r = np.zeros(out_len, dtype=np.float32)
            phase_stride = 3 * hop
            for phase in range(3):
                sub_l = y_l_frames[phase::3]
                sub_r = y_r_frames[phase::3]
                if sub_l.shape[0] == 0:
                    continue
                buf_l = np.zeros((sub_l.shape[0], phase_stride), dtype=np.float32)
                buf_r = np.zeros((sub_r.shape[0], phase_stride), dtype=np.float32)
                buf_l[:, :n_fft] = sub_l
                buf_r[:, :n_fft] = sub_r
                flat_l = buf_l.reshape(-1)
                flat_r = buf_r.reshape(-1)
                start = phase * hop
                end = min(out_len, start + flat_l.size)
                out_l[start:end] += flat_l[: end - start]
                out_r[start:end] += flat_r[: end - start]
            stereo = np.stack((out_l[hop : hop + n], out_r[hop : hop + n]), axis=1)
        else:
            block_len = 1536
            n_blocks = int(math.ceil(n / block_len))
            padded = np.zeros(n_blocks * block_len, dtype=np.float32)
            padded[:n] = x
            blocks = padded.reshape(n_blocks, block_len)
            X = np.fft.rfft(blocks, n=n_fft, axis=1).astype(np.complex64)
            y_l_blocks = np.fft.irfft(X * H_l_1d[None, :], n=n_fft, axis=1).astype(np.float32)
            y_r_blocks = np.fft.irfft(X * H_r_1d[None, :], n=n_fft, axis=1).astype(np.float32)

            out_len = (n_blocks - 1) * block_len + n_fft
            out_l = np.zeros(out_len, dtype=np.float32)
            out_r = np.zeros(out_len, dtype=np.float32)
            out_l[: n_blocks * block_len] = y_l_blocks[:, :block_len].reshape(-1)
            out_r[: n_blocks * block_len] = y_r_blocks[:, :block_len].reshape(-1)
            tail_len = n_fft - block_len
            for idx in range(n_blocks):
                pos = (idx + 1) * block_len
                out_l[pos : pos + tail_len] += y_l_blocks[idx, block_len:]
                out_r[pos : pos + tail_len] += y_r_blocks[idx, block_len:]
            stereo = np.stack((out_l[:n], out_r[:n]), axis=1)

    if str(room_tone or "off").strip().lower() == "night_quiet":
        stereo += _generate_quiet_night_room_tone(n, bank.sample_rate)

    stereo = _linked_peak_limiter(stereo, bank.sample_rate, ceiling=PEAK_CEILING_LINEAR)
    stereo = _apply_cosine_fades(stereo, bank.sample_rate, fade_seconds=FADE_SECONDS, inplace=True)
    return stereo


# ---------------------------------------------------------------------------
# Unified channel-aware entry point
# ---------------------------------------------------------------------------

def process_asmr_audio(
    audio: bytes,
    *,
    cue: VoiceDeliveryCue,
    config: AsmrRuntimeConfig,
    prefer_ffmpeg_track_a: bool = True,
) -> AsmrDspResult:
    """Process synthesized TTS audio bytes through the channel-aware ASMR DSP pipeline."""
    started = perf_counter()
    route = resolve_asmr_dsp_route(
        config.platform,
        config.dsp_profile,
        config.qq_stereo_mode,
    )
    if not config.enabled or not cue.is_asmr or route.track == "off" or not audio:
        return AsmrDspResult(
            audio=audio,
            route=AsmrDspRoute("off", "record", "wav", TRACK_A_SAMPLE_RATE, 1),
            backend="passthrough",
            peak_dbfs=-120.0,
            elapsed_ms=0.0,
        )

    if route.track == "track_a_mono":
        if prefer_ffmpeg_track_a:
            try:
                out_wav = _master_close_whisper_ffmpeg(audio, target_sr=TRACK_A_SAMPLE_RATE)
                if out_wav:
                    mono_out, _ = decode_audio_mono_f32(out_wav)
                    return AsmrDspResult(
                        audio=out_wav,
                        route=route,
                        backend="ffmpeg",
                        peak_dbfs=_peak_dbfs(mono_out),
                        elapsed_ms=(perf_counter() - started) * 1000.0,
                    )
            except Exception as error:
                logger.debug(
                    "[CompanionV2] ASMR Track A FFmpeg 管线回退纯 NumPy error_type=%s",
                    type(error).__name__,
                )
        mono, sr = decode_audio_mono_f32(audio)
        mastered, out_sr = master_close_whisper_numpy(mono, sr, target_sample_rate=TRACK_A_SAMPLE_RATE)
        out_wav = encode_wav_int16(mastered, out_sr)
        return AsmrDspResult(
            audio=out_wav,
            route=route,
            backend="numpy",
            peak_dbfs=_peak_dbfs(mastered),
            elapsed_ms=(perf_counter() - started) * 1000.0,
        )

    # Track B: 48 kHz near-field binaural HRTF stereo (fused close-mic EQ + de-ess + HRIR).
    mono, sr = decode_audio_mono_f32(audio)
    if sr != TRACK_B_SAMPLE_RATE:
        mono = _resample_fft(mono, sr, TRACK_B_SAMPLE_RATE)
    mono = _apply_close_mic_compressor(mono, TRACK_B_SAMPLE_RATE)
    bank = load_hrir_bank(config.hrir_path or None)
    stereo = render_binaural_hrir_numpy(
        mono,
        ear=cue.ear,
        room_tone=config.room_tone,
        bank=bank,
        apply_close_mic_eq=True,
    )
    wav_bytes = encode_wav_int16(stereo, TRACK_B_SAMPLE_RATE)
    out_bytes = encode_stereo_mp3(wav_bytes, bitrate=192_000) if route.output_format == "mp3" else wav_bytes
    return AsmrDspResult(
        audio=out_bytes,
        route=route,
        backend="numpy_hrir",
        peak_dbfs=_peak_dbfs(stereo),
        elapsed_ms=(perf_counter() - started) * 1000.0,
    )
