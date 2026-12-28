"""Focused unit & integration tests for CEP extension image bridge, receipts, routes, and identity."""

from __future__ import annotations

import io
from datetime import datetime, timezone
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from PIL import Image

from astrbot_host import extension_images
from astrbot_host.extension_images import (
    ExtensionImageJob,
    _prepare,
    _should_switch_generate_to_edit,
    content_hash_hex,
    generated_artifact,
    list_available_image_routes,
)
from astrbot_host.integration_registry import UnifiedCompanionExtensionAPI
from astrbot_host.native_extensions.image_native.store import ImageStore
from astrbot_host.native_extensions.image_native.types import NativeImageError
from companion_v2.conversation.media.output_settings import DEFAULTS as OUTPUT_DEFAULTS
from companion_v2.execution.models import TaskError
from companion_v2.foundation.refs import ScopeKind, ScopeRef, SubjectKind, SubjectRef

def _make_tiny_png() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (2, 2), (120, 180, 240)).save(buf, format="PNG")
    return buf.getvalue()


_TINY_PNG = _make_tiny_png()


class _FakeOnlineBackend:
    operations = ("generate", "edit")


class _FakeNAIBackend:
    operations = ("generate", "edit")


class _FakeLocalBackend:
    operations = ("generate", "edit")


class _FakeRoutedBackend:
    def __init__(self, generate_routes, edit_routes):
        self._gen = list(generate_routes)
        self._edit = list(edit_routes)

    def _ordered_route_entries(self, operation=None, *, selected_route=None, preferred_route=None):
        entries = list(self._gen if operation == "generate" else self._edit)
        if not preferred_route:
            return entries, None
        from astrbot_host.native_extensions.image_native.output_routing import resolve_preferred_route

        matched = resolve_preferred_route(preferred_route, [rid for rid, _ in entries])
        if matched is None:
            return entries, None
        promoted = [e for e in entries if e[0] == matched] + [e for e in entries if e[0] != matched]
        return promoted, matched

    def available_routes(self, operation):
        return list(self._gen if operation == "generate" else self._edit)


class _FakeAvailableOnlyBackend:
    def __init__(self, generate_routes, edit_routes):
        self._gen = list(generate_routes)
        self._edit = list(edit_routes)

    def available_routes(self, operation):
        return list(self._gen if operation == "generate" else self._edit)


def _make_context(kind: ScopeKind = ScopeKind.PRIVATE):
    scope = ScopeRef(
        "inst-1", "onebot", kind, "user-1" if kind is ScopeKind.PRIVATE else "group-1",
        bot_id="bot-1", account_id="acc-1", conversation_id="conv-1", session_id="sess-1",
    )
    role = SubjectRef("inst-1", SubjectKind.BOT, "role-1")
    return SimpleNamespace(
        key="win-1",
        scope=scope,
        role_binding=SimpleNamespace(role=role, revision=1),
    )


def _make_references(*, include_outfit: bool = True):
    id_asset = SimpleNamespace(
        asset_id="ref-base-id",
        content_hash=SimpleNamespace(sha256="a" * 64),
    )
    other_asset = SimpleNamespace(
        asset_id="ref-other-id",
        content_hash=SimpleNamespace(sha256="b" * 64),
    )
    outfit_asset = SimpleNamespace(
        asset_id="daily-outfit:2026-12-27",
        content_hash=SimpleNamespace(sha256="c" * 64),
    )

    class _FakeAssetsRepo:
        @staticmethod
        def usage_of(owner, asset_id):
            return {"base_identity": asset_id == "ref-base-id"}

    class _FakeDailyOutfit:
        @staticmethod
        def share_photo(context, at):
            return {"image_id": outfit_asset.asset_id, "local_date": "2026-12-27"} if include_outfit else None

    class _FakeReferences:
        assets = _FakeAssetsRepo()
        daily_outfit = _FakeDailyOutfit()

        @staticmethod
        def owner(context):
            return "owner-1"

        @staticmethod
        def list_assets(context, *, role=None):
            return [other_asset, id_asset]

        @staticmethod
        def read_asset(context, asset_id):
            if asset_id == "ref-base-id":
                return id_asset, b"IDENTITY_PNG_BYTES", ("identity",)
            if asset_id == outfit_asset.asset_id:
                return outfit_asset, b"OUTFIT_PNG_BYTES", ("outfit",)
            raise KeyError(asset_id)

    return _FakeReferences()


