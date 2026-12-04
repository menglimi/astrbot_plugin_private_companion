"""Comprehensive tests for multi-tier perceptual reaction dedup, tombstones, withdraw cancel, and cleanup."""

from __future__ import annotations

import asyncio
import base64
from contextlib import closing
import io
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
import unittest

from PIL import Image, ImageDraw

from astrbot_host.media import inspect_image
from companion_v2.execution.models import TaskError
from companion_v2.expression.reaction_dedup import (
    HARD_MAX_BLOCK_MAE_MAX,
    TOMBSTONE_TTL_MANUAL_REJECT,
    _compare_thumbs_numpy,
    _compare_thumbs_python,
    _compute_phash_numpy,
    _compute_phash_python,
    compare_fingerprints,
    compare_thumbs_rgb,
    compute_fingerprint,
    compute_fingerprint_from_bytes,
    decode_thumb64,
    evaluate_dedup,
)
from companion_v2.storage.semantic import SemanticStore
from tests import test_astrbot_staging_host as support
from tests.test_semantic_host_api import SemanticRequests
from tests.test_semantic_integration import SemanticPort


def _make_sticker_image(
    size: tuple[int, int] = (256, 256),
    *,
    transparent: bool = False,
    caption: str = "",
    variant: int = 0,
) -> Image.Image:
    """Draw a rich deterministic cartoon sticker image so perceptual hashes have strong structure."""
    w, h = size
    mode = "RGBA" if transparent else "RGB"
    bg = (255, 255, 255, 0) if transparent else (255, 255, 255)
    img = Image.new(mode, (w, h), bg)
    draw = ImageDraw.Draw(img)

    # Pastel circle head with clear asymmetric features (ears, eyes, blush, smile, scarf)
    cx, cy = w // 2, int(h * 0.46)
    r = int(min(w, h) * 0.30)
    fill_head = (245, 212, 186, 255) if transparent else (245, 212, 186)
    outline_dark = (58, 42, 34, 255) if transparent else (58, 42, 34)
    ear_fill = (232, 170, 146, 255) if transparent else (232, 170, 146)
    scarf_fill = (68, 128, 210, 255) if transparent else (68, 128, 210)
    blush_fill = (242, 134, 146, 255) if transparent else (242, 134, 146)

    if variant == 1:
        fill_head = (196, 232, 188, 255) if transparent else (196, 232, 188)
        scarf_fill = (224, 96, 72, 255) if transparent else (224, 96, 72)
        draw.rectangle([int(w * 0.12), int(h * 0.14), int(w * 0.88), int(h * 0.82)],
                       fill=fill_head, outline=outline_dark, width=max(2, w // 48))
        draw.polygon([(int(w * 0.15), int(h * 0.78)), (int(w * 0.85), int(h * 0.22)), (int(w * 0.85), int(h * 0.78))],
                     fill=scarf_fill)
        return img

    # Asymmetric ears
    draw.polygon([(cx - r, cy - int(r * 0.2)), (cx - int(r * 0.85), cy - int(r * 1.15)), (cx - int(r * 0.2), cy - int(r * 0.8))],
                 fill=ear_fill, outline=outline_dark)
    draw.polygon([(cx + r, cy - int(r * 0.2)), (cx + int(r * 0.85), cy - int(r * 1.15)), (cx + int(r * 0.2), cy - int(r * 0.8))],
                 fill=ear_fill, outline=outline_dark)
    # Head
    draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=fill_head, outline=outline_dark, width=max(2, w // 64))
    # Eyes (asymmetric wink)
    er = max(4, r // 6)
    draw.ellipse([cx - int(r * 0.45) - er, cy - int(r * 0.15) - er,
                  cx - int(r * 0.45) + er, cy - int(r * 0.15) + er], fill=outline_dark)
    draw.line([cx + int(r * 0.2), cy - int(r * 0.15), cx + int(r * 0.55), cy - int(r * 0.25)],
              fill=outline_dark, width=max(2, w // 56))
    # Blush & scarf
    br = max(4, r // 5)
    draw.ellipse([cx - int(r * 0.65), cy + int(r * 0.12), cx - int(r * 0.65) + br * 2, cy + int(r * 0.12) + br],
                 fill=blush_fill)
    draw.rectangle([cx - int(r * 0.8), cy + int(r * 0.75), cx + int(r * 0.8), cy + int(r * 1.18)],
                   fill=scarf_fill, outline=outline_dark, width=max(2, w // 64))

    if caption:
        # Realistic meme caption text on the bottom margin (no giant opaque banner):
        # preserves global pHash/dHash structure (so naive hash-only dedup WOULD false-positive!),
        # while creating crisp local glyph contrast that spikes 8x8 tile max_block_mae.
        y_base = int(h * 0.87)
        stroke_h = max(6, int(h * 0.055))
        glyph_color = (26, 26, 30, 255) if transparent else (26, 26, 30)
        for idx, ch in enumerate(caption[:6]):
            x0 = int(w * 0.24) + idx * max(10, int(w * 0.085))
            seed = ord(ch) % 4
            draw.line([x0, y_base, x0 + max(6, int(w * 0.05)), y_base], fill=glyph_color, width=max(2, w // 96))
            draw.line([x0 + max(3, int(w * 0.025)), y_base, x0 + max(3, int(w * 0.025)), y_base + stroke_h],
                      fill=glyph_color, width=max(2, w // 96))
            if seed % 2 == 0:
                draw.line([x0, y_base + stroke_h // 2, x0 + max(6, int(w * 0.05)), y_base + stroke_h],
                          fill=glyph_color, width=max(2, w // 96))
            else:
                draw.line([x0, y_base + stroke_h, x0 + max(6, int(w * 0.05)), y_base + stroke_h],
                          fill=glyph_color, width=max(2, w // 96))
    return img


def _encode_image(img: Image.Image, fmt: str = "PNG", **save_kwargs) -> bytes:
    buf = io.BytesIO()
    if fmt.upper() == "JPEG" and img.mode != "RGB":
        bg = Image.new("RGBA", img.size, (255, 255, 255, 255))
        img = Image.alpha_composite(bg, img.convert("RGBA")).convert("RGB")
    img.save(buf, format=fmt, **save_kwargs)
    return buf.getvalue()


def _make_gif_bytes(frames: list[Image.Image], duration_ms: int = 100) -> bytes:
    buf = io.BytesIO()
    rgb_frames = [f.convert("RGB") for f in frames]
    rgb_frames[0].save(
        buf,
        format="GIF",
        save_all=True,
        append_images=rgb_frames[1:],
        duration=duration_ms,
        loop=0,
    )
    return buf.getvalue()


class PerceptualEngineUnitTests(unittest.TestCase):
    def test_numpy_and_pure_python_paths_match_identically(self):
        img_a = _make_sticker_image((256, 256))
        img_b = _make_sticker_image((256, 256), caption="HELLO")
        gray_a = img_a.convert("L").resize((32, 32), Image.Resampling.LANCZOS).tobytes()
        gray_b = img_b.convert("L").resize((32, 32), Image.Resampling.LANCZOS).tobytes()

        self.assertEqual(_compute_phash_numpy(gray_a), _compute_phash_python(gray_a))
        self.assertEqual(_compute_phash_numpy(gray_b), _compute_phash_python(gray_b))

        fp_a = compute_fingerprint_from_bytes(_encode_image(img_a, "PNG"))
        fp_b = compute_fingerprint_from_bytes(_encode_image(img_b, "PNG"))
        raw_a = decode_thumb64(fp_a.thumb64_rgb)
        raw_b = decode_thumb64(fp_b.thumb64_rgb)

        np_res = _compare_thumbs_numpy(raw_a, raw_b)
        py_res = _compare_thumbs_python(raw_a, raw_b)
        self.assertAlmostEqual(np_res.mae, py_res.mae, places=5)
        self.assertAlmostEqual(np_res.max_block_mae, py_res.max_block_mae, places=5)
        self.assertAlmostEqual(np_res.ncc, py_res.ncc, places=5)
        self.assertAlmostEqual(np_res.center_ncc, py_res.center_ncc, places=5)

    def test_jpeg_recompression_resize_and_alpha_white_match_hard_duplicate(self):
        orig_rgba = _make_sticker_image((512, 512), transparent=True)
        png_bytes = _encode_image(orig_rgba, "PNG")
        resized_jpg = _encode_image(orig_rgba.resize((384, 384), Image.Resampling.LANCZOS), "JPEG", quality=82)
        self.assertNotEqual(png_bytes, resized_jpg)

        fp_png = compute_fingerprint(inspect_image(png_bytes, 0))
        fp_jpg = compute_fingerprint(inspect_image(resized_jpg, 0))
        self.assertNotEqual(fp_png.sha256, fp_jpg.sha256)
        self.assertLess(len(fp_png.thumb64_rgb), 5000)

        match = compare_fingerprints(fp_jpg, fp_png, target_item_id="orig", target_title="眨眼表情")
        self.assertIsNotNone(match)
        self.assertTrue(match.is_hard, match)
        self.assertEqual(match.match_tier, "perceptual_hard")
        self.assertLessEqual(match.phash_distance, 6)
        self.assertLessEqual(match.dhash_distance, 6)
        self.assertLessEqual(match.mae, 0.025)
        self.assertLessEqual(match.max_block_mae, HARD_MAX_BLOCK_MAE_MAX)
        self.assertGreaterEqual(match.ncc, 0.985)

    def test_caption_edited_meme_variant_never_false_positives_as_hard_duplicate(self):
        base = _make_sticker_image((320, 320))
        captioned = _make_sticker_image((320, 320), caption="ABCDEF")

        fp_base = compute_fingerprint(inspect_image(_encode_image(base, "PNG"), 0))
        fp_cap = compute_fingerprint(inspect_image(_encode_image(captioned, "PNG"), 0))

        # Prove this is the exact adversarial case where naive hash-only dedup WOULD false-positive:
        from companion_v2.expression.reaction_dedup import hamming_distance
        self.assertLessEqual(hamming_distance(fp_cap.phash, fp_base.phash), 6)
        self.assertLessEqual(hamming_distance(fp_cap.dhash, fp_base.dhash), 6)

        tc = compare_thumbs_rgb(fp_cap.thumb64_rgb, fp_base.thumb64_rgb)
        # Caption region spikes local 8x8 tile MAE well above HARD_MAX_BLOCK_MAE_MAX!
        self.assertGreater(tc.max_block_mae, HARD_MAX_BLOCK_MAE_MAX)

        match = compare_fingerprints(fp_cap, fp_base, target_item_id="base-1", target_title="原底图")
        self.assertIsNotNone(match)
        self.assertFalse(match.is_hard, f"Caption-edited variant must NOT be hard duplicate: {match}")
        self.assertEqual(match.match_tier, "perceptual_soft")
        self.assertEqual(match.kind, "caption_variant")

        decision = evaluate_dedup(fp_cap, [("base-1", "原底图", fp_base)], (), mode="perceptual")
        self.assertEqual(decision.action, "allow")
        self.assertEqual(len(decision.similar_items), 1)
        self.assertEqual(decision.similar_items[0]["id"], "base-1")

    def test_solid_colors_do_not_false_match(self):
        red = _encode_image(Image.new("RGB", (128, 128), "red"), "PNG")
        blue = _encode_image(Image.new("RGB", (128, 128), "blue"), "PNG")
        fp_red = compute_fingerprint(inspect_image(red, 0))
        fp_blue = compute_fingerprint(inspect_image(blue, 0))
        self.assertIsNone(compare_fingerprints(fp_blue, fp_red, target_item_id="red"))

    def test_animated_gif_vs_static_jpg_surfaces_soft_match_and_gif_vs_gif_uses_keyframes(self):
        f0 = _make_sticker_image((160, 160))
        f1 = _make_sticker_image((160, 160), caption="MID1")
        f2 = _make_sticker_image((160, 160), caption="END2")
        f_alt = _make_sticker_image((160, 160), variant=1)

        static_jpg = _encode_image(f0, "JPEG", quality=85)
        gif_a = _make_gif_bytes([f0, f1, f2], duration_ms=90)
        gif_a_remux = _make_gif_bytes([f0, f1, f2], duration_ms=130)  # different timing bytes, same frames
        gif_b_diff_motion = _make_gif_bytes([f0, f_alt, f_alt], duration_ms=90)

        fp_static = compute_fingerprint(inspect_image(static_jpg, 0))
        fp_gif_a = compute_fingerprint(inspect_image(gif_a, 0))
        fp_gif_remux = compute_fingerprint(inspect_image(gif_a_remux, 0))
        fp_gif_diff = compute_fingerprint(inspect_image(gif_b_diff_motion, 0))

        self.assertTrue(fp_gif_a.is_animated)
        self.assertEqual(len(fp_gif_a.keyframe_hashes), 3)

        # Animated GIF vs static JPG -> NEVER auto-drop; surfaces animated_replaces_static soft match.
        vs_static = compare_fingerprints(fp_gif_a, fp_static, target_item_id="static-1", target_title="静图版")
        self.assertIsNotNone(vs_static)
        self.assertFalse(vs_static.is_hard)
        self.assertEqual(vs_static.kind, "animated_replaces_static")
        self.assertEqual(vs_static.to_similar_entry()["label"], "动图版本可替换静图")

        # Re-muxed GIF vs GIF -> Hard Duplicate via median keyframe distance.
        vs_remux = compare_fingerprints(fp_gif_remux, fp_gif_a, target_item_id="gif-1", target_title="动图版")
        self.assertIsNotNone(vs_remux)
        self.assertTrue(vs_remux.is_hard)

        # Same first frame but different motion in mid/last frames -> NOT Hard Duplicate!
        vs_diff = compare_fingerprints(fp_gif_diff, fp_gif_a, target_item_id="gif-1", target_title="动图版")
        self.assertTrue(vs_diff is None or not vs_diff.is_hard)


class SemanticStoreSchemaV9AndMergeTests(unittest.TestCase):
    def test_schema_v8_to_v9_migration_backfill_and_merge_preserve_all_stats(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            db_path = root / "semantic-catalog.sqlite3"
            # Seed a legacy v8 database directly.
            with closing(sqlite3.connect(db_path)) as db:
                with db:
                    db.execute("CREATE TABLE settings (id INTEGER PRIMARY KEY, revision INTEGER NOT NULL, payload TEXT NOT NULL, explicit TEXT NOT NULL DEFAULT '[]')")
                    db.execute("INSERT INTO settings VALUES (1, 2, '{}', '[]')")
                    db.execute("CREATE TABLE items (owner TEXT NOT NULL, kind TEXT NOT NULL, id TEXT NOT NULL, revision INTEGER NOT NULL, payload TEXT NOT NULL, content BLOB, enabled INTEGER NOT NULL DEFAULT 1, PRIMARY KEY(owner, kind, id))")
                    db.execute("CREATE TABLE uses (owner TEXT, id TEXT, batch TEXT, used_at REAL, PRIMARY KEY(owner,id,batch))")
                    db.execute("CREATE TABLE reaction_affinity (owner TEXT NOT NULL, actor TEXT NOT NULL, id TEXT NOT NULL, score INTEGER NOT NULL DEFAULT 0, positive_count INTEGER NOT NULL DEFAULT 0, negative_count INTEGER NOT NULL DEFAULT 0, PRIMARY KEY(owner,actor,id))")
                    db.execute("CREATE TABLE reaction_deliveries (owner TEXT NOT NULL, actor TEXT NOT NULL, batch TEXT NOT NULL, id TEXT NOT NULL, delivered_at REAL NOT NULL, feedback_event TEXT, feedback_signal TEXT, PRIMARY KEY(owner,id,batch))")
                    png_keep = _encode_image(_make_sticker_image((320, 320)), "PNG")
                    jpg_dup = _encode_image(_make_sticker_image((256, 256)), "JPEG", quality=85)
                    db.execute("INSERT INTO items VALUES ('owner-1', 'reaction', 'keep-id', 1, ?, ?, 1)",
                               (json.dumps({"name": "眨眼", "description": "眨眼问候", "visible_text": "", "tags": "", "emotions": "开心", "intents": ""}), png_keep))
                    db.execute("INSERT INTO items VALUES ('owner-1', 'reaction', 'dup-id', 1, ?, ?, 1)",
                               (json.dumps({"name": "眨眼副本", "description": "", "visible_text": "", "tags": "问候", "emotions": "", "intents": "打招呼"}), jpg_dup))
                    db.execute("INSERT INTO uses VALUES ('owner-1', 'keep-id', 'b1', 100.0)")
                    db.execute("INSERT INTO uses VALUES ('owner-1', 'dup-id', 'b2', 101.0)")
                    db.execute("INSERT INTO reaction_affinity VALUES ('owner-1', 'actor-a', 'keep-id', 2, 2, 0)")
                    db.execute("INSERT INTO reaction_affinity VALUES ('owner-1', 'actor-a', 'dup-id', 3, 4, 1)")
                    db.execute("PRAGMA user_version=8")

            # Upgrade 8 -> 9 is idempotent and creates new tables.
            store = SemanticStore(root)
            with store.db(read_only=True) as db:
                self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], 9)
                tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                self.assertIn("reaction_fingerprints", tables)
                self.assertIn("reaction_dedup_tombstones", tables)
            # Re-open idempotently
            store = SemanticStore(root)
            self.assertEqual(store.settings()["reactions_dedup_mode"], "perceptual")

            # Lazy backfill populates both legacy items
            self.assertEqual(store.count_missing_reaction_fingerprints("owner-1"), 2)
            bf = store.backfill_reaction_fingerprints("owner-1")
            self.assertEqual(bf["backfilled"], 2)
            self.assertEqual(store.count_missing_reaction_fingerprints("owner-1"), 0)
            self.assertEqual(store.backfill_reaction_fingerprints("owner-1")["backfilled"], 0)

            # Merge dup-id into keep-id: preserves uses, sums affinity, fills blank tags/intents
            merged = store.merge_reaction_duplicate("owner-1", "keep-id", "dup-id",
                                                    expected_keep_revision=1, expected_remove_revision=1)
            self.assertEqual(merged["merged_uses"], 1)
            self.assertEqual(merged["merged_affinity"], 1)
            self.assertTrue(merged["metadata_enriched"])

            kept = store.get("owner-1", "reaction", "keep-id")
            self.assertEqual(kept["payload"]["tags"], "问候")
            self.assertEqual(kept["payload"]["intents"], "打招呼")
            self.assertEqual(kept["revision"], 2)

            usage, affinity = store.reaction_usage_and_affinity_stats("owner-1")
            self.assertEqual(usage["keep-id"], 2)
            self.assertEqual(affinity["keep-id"], 5)
            self.assertIsNone(store.get_reaction_fingerprint("owner-1", "dup-id"))
            with self.assertRaises(TaskError) as missing:
                store.get("owner-1", "reaction", "dup-id")
            self.assertEqual(missing.exception.code, "semantic_item_missing")


class CountingSemanticPort(SemanticPort):
    def __init__(self):
        super().__init__()
        self.analyze_calls = 0
        self.suitable = True
        self.gate: asyncio.Event | None = None
        self.started: asyncio.Event | None = None

    async def analyze(self, identifier, prompt, images=()):
        self.analyze_calls += 1
        if self.started is not None:
            self.started.set()
        if self.gate is not None:
            await self.gate.wait()
        if not self.suitable:
            return {"suitable": False}
        return {
            "suitable": True,
            "name": "自动收录表情",
            "description": "可爱的眨眼表情包",
            "visible_text": "",
            "tags": "眨眼,问候",
            "emotions": "开心",
            "intents": "回应问候",
        }


class ReactionDedupEndToEndAPITests(SemanticRequests, unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        temporary = TemporaryDirectory(prefix="companion-dedup-e2e-")
        self.addCleanup(temporary.cleanup)
        self.native = support.WebContext()
        types = support.NativeAdapterTypes(
            "4.27.2", support.FakeEvent, support.FakeProvider,
            NS, NS, support.FakeReverseApi,
        )
        self.controller = support.AstrBotStagingController(
            self.native, support.host_config(), Path(temporary.name),
            native_types=types, now=lambda: support.NOW,
        )
        self.addAsyncCleanup(self.controller.terminate)
        self.selection = {
            "target_id": self.controller.settings.profile_id,
            "role_id": self.controller.settings.role_id,
        }
        self.register_semantic()

    async def _start(self):
        (await self.controller.initialize_profile()).unwrap()
        (await self.controller.start()).unwrap()
        port = CountingSemanticPort()
        service = self.controller.session.application.semantics
        service.gateway.port = port
        context = self.controller.session.profile.target
        owner = service.ensure_reaction_catalog(context)
        return service, port, owner, context

    async def test_pre_vlm_zero_token_skip_inflight_burst_and_caption_soft_badge(self):
        service, port, owner, _context = await self._start()
        cfg = service.store.settings()
        service.store.configure({"reactions_collection_mode": "confirm"}, cfg["revision"])

        base_img = _make_sticker_image((320, 320))
        png_orig = inspect_image(_encode_image(base_img, "PNG"), 0)
        jpg_recomp = inspect_image(_encode_image(base_img.resize((256, 256), Image.Resampling.LANCZOS), "JPEG", quality=82), 0)
        captioned = inspect_image(_encode_image(_make_sticker_image((320, 320), caption="换字测试"), "PNG"), 0)

        # 1. Concurrent group burst of the same meme (PNG + re-compressed JPEG) -> only 1 VLM call!
        port.started = asyncio.Event()
        port.gate = asyncio.Event()
        task1 = asyncio.create_task(service.reactions.collect_candidate(owner, png_orig, "group_capture", lambda: None))
        await asyncio.wait_for(port.started.wait(), timeout=2)
        report_burst = {}
        status2, item2 = await service.reactions.collect_candidate(
            owner, jpg_recomp, "group_capture", lambda: None, report=report_burst)
        self.assertEqual(status2, "duplicate")
        self.assertIsNone(item2)
        self.assertEqual(report_burst["code"], "inflight_duplicate")
        self.assertTrue(report_burst["skipped_vlm"])
        self.assertEqual(port.analyze_calls, 1)

        port.gate.set()
        status1, item1 = await task1
        self.assertEqual(status1, "pending_confirmation")
        self.assertIsNotNone(item1)
        port.started = None
        port.gate = None

        # 2. Re-compressed JPEG against awaiting_confirmation item -> 0 VLM tokens!
        report_dup = {}
        status3, item3 = await service.reactions.collect_candidate(
            owner, jpg_recomp, "group_capture", lambda: None, report=report_dup)
        self.assertEqual(status3, "duplicate")
        self.assertEqual(item3["id"], item1["id"])
        self.assertEqual(report_dup["code"], "perceptual_duplicate")
        self.assertEqual(port.analyze_calls, 1)

        # 3. Caption-edited variant -> NOT dropped, enters awaiting_confirmation with similar_items badge!
        status4, item4 = await service.reactions.collect_candidate(owner, captioned, "group_capture", lambda: None)
        self.assertEqual(status4, "pending_confirmation")
        self.assertEqual(port.analyze_calls, 2)
        similar = item4["payload"].get("similar_items")
        self.assertTrue(similar, "caption variant should carry similar_items badge")
        self.assertEqual(similar[0]["id"], item1["id"])

        # 4. exact_only mode allows perceptual re-compressed JPEG through to VLM (exact SHA-256 still skipped)
        cfg = service.store.settings()
        service.store.configure({"reactions_dedup_mode": "exact_only"}, cfg["revision"])
        status_exact, _ = await service.reactions.collect_candidate(owner, png_orig, "group_capture", lambda: None)
        self.assertEqual(status_exact, "duplicate")
        self.assertEqual(port.analyze_calls, 2)

        status_recomp_exact_only, _ = await service.reactions.collect_candidate(
            owner, jpg_recomp, "group_capture", lambda: None)
        self.assertEqual(status_recomp_exact_only, "pending_confirmation")
        self.assertEqual(port.analyze_calls, 3)

    async def test_vlm_rejected_manual_reject_tombstones_and_manual_upload_override(self):
        service, port, owner, _context = await self._start()
        cfg = service.store.settings()
        service.store.configure({"reactions_collection_mode": "confirm"}, cfg["revision"])

        photo = _make_sticker_image((256, 256), variant=1)
        photo_png = inspect_image(_encode_image(photo, "PNG"), 0)
        photo_jpg = inspect_image(_encode_image(photo, "JPEG", quality=84), 0)

        # VLM rejects once -> tombstone blocks re-compressed copy with 0 VLM tokens!
        port.suitable = False
        s1, _ = await service.reactions.collect_candidate(owner, photo_png, "group_capture", lambda: None)
        self.assertEqual(s1, "rejected")
        self.assertEqual(port.analyze_calls, 1)

        rep = {}
        s2, _ = await service.reactions.collect_candidate(owner, photo_jpg, "group_capture", lambda: None, report=rep)
        self.assertEqual(s2, "rejected")
        self.assertEqual(rep["code"], "tombstone_vlm_rejected")
        self.assertTrue(rep["skipped_vlm"])
        self.assertEqual(port.analyze_calls, 1)

        # Manual upload clears matching tombstone and succeeds!
        imp = await self.semantic_request(
            self.selection,
            action="import",
            content=base64.b64encode(_encode_image(photo, "PNG")).decode("ascii"),
            metadata={"name": "我就是要上传"},
        )
        self.assertEqual(imp["status"], "ok", imp)
        self.assertTrue(imp["data"]["created"])
        self.assertEqual(service.store.count_reaction_tombstones(owner)["total"], 0)

        # Manual upload of visually-identical JPEG blocked unless allow_similar=True
        dup_imp = await self.semantic_request(
            self.selection,
            action="import",
            content=base64.b64encode(_encode_image(photo, "JPEG", quality=84)).decode("ascii"),
            metadata={"name": "重复版"},
        )
        self.assertEqual(dup_imp["status"], "ok", dup_imp)
        self.assertFalse(dup_imp["data"]["created"])
        self.assertTrue(dup_imp["data"]["dedup"]["can_override"])

        override_imp = await self.semantic_request(
            self.selection,
            action="import",
            content=base64.b64encode(_encode_image(photo, "JPEG", quality=84)).decode("ascii"),
            metadata={"name": "强制导入"},
            allow_similar=True,
        )
        self.assertEqual(override_imp["status"], "ok", override_imp)
        self.assertTrue(override_imp["data"]["created"])

        # Manual reject via API records tombstone -> future auto-collection burns 0 VLM tokens!
        port.suitable = True
        sticker = _make_sticker_image((256, 256))
        st_png = inspect_image(_encode_image(sticker, "PNG"), 0)
        st_jpg = inspect_image(_encode_image(sticker, "JPEG", quality=85), 0)
        st_status, st_item = await service.reactions.collect_candidate(owner, st_png, "group_capture", lambda: None)
        self.assertEqual(st_status, "pending_confirmation")
        calls_before_reject = port.analyze_calls

        rej = await self.semantic_request(
            self.selection, action="reject_reaction", id=st_item["id"], revision=st_item["revision"])
        self.assertEqual(rej["status"], "ok", rej)
        self.assertTrue(rej["data"]["tombstone_recorded"])

        rep_manual = {}
        s_again, _ = await service.reactions.collect_candidate(
            owner, st_jpg, "group_capture", lambda: None, report=rep_manual)
        self.assertEqual(s_again, "rejected")
        self.assertEqual(rep_manual["code"], "tombstone_manual_reject")
        self.assertEqual(port.analyze_calls, calls_before_reject)

    async def test_message_withdrawn_records_cancelled_without_tripping_circuit_breaker(self):
        service, _port, owner, context = await self._start()
        cfg = service.store.settings()
        service.store.configure({
            "reactions_collection_private_enabled": True,
            "reactions_collection_private_probability": 1.0,
        }, cfg["revision"])

        png_bytes = _encode_image(_make_sticker_image((128, 128)), "PNG")
        captured = inspect_image(png_bytes, 0)
        from companion_v2.conversation.media.models import PromptImage, OWNER as IMG_OWNER
        from companion_v2.foundation.refs import SourceRef, VersionRef

        source_ref = SourceRef("img-src-1", IMG_OWNER, context.scope, VersionRef("img-src-1", 1), support.NOW)
        parent_ref = SourceRef("msg-1", "conversation.input", context.scope, VersionRef("msg-1", 1), support.NOW)
        prompt_img = PromptImage(source_ref, parent_ref, captured.descriptor, base64.b64encode(png_bytes).decode("ascii"))

        for idx, err_code in enumerate(("message_withdrawn", "source_revoked", "source_expired") * 2):
            async def fail_collect(_owner, _cand, _src, _validate, *, report=None, _code=err_code):
                raise TaskError(_code, f"simulated {_code}")

            service.reactions.collect_candidate = fail_collect
            fake_event = NS(images=(captured.descriptor,))
            service.schedule_reaction_collection(
                f"withdraw-batch-{idx}", context, native_images=(prompt_img,), native_event=fake_event)
            while service.background:
                await asyncio.gather(*tuple(service.background.values()))

        summary = service.store.reaction_collection_summary(owner)
        self.assertEqual(summary["totals"]["private_capture"]["failed"], 0)
        self.assertEqual(summary["totals"]["private_capture"]["cancelled"], 6)
        self.assertFalse(service.reaction_collection_circuit_state()["open"])
        self.assertEqual(service._reaction_collection_failures, 0)

    async def test_scan_cleanup_merge_and_tombstone_reset_endpoints_enforce_edit_token(self):
        service, _port, owner, _context = await self._start()

        base = _make_sticker_image((512, 512))
        high_res_png = inspect_image(_encode_image(base, "PNG"), 0)
        low_res_jpg = inspect_image(_encode_image(base.resize((256, 256), Image.Resampling.LANCZOS), "JPEG", quality=85), 0)
        awaiting_dup_jpg = inspect_image(_encode_image(base.resize((384, 384), Image.Resampling.LANCZOS), "JPEG", quality=80), 0)
        caption_var_png = inspect_image(_encode_image(_make_sticker_image((320, 320), caption="换字"), "PNG"), 0)

        # Insert directly via store (bypassing manual dedup) to simulate legacy duplicate catalog
        e_low = service.store.put(owner, "reaction", low_res_jpg.descriptor.content_hash, {
            "name": "低清旧图", "description": "眨眼", "visible_text": "", "tags": "旧标签", "emotions": "", "intents": "",
            "descriptor": {"width": 256, "height": 256, "byte_count": len(low_res_jpg.content), "mime_type": "image/jpeg",
                           "position": 0, "content_hash": low_res_jpg.descriptor.content_hash},
            "collection_source": "legacy_migration", "analysis": "legacy_imported",
        }, content=low_res_jpg.content, enabled=True)
        e_high = service.store.put(owner, "reaction", high_res_png.descriptor.content_hash, {
            "name": "高清主图", "description": "清晰眨眼问候", "visible_text": "", "tags": "", "emotions": "开心", "intents": "问候",
            "descriptor": {"width": 512, "height": 512, "byte_count": len(high_res_png.content), "mime_type": "image/png",
                           "position": 0, "content_hash": high_res_png.descriptor.content_hash},
            "collection_source": "manual", "analysis": "manual", "manual_fields": ["name", "description"],
        }, content=high_res_png.content, enabled=True)
        a_dup = service.store.put(owner, "reaction", awaiting_dup_jpg.descriptor.content_hash, {
            "name": "待确认重复图", "description": "眨眼", "collection_state": "awaiting_confirmation",
            "descriptor": {"width": 384, "height": 384, "byte_count": len(awaiting_dup_jpg.content), "mime_type": "image/jpeg",
                           "position": 0, "content_hash": awaiting_dup_jpg.descriptor.content_hash},
            "collection_source": "group_capture", "analysis": "auto_reviewed",
        }, content=awaiting_dup_jpg.content, enabled=False)
        a_var = service.store.put(owner, "reaction", caption_var_png.descriptor.content_hash, {
            "name": "换字变体待确认", "description": "带字眨眼", "collection_state": "awaiting_confirmation",
            "descriptor": {"width": 320, "height": 320, "byte_count": len(caption_var_png.content), "mime_type": "image/png",
                           "position": 0, "content_hash": caption_var_png.descriptor.content_hash},
            "collection_source": "group_capture", "analysis": "auto_reviewed",
        }, content=caption_var_png.content, enabled=False)

        with service.store.db() as db:
            db.execute("INSERT INTO uses VALUES (?, ?, 'b-high', 100.0)", (owner, e_high["id"]))
            db.execute("INSERT INTO uses VALUES (?, ?, 'b-low', 101.0)", (owner, e_low["id"]))
            db.execute("INSERT INTO reaction_affinity VALUES (?, 'u1', ?, 4, 4, 0)", (owner, e_high["id"]))
            db.execute("INSERT INTO reaction_affinity VALUES (?, 'u1', ?, 2, 2, 0)", (owner, e_low["id"]))

        # Add one tombstone so we can test clear_reaction_tombstones too
        service.store.put_reaction_tombstone(
            owner,
            compute_fingerprint(inspect_image(_encode_image(_make_sticker_image((128, 128), variant=1), "PNG"), 0)),
            reason="manual_reject",
            ttl_seconds=TOMBSTONE_TTL_MANUAL_REJECT,
        )

        # Scan duplicates (lazily backfills all 4 fingerprints)
        scan = await self.semantic_request(self.selection, action="scan_reaction_duplicates", include_similar=True)
        self.assertEqual(scan["status"], "ok", scan)
        data = scan["data"]
        self.assertEqual(data["backfilled"], 4)
        self.assertEqual(data["total_scanned"], 4)
        self.assertEqual(len(data["edit_token"]), 64)

        # Awaiting duplicates contains ONLY a_dup (NOT caption variant a_var!)
        self.assertEqual([p["awaiting"]["id"] for p in data["awaiting_duplicates"]], [a_dup["id"]])
        self.assertTrue(data["awaiting_duplicates"][0]["awaiting"]["thumbnail_url"].startswith("data:image/"))

        # Library duplicate groups defaults to keeping e_high (higher res + higher usage/affinity + better metadata)
        self.assertEqual(len(data["library_duplicate_groups"]), 1)
        group = data["library_duplicate_groups"][0]
        self.assertEqual(group["keep"]["id"], e_high["id"])
        self.assertEqual([d["id"] for d in group["remove"]], [e_low["id"]])

        # Caption variant appears in similar_pairs (informational only)
        similar_ids = {(p["left"]["id"], p["right"]["id"]) for p in data["similar_pairs"]}
        self.assertTrue(any(a_var["id"] in pair for pair in similar_ids))

        # Stale/wrong edit_token MUST be rejected with semantic_conflict
        bad_cleanup = await self.semantic_request(
            self.selection,
            action="cleanup_reaction_duplicates",
            edit_token="0" * 64,
            mode="awaiting_duplicates",
            remove_awaiting_ids=[a_dup["id"]],
        )
        self.assertEqual(bad_cleanup["data"]["code"], "semantic_conflict")

        # Cleanup awaiting duplicates with valid edit_token
        clean_await = await self.semantic_request(
            self.selection,
            action="cleanup_reaction_duplicates",
            edit_token=data["edit_token"],
            mode="awaiting_duplicates",
            remove_awaiting_ids=[a_dup["id"]],
        )
        self.assertEqual(clean_await["status"], "ok", clean_await)
        self.assertEqual(clean_await["data"]["removed_awaiting_ids"], [a_dup["id"]])
        # Caption variant a_var is untouched!
        self.assertEqual(service.store.get(owner, "reaction", a_var["id"])["id"], a_var["id"])

        # Merge library duplicate using fresh edit_token
        merge_resp = await self.semantic_request(
            self.selection,
            action="cleanup_reaction_duplicates",
            edit_token=clean_await["data"]["edit_token"],
            mode="merge_library",
            merge_pairs=[{
                "keep_id": e_high["id"],
                "remove_id": e_low["id"],
                "keep_revision": e_high["revision"],
                "remove_revision": e_low["revision"],
            }],
        )
        self.assertEqual(merge_resp["status"], "ok", merge_resp)
        self.assertEqual(merge_resp["data"]["merged_count"], 1)
        usage, affinity = service.store.reaction_usage_and_affinity_stats(owner)
        self.assertEqual(usage[e_high["id"]], 2)
        self.assertEqual(affinity[e_high["id"]], 6)
        self.assertEqual(service.store.get(owner, "reaction", e_high["id"])["payload"]["tags"], "旧标签")

        # Clear tombstones rejects stale token and succeeds with current token
        bad_clear = await self.semantic_request(
            self.selection, action="clear_reaction_tombstones", edit_token=data["edit_token"])
        self.assertEqual(bad_clear["data"]["code"], "semantic_conflict")

        ok_clear = await self.semantic_request(
            self.selection, action="clear_reaction_tombstones", edit_token=merge_resp["data"]["edit_token"])
        self.assertEqual(ok_clear["status"], "ok", ok_clear)
        self.assertEqual(ok_clear["data"]["cleared"], 1)
        self.assertEqual(ok_clear["data"]["tombstone_stats"]["total"], 0)
