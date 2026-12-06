"""Synthetic images and mocked ncnn cover optional enlargement without a GPU."""
import asyncio
import io
from pathlib import Path
import random
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, patch

from PIL import Image

from astrbot_host.native_extensions.image_native import local_upscale as up
from astrbot_host.native_extensions.image_native.owner import NativeImageOwner
from astrbot_host.native_extensions.image_native.types import BackendResult, ImageInvocation, NativeImageError, inspect_image


def png(size=(16, 8), color="red"):
    output = io.BytesIO()
    Image.new("RGB", size, color).save(output, "PNG")
    return output.getvalue()


class LocalUpscaleTests(unittest.IsolatedAsyncioTestCase):
    async def test_off_and_edit_preserve_exact_bytes_and_hashes(self):
        raw = png()
        for operation, config, status in (("generate", {}, "off"), ("edit", {"mode": "lanczos"}, "operation_skipped"),
                                          ("mask_edit", {"mode": "lanczos"}, "operation_skipped")):
            result, metadata = await up.postprocess((raw,), operation, config)
            self.assertEqual(result, (raw,))
            record = metadata["images"][0]
            self.assertEqual(record["status"], status)
            self.assertEqual(record["input"], record["output"])
            self.assertEqual(record["input"]["sha256"], inspect_image(raw)["sha256"])

    async def test_lanczos_enlarges_without_shrinking(self):
        raw = png()
        result, metadata = await up.postprocess((raw,), "generate", {"mode": "lanczos", "target_long_edge": 32})
        self.assertEqual((inspect_image(result[0])["width"], inspect_image(result[0])["height"]), (32, 16))
        self.assertEqual(metadata["images"][0]["status"], "applied")
        again, metadata = await up.postprocess(result, "generate", {"mode": "lanczos", "target_long_edge": 16})
        self.assertEqual(again, result)
        self.assertEqual(metadata["images"][0]["status"], "already_large")

    async def test_animated_png_skips(self):
        output = io.BytesIO()
        Image.new("RGB", (16, 8), "red").save(output, "PNG", save_all=True,
            append_images=[Image.new("RGB", (16, 8), "blue")], duration=100, loop=0)
        raw = output.getvalue()
        result, metadata = await up.postprocess((raw,), "generate", {"mode": "lanczos"})
        self.assertEqual(result, (raw,))
        self.assertEqual(metadata["images"][0]["status"], "animation_skipped")

    async def test_candidate_byte_pixel_turn_and_count_budget_fallback(self):
        raw = png()
        for budget, amount in (("MAX_IMAGE_BYTES", 1), ("MAX_IMAGE_PIXELS", 1),
                               ("MAX_TURN_BYTES", len(raw)), ("MAX_TURN_IMAGES", 0)):
            with self.subTest(budget=budget), patch.object(up, budget, amount):
                result, metadata = await up.postprocess((raw,), "generate", {"mode": "lanczos", "target_long_edge": 64})
                self.assertEqual(result, (raw,))
                self.assertEqual(metadata["images"][0]["status"], "output_budget")
        # Reserve unchanged originals while checking the combined turn budget.
        with patch.object(up, "MAX_TURN_BYTES", len(raw) * 2 + 1):
            result, metadata = await up.postprocess((raw, raw), "generate", {"mode": "lanczos", "target_long_edge": 64})
            self.assertEqual(result, (raw, raw))

    async def test_processing_exception_falls_back_without_path_leak(self):
        raw = png()
        with patch.object(up, "_resize", side_effect=OSError("secret executable path")):
            result, metadata = await up.postprocess((raw,), "generate", {"mode": "lanczos"})
        self.assertEqual(result, (raw,))
        self.assertEqual(metadata["images"][0]["status"], "processing_failed")
        self.assertNotIn("secret", str(metadata))

    def ncnn_config(self, root):
        executable = root / "realesrgan.exe"
        executable.touch()
        models = root / "models"
        models.mkdir()
        for suffix in (".param", ".bin"):
            (models / (up.MODELS[0] + suffix)).touch()
        return {"mode": "ncnn", "executable": str(executable), "models_dir": str(models),
                "target_long_edge": 32, "timeout_seconds": 1}

    async def test_ncnn_success_uses_fixed_argv(self):
        with TemporaryDirectory() as temporary:
            config = self.ncnn_config(Path(temporary))
            async def spawn(*args, **kwargs):
                self.assertEqual(args[0], config["executable"])
                self.assertNotIn("shell", kwargs)
                self.assertEqual(args[args.index("-n") + 1], up.MODELS[0])
                self.assertEqual(args[args.index("-s") + 1], "4")
                Path(args[args.index("-o") + 1]).write_bytes(png((64, 32)))
                return SimpleNamespace(wait=AsyncMock(return_value=0), returncode=0)
            with patch.object(up.asyncio, "create_subprocess_exec", side_effect=spawn):
                result, metadata = await up.postprocess((png(),), "generate", config)
            self.assertEqual(inspect_image(result[0])["width"], 32)
            self.assertEqual(metadata["images"][0]["status"], "applied")
            self.assertNotIn(temporary, str(metadata))

    async def test_ncnn_intermediate_uses_artifact_limit_and_final_image_uses_message_limit(self):
        width, height = 64, 32
        pixels = random.Random(1102).randbytes(width * height * 3)
        output = io.BytesIO()
        Image.frombytes("RGB", (width, height), pixels).save(output, "PNG")
        intermediate = output.getvalue()
        original = png()
        self.assertGreater(len(intermediate), 2400)

        async def spawn(*args, **kwargs):
            Path(args[args.index("-o") + 1]).write_bytes(intermediate)
            return SimpleNamespace(wait=AsyncMock(return_value=0), returncode=0)

        with TemporaryDirectory() as temporary, patch.object(up.asyncio, "create_subprocess_exec", side_effect=spawn):
            config = self.ncnn_config(Path(temporary))
            with patch.object(up, "MAX_IMAGE_BYTES", 2400):
                result, metadata = await up.postprocess((original,), "generate", config)
            info = inspect_image(result[0])
            self.assertEqual((info["width"], info["height"]), (32, 16))
            self.assertLessEqual(len(result[0]), 2400)
            self.assertEqual(metadata["images"][0]["status"], "applied")
            with patch.object(up, "MAX_IMAGE_BYTES", len(original)):
                result, metadata = await up.postprocess((original,), "generate", config)
            self.assertEqual(result, (original,))
            self.assertEqual(metadata["images"][0]["status"], "output_budget")

    async def test_missing_resources_and_failed_gpu_preserve_original(self):
        raw = png()
        with TemporaryDirectory() as temporary:
            config = self.ncnn_config(Path(temporary))
            process = SimpleNamespace(wait=AsyncMock(return_value=1), returncode=1)
            with patch.object(up.asyncio, "create_subprocess_exec", AsyncMock(return_value=process)):
                result, metadata = await up.postprocess((raw,), "generate", config)
            self.assertEqual(result, (raw,))
            self.assertEqual(metadata["images"][0]["status"], "process_failed")
            Path(config["executable"]).unlink()
            result, metadata = await up.postprocess((raw,), "generate", config)
            self.assertEqual(result, (raw,))
            self.assertEqual(metadata["images"][0]["status"], "resources_missing")

    async def test_ncnn_downsamples_a_large_intermediate_before_enforcing_delivery_pixels(self):
        original = png((1024, 1280))
        intermediate = png((4096, 5120))

        async def spawn(*args, **kwargs):
            Path(args[args.index("-o") + 1]).write_bytes(intermediate)
            return SimpleNamespace(wait=AsyncMock(return_value=0), returncode=0)

        with TemporaryDirectory() as temporary, patch.object(up.asyncio, "create_subprocess_exec", side_effect=spawn) as launch:
            config = self.ncnn_config(Path(temporary)) | {"target_long_edge": 1536}
            result, metadata = await up.postprocess((original,), "generate", config)
            info = inspect_image(result[0])
            self.assertEqual((info["width"], info["height"]), (1229, 1536))
            self.assertEqual(metadata["images"][0]["status"], "applied")
            launch.assert_awaited_once()

            with patch.object(up, "MAX_NCNN_INTERMEDIATE_PIXELS", 20_000_000):
                result, metadata = await up.postprocess((original,), "generate", config)
            self.assertEqual(result, (original,))
            self.assertEqual(metadata["images"][0]["status"], "output_budget")
            launch.assert_awaited_once()

    async def test_timeout_and_cancellation_kill_and_wait(self):
        with TemporaryDirectory() as temporary:
            config = self.ncnn_config(Path(temporary))
            for exception in (asyncio.TimeoutError(), asyncio.CancelledError()):
                calls = []
                class Process:
                    returncode = None
                    async def wait(self):
                        calls.append("wait")
                        if len(calls) == 1:
                            raise exception
                        self.returncode = -1
                        return -1
                    def kill(self):
                        calls.append("kill")
                with patch.object(up.asyncio, "create_subprocess_exec", AsyncMock(return_value=Process())):
                    if isinstance(exception, asyncio.CancelledError):
                        with self.assertRaises(asyncio.CancelledError):
                            await up.postprocess((png(),), "generate", config)
                    else:
                        result, metadata = await up.postprocess((png(),), "generate", config)
                        self.assertEqual(result, (png(),))
                        self.assertEqual(metadata["images"][0]["status"], "timeout")
                self.assertEqual(calls, ["wait", "kill", "wait"])

    async def test_real_task_cancel_reaps_during_spawn_and_wait(self):
        for during_spawn in (True, False):
            with TemporaryDirectory() as temporary:
                config = self.ncnn_config(Path(temporary))
                entered, release = asyncio.Event(), asyncio.Event()
                calls = []
                class Process:
                    returncode = None
                    def kill(self):
                        calls.append("kill")
                        self.returncode = -1
                    async def wait(self):
                        calls.append("wait")
                        if self.returncode is None:
                            entered.set()
                            await release.wait()
                        return self.returncode
                process = Process()
                async def spawn(*args, **kwargs):
                    if during_spawn:
                        entered.set()
                        await release.wait()
                    return process
                with patch.object(up.asyncio, "create_subprocess_exec", side_effect=spawn):
                    task = asyncio.create_task(up.postprocess((png(),), "generate", config))
                    await entered.wait()
                    task.cancel()
                    # Let cancellation enter cleanup before process creation resolves.
                    await asyncio.sleep(0)
                    release.set()
                    with self.assertRaises(asyncio.CancelledError):
                        await task
                self.assertEqual(process.returncode, -1)
                self.assertIn("kill", calls)
                self.assertEqual(calls[-1], "wait")

    async def test_execute_recover_complete_before_lookup_and_never_repeat(self):
        raw = png()
        for pending in (False, True):
            with TemporaryDirectory() as temporary:
                async def execute(invocation, references, dispatch):
                    await dispatch()
                    return BackendResult(locator={"id": "remote"}) if pending else BackendResult(images=(raw,))
                backend = SimpleNamespace(config={"postprocess": {"mode": "lanczos", "target_long_edge": 32}},
                    execute=execute, recover=AsyncMock(return_value=BackendResult(images=(raw,))))
                owner = NativeImageOwner(Path(temporary), backend)
                request = ImageInvocation("scope", "request", "invocation", "origin", "generate", "prompt")
                with patch.object(up, "postprocess", wraps=up.postprocess) as process:
                    result = await owner.execute(request, before_dispatch=lambda: True)
                    if pending:
                        result = await owner.recover("scope", result["id"], authorize=lambda: True)
                    self.assertEqual(result["state"], "succeeded")
                    artifact = result["receipt"]["artifacts"][0]
                    self.assertEqual(artifact["width"], 32)
                    metadata, data = owner.store.artifact("scope", artifact["artifact_id"])
                    self.assertEqual(inspect_image(data)["sha256"], artifact["sha256"])
                    self.assertEqual(metadata["operation_receipt"]["backend"]["postprocess"]["images"][0]["status"], "applied")
                    self.assertEqual(await owner.execute(request, before_dispatch=lambda: True), result)
                    self.assertEqual(await owner.recover("scope", result["id"], authorize=lambda: True), result)
                    self.assertEqual(process.call_count, 1)
                await owner.close()

    def test_strict_configuration(self):
        self.assertEqual(up.configuration()["mode"], "off")
        for value in ({"mode": "ai"}, {"target_long_edge": True}, {"target_long_edge": 4097},
                      {"timeout_seconds": 0}, {"command": "bad"}, {"model": "../other"},
                      {"executable": "relative.exe"}, {"mode": "ncnn"}):
            with self.subTest(value=value), self.assertRaises(NativeImageError):
                up.configuration(value)


if __name__ == "__main__":
    unittest.main()