class ExtensionImagesRoutesAndIdentityTests(unittest.IsolatedAsyncioTestCase):
    def _build_env(
        self,
        *,
        generate_routes,
        edit_routes,
        include_outfit: bool = True,
        invokable_actions=None,
        image_quota=None,
        execute_hook=None,
        store=None,
    ):
        ctx = _make_context(ScopeKind.PRIVATE)
        now = datetime(2026, 12, 27, 10, 0, tzinfo=timezone.utc)
        allowed_actions = set(invokable_actions or ("image.generate", "image.edit"))
        captured: list[tuple] = []
        invokable_calls: list[str] = []

        class _FakeOwner:
            def __init__(self):
                self.backend = _FakeRoutedBackend(generate_routes, edit_routes)
                self.store = store if store is not None else SimpleNamespace()

            async def execute(self, invocation, *, references=(), before_dispatch=None):
                if callable(before_dispatch):
                    await before_dispatch()
                captured.append((invocation, references))
                if callable(execute_hook):
                    return await execute_hook(invocation, references)
                return {
                    "state": "succeeded",
                    "receipt": {
                        "backend": {"backend": "online", "model": "gpt-image-1"},
                        "artifacts": [{"artifact_id": "art-1"}],
                    },
                }

        owner = _FakeOwner()
        declarations = [
            SimpleNamespace(
                host_tool_id=f"tool:{act}",
                descriptor=SimpleNamespace(tool=SimpleNamespace(action=act)),
            )
            for act in sorted(allowed_actions)
        ]
        by_id = {d.host_tool_id: d for d in declarations}

        output_cfg = {
            "settings": {
                "backend": "auto",
                "operation_routes": {
                    "generate": [rid for rid, _ in generate_routes],
                    "edit": [rid for rid, _ in edit_routes],
                },
                "endpoints": [
                    {
                        "id": "ep-main",
                        "name": "主画图接口",
                        "model": "gpt-image-1",
                        "platform": "openai",
                        "api_key": "fake-token-never-expose-test-value",
                        "base_url": "https://secret.internal.example/v1",
                        "enabled": True,
                    }
                ],
                "comfyui": {"base_url": ""},
                "sd_webui": {"base_url": ""},
            },
            "nai": {"available": True, "default_model": "nai-diffusion-4-5-full"},
        }
        native = SimpleNamespace(
            declarations=lambda: declarations,
            current_declaration=lambda tid: by_id.get(tid),
            role_guard=None,
            image_extension_api=lambda: SimpleNamespace(output_configuration=lambda: output_cfg),
        )

        def _is_invokable(act, c, at):
            invokable_calls.append(act)
            return act in allowed_actions

        external = SimpleNamespace(is_invokable=_is_invokable)
        messages = SimpleNamespace(image_quota=image_quota) if image_quota is not None else None
        app = SimpleNamespace(
            external=external,
            tasks=SimpleNamespace(now=lambda: now),
            now=lambda: now,
            references=_make_references(include_outfit=include_outfit),
            reference_settings=SimpleNamespace(read=lambda c, at: {"enabled": True, "daily_outfit_enabled": True}),
            messages=messages,
        )
        target = {
            "application": app,
            "context": ctx,
            "runtime": SimpleNamespace(),
            "window_id": "win-1",
            "role_id": "role-1",
            "user_id": "user-1",
        }
        api = SimpleNamespace(
            controller=SimpleNamespace(native_extensions=native),
            _resolve_cep_v2_target=lambda **kw: (target, None),
            _resolve_native_image_owner=lambda _app: owner,
        )
        job = ExtensionImageJob(api, "map_companion", "tok-1", "v1", "user-1", "acc-1", "role-1", "win-1")
        return job, captured, native, owner, invokable_calls

    async def test_include_character_autoloads_identity_and_outfit_and_switches_generate_to_edit_on_online_backend(self):
        job, captured, _native, _owner, _calls = self._build_env(
            generate_routes=[("online:ep-main", _FakeOnlineBackend()), ("nai", _FakeNAIBackend())],
            edit_routes=[("online:ep-main", _FakeOnlineBackend()), ("nai", _FakeNAIBackend())],
            include_outfit=True,
        )
        payload = {
            "source_plugin": "map_companion",
            "request_id": "req-1",
            "attempt": 1,
            "operation": "generate",
            "prompt": "咖啡馆窗边喝拿铁的自拍",
            "include_character": True,
            "references": [],
        }
        with (
            patch.object(extension_images, "effective_settings", return_value=dict(OUTPUT_DEFAULTS)),
            patch.object(extension_images, "image_request_denial", return_value=None),
            patch.object(extension_images, "native_scope", return_value="scope-1"),
        ):
            receipt = await job.submit(payload)

        self.assertTrue(receipt["ok"])
        self.assertEqual(len(captured), 1)
        invocation, refs = captured[0]
        self.assertEqual(invocation.operation, "edit")
        self.assertTrue(invocation.envelope.get("auto_character_edit"))
        self.assertEqual(invocation.envelope["image_intent"]["subject_mode"], "character")
        self.assertEqual([r.role for r in refs], ["identity", "outfit"])
        self.assertEqual([r.reference_id for r in refs], ["ref-base-id", "daily-outfit:2026-12-27"])
        self.assertEqual(refs[0].data, b"IDENTITY_PNG_BYTES")
        self.assertEqual(refs[0].sha256, "a" * 64)
        self.assertEqual(refs[1].data, b"OUTFIT_PNG_BYTES")
        self.assertEqual(refs[1].sha256, "c" * 64)

    async def test_empty_preferred_route_respects_non_online_primary_generate_routes(self):
        for primary_id, backend_cls in (
            ("nai", _FakeNAIBackend),
            ("comfyui", _FakeLocalBackend),
            ("sd_webui", _FakeLocalBackend),
        ):
            with self.subTest(primary_route=primary_id):
                job, captured, _native, _owner, _calls = self._build_env(
                    generate_routes=[(primary_id, backend_cls()), ("online:ep-main", _FakeOnlineBackend())],
                    edit_routes=[("online:ep-main", _FakeOnlineBackend())],
                    include_outfit=True,
                )
                payload = {
                    "source_plugin": "map_companion",
                    "request_id": f"req-primary-{primary_id}",
                    "attempt": 1,
                    "operation": "generate",
                    "prompt": "sunny park portrait",
                    "include_character": True,
                    "references": [],
                }
                with (
                    patch.object(extension_images, "effective_settings", return_value=dict(OUTPUT_DEFAULTS)),
                    patch.object(extension_images, "image_request_denial", return_value=None),
                    patch.object(extension_images, "native_scope", return_value="scope-1"),
                ):
                    receipt = await job.submit(payload)

                self.assertTrue(receipt["ok"])
                invocation, refs = captured[0]
                self.assertEqual(invocation.operation, "generate")
                self.assertEqual(refs, ())
                self.assertFalse(invocation.envelope.get("auto_character_edit", False))

        # Also verify available_routes()-only backends respect primary generate route first.
        owner_avail = SimpleNamespace(
            backend=_FakeAvailableOnlyBackend(
                [("nai", _FakeNAIBackend()), ("online:ep-main", _FakeOnlineBackend())],
                [("online:ep-main", _FakeOnlineBackend())],
            )
        )
        self.assertFalse(_should_switch_generate_to_edit(owner_avail, ""))
        self.assertTrue(_should_switch_generate_to_edit(owner_avail, "online:ep-main"))

    async def test_preferred_route_nai_keeps_generate_and_propagates_preferred_route(self):
        job, captured, _native, _owner, _calls = self._build_env(
            generate_routes=[("online:ep-main", _FakeOnlineBackend()), ("nai", _FakeNAIBackend())],
            edit_routes=[("online:ep-main", _FakeOnlineBackend()), ("nai", _FakeNAIBackend())],
        )
        payload = {
            "source_plugin": "map_companion",
            "request_id": "req-2",
            "attempt": 1,
            "operation": "generate",
            "prompt": "1girl, solo, cafe window",
            "include_character": True,
            "preferred_route": "nai",
            "references": [],
        }
        with (
            patch.object(extension_images, "effective_settings", return_value=dict(OUTPUT_DEFAULTS)),
            patch.object(extension_images, "image_request_denial", return_value=None),
            patch.object(extension_images, "native_scope", return_value="scope-1"),
        ):
            receipt = await job.submit(payload)

        self.assertTrue(receipt["ok"])
        invocation, refs = captured[0]
        self.assertEqual(invocation.operation, "generate")
        self.assertEqual(refs, ())
        self.assertEqual(invocation.parameters.get("preferred_route"), "nai")
        self.assertEqual(invocation.envelope.get("preferred_route"), "nai")
        self.assertEqual(invocation.envelope["arguments"].get("preferred_route"), "nai")

    async def test_preferred_route_online_switches_to_edit_even_when_nai_is_first(self):
        job, captured, _native, _owner, _calls = self._build_env(
            generate_routes=[("nai", _FakeNAIBackend()), ("online:ep-main", _FakeOnlineBackend())],
            edit_routes=[("nai", _FakeNAIBackend()), ("online:ep-main", _FakeOnlineBackend())],
            include_outfit=False,
        )
        payload = {
            "source_plugin": "map_companion",
            "request_id": "req-3",
            "attempt": 1,
            "operation": "generate",
            "prompt": "在公园散步",
            "include_character": True,
            "preferred_route": "online:ep-main",
            "references": [],
        }
        with (
            patch.object(extension_images, "effective_settings", return_value=dict(OUTPUT_DEFAULTS)),
            patch.object(extension_images, "image_request_denial", return_value=None),
            patch.object(extension_images, "native_scope", return_value="scope-1"),
        ):
            receipt = await job.submit(payload)

        self.assertTrue(receipt["ok"])
        invocation, refs = captured[0]
        self.assertEqual(invocation.operation, "edit")
        self.assertEqual(invocation.parameters.get("preferred_route"), "online:ep-main")
        self.assertEqual([r.role for r in refs], ["identity"])

    async def test_missing_or_invalid_operation_rejected_before_check_as_non_retryable(self):
        for bad_op in (None, "", "upscale", 123):
            with self.subTest(operation=bad_op):
                job, captured, _native, _owner, invokable_calls = self._build_env(
                    generate_routes=[("online:ep-main", _FakeOnlineBackend())],
                    edit_routes=[("online:ep-main", _FakeOnlineBackend())],
                )
                payload = {
                    "source_plugin": "map_companion",
                    "request_id": "req-bad-op",
                    "attempt": 1,
                    "prompt": "sunny street",
                }
                if bad_op is not None:
                    payload["operation"] = bad_op
                with (
                    patch.object(extension_images, "effective_settings", return_value=dict(OUTPUT_DEFAULTS)),
                    patch.object(extension_images, "image_request_denial", return_value=None),
                    patch.object(extension_images, "native_scope", return_value="scope-1"),
                ):
                    result = await job.submit(payload)

                self.assertFalse(result["ok"])
                self.assertEqual(result["status"], "failed")
                self.assertEqual(result["reason"], "unsupported_image_operation")
                self.assertFalse(result["retryable"])
                self.assertFalse(result["submitted"])
                self.assertFalse(result["may_be_billed"])
                self.assertEqual(invokable_calls, [], "_check/is_invokable must not run before operation validation")
                self.assertEqual(captured, [])

    async def test_submit_enforces_and_releases_extension_image_quota(self):
        reserved = []
        released = []

        class _FakeQuota:
            def __init__(self):
                self.admit_calls = 0

            def admit_native(self, context, now_dt):
                self.admit_calls += 1

            def reserve_extension_image(self, context, now_dt):
                token = f"res-{len(reserved) + 1}"
                reserved.append(token)
                return token

            def release_extension_image(self, token):
                released.append(token)

        quota = _FakeQuota()

        async def _fail_unsent(_inv, _refs):
            return {
                "state": "failed",
                "error": "provider_rejected",
                "receipt": {"diagnostics": [{"submitted": False, "may_be_billed": False, "retryable": False}]},
            }

        job_fail, _, _, _, _ = self._build_env(
            generate_routes=[("online:ep-main", _FakeOnlineBackend())],
            edit_routes=[("online:ep-main", _FakeOnlineBackend())],
            image_quota=quota,
            execute_hook=_fail_unsent,
        )
        payload = {
            "source_plugin": "map_companion",
            "request_id": "req-q-1",
            "attempt": 1,
            "operation": "generate",
            "prompt": "quiet library",
        }
        with (
            patch.object(extension_images, "effective_settings", return_value=dict(OUTPUT_DEFAULTS)),
            patch.object(extension_images, "image_request_denial", return_value=None),
            patch.object(extension_images, "native_scope", return_value="scope-1"),
        ):
            res_fail = await job_fail.submit(payload)
        self.assertFalse(res_fail["ok"])
        self.assertEqual(reserved, ["res-1"])
        self.assertEqual(released, ["res-1"])

        # Confirmed success keeps quota slot.
        job_ok, _, _, _, _ = self._build_env(
            generate_routes=[("online:ep-main", _FakeOnlineBackend())],
            edit_routes=[("online:ep-main", _FakeOnlineBackend())],
            image_quota=quota,
        )
        with (
            patch.object(extension_images, "effective_settings", return_value=dict(OUTPUT_DEFAULTS)),
            patch.object(extension_images, "image_request_denial", return_value=None),
            patch.object(extension_images, "native_scope", return_value="scope-1"),
        ):
            res_ok = await job_ok.submit({**payload, "request_id": "req-q-2"})
        self.assertTrue(res_ok["ok"])
        self.assertEqual(reserved, ["res-1", "res-2"])
        self.assertEqual(released, ["res-1"])

        # Quota denial blocks unsent cleanly.
        class _DeniedQuota:
            def admit_native(self, context, now_dt):
                raise TaskError("image_daily_limit_reached", "daily quota exceeded")

        job_denied, captured_denied, _, _, _ = self._build_env(
            generate_routes=[("online:ep-main", _FakeOnlineBackend())],
            edit_routes=[("online:ep-main", _FakeOnlineBackend())],
            image_quota=_DeniedQuota(),
        )
        with (
            patch.object(extension_images, "effective_settings", return_value=dict(OUTPUT_DEFAULTS)),
            patch.object(extension_images, "image_request_denial", return_value=None),
            patch.object(extension_images, "native_scope", return_value="scope-1"),
        ):
            res_denied = await job_denied.submit({**payload, "request_id": "req-q-3"})
        self.assertFalse(res_denied["ok"])
        self.assertEqual(res_denied["reason"], "image_daily_limit_reached")
        self.assertFalse(res_denied["retryable"])
        self.assertEqual(captured_denied, [])

    async def test_status_offloads_by_request_to_thread_and_recovers_pending(self):
        loop_thread = threading.current_thread()
        observed_threads: list[threading.Thread] = []
        state_holder = {
            "record": {
                "id": "imgop_1",
                "state": "succeeded",
                "request": {
                    "origin_key": "win-1",
                    "operation": "generate",
                    "envelope": {"extension_request": True},
                },
                "receipt": {
                    "backend": {"backend": "online", "model": "gpt-image-1"},
                    "artifacts": [{"artifact_id": "art-ok"}],
                },
            }
        }

        def _by_request(scope, key):
            observed_threads.append(threading.current_thread())
            if state_holder.get("error"):
                raise state_holder["error"]
            return state_holder["record"]

        store = SimpleNamespace(by_request=_by_request)
        job, _captured, _native, owner, _calls = self._build_env(
            generate_routes=[("online:ep-main", _FakeOnlineBackend())],
            edit_routes=[("online:ep-main", _FakeOnlineBackend())],
            store=store,
        )

        async def _recover(scope, op_id, *, authorize=None):
            if callable(authorize):
                await authorize()
            return {
                "id": op_id,
                "state": "succeeded",
                "request": state_holder["record"]["request"],
                "receipt": {
                    "backend": {"backend": "online", "model": "gpt-image-1"},
                    "artifacts": [{"artifact_id": "art-recovered"}],
                },
            }

        owner.recover = _recover

        with (
            patch.object(extension_images, "effective_settings", return_value=dict(OUTPUT_DEFAULTS)),
            patch.object(extension_images, "image_request_denial", return_value=None),
            patch.object(extension_images, "native_scope", return_value="scope-1"),
        ):
            ok_status = await job.status("req-1", 1)
            self.assertTrue(ok_status["ok"])
            self.assertEqual(ok_status["artifact_id"], "art-ok")

            # Pending record invokes owner.recover cleanly.
            state_holder["record"] = {
                **state_holder["record"],
                "state": "pending",
                "receipt": {},
            }
            recovered = await job.status("req-1", 1)
            self.assertTrue(recovered["ok"])
            self.assertEqual(recovered["artifact_id"], "art-recovered")

            # Origin mismatch is rejected as not found.
            state_holder["record"] = {
                "id": "imgop_other",
                "state": "succeeded",
                "request": {
                    "origin_key": "win-other",
                    "operation": "generate",
                    "envelope": {"extension_request": True},
                },
                "receipt": {},
            }
            wrong_origin = await job.status("req-1", 1)
            self.assertFalse(wrong_origin["ok"])
            self.assertEqual(wrong_origin["reason"], "image_operation_not_found")

            # sqlite3.Error maps cleanly to image_receipt_unavailable.
            state_holder["error"] = sqlite3.OperationalError("database is locked")
            db_err = await job.status("req-1", 1)
            self.assertFalse(db_err["ok"])
            self.assertEqual(db_err["reason"], "image_receipt_unavailable")

        self.assertEqual(len(observed_threads), 4)
        self.assertTrue(all(t is not loop_thread for t in observed_threads),
                        "status() must offload store.by_request off the event loop")

    def test_generate_rejects_edit_mask_and_edit_source_reference_roles(self):
        resolved = {"context": _make_context(), "window_id": "win-1"}
        for bad_role in ("edit_mask", "edit_source"):
            with self.subTest(role=bad_role):
                payload = {
                    "source_plugin": "map_companion",
                    "request_id": "req-gen-bad-ref",
                    "attempt": 1,
                    "operation": "generate",
                    "prompt": "sunny street",
                    "references": [{"role": bad_role, "content": _TINY_PNG, "sha256": "a" * 64}],
                }
                with (
                    patch.object(extension_images, "native_scope", return_value="scope-1"),
                    self.assertRaises(NativeImageError) as ctx_err,
                ):
                    _prepare(payload, resolved, "key-1", {})
                self.assertEqual(ctx_err.exception.code, "invalid_image_reference_roles")

    def test_invalid_preferred_route_rejected_in_prepare(self):
        resolved = {"context": _make_context(), "window_id": "win-1"}
        payload = {
            "source_plugin": "map_companion",
            "request_id": "req-bad",
            "attempt": 1,
            "operation": "generate",
            "prompt": "sunny street",
            "preferred_route": "bad\nroute",
        }
        with (
            patch.object(extension_images, "native_scope", return_value="scope-1"),
            self.assertRaises(NativeImageError),
        ):
            _prepare(payload, resolved, "key-1", {})

    def test_list_available_image_routes_redacts_secrets_and_preserves_local_routes_without_config(self):
        job, _captured, native, owner, _calls = self._build_env(
            generate_routes=[("online:ep-main", _FakeOnlineBackend()), ("nai", _FakeNAIBackend())],
            edit_routes=[("online:ep-main", _FakeOnlineBackend())],
        )
        result = job.routes()
        self.assertTrue(result["ok"])
        self.assertEqual(result["default_route"], "online:ep-main")
        self.assertEqual([r["route_id"] for r in result["routes"]], ["online:ep-main", "nai"])
        online_entry, nai_entry = result["routes"]
        self.assertEqual(online_entry["kind"], "online")
        self.assertTrue(online_entry["supports_edit"])
        self.assertEqual(online_entry["prompt_mode"], "natural")
        self.assertEqual(nai_entry["kind"], "nai")
        self.assertFalse(nai_entry["supports_edit"])
        self.assertEqual(nai_entry["prompt_mode"], "tags")
        serialized = repr(result)
        self.assertNotIn("fake-token-never-expose", serialized)
        self.assertNotIn("secret.internal.example", serialized)

        direct = list_available_image_routes(native, owner=owner)
        self.assertEqual(direct["routes"], result["routes"])

        # Local routes advertised by owner.backend.available_routes stay listed even when output_configuration() is unavailable.
        local_owner = SimpleNamespace(
            backend=_FakeAvailableOnlyBackend(
                [("comfyui", _FakeLocalBackend()), ("sd_webui", _FakeLocalBackend())],
                [("comfyui", _FakeLocalBackend())],
            )
        )
        local_catalog = list_available_image_routes(None, owner=local_owner)
        self.assertEqual([r["route_id"] for r in local_catalog["routes"]], ["comfyui", "sd_webui"])
        self.assertEqual(local_catalog["default_route"], "comfyui")

    def test_content_hash_hex_prefers_sha256_before_value(self):
        digest_obj = SimpleNamespace(sha256=" AB" * 1 + "cd" * 31, value="f" * 64)
        self.assertEqual(content_hash_hex(digest_obj), ("ab" + "cd" * 31))
        legacy_obj = SimpleNamespace(value="E" * 64)
        self.assertEqual(content_hash_hex(legacy_obj), "e" * 64)

    def test_image_store_completed_artifacts_and_list_extension_artifacts_end_to_end(self):
        with TemporaryDirectory(prefix="ext-img-store-") as td:
            store = ImageStore(Path(td), "gen-1", identity_key="test-identity")
            scope = "scope-win-test"

            def _record(req_id, origin_key, *, complete=True):
                req = {
                    "scope_key": scope,
                    "request_id": req_id,
                    "invocation_id": req_id,
                    "origin_key": origin_key,
                    "operation": "generate",
                    "prompt": "quiet cafe",
                    "negative_prompt": "",
                    "parameters": {},
                    "reference_ids": [],
                    "envelope": {"extension_request": True},
                }
                op, _ = store.begin(req)
                store.state(scope, op["id"], "dispatching")
                if complete:
                    return store.complete(scope, op["id"], (_TINY_PNG,), {"backend": "online", "model": "gpt-image-1"})
                return store.state(scope, op["id"], "failed", error="provider_rejected")

            op1 = _record("req-1", "win-1", complete=True)
            _record("req-other-win", "win-2", complete=True)
            _record("req-failed", "win-1", complete=False)
            op2 = _record("req-2", "win-1", complete=True)

            rows = store.completed_artifacts(scope, origin_key="win-1", limit=10)
            self.assertEqual(len(rows), 2)
            self.assertEqual(rows[0]["artifact_id"], op2["receipt"]["artifacts"][0]["artifact_id"])
            self.assertEqual(rows[1]["artifact_id"], op1["receipt"]["artifacts"][0]["artifact_id"])
            self.assertIn("completed_at", rows[0])

            # Invalid query bounds raise NativeImageError.
            with self.assertRaises(NativeImageError):
                store.completed_artifacts(scope, origin_key="win-1", limit=0)
            with self.assertRaises(NativeImageError):
                store.completed_artifacts(scope, origin_key="", limit=10)

            # generated_artifact projects fields cleanly and rejects mismatched origin_key.
            target = {"window_id": "win-1", "role_id": "role-1", "user_id": "user-1", "application": None, "context": _make_context()}
            projected = generated_artifact(rows[0], target)
            self.assertEqual(projected["artifact_id"], rows[0]["artifact_id"])
            self.assertEqual(projected["origin"], "generated")
            self.assertEqual(projected["status"], "completed")
            self.assertEqual(projected["window_id"], "win-1")
            self.assertEqual(projected["role_id"], "role-1")
            self.assertIn("created_at", projected)
            with self.assertRaises(NativeImageError):
                generated_artifact(rows[0], {**target, "window_id": "win-other"})

            # End-to-end UnifiedCompanionExtensionAPI.list_extension_artifacts.
            api = UnifiedCompanionExtensionAPI.__new__(UnifiedCompanionExtensionAPI)
            api.controller = SimpleNamespace(
                _terminated=False,
                native_extensions=SimpleNamespace(
                    image_extension_api=lambda: SimpleNamespace(owner=SimpleNamespace(store=store))
                ),
            )
            api._resolve_cep_v2_target = lambda **kw: (target, None)
            with patch.object(extension_images, "native_scope", return_value=scope):
                listed = api.list_extension_artifacts(
                    extension_id="ext-1", extension_token="tok-1", authorization_version="v1",
                    user_id="user-1", account_id="acc-1", role_id="role-1", window_id="win-1", limit=10,
                )
            self.assertTrue(listed["ok"])
            self.assertEqual(len(listed["artifacts"]), 2)
            self.assertEqual(listed["artifacts"][0]["artifact_id"], op2["receipt"]["artifacts"][0]["artifact_id"])

            # Invalid limit rejected before store access.
            bad_limit = api.list_extension_artifacts(
                extension_id="ext-1", extension_token="tok-1", authorization_version="v1",
                user_id="user-1", account_id="acc-1", role_id="role-1", window_id="win-1", limit=0,
            )
            self.assertFalse(bad_limit["ok"])
            self.assertEqual(bad_limit["error"], "invalid_limit")

            # NativeImageError & sqlite3.Error are caught gracefully (never uncaught crash).
            with (
                patch.object(extension_images, "native_scope", return_value=scope),
                patch.object(store, "completed_artifacts", side_effect=NativeImageError("image_receipt_corrupt")),
            ):
                corrupt_resp = api.list_extension_artifacts(
                    extension_id="ext-1", extension_token="tok-1", authorization_version="v1",
                    user_id="user-1", account_id="acc-1", role_id="role-1", window_id="win-1", limit=10,
                )
            self.assertFalse(corrupt_resp["ok"])
            self.assertEqual(corrupt_resp["error"], "image_receipt_corrupt")

            with (
                patch.object(extension_images, "native_scope", return_value=scope),
                patch.object(store, "completed_artifacts", side_effect=sqlite3.OperationalError("locked")),
            ):
                db_resp = api.list_extension_artifacts(
                    extension_id="ext-1", extension_token="tok-1", authorization_version="v1",
                    user_id="user-1", account_id="acc-1", role_id="role-1", window_id="win-1", limit=10,
                )
            self.assertFalse(db_resp["ok"])
            self.assertEqual(db_resp["error"], "artifact_store_unavailable")

    def test_resolve_native_image_store_falls_back_to_service_store_when_owner_lacks_store(self):
        fake_store = SimpleNamespace(artifact=lambda *a, **kw: ({}, b""))
        fake_owner = SimpleNamespace()  # intentionally has no .store attribute
        fake_svc = SimpleNamespace(owner=fake_owner, store=fake_store)
        api = UnifiedCompanionExtensionAPI.__new__(UnifiedCompanionExtensionAPI)
        api.controller = SimpleNamespace(
            native_extensions=SimpleNamespace(image_extension_api=lambda: fake_svc)
        )
        self.assertIs(api._resolve_native_image_owner(None), fake_owner)
        self.assertIs(api._resolve_native_image_store(None), fake_store)

    def test_unified_api_exposes_extension_image_bridge_methods_and_primitives(self):
        api = UnifiedCompanionExtensionAPI.__new__(UnifiedCompanionExtensionAPI)
        api.controller = SimpleNamespace(_terminated=False)
        api._extension_bus = SimpleNamespace(
            legacy_protocol_version="cep.v1",
            protocol_version="cep.v2",
            supported_protocol_versions=("cep.v2", "cep.v1"),
        )
        caps = api.capabilities()
        for name in (
            "generate_role_image",
            "list_image_routes",
            "list_extension_artifacts",
            "submit_extension_image",
            "get_extension_image_status",
            "list_extension_image_routes",
        ):
            self.assertIn(name, caps["cep_v2_primitives"])
            self.assertTrue(callable(getattr(api, name, None)))
        self.assertTrue(callable(getattr(api, "_resolve_native_image_owner", None)))
        self.assertTrue(callable(getattr(api, "_resolve_native_image_store", None)))


if __name__ == "__main__":
    unittest.main()
