"""Security, validation, background measurement, and caching tests for the YSM workbench."""

from __future__ import annotations

import asyncio
import base64
import io
import json
import os
from pathlib import Path
import struct
from tempfile import TemporaryDirectory, gettempdir
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from urllib.parse import urlencode
import zipfile

import tests.astrbot_data_root  # noqa: F401
from astrbot.api.web import PluginRequest, bind_request_context
from PIL import Image, ImageDraw
from starlette.requests import Request

import astrbot_host.page_api as page_api_mod
from astrbot_host.page_api import PageWebAPI, PREFIX
import astrbot_host.room_ysm_import as ysm_import_mod
from astrbot_host.room_ysm import SheetError, agent_handoff, build_resident
from astrbot_host.room_ysm_import import (
    PackError,
    PublishedPackError,
    import_resident,
    sanitize_pack_error_text,
)
from astrbot_host.ysm_engine.analyze_ref import analyze_reference
import astrbot_host.ysm_engine.validate as ysm_validate_mod
from astrbot_host.ysm_engine.validate import validate_pack


SCOPE = json.dumps(["installation", "bot", "private", "角色甲"], ensure_ascii=False)


def _draw_three_view_sheet(
    background,
    *,
    mode: str = "RGB",
    centers=(90, 270, 450),
    head_color="#675042",
    torso_color="#43715d",
    legs_color="#21374d",
) -> Image.Image:
    sheet = Image.new(mode, (540, 300), background)
    draw = ImageDraw.Draw(sheet)
    for cx in centers:
        draw.rectangle((cx - 40, 12, cx + 40, 88), head_color)
        draw.rectangle((cx - 36, 88, cx + 36, 190), torso_color)
        draw.rectangle((cx - 24, 190, cx + 24, 278), legs_color)
    return sheet


def _to_data_url(image: Image.Image) -> str:
    buf = io.BytesIO()
    image.save(buf, "PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii")


def _sample_valid_pack_zip() -> bytes:
    sheet = _draw_three_view_sheet("white")
    result = build_resident(_to_data_url(sheet), head_percent=29, face_right=False)
    return base64.b64decode(result["zip"])


def _rewrite_zip_files(raw_zip: bytes, replacements: dict[str, bytes]) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(raw_zip), "r") as src, zipfile.ZipFile(
        out, "w", compression=zipfile.ZIP_DEFLATED
    ) as dst:
        for info in src.infolist():
            data = src.read(info.filename)
            for suffix, new_bytes in replacements.items():
                if info.filename.endswith(suffix):
                    data = new_bytes
                    break
            dst.writestr(info.filename, data)
    return out.getvalue()


def _forge_zip_entry_declared_size(raw_zip: bytes, target_name: str, forged_size: int) -> bytes:
    """Create a ZIP where local + central headers claim `forged_size` for `target_name`."""
    buf = bytearray(raw_zip)
    eocd = buf.rfind(b"PK\x05\x06")
    assert eocd != -1
    cd_offset = struct.unpack_from("<I", buf, eocd + 16)[0]
    cd_size = struct.unpack_from("<I", buf, eocd + 12)[0]
    pos = cd_offset
    patched = False
    while pos < cd_offset + cd_size:
        assert buf[pos : pos + 4] == b"PK\x01\x02"
        name_len, extra_len, comment_len = struct.unpack_from("<HHH", buf, pos + 28)
        local_offset = struct.unpack_from("<I", buf, pos + 42)[0]
        name = buf[pos + 46 : pos + 46 + name_len].decode("utf-8")
        if name == target_name:
            struct.pack_into("<I", buf, pos + 24, forged_size)
            assert buf[local_offset : local_offset + 4] == b"PK\x03\x04"
            struct.pack_into("<I", buf, local_offset + 22, forged_size)
            patched = True
        pos += 46 + name_len + extra_len + comment_len
    assert patched
    return bytes(buf)


def _assert_no_host_path_leak(testcase: unittest.TestCase, text: str, temp_dir: Path | None = None):
    testcase.assertNotRegex(text, r"[A-Za-z]:[/\\]", f"Windows host path leaked in: {text!r}")
    testcase.assertNotRegex(
        text,
        r"/(?:Users|home|tmp|var|private|opt|etc|root|srv|mnt|Volumes)/",
        f"POSIX host path leaked in: {text!r}",
    )
    testcase.assertNotIn("companion-ysm-import-", text)
    testcase.assertNotIn(gettempdir(), text)
    if temp_dir is not None:
        testcase.assertNotIn(str(temp_dir), text)
        testcase.assertNotIn(temp_dir.name, text)
    for env_key in ("USERNAME", "USER"):
        user = os.environ.get(env_key, "").strip()
        if len(user) >= 3:
            testcase.assertNotIn(f"/{user}/", text)
            testcase.assertNotIn(f"\\{user}\\", text)


class RoomYsmSecurityAndValidationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.valid_zip = _sample_valid_pack_zip()

    def test_zip_bomb_with_forged_header_file_size_is_stopped_by_streaming_limit(self):
        # 1. High-ratio deflate Zip Bomb (~10 MiB uncompressed from ~10 KiB compressed)
        #    for ysm.json (limit 256 KiB): aborted by streaming chunk limit.
        bomb_buf = io.BytesIO()
        with zipfile.ZipFile(bomb_buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("pack/ysm.json", b" " * (10 * 1024 * 1024))
        self.assertLess(len(bomb_buf.getvalue()), 64 * 1024)
        with self.assertRaises(PackError) as bomb_ctx:
            import_resident(base64.b64encode(bomb_buf.getvalue()).decode("ascii"))
        self.assertIn("资源过大", str(bomb_ctx.exception))

        # 2. Forged ZIP headers claiming file_size=16 while the compressed stream is huge.
        forged_zip = _forge_zip_entry_declared_size(bomb_buf.getvalue(), "pack/ysm.json", 16)
        with zipfile.ZipFile(io.BytesIO(forged_zip), "r") as zf:
            self.assertEqual(zf.getinfo("pack/ysm.json").file_size, 16)
        with self.assertRaises(PackError):
            import_resident(base64.b64encode(forged_zip).decode("ascii"))

        # 3. Direct streaming proof: even if ZipInfo.file_size lies (16 bytes) while the
        #    underlying stream yields gigabytes, _read_archive halts strictly at limit + 1 bytes.
        bytes_pulled = 0

        class _EndlessStream:
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def read(self, size=-1):
                nonlocal bytes_pulled
                chunk_len = 65536 if size < 0 else size
                bytes_pulled += chunk_len
                return b"x" * chunk_len

        class _DeceptiveArchive:
            def namelist(self):
                return ["pack/ysm.json"]

            def getinfo(self, path):
                info = zipfile.ZipInfo(path)
                info.file_size = 16
                info.compress_type = zipfile.ZIP_DEFLATED
                info.flag_bits = 0
                return info

            def open(self, entry):
                return _EndlessStream()

        with TemporaryDirectory() as tmp:
            with self.assertRaises(PackError) as stream_ctx:
                ysm_import_mod._read_archive(_DeceptiveArchive(), Path(tmp))
        self.assertIn("资源过大", str(stream_ctx.exception))
        self.assertEqual(bytes_pulled, 256 * 1024 + 1)

    def test_zip_bomb_exceeding_cumulative_uncompressed_limit_is_rejected(self):
        # Each individual asset stays below per-file MAX_JSON_BYTES, but combined
        # decompressed bytes exceed MAX_TOTAL_UNCOMPRESSED_BYTES.
        padded_main = self._pad_json_entry(self.valid_zip, "models/main.json", 90_000)
        padded_arm = self._pad_json_entry(self.valid_zip, "models/arm.json", 90_000)
        padded_anim = self._pad_json_entry(self.valid_zip, "animations/main.animation.json", 90_000)
        big_total_zip = _rewrite_zip_files(
            self.valid_zip,
            {
                "models/main.json": padded_main,
                "models/arm.json": padded_arm,
                "animations/main.animation.json": padded_anim,
            },
        )
        encoded = base64.b64encode(big_total_zip).decode("ascii")
        with patch.object(ysm_import_mod, "MAX_TOTAL_UNCOMPRESSED_BYTES", 200_000):
            with self.assertRaises(PackError) as ctx:
                import_resident(encoded)
        self.assertIn("总大小超出限制", str(ctx.exception))

    def test_high_compression_ratio_legitimate_pack_is_not_rejected(self):
        # Legitimate verbose JSON files easily compress 30:1-100:1; verify streaming
        # checks actual decompressed bytes against the generous ceiling without ratio traps.
        padded_anim = self._pad_json_entry(self.valid_zip, "animations/main.animation.json", 512 * 1024)
        high_ratio_zip = _rewrite_zip_files(
            self.valid_zip,
            {"animations/main.animation.json": padded_anim},
        )
        with zipfile.ZipFile(io.BytesIO(high_ratio_zip), "r") as zf:
            info = next(i for i in zf.infolist() if i.filename.endswith("animations/main.animation.json"))
            self.assertGreater(info.file_size / max(1, info.compress_size), 50.0)
        result = import_resident(base64.b64encode(high_ratio_zip).decode("ascii"))
        self.assertEqual(result["format"], "cottage.ysm.v1")
        self.assertEqual(result["name"], "小屋住客")

    @staticmethod
    def _pad_json_entry(raw_zip: bytes, suffix: str, target_bytes: int) -> bytes:
        with zipfile.ZipFile(io.BytesIO(raw_zip), "r") as zf:
            for name in zf.namelist():
                if name.endswith(suffix):
                    payload = zf.read(name)
                    if len(payload) < target_bytes:
                        payload = payload + b" " * (target_bytes - len(payload))
                    return payload
        raise AssertionError(f"missing {suffix}")

    def test_published_ysgp_pack_remains_rejected(self):
        encoded = base64.b64encode(b"YSGP\x00\x01\x02").decode("ascii")
        with self.assertRaises(PublishedPackError):
            import_resident(encoded)

    def test_import_prechecks_arm_and_animations_and_sanitizes_host_paths(self):
        cases = [
            {"models/arm.json": b"\xef\xbb\xbf{}"},
            {"models/arm.json": b'{"format_version": "1.12.0", "minecraft:geometry": ['},
            {"animations/main.animation.json": b"\xef\xbb\xbf{}"},
            {"animations/main.animation.json": b'{"format_version": "1.8.0", "animations": {"idle": {"bones": null}}}'},
            {"animations/arm.animation.json": b"not-json"},
        ]
        for replacements in cases:
            broken_zip = _rewrite_zip_files(self.valid_zip, replacements)
            encoded = base64.b64encode(broken_zip).decode("ascii")
            with self.assertRaises(PackError) as ctx:
                import_resident(encoded)
            _assert_no_host_path_leak(self, str(ctx.exception))

    def test_sanitize_pack_error_text_strips_windows_spaces_unc_and_posix_paths(self):
        temp_dir = Path(gettempdir()) / "companion-ysm-import-sample"
        samples = [
            f"UTF-8 BOM detected: {temp_dir / 'animation-main.json'}",
            "Failed reading 'C:\\Users\\Alice Smith\\AppData\\Local\\Temp\\companion-ysm-import-x\\arm.json'",
            "Failed reading 'C:\\Users\\O'Brien\\pack\\arm.json'",
            'Failed reading "C:\\Users\\O\'Brien\\pack\\arm.json"',
            "Failed reading C:\\Users\\O'Brien\\pack\\arm.json: line 1",
            "Failed reading C:\\Users\\Alice Smith",
            "Error opening C:\\Users\\Alice Smith\\My Folder",
            "Error opening /Users/Alice Smith/My Folder",
            "Failed reading C:\\Users\\Alice Smith\\AppData\\Local\\Temp\\companion-ysm-import-x\\arm.json: line 1",
            "Failed reading c:\\users\\Alice Smith\\AppData\\Local\\Temp\\x\\arm.json: line 1",
            "Failed reading C:\\Users\\Alice Smith\\My Temp\\arm.json: line 1",
            "Failed reading D:\\My Work\\AstrBot Data\\arm.json: line 1",
            "Invalid JSON in companion-ysm-import-abc123\\model-main.json",
            "Invalid JSON in /app/data/companion-ysm-import-xyz/arm.json",
            "Failed reading /Users/alice/tmp/companion-ysm-import-x/main.json",
            "Failed reading /Users/Alice Smith/tmp/arm.json: line 1",
            "Bad file \\\\fileserver\\share\\secret\\model.json",
            "Bad file \\\\fileserver\\share\\dir with space\\arm.json",
        ]
        for sample in samples:
            cleaned = sanitize_pack_error_text(sample, temp_dir)
            _assert_no_host_path_leak(self, cleaned, temp_dir)
            for secret in ("Alice", "Smith", "O'Brien", "Brien", "AstrBot Data", "dir with space", "My Folder"):
                self.assertNotIn(secret, cleaned, f"leaked {secret!r} from {sample!r} -> {cleaned!r}")
            # Without directory argument, temporary directory prefix is still stripped cleanly.
            cleaned_no_dir = sanitize_pack_error_text(sample)
            _assert_no_host_path_leak(self, cleaned_no_dir)
            for secret in ("Alice", "Smith", "O'Brien", "Brien", "AstrBot Data", "dir with space", "My Folder"):
                self.assertNotIn(secret, cleaned_no_dir, f"leaked {secret!r} from {sample!r} -> {cleaned_no_dir!r}")
        self.assertEqual(
            sanitize_pack_error_text("请交付 delivery/resident.zip 与 models/arm.json"),
            "请交付 delivery/resident.zip 与 models/arm.json",
        )
        self.assertEqual(
            sanitize_pack_error_text("参考 https://example.com/docs/guide.html 或 http://localhost:8080/a/b.json"),
            "参考 https://example.com/docs/guide.html 或 http://localhost:8080/a/b.json",
        )
        # Linux /tmp tempdir and relative base_dir must never corrupt pack relative paths or URLs.
        with patch.object(ysm_validate_mod, "gettempdir", return_value="/tmp"):
            self.assertEqual(
                sanitize_pack_error_text("models/tmp/arm.json 缺少有效的 minecraft:geometry。"),
                "models/tmp/arm.json 缺少有效的 minecraft:geometry。",
            )
            self.assertEqual(
                sanitize_pack_error_text("models/tmp_arm.json 不是有效的 JSON"),
                "models/tmp_arm.json 不是有效的 JSON",
            )
            self.assertEqual(
                sanitize_pack_error_text("参考 https://example.com/tmp/guide.html"),
                "参考 https://example.com/tmp/guide.html",
            )
            self.assertEqual(
                sanitize_pack_error_text("Invalid JSON in /tmp/companion-ysm-import-abc/arm.json"),
                "Invalid JSON in arm.json",
            )
        self.assertEqual(
            sanitize_pack_error_text("cottage.ysm.v1 error in cottage/arm.json", Path("cottage")),
            "cottage.ysm.v1 error in cottage/arm.json",
        )

    def test_sanitize_host_paths_stays_strictly_linear_on_adversarial_inputs(self):
        adversarial_inputs = [
            "C:\\" + "\\ " * 100,
            "C:/" + "/ " * 100,
            "C:\\" + "a \\" * 2000,
            "C:/" + "a /" * 2000,
            "/Users/" + "a /" * 2000,
            "'" + "C:\\" + "a'b" * 200,
            "/tmp/a " * 1500,
        ]
        for payload in adversarial_inputs:
            t0 = time.perf_counter()
            sanitize_pack_error_text(payload)
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            self.assertLess(elapsed_ms, 20.0, f"ReDoS regression: {elapsed_ms:.2f}ms on len={len(payload)}")

        # Oversized animation key containing adversarial path-like sequences stays fast & bounded.
        evil_key = "C:\\" + "\\ " * 120
        evil_anim = json.dumps({"format_version": "1.8.0", "animations": {evil_key: None}}).encode("utf-8")
        evil_zip = _rewrite_zip_files(self.valid_zip, {"animations/main.animation.json": evil_anim})
        t0 = time.perf_counter()
        with self.assertRaises(PackError) as ctx:
            import_resident(base64.b64encode(evil_zip).decode("ascii"))
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        self.assertLess(elapsed_ms, 500.0)
        self.assertLessEqual(len(str(ctx.exception)), 160)

    def test_validate_pack_gracefully_reports_malformed_truncated_bom_and_wrong_type_json(self):
        with TemporaryDirectory(prefix="ysm-val-test-") as tmp:
            root = Path(tmp)
            # Missing ysm.json never leaks host directory path.
            missing_errors = validate_pack(root, quiet=True)
            self.assertTrue(missing_errors)
            for err in missing_errors:
                _assert_no_host_path_leak(self, err, root)

            # Extract valid pack as a clean baseline.
            with zipfile.ZipFile(io.BytesIO(self.valid_zip), "r") as zf:
                zf.extractall(root)
            pack_dir = root / "cottage"
            self.assertEqual(validate_pack(pack_dir, quiet=True), [])

            # Non-object / truncated / BOM / NaN / NUL-byte / float spec / malformed schema cases never raise.
            valid_ysm = json.loads((pack_dir / "ysm.json").read_text(encoding="utf-8"))
            ysm_nul_lang = json.loads(json.dumps(valid_ysm))
            ysm_nul_lang["files"]["language_path"] = "lang\x00evil"
            ysm_nul_main = json.loads(json.dumps(valid_ysm))
            ysm_nul_main["files"]["player"]["model"]["main"] = "models/main\x00.json"
            ysm_float_spec = json.loads(json.dumps(valid_ysm))
            ysm_float_spec["spec"] = 2.0

            mutations = [
                ("ysm.json", b"[]"),
                ("ysm.json", b'{"spec": 2,'),
                ("ysm.json", b"\xef\xbb\xbf" + (pack_dir / "ysm.json").read_bytes()),
                ("ysm.json", json.dumps(ysm_nul_lang).encode("utf-8")),
                ("ysm.json", json.dumps(ysm_nul_main).encode("utf-8")),
                ("ysm.json", json.dumps(ysm_float_spec).encode("utf-8")),
                ("models/main.json", b"null"),
                ("models/main.json", b'{"format_version":"1.12.0","minecraft:geometry":[]}'),
                ("models/main.json", b'{"format_version":"1.12.0","minecraft:geometry":[null]}'),
                ("models/main.json", b'{"format_version":"1.12.0","minecraft:geometry":[{"description":null,"bones":null}]}'),
                (
                    "models/main.json",
                    json.dumps({
                        "format_version": "1.12.0",
                        "minecraft:geometry": [{
                            "description": {"texture_width": 1024, "texture_height": 1024},
                            "bones": [
                                None,
                                {"name": [], "parent": []},
                                {
                                    "name": "Head",
                                    "parent": [],
                                    "cubes": [
                                        None,
                                        {"uv": {"north": None, "south": {"uv": [1], "uv_size": [True, 2]}}},
                                    ],
                                },
                            ],
                        }],
                    }).encode("utf-8"),
                ),
                ("models/arm.json", b'{"format_version":"1.12.0","minecraft:geometry":[]}'),
                (
                    "models/arm.json",
                    json.dumps({
                        "format_version": "1.12.0",
                        "minecraft:geometry": [{
                            "description": {"texture_width": 1024, "texture_height": 1024},
                            "bones": [
                                {"name": "LeftArm", "rotation": None},
                                {"name": "RightArm", "rotation": ["bad", 0, 0]},
                            ],
                        }],
                    }).encode("utf-8"),
                ),
                ("animations/main.animation.json", b"\xef\xbb\xbf{\"format_version\":\"1.8.0\",\"animations\":{}}"),
                ("animations/main.animation.json", b'{"format_version":"1.8.0","animations":null}'),
                ("animations/main.animation.json", b'{"format_version":"1.8.0","animations":{"idle":null,"walk":{"bones":null}}}'),
                ("animations/main.animation.json", b'{"format_version":"1.8.0","animations":{"idle":{"bones":{"Body":{"rotation":[NaN,0,0]}}}}}'),
                ("animations/main.animation.json", b"\xff\xfe\x00\x00"),
                ("textures/default.png", b"not-a-valid-png"),
            ]

            originals = {rel: (pack_dir / rel).read_bytes() for rel, _ in mutations}
            for rel, broken_bytes in mutations:
                target = pack_dir / rel
                target.write_bytes(broken_bytes)
                try:
                    errors = validate_pack(pack_dir, quiet=True)
                    self.assertTrue(errors, f"expected validation errors for {rel} -> {broken_bytes[:40]!r}")
                    for err in errors:
                        _assert_no_host_path_leak(self, err, pack_dir)
                finally:
                    target.write_bytes(originals[rel])

    def test_analyze_reference_and_handoff_handle_light_gray_cream_and_transparent_backgrounds(self):
        # Light gray (#EAEAEA) has Euclidean distance ~36.4 from pure white (>12).
        # Asymmetric horizontal positions catch any regression back to naive equal-third slicing.
        centers = (85, 265, 455)
        light_gray = _draw_three_view_sheet("#EAEAEA", centers=centers)
        cream = _draw_three_view_sheet("#F5EFE4", centers=centers)
        transparent_white_outfit = _draw_three_view_sheet(
            (0, 0, 0, 0),
            mode="RGBA",
            centers=centers,
            head_color="#3B2E2A",
            torso_color="#FFFFFF",
            legs_color="#2A445E",
        )

        with TemporaryDirectory(prefix="ysm-ref-test-") as tmp:
            root = Path(tmp)
            for label, image, forbidden_hex in (
                ("light_gray", light_gray, "#EAEAEA"),
                ("cream", cream, "#F5EFE4"),
            ):
                ref_path = root / f"{label}.png"
                out_dir = root / f"out_{label}"
                image.save(ref_path)
                meta = analyze_reference(ref_path, out_dir, target_height_u=32.0, expected_views=3)
                self.assertEqual(set(meta["views"].keys()), {"ref_front", "ref_side", "ref_back"})
                self.assertEqual(meta["global_y"][0], 12)
                self.assertEqual(meta["global_y"][1], 279)
                for vname, cx in zip(("ref_front", "ref_side", "ref_back"), centers):
                    bbox = meta["views"][vname]["bbox"]
                    self.assertEqual(bbox, [cx - 40, 12, cx + 41, 279])
                    self.assertEqual(meta["views"][vname]["width_px"], 81)
                    crop_path = out_dir / "crops" / f"{vname}.png"
                    self.assertTrue(crop_path.is_file())
                    with Image.open(crop_path) as crop_im:
                        self.assertEqual(crop_im.width, 81 + 24)
                palette_hexes = {item["hex"].upper() for item in meta["dominant_palette"]}
                self.assertNotIn(forbidden_hex, palette_hexes)
                self.assertIn("#43715D", palette_hexes)

            # Transparent PNG with white outfit keeps the white torso in foreground & palette.
            tr_path = root / "transparent.png"
            tr_out = root / "out_transparent"
            transparent_white_outfit.save(tr_path)
            tr_meta = analyze_reference(tr_path, tr_out, target_height_u=32.0, expected_views=3)
            self.assertEqual(tr_meta["global_y"][0], 12)
            self.assertEqual(tr_meta["global_y"][1], 279)
            self.assertEqual(tr_meta["views"]["ref_front"]["width_px"], 81)
            tr_palette = {item["hex"].upper() for item in tr_meta["dominant_palette"]}
            self.assertIn("#FFFFFF", tr_palette)

        # End-to-end agent_handoff with light-gray background produces accurate crops & ref_analysis.json.
        handoff_bytes = agent_handoff(_to_data_url(light_gray), face_right=False)
        with zipfile.ZipFile(io.BytesIO(handoff_bytes), "r") as zf:
            analysis = json.loads(zf.read("reference/ref_analysis.json").decode("utf-8"))
            self.assertEqual(analysis["views"]["ref_front"]["width_px"], 81)
            self.assertEqual(analysis["views"]["ref_side"]["width_px"], 81)
            self.assertEqual(analysis["views"]["ref_back"]["width_px"], 81)
            self.assertNotIn("#EAEAEA", [item["hex"].upper() for item in analysis["dominant_palette"]])
            with Image.open(io.BytesIO(zf.read("reference/crops/ref_front.png"))) as front_crop:
                self.assertEqual(front_crop.width, 105)

        # End-to-end agent_handoff with transparent PNG + white outfit also succeeds accurately.
        tr_handoff = agent_handoff(_to_data_url(transparent_white_outfit), face_right=True)
        with zipfile.ZipFile(io.BytesIO(tr_handoff), "r") as zf:
            analysis = json.loads(zf.read("reference/ref_analysis.json").decode("utf-8"))
            self.assertEqual(analysis["views"]["ref_front"]["width_px"], 81)
            self.assertIn("#FFFFFF", [item["hex"].upper() for item in analysis["dominant_palette"]])

        # A completely blank light-gray sheet is cleanly rejected instead of faking 3 views.
        blank_gray = Image.new("RGB", (540, 300), "#EAEAEA")
        with self.assertRaises(SheetError):
            agent_handoff(_to_data_url(blank_gray), face_right=False)

        # build_resident shares adaptive foreground segmentation so white clothing on a
        # light-gray (#EAEAEA) backdrop stays intact instead of being erased as background.
        white_on_gray = _draw_three_view_sheet(
            "#EAEAEA",
            centers=centers,
            head_color="#503C32",
            torso_color="#FFFFFF",
            legs_color="#21374D",
        )
        rough = build_resident(_to_data_url(white_on_gray), head_percent=29, face_right=False)
        self.assertEqual(rough["module"]["format"], "cottage.ysm.v1")
        self.assertTrue(rough["zip"])
        rough_tr = build_resident(_to_data_url(transparent_white_outfit), head_percent=29, face_right=True)
        self.assertEqual(rough_tr["module"]["format"], "cottage.ysm.v1")


class RoomYsmPageApiTests(unittest.IsolatedAsyncioTestCase):
    async def _call(
        self,
        api: PageWebAPI,
        *,
        method: str = "POST",
        path: str = "/page/room-animation",
        query: dict | None = None,
        body_obj: dict | None = None,
        username: str = "admin",
    ):
        raw_body = json.dumps(body_obj, ensure_ascii=False).encode("utf-8") if body_obj is not None else b""

        async def receive():
            return {"type": "http.request", "body": raw_body}

        raw_req = Request(
            {
                "type": "http",
                "method": method,
                "path": PREFIX + path,
                "headers": [],
                "query_string": urlencode(query or {}).encode("ascii"),
            },
            receive,
        )
        with bind_request_context(PluginRequest(raw_req, username=username, plugin_name=PREFIX[1:])):
            if path == "/page/room-animation/ysm":
                resp = await api.build_room_ysm()
            elif path == "/page/room-animation/export" and method == "POST":
                resp = await api.stage_room_animation()
            elif path == "/page/room-animation/export" and method == "GET":
                resp = await api.download_room_animation()
            elif method == "GET":
                resp = await api.room_animation()
            else:
                resp = await api.save_room_animation()
        if isinstance(resp, dict):
            return resp
        if hasattr(resp, "body"):
            return json.loads(resp.body)
        return resp

    @staticmethod
    def _minimal_ysm_actor(name: str = "角色甲", atlas_pad: int = 16) -> dict:
        cube = {"origin": [0, 0, 0], "size": [1, 1, 1], "uv": {"north": {"uv": [0, 0], "uv_size": [1, 1]}}}
        geometry = {
            "description": {"texture_width": 1, "texture_height": 1},
            "bones": [{"name": "Waist", "cubes": [cube]}],
        }
        atlas = "data:image/png;base64," + ("A" * atlas_pad)
        return {
            "id": "ysm-actor-1",
            "name": name,
            "enabled": True,
            "ysm": {"format": "cottage.ysm.v1", "geometry": geometry, "atlas": atlas},
        }

    async def test_json_parsing_runs_off_event_loop_via_to_thread(self):
        with TemporaryDirectory() as directory:
            api = PageWebAPI(SimpleNamespace(data_root=Path(directory), _terminated=False))
            called_funcs = []
            real_to_thread = asyncio.to_thread

            async def spy_to_thread(func, *args, **kwargs):
                called_funcs.append(getattr(func, "__name__", str(func)))
                return await real_to_thread(func, *args, **kwargs)

            with patch.object(page_api_mod.asyncio, "to_thread", side_effect=spy_to_thread):
                saved = await self._call(
                    api,
                    body_obj={"scope": SCOPE, "key": "resident", "version": "", "value": {"name": "a"}},
                )
                self.assertEqual(saved["status"], "ok")

                staged = await self._call(
                    api,
                    path="/page/room-animation/export",
                    body_obj={"data": base64.b64encode(b"hello").decode("ascii")},
                )
                self.assertEqual(staged["status"], "ok")

                built = await self._call(
                    api,
                    path="/page/room-animation/ysm",
                    body_obj={"scope": SCOPE, "action": "import", "zip": base64.b64encode(b"bad").decode("ascii")},
                )
                self.assertEqual(built["status"], "error")

            self.assertGreaterEqual(called_funcs.count("_decode_json_bytes"), 3)

    async def test_stage_animation_bytes_enforces_count_total_bytes_lru_and_ttl(self):
        with TemporaryDirectory() as directory:
            api = PageWebAPI(SimpleNamespace(data_root=Path(directory), _terminated=False))
            api._max_animation_export_items = 3
            api._max_animation_export_bytes = 100
            api._animation_export_ttl = 0.08

            # Oversized single export is rejected cleanly.
            oversized = await self._call(
                api,
                path="/page/room-animation/export",
                body_obj={"data": base64.b64encode(b"x" * 101).decode("ascii")},
            )
            self.assertEqual(oversized["data"]["code"], "room_animation_export_invalid")

            # Item count cap evicts oldest ticket first.
            tickets = []
            for idx in range(4):
                res = await self._call(
                    api,
                    path="/page/room-animation/export",
                    body_obj={"data": base64.b64encode(f"item-{idx:02d}".encode("ascii")).decode("ascii")},
                )
                self.assertEqual(res["status"], "ok")
                tickets.append(res["data"]["ticket"])
            self.assertEqual(len(api._animation_exports), 3)
            self.assertNotIn(("admin", tickets[0]), api._animation_exports)
            self.assertIn(("admin", tickets[3]), api._animation_exports)

            # Byte budget cap evicts older tickets so total never exceeds 100 bytes.
            t_big1 = api._stage_animation_bytes("admin", b"a" * 60)["ticket"]
            self.assertLessEqual(sum(len(v) for v in api._animation_exports.values()), 100)
            t_big2 = api._stage_animation_bytes("admin", b"b" * 60)["ticket"]
            self.assertNotIn(("admin", t_big1), api._animation_exports)
            self.assertIn(("admin", t_big2), api._animation_exports)
            self.assertLessEqual(sum(len(v) for v in api._animation_exports.values()), 100)

            # Expired ticket is rejected on download.
            await asyncio.sleep(0.12)
            expired = await self._call(
                api,
                method="GET",
                path="/page/room-animation/export",
                query={"ticket": t_big2},
            )
            self.assertEqual(expired["data"]["code"], "room_animation_export_expired")
            self.assertEqual(len(api._animation_exports), 0)

    async def test_ysm_save_drops_legacy_paper_when_combined_document_exceeds_limit(self):
        with TemporaryDirectory() as directory:
            api = PageWebAPI(SimpleNamespace(data_root=Path(directory), _terminated=False))
            legacy = {"name": "旧纸片", "enabled": True, "module": {"atlas": "p" * 2800}}
            res_legacy = await self._call(
                api,
                body_obj={"scope": SCOPE, "key": "resident", "version": "", "value": legacy},
            )
            self.assertEqual(res_legacy["status"], "ok")
            version = res_legacy["data"]["version"]

            actor = self._minimal_ysm_actor(atlas_pad=1800)
            with patch.object(page_api_mod, "MAX_ANIMATION_DOCUMENT_BYTES", 3500):
                saved = await self._call(
                    api,
                    body_obj={
                        "scope": SCOPE,
                        "key": "resident",
                        "view": "ysm",
                        "version": version,
                        "value": actor,
                    },
                )
                self.assertEqual(saved["status"], "ok")

                # Active YSM resident is stored and readable, while overflowing hidden paper was dropped.
                ysm_doc = await self._call(
                    api,
                    method="GET",
                    query={"scope": SCOPE, "key": "resident", "view": "ysm"},
                )
                self.assertEqual(ysm_doc["data"]["value"], actor)
                full_doc = await self._call(
                    api,
                    method="GET",
                    query={"scope": SCOPE, "key": "resident"},
                )
                self.assertNotIn("paper", full_doc["data"]["value"])

                # A YSM resident that alone exceeds the hard cap is still rejected.
                huge_actor = self._minimal_ysm_actor(atlas_pad=4000)
                rejected = await self._call(
                    api,
                    body_obj={
                        "scope": SCOPE,
                        "key": "resident",
                        "view": "ysm",
                        "version": saved["data"]["version"],
                        "value": huge_actor,
                    },
                )
                self.assertEqual(rejected["data"]["code"], "room_animation_unavailable")

    async def test_build_room_ysm_error_hint_never_exposes_host_paths(self):
        with TemporaryDirectory() as directory:
            api = PageWebAPI(SimpleNamespace(data_root=Path(directory), _terminated=False))
            valid_zip = _sample_valid_pack_zip()
            broken_zip = _rewrite_zip_files(valid_zip, {"animations/main.animation.json": b"\xef\xbb\xbf{}"})
            resp = await self._call(
                api,
                path="/page/room-animation/ysm",
                body_obj={
                    "scope": SCOPE,
                    "action": "import",
                    "zip": base64.b64encode(broken_zip).decode("ascii"),
                },
            )
            self.assertEqual(resp["status"], "error")
            hint = resp["data"].get("hint", "")
            self.assertTrue(hint)
            _assert_no_host_path_leak(self, hint)
            _assert_no_host_path_leak(self, resp.get("message", ""))


if __name__ == "__main__":
    unittest.main()
