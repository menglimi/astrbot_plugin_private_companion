"""Comprehensive tests for CEP v2.5 unified capabilities.

Covers:
1. AST pure-domain import boundary check (zero ``astrbot`` / ``astrbot_host`` imports
   in ``companion_v2/cep/capabilities.py``) + zero plugin-name hardcoding + forward
   compatibility with unknown optional fields.
2. CEP v2 authorization gating across all 3 capabilities (unregistered, bad token,
   missing capability, unconsented live Star plugin vs 陪伴小屋 WindowGrants consent,
   stale authorization_version, host-granted extensions).
3. ``decision.infer`` shared Laya/JEV/GD2 broker: pool reuse, JSON schema translation,
   HTTP 413 image compression + automatic retry, text 413 trimming, timeout / circuit
   breaker / unconfigured graceful degradation.
4. ``media.vision.read`` shared vision cache: host ``vision_cache`` delegation,
   ``vision.caption.lookup`` bus delegation, graceful miss when disabled, cross-plugin
   ``publish_vision_caption`` + ``vision.caption.ready`` zero-duplicate-caption sharing.
5. ``media.image.generate`` unified role image routing: ``list_image_routes`` redaction,
   ``preferred_route`` (``auto`` / ``nai`` / ``official``), ``base_identity`` +
   ``daily_outfit`` reference anchoring, real ``NativeImageOwner`` / ``ImageStore``
   materialization, and unconfigured provider degradation.
6. Legacy CEP v1 / v2 backward compatibility regression tests simulating untouched
   older plugins so existing plugins never break.
"""

from __future__ import annotations

import ast
import asyncio
import base64
import hashlib
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
from unittest import IsolatedAsyncioTestCase

from PIL import Image

from . import astrbot_data_root  # noqa: F401
from .test_cep_v1_and_game_compat_and_v2_security import NOW, _make_api, _make_private_context
from astrbot_host.cep_capabilities_bridge import CepCapabilitiesBridge
from astrbot_host.extension_access import WINDOW_CAPABILITIES, WindowGrants
from astrbot_host.extension_bus import (
    ALLOWED_EXTENSION_DATA_CAPABILITIES,
    CEP_V1_PROTOCOL_VERSION,
    CEP_V2_PROTOCOL_VERSION,
    EXTENSION_CAPABILITY_ACTIVITY_LEASE,
    EXTENSION_CAPABILITY_AFTERGLOW_RECORD,
    EXTENSION_CAPABILITY_DECISION_INFER,
    EXTENSION_CAPABILITY_EXTERNAL_STATE_WRITE,
    EXTENSION_CAPABILITY_IMAGE_GENERATE,
    EXTENSION_CAPABILITY_MEDIA_IMAGE_GENERATE,
    EXTENSION_CAPABILITY_MEDIA_VISION_READ,
    EXTENSION_CAPABILITY_MEDIA_VISION_WRITE,
    EXTENSION_CAPABILITY_ROLE_CONTEXT_READ,
)
from astrbot_host.multi_settings import PrivateTarget
from astrbot_host.native_extensions.image_native.owner import NativeImageOwner
from astrbot_host.native_extensions.image_native.types import BackendResult, NativeImageError
from companion_v2.cep.capabilities import (
    DECISION_INFER_SCHEMA_VERSION,
    DecisionInferRequest,
    DecisionInferResult,
    ERROR_CIRCUIT_OPEN,
    ERROR_DECISION_TIMEOUT,
    ERROR_IMAGE_PROVIDER_UNAVAILABLE,
    ERROR_INVALID_REQUEST,
    ERROR_LAYA_NOT_CONFIGURED,
    ERROR_PAYLOAD_TOO_LARGE,
    ERROR_UNAUTHORIZED,
    ROLE_IMAGE_GENERATE_SCHEMA_VERSION,
    RoleImageGenerateRequest,
    RoleImageGenerateResult,
    VISION_CAPTION_SCHEMA_VERSION,
    VisionCaptionLookupRequest,
    VisionCaptionResult,
    select_role_image_route,
)
from companion_v2.decision.client import LayaClientError
from companion_v2.decision.port import LayaDecisionPort
from companion_v2.execution.models import TaskContext
from companion_v2.references.models import ReferenceRole
from companion_v2.storage.runtime import StorageRuntime


REPO_ROOT = Path(__file__).resolve().parents[1]
CAPABILITIES_FILE = REPO_ROOT / "companion_v2" / "cep" / "capabilities.py"
BRIDGE_FILE = REPO_ROOT / "astrbot_host" / "cep_capabilities_bridge.py"


def _make_png(width: int = 32, height: int = 32, color: tuple[int, int, int] = (120, 180, 220)) -> bytes:
    buf = BytesIO()
    Image.new("RGB", (width, height), color).save(buf, format="PNG")
    return buf.getvalue()


def _make_large_noisy_png(width: int = 1200, height: int = 900) -> bytes:
    """Create a large real PNG image (>200 KB) that shrinks dramatically when downscaled to WebP/JPEG."""
    img = Image.new("RGB", (width, height))
    pixels = img.load()
    for y in range(0, height, 2):
        for x in range(0, width, 2):
            r = (x * 17 + y * 31) % 256
            g = (x * 29 + y * 13) % 256
            b = (x * 7 + y * 43) % 256
            pixels[x, y] = (r, g, b)
            if x + 1 < width:
                pixels[x + 1, y] = ((r + 19) % 256, g, b)
            if y + 1 < height:
                pixels[x, y + 1] = (r, (g + 23) % 256, b)
            if x + 1 < width and y + 1 < height:
                pixels[x + 1, y + 1] = (r, g, (b + 37) % 256)
    buf = BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


class _FakeReferenceService:
    """Minimal pure in-memory reference service exposing base_identity + daily_outfit."""

    def __init__(self, *, identity_bytes: bytes | None, outfit_bytes: bytes | None) -> None:
        self._assets: dict[str, tuple[NS, bytes, tuple[ReferenceRole, ...]]] = {}
        self._usage: dict[str, dict[str, bool]] = {}
        self._identity_list: list[NS] = []
        self._outfit_id: str | None = None

        if identity_bytes is not None:
            sha = hashlib.sha256(identity_bytes).hexdigest()
            asset = NS(asset_id="asset-base-identity", content_hash=NS(value=sha))
            self._assets[asset.asset_id] = (asset, identity_bytes, (ReferenceRole.IDENTITY,))
            self._usage[asset.asset_id] = {"base_identity": True}
            self._identity_list.append(asset)

        if outfit_bytes is not None:
            sha = hashlib.sha256(outfit_bytes).hexdigest()
            asset = NS(asset_id="asset-daily-outfit", content_hash=NS(value=sha))
            self._assets[asset.asset_id] = (asset, outfit_bytes, (ReferenceRole.OUTFIT,))
            self._usage[asset.asset_id] = {"daily_outfit": True}
            self._outfit_id = asset.asset_id

        self.assets = NS(usage_of=lambda _owner, asset_id: self._usage.get(asset_id, {}))
        self.daily_outfit = NS(
            share_photo=lambda _ctx, _at: ({"image_id": self._outfit_id} if self._outfit_id else None)
        )

    def list_assets(self, _ctx, *, role=None):
        if role is ReferenceRole.IDENTITY:
            return list(self._identity_list)
        return []

    def owner(self, _ctx):
        return "role-owner"

    def read_asset(self, _ctx, asset_id: str):
        return self._assets[asset_id]


class _FakeRoutedImageBackend:
    """Multi-route backend supporting ``online:official`` (generate+edit) and ``nai`` (generate)."""

    revision = "fake-routed-v1"

    def __init__(self, *, default_first: str = "online:official") -> None:
        self.default_first = default_first
        self.calls: list[dict] = []
        self._png = _make_png(48, 48, (90, 140, 210))
        self._routes = {
            "online:official": NS(operations=("generate", "edit")),
            "nai": NS(operations=("generate",)),
        }

    def available_routes(self, operation: str):
        order = (
            ["online:official", "nai"]
            if self.default_first == "online:official"
            else ["nai", "online:official"]
        )
        return [(rid, self._routes[rid]) for rid in order if operation in self._routes[rid].operations]

    def _ordered_route_entries(self, operation: str, *, preferred_route: str | None = None):
        entries = self.available_routes(operation)
        if preferred_route:
            for idx, (rid, cand) in enumerate(entries):
                if rid == preferred_route:
                    reordered = [entries[idx], *[e for i, e in enumerate(entries) if i != idx]]
                    return reordered, rid
            return entries, None
        return entries, None

    async def execute(self, invocation, references, dispatch):
        await dispatch()
        preferred = str(invocation.parameters.get("preferred_route") or "")
        entries, matched = self._ordered_route_entries(invocation.operation, preferred_route=preferred or None)
        chosen = matched or (entries[0][0] if entries else "online:official")
        self.calls.append({
            "operation": invocation.operation,
            "preferred_route": preferred,
            "chosen_route": chosen,
            "aspect_ratio": invocation.parameters.get("aspect_ratio", ""),
            "reference_roles": tuple(ref.role for ref in references),
            "reference_ids": tuple(ref.reference_id for ref in references),
            "caller_tag": invocation.envelope.get("caller_tag", ""),
            "prompt": invocation.prompt,
        })
        return BackendResult(
            images=(self._png,),
            receipt={
                "backend": "nai" if chosen == "nai" else "online_api",
                "route_id": chosen,
                "model": "nai-diffusion-4.5" if chosen == "nai" else "gemini-image-official",
            },
        )


class CepV25CapabilitiesTests(IsolatedAsyncioTestCase):
    def setUp(self):
        self._tmp = TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.data_root = Path(self._tmp.name)
        self.runtime = StorageRuntime.open(data_root=self.data_root, installation_id="inst-sec")
        self.addCleanup(self.runtime.close)

        self.target = PrivateTarget("u1", "qq-main", "u1", "bot-1", "same-user")
        raw_ctx = _make_private_context(self.target.participant_id, account_id="u1", key_suffix="u1")
        self.context = TaskContext(raw_ctx.actor, raw_ctx.role_binding, raw_ctx.audience)

        self.application = NS(
            runtime=self.runtime,
            tasks=NS(now=lambda: NOW),
            now=lambda: NOW,
            references=_FakeReferenceService(
                identity_bytes=_make_png(24, 24, (200, 100, 100)),
                outfit_bytes=_make_png(24, 24, (100, 200, 100)),
            ),
            reference_settings=NS(read=lambda _ctx, _at: {"enabled": True, "daily_outfit_enabled": True}),
            vision_cache=None,
        )
        self.application.private_account_link_active_binding = self._active_binding

        self.controller, self.host, self.api = _make_api(
            session=NS(application=self.application, profile=NS(target=self.context)),
            settings=NS(
                all_targets=(self.target,),
                personas=(NS(role_id="role-alpha", bot_id="bot-1", persona_id="persona-a"),),
            ),
        )
        self.controller.data_root = self.data_root
        self.controller._control_lock = asyncio.Lock()
        self.controller.authority = NS(
            target=lambda key: self.target if key == "u1" else (_ for _ in ()).throw(KeyError(key)),
            context=lambda key, _: self.context if key == "u1" else (_ for _ in ()).throw(KeyError(key)),
        )
        self.selection = {"target_id": "u1", "role_id": "role-alpha", "bot_id": "bot-1"}
        self.grants = WindowGrants(self.api)
        self._stars: dict[str, NS] = {}
        self.host.get_registered_star = lambda name: self._stars.get(name)
        self.addCleanup(self.api.close_extensions)

    def _active_binding(self, member):
        return {
            "ok": True,
            "target_id": "u1",
            "scope_key": self.context.scope.key,
            "role_id": self.context.role_binding.role.subject_id,
            "owner_bot_id": "u1",
            "role_binding_revision": self.context.role_binding.revision,
            "session_id": f"qq-main:FriendMessage:{self.context.scope.session_id}",
        }

    def _register_star_plugin(self, plugin_id: str, capabilities: tuple[str, ...]) -> tuple[str, object]:
        plugin_obj = object()
        self._stars[plugin_id] = NS(name=plugin_id, activated=True, star_cls=plugin_obj)
        token = self.api.register_extension(
            plugin_id,
            plugin_id=plugin_id,
            plugin=plugin_obj,
            capabilities=capabilities,
        )
        return token, plugin_obj

    def _grant_window_caps(self, plugin_id: str, token: str, capabilities: list[str]) -> dict[str, str]:
        snapshot = self.grants.dashboard(self.selection)
        entry_view = next(item for item in snapshot["extensions"] if item["extension_id"] == plugin_id)
        self.grants.update(
            selection=self.selection,
            extension_id=plugin_id,
            capabilities=capabilities,
            context_key=snapshot["context_key"],
            edit_token=entry_view["edit_token"],
        )
        target_info = self.api.get_extension_target(
            extension_id=plugin_id,
            extension_token=token,
            account_id="u1",
        )
        self.assertTrue(target_info["ok"], target_info)
        return {
            "user_id": target_info["user_id"],
            "account_id": target_info["account_id"],
            "role_id": target_info["role_id"],
            "window_id": target_info["window_id"],
            "authorization_version": target_info["authorization_version"],
        }

    def _attach_image_owner(self, *, default_first: str = "online:official") -> tuple[NativeImageOwner, _FakeRoutedImageBackend]:
        backend = _FakeRoutedImageBackend(default_first=default_first)
        owner = NativeImageOwner(self.data_root / f"native_img_{default_first.replace(':', '_')}", backend)
        output_cfg = {
            "settings": {
                "backend": "auto",
                "endpoints": [
                    {
                        "id": "official",
                        "name": "Official Image API",
                        "model": "gemini-image-official",
                        "platform": "gemini",
                        "enabled": True,
                        "api_key": "sk-super-secret-must-never-leak",
                        "base_url": "https://secret-internal-relay.example/v1",
                    }
                ],
            },
            "nai": {
                "available": True,
                "default_model": "nai-diffusion-4.5",
                "api_key": "nai-super-secret-must-never-leak",
            },
        }
        img_api = NS(owner=owner, store=owner.store, output_configuration=lambda: output_cfg)
        self.controller.native_extensions = NS(
            image_extension_api=lambda: img_api,
            declarations=lambda: (),
            role_guard=None,
        )
        return owner, backend

    # -----------------------------------------------------------------------
    # 1. Pure-Domain AST Import Boundary & Contract Tests
    # -----------------------------------------------------------------------

    def test_pure_domain_ast_has_zero_host_or_astrbot_imports(self):
        source = CAPABILITIES_FILE.read_text(encoding="utf-8")
        tree = ast.parse(source, filename=str(CAPABILITIES_FILE))
        forbidden: list[str] = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    top = alias.name.split(".", 1)[0]
                    if top in ("astrbot", "astrbot_host"):
                        forbidden.append(alias.name)
            elif isinstance(node, ast.ImportFrom):
                mod = node.module or ""
                top = mod.split(".", 1)[0]
                if top in ("astrbot", "astrbot_host"):
                    forbidden.append(mod)
        self.assertEqual(forbidden, [], f"Forbidden host imports in capabilities.py: {forbidden}")

        # Verify zero third-party plugin IDs are hardcoded in pure domain or host bridge.
        for path in (CAPABILITIES_FILE, BRIDGE_FILE):
            text = path.read_text(encoding="utf-8")
            for plugin_name in (
                "astrbot_plugin_game_companion",
                "astrbot_plugin_video_watch",
                "astrbot_plugin_memory_companion",
                "astrbot_plugin_map_companion",
            ):
                self.assertNotIn(plugin_name, text, f"Hardcoded plugin ID {plugin_name} found in {path.name}")

    def test_contracts_json_roundtrip_and_forward_compatible_unknown_fields(self):
        dec_req = DecisionInferRequest.from_mapping({
            "head_id": "scene_relevance",
            "system_prompt": "Check whether the companion should react.",
            "prompt": "Player cleared boss stage 3.",
            "json_schema": {"type": "boolean"},
            "timeout_seconds": 45,
            "purpose": "custom_ext.gate",
            "schema_version": "cep.decision_infer.v2.6",
            "future_metadata_field": {"nested": True},
        })
        self.assertEqual(dec_req.head_id, "scene_relevance")
        self.assertEqual(dec_req.timeout_seconds, 45.0)
        self.assertEqual(dec_req.schema_version, "cep.decision_infer.v2.6")
        encoded = json.dumps(dec_req.to_dict(), ensure_ascii=False)
        self.assertIn("scene_relevance", encoded)

        vis_req = VisionCaptionLookupRequest.from_mapping({
            "sha256": "a" * 64,
            "group_id": "g-100",
            "unknown_future_flag": 123,
        })
        self.assertEqual(vis_req.image_sha256, "a" * 64)
        self.assertEqual(vis_req.to_cep_query()["sha256"], "a" * 64)

        img_req = RoleImageGenerateRequest.from_mapping({
            "role_id": "role-alpha",
            "scene_prompt": "standing on a sunlit pier",
            "preferred_route": "official",
            "include_identity_refs": True,
            "include_daily_outfit_ref": False,
            "aspect_ratio": "3:4",
            "caller_tag": "ext.travel",
            "future_v3_hint": "ignored_safely",
        })
        self.assertEqual(img_req.preferred_route, "official")
        self.assertFalse(img_req.include_daily_outfit_ref)
        self.assertEqual(
            select_role_image_route(
                "official",
                [
                    {"route_id": "nai", "kind": "nai", "label": "NovelAI"},
                    {"route_id": "online:official", "kind": "online", "label": "Official API"},
                ],
            ),
            "online:official",
        )

        # Verify CEP v2.5 capabilities are exposed cleanly (unified image.generate, separate vision read/write).
        for cap in (
            EXTENSION_CAPABILITY_DECISION_INFER,
            EXTENSION_CAPABILITY_MEDIA_VISION_READ,
            EXTENSION_CAPABILITY_MEDIA_VISION_WRITE,
            EXTENSION_CAPABILITY_IMAGE_GENERATE,
        ):
            self.assertIn(cap, ALLOWED_EXTENSION_DATA_CAPABILITIES)
            self.assertIn(cap, WINDOW_CAPABILITIES)
            self.assertIn(cap, self.api.capabilities()["extension_data_capabilities"])
        self.assertNotIn(EXTENSION_CAPABILITY_MEDIA_IMAGE_GENERATE, WINDOW_CAPABILITIES)
        self.assertNotIn(EXTENSION_CAPABILITY_MEDIA_IMAGE_GENERATE, ALLOWED_EXTENSION_DATA_CAPABILITIES)

    # -----------------------------------------------------------------------
    # 2. Authorization Gating Tests (All 3 Capabilities)
    # -----------------------------------------------------------------------

    async def test_authorization_gating_rejects_unregistered_bad_token_missing_cap_and_unconsented(self):
        # 2a. Unregistered extension rejected cleanly on all 3 capabilities.
        dec_unreg = await self.api.decision_infer("ghost_ext", "tok", {"head_id": "h1", "prompt": "hi"})
        self.assertFalse(dec_unreg["ok"])
        self.assertEqual(dec_unreg["error_code"], ERROR_UNAUTHORIZED)
        self.assertTrue(dec_unreg["degraded"])

        vis_unreg = await self.api.lookup_vision_caption("ghost_ext", "tok", {"image_sha256": "a" * 64})
        self.assertFalse(vis_unreg["hit"])
        self.assertEqual(vis_unreg["error_code"], ERROR_UNAUTHORIZED)

        img_unreg = await self.api.generate_role_image(
            "ghost_ext", "tok", {"role_id": "role-alpha", "scene_prompt": "cafe"},
        )
        self.assertFalse(img_unreg["ok"])
        self.assertEqual(img_unreg["error_code"], ERROR_UNAUTHORIZED)

        routes_unreg = self.api.list_image_routes("ghost_ext", "tok")
        self.assertFalse(routes_unreg["ok"])
        self.assertEqual(routes_unreg["error_code"], ERROR_UNAUTHORIZED)

        # 2b. Registered plugin with WRONG token rejected.
        token, _ = self._register_star_plugin(
            "ext_auth_test",
            (
                EXTENSION_CAPABILITY_DECISION_INFER,
                EXTENSION_CAPABILITY_MEDIA_VISION_READ,
                EXTENSION_CAPABILITY_MEDIA_IMAGE_GENERATE,
            ),
        )
        bad_tok = await self.api.decision_infer("ext_auth_test", "wrong-token", {"head_id": "h1", "prompt": "hi"})
        self.assertFalse(bad_tok["ok"])
        self.assertEqual(bad_tok["error_code"], ERROR_UNAUTHORIZED)

        # 2c. Live Star plugin registered WITH capabilities, BEFORE user consent in 陪伴小屋 -> rejected!
        unconsented_dec = await self.api.decision_infer("ext_auth_test", token, {"head_id": "h1", "prompt": "hi"})
        self.assertFalse(unconsented_dec["ok"])
        self.assertEqual(unconsented_dec["error_code"], ERROR_UNAUTHORIZED)
        self.assertEqual(unconsented_dec["error_detail"], "account_not_authorized")

        unconsented_vis = await self.api.lookup_vision_caption(
            "ext_auth_test", token, {"image_sha256": "b" * 64},
        )
        self.assertFalse(unconsented_vis["hit"])
        self.assertEqual(unconsented_vis["error_code"], ERROR_UNAUTHORIZED)

        unconsented_img = await self.api.generate_role_image(
            "ext_auth_test", token, {"role_id": "role-alpha", "scene_prompt": "sunset"},
        )
        self.assertFalse(unconsented_img["ok"])
        self.assertEqual(unconsented_img["error_code"], ERROR_UNAUTHORIZED)

        # Verify REAL host diagnostics summary received honest needs_authorization entries (no monkey-patch!).
        diag_summary = self.api.get_extension_diagnostics_summary("ext_auth_test")
        self.assertEqual(len(diag_summary["extensions"]), 1)
        ext_diag = diag_summary["extensions"][0]
        self.assertEqual(ext_diag["status"], "needs_authorization")
        self.assertIn(EXTENSION_CAPABILITY_DECISION_INFER, ext_diag["missing_capabilities"])
        self.assertIn(EXTENSION_CAPABILITY_MEDIA_VISION_READ, ext_diag["missing_capabilities"])
        self.assertIn(EXTENSION_CAPABILITY_IMAGE_GENERATE, ext_diag["missing_capabilities"])
        # Unregistered ghost_ext must NOT pollute the live diagnostics summary!
        self.assertEqual(self.api.get_extension_diagnostics_summary("ghost_ext")["extensions"], [])

        # 2d. Grant ONLY decision.infer in 陪伴小屋 -> decision.infer authorized, vision/image STILL denied!
        auth_ctx = self._grant_window_caps("ext_auth_test", token, [EXTENSION_CAPABILITY_DECISION_INFER])

        # Configure mock decision service to prove authorization succeeds cleanly.
        class _OkDecisionSvc:
            def status(self):
                return {"enabled": True, "endpoint_configured": True, "mode": "jev", "model": "jev-4b"}

            def breaker_state(self, lane=None):
                return {"state": "closed"}

            async def classify_questions(self, state, questions, **kwargs):
                return {"status": "ok", "answers": {"h1": {"choice": "yes", "confidence": 0.91}}, "mode": "jev", "model": "jev-4b"}

        self.api.cep_capabilities._decision_service_resolver = lambda: _OkDecisionSvc()
        ok_dec = await self.api.decision_infer(
            "ext_auth_test",
            token,
            {"head_id": "h1", "prompt": "hi"},
            **auth_ctx,
        )
        self.assertTrue(ok_dec["ok"], ok_dec)
        self.assertEqual(ok_dec["parsed_json"]["value"], True)

        # Vision and image remain denied because user did not grant them.
        still_denied_vis = await self.api.lookup_vision_caption(
            "ext_auth_test", token, {"image_sha256": "b" * 64}, **auth_ctx,
        )
        self.assertEqual(still_denied_vis["error_code"], ERROR_UNAUTHORIZED)

        still_denied_img = await self.api.generate_role_image(
            "ext_auth_test", token, {"role_id": "role-alpha", "scene_prompt": "sunset"}, **auth_ctx,
        )
        self.assertEqual(still_denied_img["error_code"], ERROR_UNAUTHORIZED)

        # 2e. Stale authorization_version after user revokes consent in 陪伴小屋 -> denied cleanly.
        snap_after = self.grants.dashboard(self.selection)
        view_after = next(item for item in snap_after["extensions"] if item["extension_id"] == "ext_auth_test")
        self.grants.update(
            selection=self.selection,
            extension_id="ext_auth_test",
            capabilities=[],
            context_key=snap_after["context_key"],
            edit_token=view_after["edit_token"],
        )
        revoked_dec = await self.api.decision_infer(
            "ext_auth_test",
            token,
            {"head_id": "h1", "prompt": "hi"},
            **auth_ctx,
        )
        self.assertFalse(revoked_dec["ok"])
        self.assertEqual(revoked_dec["error_code"], ERROR_UNAUTHORIZED)

    # -----------------------------------------------------------------------
    # 3. decision.infer (Laya / JEV / GD2 Broker) Tests
    # -----------------------------------------------------------------------

    async def test_decision_infer_reuses_laya_port_pool_and_structured_json_schema(self):
        token = self.api.register_extension(
            "ext_decision_pool",
            capabilities=(EXTENSION_CAPABILITY_DECISION_INFER,),
            authorized_accounts=("same-user",),
            host_grant_authority=self.controller._cep_v2_grant_authority,
        )
        captured: list[dict] = []

        class _PoolService:
            def status(self):
                return {
                    "enabled": True,
                    "endpoint_configured": True,
                    "mode": "gemini_decision",
                    "model": "gemini-2.5-flash",
                    "timeout_seconds": 35.0,
                }

            def breaker_state(self, lane=None):
                return {"state": "closed"}

            async def classify_questions(self, state, questions, **kwargs):
                captured.append({"state": state, "questions": questions, "kwargs": kwargs})
                return {
                    "status": "ok",
                    "mode": "gemini_decision",
                    "model": "gemini-2.5-flash",
                    "elapsed_ms": 42,
                    "answers": {
                        "should_speak": {"value": True, "confidence": 0.94},
                        "tone": {"choice": "cheerful", "confidence": 0.88},
                    },
                }

        # Wire via controller._laya_decision_port just like production controller.py!
        self.controller._laya_decision_port = LayaDecisionPort(lambda: _PoolService())

        result = await self.api.decision_infer(
            "ext_decision_pool",
            token,
            DecisionInferRequest(
                head_id="reaction_gate",
                system_prompt="Decide whether companion should comment and pick tone.",
                prompt="User just landed a triple combo.",
                json_schema={
                    "type": "object",
                    "properties": {
                        "should_speak": {"type": "boolean", "description": "Should react now?"},
                        "tone": {"enum": ["cheerful", "calm", "teasing"], "description": "Reaction tone"},
                    },
                },
                timeout_seconds=25.0,
                purpose="game_session.combo",
            ),
        )
        self.assertIsInstance(result, dict)
        json.dumps(result, ensure_ascii=False)
        self.assertTrue(result["ok"], result)
        self.assertFalse(result["degraded"])
        self.assertEqual(result["error_code"], "")
        self.assertEqual(result["provider_used"], "gemini_decision:gemini-2.5-flash")
        self.assertEqual(result["latency_ms"], 42)
        self.assertEqual(result["parsed_json"], {"should_speak": True, "tone": "cheerful"})
        self.assertEqual(len(captured), 1)
        self.assertEqual(captured[0]["kwargs"]["logical_source"], "cep:game_session.combo")
        self.assertGreaterEqual(captured[0]["kwargs"]["timeout_seconds"], 24.0)

    async def test_decision_infer_413_image_compression_retry_and_exhaustion(self):
        token = self.api.register_extension(
            "ext_vision_broker",
            capabilities=(EXTENSION_CAPABILITY_DECISION_INFER,),
            authorized_accounts=("same-user",),
            host_grant_authority=self.controller._cep_v2_grant_authority,
        )
        large_png = _make_large_noisy_png(1200, 900)
        orig_data_url = f"data:image/png;base64,{base64.b64encode(large_png).decode('ascii')}"
        seen_payload_sizes: list[int] = []
        seen_resolutions: list[str | None] = []

        class _Retry413Service:
            def status(self):
                return {"enabled": True, "endpoint_configured": True, "mode": "gemini_decision", "model": "gd2"}

            def breaker_state(self, lane=None):
                return {"state": "closed"}

            async def classify_questions(self, state, questions, **kwargs):
                imgs = kwargs.get("images") or []
                seen_payload_sizes.append(len(imgs[0]) if imgs and isinstance(imgs[0], str) else 0)
                seen_resolutions.append(kwargs.get("image_resolution"))
                if len(seen_payload_sizes) == 1:
                    raise LayaClientError("laya_http_error", "Laya HTTP 413: Payload Too Large", http_status=413)
                return {
                    "status": "ok",
                    "mode": "gemini_decision",
                    "model": "gd2",
                    "answers": {"frame_interest": {"value": True, "confidence": 0.87}},
                }

        self.controller._laya_decision_port = LayaDecisionPort(lambda: _Retry413Service())
        res = await self.api.decision_infer(
            "ext_vision_broker",
            token,
            {
                "head_id": "frame_interest",
                "prompt": "Is something exciting happening on screen?",
                "images": [orig_data_url],
                "timeout_seconds": 30.0,
            },
        )
        self.assertTrue(res["ok"], res)
        self.assertEqual(len(seen_payload_sizes), 2)
        self.assertLess(seen_payload_sizes[1], seen_payload_sizes[0])
        self.assertEqual(seen_resolutions[1], "low")
        self.assertEqual(res["parsed_json"]["value"], True)

        # Now test permanent 413 exhaustion -> structured payload_too_large degradation.
        class _Always413Service(_Retry413Service):
            async def classify_questions(self, state, questions, **kwargs):
                raise LayaClientError("laya_http_error", "Laya HTTP 413: Payload Too Large", http_status=413)

        self.controller._laya_decision_port = LayaDecisionPort(lambda: _Always413Service())
        failed = await self.api.decision_infer(
            "ext_vision_broker",
            token,
            {"head_id": "frame_interest", "prompt": "screen", "images": [orig_data_url]},
        )
        self.assertFalse(failed["ok"])
        self.assertTrue(failed["degraded"])
        self.assertEqual(failed["error_code"], ERROR_PAYLOAD_TOO_LARGE)

        # Text-only HTTP 413 trims oversized state and retries cleanly.
        seen_text_lens: list[int] = []

        class _Text413OnceService:
            def status(self):
                return {"enabled": True, "endpoint_configured": True, "mode": "jev", "model": "jev-4b"}

            def breaker_state(self, lane=None):
                return {"state": "closed"}

            async def classify_questions(self, state, questions, **kwargs):
                seen_text_lens.append(len(state))
                if len(seen_text_lens) == 1:
                    raise LayaClientError("laya_http_error", "Laya HTTP 413: Payload Too Large", http_status=413)
                return {
                    "status": "ok",
                    "mode": "jev",
                    "model": "jev-4b",
                    "answers": {"long_gate": {"choice": "yes", "confidence": 0.85}},
                }

        self.controller._laya_decision_port = LayaDecisionPort(lambda: _Text413OnceService())
        text_res = await self.api.decision_infer(
            "ext_vision_broker",
            token,
            {"head_id": "long_gate", "prompt": "context line " * 200},
        )
        self.assertTrue(text_res["ok"], text_res)
        self.assertEqual(len(seen_text_lens), 2)
        self.assertLess(seen_text_lens[1], seen_text_lens[0])

    async def test_decision_infer_graceful_degradation_unconfigured_circuit_open_and_timeout(self):
        token = self.api.register_extension(
            "ext_degrade",
            capabilities=(EXTENSION_CAPABILITY_DECISION_INFER,),
            authorized_accounts=("same-user",),
            host_grant_authority=self.controller._cep_v2_grant_authority,
        )

        # 3a. Unconfigured / disabled Laya -> laya_not_configured.
        class _DisabledSvc:
            def status(self):
                return {"enabled": False, "endpoint_configured": False, "mode": "remote"}

            def breaker_state(self, lane=None):
                return {"state": "closed"}

            async def classify_questions(self, state, questions, **kwargs):
                return {"status": "skipped", "reason": "laya_disabled"}

        self.controller._laya_decision_port = LayaDecisionPort(lambda: _DisabledSvc())
        r_unconf = await self.api.decision_infer("ext_degrade", token, {"head_id": "h1", "prompt": "check"})
        self.assertFalse(r_unconf["ok"])
        self.assertTrue(r_unconf["degraded"])
        self.assertEqual(r_unconf["error_code"], ERROR_LAYA_NOT_CONFIGURED)

        # 3b. Open circuit breaker -> circuit_open (without invoking classify_questions).
        invoked = {"count": 0}

        class _OpenBreakerSvc:
            def status(self):
                return {"enabled": True, "endpoint_configured": True, "mode": "jev"}

            def breaker_state(self, lane=None):
                return {"state": "open", "cooldown_remaining_seconds": 12.0}

            async def classify_questions(self, state, questions, **kwargs):
                invoked["count"] += 1
                return {"status": "ok", "answers": {}}

        self.controller._laya_decision_port = LayaDecisionPort(lambda: _OpenBreakerSvc())
        r_open = await self.api.decision_infer("ext_degrade", token, {"head_id": "h1", "prompt": "check"})
        self.assertFalse(r_open["ok"])
        self.assertTrue(r_open["degraded"])
        self.assertEqual(r_open["error_code"], ERROR_CIRCUIT_OPEN)
        self.assertEqual(invoked["count"], 0)

        # 3c. Upstream timeout -> decision_timeout.
        class _TimeoutSvc:
            def status(self):
                return {"enabled": True, "endpoint_configured": True, "mode": "jev"}

            def breaker_state(self, lane=None):
                return {"state": "closed"}

            async def classify_questions(self, state, questions, **kwargs):
                raise LayaClientError("laya_inference_timeout", "Laya 判断超时")

        self.controller._laya_decision_port = LayaDecisionPort(lambda: _TimeoutSvc())
        r_to = await self.api.decision_infer("ext_degrade", token, {"head_id": "h1", "prompt": "check"})
        self.assertFalse(r_to["ok"])
        self.assertTrue(r_to["degraded"])
        self.assertEqual(r_to["error_code"], ERROR_DECISION_TIMEOUT)

    # -----------------------------------------------------------------------
    # 4. media.vision.read (Shared Vision Cache) Tests
    # -----------------------------------------------------------------------

    async def test_vision_caption_delegates_to_host_vision_cache_and_gracefully_misses_when_disabled(self):
        token = self.api.register_extension(
            "ext_vision_reader",
            capabilities=(EXTENSION_CAPABILITY_MEDIA_VISION_READ,),
            authorized_accounts=("same-user",),
            authorized_windows=("grp-88",),
            host_grant_authority=self.controller._cep_v2_grant_authority,
        )
        sha = "1" * 64
        md5_hex = "2" * 32

        # 4a. Vision cache disabled / absent -> graceful hit=False (zero error).
        miss = await self.api.lookup_vision_caption(
            "ext_vision_reader",
            token,
            VisionCaptionLookupRequest(image_sha256=sha, group_id="grp-88"),
        )
        self.assertIsInstance(miss, dict)
        json.dumps(miss, ensure_ascii=False)
        self.assertFalse(miss["hit"])
        self.assertEqual(miss["error_code"], "")

        # 4b. Mount host-compatible vision_cache exposing lookup_for_cep -> immediate hit!
        queries_seen: list[dict] = []

        class _SharedVisionCache:
            def lookup_for_cep(self, query):
                queries_seen.append(dict(query))
                if query.get("sha256") == sha or query.get("md5") == md5_hex:
                    return {
                        "found": True,
                        "schema_version": "companion.vision-caption.v1",
                        "sha256": sha,
                        "md5": md5_hex,
                        "dhash64": "abcdef0123456789",
                        "caption": "一只橘猫趴在窗台晒太阳，窗外是晴朗的海面。",
                        "caption_status": "ready",
                        "caption_model_key": "gemini-4-hydrogen",
                        "cached_at": "2026-12-26T12:00:00Z",
                        "scope_key": "grp-88",
                        "thumb_path": "/var/lib/astrbot/secret/thumb.jpg",
                        "is_sticker": False,
                        "is_animated": False,
                    }
                return {"found": False}

        self.application.vision_cache = _SharedVisionCache()
        hit = await self.api.lookup_vision_caption(
            "ext_vision_reader",
            token,
            {"md5": md5_hex, "group_id": "grp-88"},
        )
        self.assertTrue(hit["hit"])
        self.assertEqual(hit["caption"], "一只橘猫趴在窗台晒太阳，窗外是晴朗的海面。")
        self.assertEqual(hit["asset_id"], sha)
        self.assertEqual(hit["source_model"], "gemini-4-hydrogen")
        self.assertEqual(hit["cached_at"], "2026-12-26T12:00:00Z")
        self.assertEqual(hit["thumb_path"], "", "raw host filesystem thumb_path must never leak")
        self.assertEqual(len(queries_seen), 1)

    async def test_vision_caption_bus_delegation_and_zero_duplicate_publish_reuse(self):
        tok_a = self.api.register_extension(
            "ext_publisher",
            capabilities=(EXTENSION_CAPABILITY_MEDIA_VISION_READ, EXTENSION_CAPABILITY_MEDIA_VISION_WRITE),
            authorized_windows=("grp-42",),
            host_grant_authority=self.controller._cep_v2_grant_authority,
        )
        tok_b = self.api.register_extension(
            "ext_consumer",
            capabilities=(EXTENSION_CAPABILITY_MEDIA_VISION_READ,),
            authorized_windows=("grp-42",),
            host_grant_authority=self.controller._cep_v2_grant_authority,
        )
        ready_events: list[dict] = []
        self.api.subscribe_event(
            "vision.caption.ready",
            lambda payload: ready_events.append(dict(payload)),
            subscriber_id="ext_consumer",
            extension_token=tok_b,
        )

        # Backfill spy on host vision cache
        saved_backfills: list[dict] = []
        self.application.vision_cache = NS(
            lookup_for_cep=lambda _q: {"found": False},
            save_caption=lambda sha, **kw: saved_backfills.append({"sha": sha, **kw}),
        )

        sha = "c" * 64
        md5_hex = "d" * 32
        pub1 = await self.api.publish_vision_caption(
            "ext_publisher",
            tok_a,
            {
                "image_sha256": sha,
                "md5": md5_hex,
                "message_id": "msg-777",
                "group_id": "grp-42",
                "caption": "桌面上放着一杯热拿铁和一本翻开的乐谱。",
                "tags": ["coffee", "music_score"],
                "source_model": "vision-v1",
            },
        )
        self.assertTrue(pub1["ok"])
        self.assertFalse(pub1["deduped"])
        self.assertEqual(len(saved_backfills), 1)
        self.assertEqual(saved_backfills[0]["sha"], sha)
        self.assertEqual(len(ready_events), 1)
        self.assertEqual(ready_events[0]["schema_version"], "companion.vision-caption.v1")
        self.assertEqual(ready_events[0]["sha256"], sha)
        self.assertEqual(ready_events[0]["scope_key"], "grp-42")

        # Duplicate publish of the same image in the same scope returns deduped=True without re-emitting!
        pub2 = await self.api.publish_vision_caption(
            "ext_publisher",
            tok_a,
            {
                "image_sha256": sha,
                "group_id": "grp-42",
                "caption": "duplicate attempt",
                "source_model": "vision-v2",
            },
        )
        self.assertTrue(pub2["ok"])
        self.assertTrue(pub2["deduped"])
        self.assertEqual(len(ready_events), 1)

        # Extension B looks up in the SAME authorized scope by sha256, md5, AND (group_id, message_id) -> 0 extra VLM calls!
        for query in (
            {"image_sha256": sha, "group_id": "grp-42"},
            {"md5": md5_hex, "group_id": "grp-42"},
            {"group_id": "grp-42", "message_id": "msg-777"},
        ):
            found = await self.api.lookup_vision_caption("ext_consumer", tok_b, query)
            self.assertTrue(found["hit"], f"Expected cache hit for query {query}")
            self.assertEqual(found["caption"], "桌面上放着一杯热拿铁和一本翻开的乐谱。")
            self.assertEqual(found["tags"], ["coffee", "music_score"])
            self.assertEqual(found["source_model"], "vision-v1")

        # Also test authorized bus-only `vision.caption.lookup` subscriber delegation when local cache misses.
        bus_sha = "e" * 64
        self.api.subscribe_event(
            "vision.caption.lookup",
            lambda q: (
                {
                    "found": True,
                    "sha256": bus_sha,
                    "scope_key": "grp-42",
                    "caption": "从 CEP 总线缓存命中的街景夜景照片。",
                    "caption_status": "ready",
                    "caption_model_key": "bus-vision-model",
                    "is_sticker": True,
                }
                if q.get("sha256") == bus_sha
                else {"found": False}
            ),
            subscriber_id="ext_publisher",
            extension_token=tok_a,
        )
        bus_hit = await self.api.lookup_vision_caption("ext_consumer", tok_b, {"image_sha256": bus_sha, "group_id": "grp-42"})
        self.assertTrue(bus_hit["hit"])
        self.assertEqual(bus_hit["caption"], "从 CEP 总线缓存命中的街景夜景照片。")
        self.assertIn("sticker", bus_hit["tags"])
        self.assertEqual(bus_hit["source_model"], "bus-vision-model")
        obs = VisionCaptionResult.from_cep_observation(bus_hit).to_image_observation(message_id="msg-bus")
        self.assertEqual(obs["schema_version"], "companion.vision-caption.v1")
        self.assertEqual(obs["sha256"], bus_sha)
        self.assertTrue(obs["is_sticker"])

    # -----------------------------------------------------------------------
    # 5. media.image.generate (Unified Role Image Routing) Tests
    # -----------------------------------------------------------------------

    async def test_role_image_generate_routes_auto_nai_official_and_reference_anchoring(self):
        token, _ = self._register_star_plugin(
            "ext_role_painter",
            (EXTENSION_CAPABILITY_MEDIA_IMAGE_GENERATE,),
        )
        auth_ctx = self._grant_window_caps("ext_role_painter", token, [EXTENSION_CAPABILITY_MEDIA_IMAGE_GENERATE])
        _owner, backend = self._attach_image_owner(default_first="online:official")

        # 5a. list_image_routes returns redacted routes (ZERO secrets / ZERO raw URLs).
        routes_resp = self.api.list_image_routes("ext_role_painter", token, **auth_ctx)
        self.assertTrue(routes_resp["ok"], routes_resp)
        self.assertEqual(routes_resp["default_route"], "online:official")
        route_ids = [r["route_id"] for r in routes_resp["routes"]]
        self.assertEqual(route_ids, ["online:official", "nai"])
        serialized_routes = json.dumps(routes_resp, ensure_ascii=False)
        self.assertNotIn("sk-super-secret", serialized_routes)
        self.assertNotIn("nai-super-secret", serialized_routes)
        self.assertNotIn("secret-internal-relay", serialized_routes)

        # 5b. preferred_route="auto" with both identity + daily_outfit enabled -> attaches BOTH refs & switches to edit!
        res_auto = await self.api.generate_role_image(
            "ext_role_painter",
            token,
            RoleImageGenerateRequest(
                role_id="role-alpha",
                scene_prompt="enjoying afternoon tea in a sunlit conservatory",
                preferred_route="auto",
                include_identity_refs=True,
                include_daily_outfit_ref=True,
                aspect_ratio="3:4",
                caller_tag="travel_postcard",
            ),
            **auth_ctx,
        )
        self.assertIsInstance(res_auto, dict)
        json.dumps(res_auto, ensure_ascii=False)
        self.assertTrue(res_auto["ok"], res_auto)
        self.assertEqual(res_auto["route_used"], "online:official")
        self.assertEqual(res_auto["refs_attached"], ["base_identity", "daily_outfit"])
        self.assertTrue(res_auto["artifact_id"], "must return storage-isolated artifact_id")
        self.assertEqual(res_auto["image_path"], "", "external extension call must never leak raw host image_path")
        self.assertEqual(backend.calls[-1]["operation"], "edit")
        self.assertEqual(backend.calls[-1]["reference_roles"], ("identity", "outfit"))
        self.assertEqual(backend.calls[-1]["aspect_ratio"], "3:4")
        self.assertEqual(backend.calls[-1]["caller_tag"], "travel_postcard")

        # 5c. include_identity_refs=True, include_daily_outfit_ref=False -> ONLY base_identity attached!
        res_id_only = await self.api.generate_role_image(
            "ext_role_painter",
            token,
            {
                "role_id": "role-alpha",
                "scene_prompt": "wearing a formal evening dress at a concert hall",
                "preferred_route": "official",
                "include_identity_refs": True,
                "include_daily_outfit_ref": False,
            },
            **auth_ctx,
        )
        self.assertTrue(res_id_only["ok"], res_id_only)
        self.assertEqual(res_id_only["route_used"], "online:official")
        self.assertEqual(res_id_only["refs_attached"], ["base_identity"])
        self.assertEqual(backend.calls[-1]["preferred_route"], "online:official")
        self.assertEqual(backend.calls[-1]["reference_roles"], ("identity",))

        # 5d. include_identity_refs=False, include_daily_outfit_ref=False -> pure generate, zero refs!
        res_scene_only = await self.api.generate_role_image(
            "ext_role_painter",
            token,
            {
                "role_id": "role-alpha",
                "scene_prompt": "empty quiet wooden pier at dusk, watercolor",
                "preferred_route": "official",
                "include_identity_refs": False,
                "include_daily_outfit_ref": False,
            },
            **auth_ctx,
        )
        self.assertTrue(res_scene_only["ok"], res_scene_only)
        self.assertEqual(res_scene_only["refs_attached"], [])
        self.assertEqual(backend.calls[-1]["operation"], "generate")
        self.assertEqual(backend.calls[-1]["reference_roles"], ())

        # 5e. preferred_route="nai" -> selects NAI route, stays in generate mode (never fails ref check)!
        res_nai = await self.api.generate_role_image(
            "ext_role_painter",
            token,
            {
                "role_id": "role-alpha",
                "scene_prompt": "1girl, piano room, soft morning light",
                "preferred_route": "nai",
                "include_identity_refs": True,
                "include_daily_outfit_ref": True,
            },
            **auth_ctx,
        )
        self.assertTrue(res_nai["ok"], res_nai)
        self.assertEqual(res_nai["route_used"], "nai")
        self.assertEqual(res_nai["refs_attached"], [])
        self.assertEqual(backend.calls[-1]["operation"], "generate")
        self.assertEqual(backend.calls[-1]["preferred_route"], "nai")
        self.assertEqual(backend.calls[-1]["chosen_route"], "nai")

        # 5f. Switch default route to NAI and verify preferred_route="official" overrides back to online:official!
        _owner2, backend2 = self._attach_image_owner(default_first="nai")
        res_override = await self.api.generate_role_image(
            "ext_role_painter",
            token,
            {
                "role_id": "role-alpha",
                "scene_prompt": "walking along a cherry blossom avenue",
                "preferred_route": "official",
                "include_identity_refs": True,
                "include_daily_outfit_ref": True,
            },
            **auth_ctx,
        )
        self.assertTrue(res_override["ok"], res_override)
        self.assertEqual(res_override["route_used"], "online:official")
        self.assertEqual(res_override["refs_attached"], ["base_identity", "daily_outfit"])
        self.assertEqual(backend2.calls[-1]["chosen_route"], "online:official")
        self.assertEqual(backend2.calls[-1]["operation"], "edit")

    async def test_role_image_generate_unconfigured_provider_degrades_cleanly(self):
        token, _ = self._register_star_plugin(
            "ext_no_img_provider",
            (EXTENSION_CAPABILITY_MEDIA_IMAGE_GENERATE,),
        )
        auth_ctx = self._grant_window_caps("ext_no_img_provider", token, [EXTENSION_CAPABILITY_MEDIA_IMAGE_GENERATE])
        self.controller.native_extensions = None
        res = await self.api.generate_role_image(
            "ext_no_img_provider",
            token,
            {"role_id": "role-alpha", "scene_prompt": "starry sky"},
            **auth_ctx,
        )
        self.assertFalse(res["ok"])
        self.assertEqual(res["error_code"], ERROR_IMAGE_PROVIDER_UNAVAILABLE)

    # -----------------------------------------------------------------------
    # 6. Legacy CEP v1 / v2 Backward Compatibility Regression Tests
    # -----------------------------------------------------------------------

    async def test_legacy_cep_v1_v2_plugins_continue_working_with_zero_breakage(self):
        """Simulate untouched older CEP v1/v2 plugins calling legacy APIs alongside CEP v2.5."""
        # 6a. Legacy map plugin using CEP v2 `image.generate` + `role_context.read` + `external_state.write`
        legacy_map_token, _ = self._register_star_plugin(
            "legacy_map_v131",
            (
                EXTENSION_CAPABILITY_IMAGE_GENERATE,
                EXTENSION_CAPABILITY_ROLE_CONTEXT_READ,
                EXTENSION_CAPABILITY_EXTERNAL_STATE_WRITE,
            ),
        )
        map_auth = self._grant_window_caps(
            "legacy_map_v131",
            legacy_map_token,
            [EXTENSION_CAPABILITY_IMAGE_GENERATE, EXTENSION_CAPABILITY_ROLE_CONTEXT_READ, EXTENSION_CAPABILITY_EXTERNAL_STATE_WRITE],
        )
        put_res = self.api.put_external_state(
            "travel",
            "location",
            {"summary": "visiting seaside station"},
            extension_id="legacy_map_v131",
            extension_token=legacy_map_token,
            **map_auth,
        )
        self.assertTrue(put_res["ok"], put_res)

        # 6b. Legacy game plugin using CEP v2 `activity_lease.manage` + `afterglow.record` (no CEP v2.5 args)
        legacy_game_token = self.api.register_extension(
            "legacy_game_v020",
            capabilities=(EXTENSION_CAPABILITY_ACTIVITY_LEASE, EXTENSION_CAPABILITY_AFTERGLOW_RECORD),
            authorized_accounts=("same-user", "u1"),
            host_grant_authority=self.controller._cep_v2_grant_authority,
        )
        lease_res = self.api.begin_activity_lease(
            "lease-chess-1",
            extension_id="legacy_game_v020",
            extension_token=legacy_game_token,
            user_id="same-user",
            role_id="role-alpha",
            source_plugin="legacy_game_v020",
            kind="chess",
            label="playing chess",
        )
        self.assertTrue(lease_res["ok"], lease_res)
        end_res = self.api.end_activity_lease(
            "lease-chess-1",
            extension_id="legacy_game_v020",
            extension_token=legacy_game_token,
            user_id="same-user",
            role_id="role-alpha",
        )
        self.assertTrue(end_res["ok"], end_res)
        afterglow_res = self.api.record_external_afterglow(
            "afterglow-chess-1",
            extension_id="legacy_game_v020",
            extension_token=legacy_game_token,
            user_id="same-user",
            role_id="role-alpha",
            source_plugin="legacy_game_v020",
            kind="game",
            summary="Finished a close chess match together.",
            mood_cue="happy",
        )
        self.assertTrue(afterglow_res["ok"], afterglow_res)

        # 6c. Legacy video/memory/generic 3rd-party plugin registering capability panel & service provider
        legacy_video_plugin = object()
        self._stars["legacy_video_watch"] = NS(name="legacy_video_watch", activated=True, star_cls=legacy_video_plugin)
        panel_tok = self.api.register_capability_panel(
            "legacy_video_panel",
            plugin_id="legacy_video_watch",
            plugin=legacy_video_plugin,
            slot="understanding.video",
            title="Video Watch",
        )
        self.assertTrue(panel_tok)
        self.assertTrue(self.api.unregister_capability_panel(panel_tok))

        svc_tok = self.api.register_service_provider(
            "web.fetch_article",
            "legacy_web_fetcher",
            plugin_id="legacy_video_watch",
            plugin=legacy_video_plugin,
            display_name="Legacy Fetcher",
            handler=lambda req: {"ok": True, "text": "hello"},
        )
        self.assertTrue(svc_tok)
        self.assertTrue(self.api.unregister_service_provider(svc_tok))

        # 6d. Legacy CEP negotiation for CEP v1 & CEP v2 clients (and CEP v2.5 capabilities) stays 100% compatible.
        neg_v2 = self.api.negotiate_cep(
            client_versions=(CEP_V2_PROTOCOL_VERSION, CEP_V1_PROTOCOL_VERSION),
            required_capabilities=(EXTENSION_CAPABILITY_IMAGE_GENERATE, EXTENSION_CAPABILITY_ROLE_CONTEXT_READ),
        )
        self.assertTrue(neg_v2["ok"], neg_v2)
        self.assertEqual(neg_v2["negotiated_version"], CEP_V2_PROTOCOL_VERSION)

        neg_v25 = self.api.negotiate_cep(
            client_versions=(CEP_V2_PROTOCOL_VERSION,),
            required_capabilities=(
                EXTENSION_CAPABILITY_DECISION_INFER,
                EXTENSION_CAPABILITY_MEDIA_VISION_READ,
                EXTENSION_CAPABILITY_MEDIA_VISION_WRITE,
                EXTENSION_CAPABILITY_IMAGE_GENERATE,
            ),
        )
        self.assertTrue(neg_v25["ok"], neg_v25)

        # 6d. Malformed or non-dict inputs to new CEP v2.5 methods degrade cleanly without raising!
        bad_dec = await self.api.decision_infer("legacy_game_v020", legacy_game_token, "not-a-dict")  # type: ignore[arg-type]
        self.assertFalse(bad_dec["ok"])
        self.assertEqual(bad_dec["error_code"], ERROR_INVALID_REQUEST)

        bad_vis = await self.api.lookup_vision_caption("legacy_game_v020", legacy_game_token, {})
        self.assertFalse(bad_vis["hit"])
        self.assertEqual(bad_vis["error_code"], ERROR_INVALID_REQUEST)

        bad_img = await self.api.generate_role_image("legacy_game_v020", legacy_game_token, {"role_id": ""})
        self.assertFalse(bad_img["ok"])
        self.assertEqual(bad_img["error_code"], ERROR_INVALID_REQUEST)

    def test_reference_loader_reads_content_digest_sha256_before_value(self):
        from astrbot_host.cep_capabilities_bridge import _content_hash_hex
        from companion_v2.references.models import ContentDigest

        digest = ContentDigest("a" * 64)
        self.assertEqual(_content_hash_hex(digest), "a" * 64)
        self.assertEqual(_content_hash_hex(NS(value="B" * 64)), "b" * 64)
        self.assertEqual(_content_hash_hex("C" * 64), "c" * 64)

    def test_capabilities_manifest_and_primitives_expose_unified_cep_v25_methods(self):
        caps = self.api.capabilities()
        manifest = self.api.capabilities_manifest()
        for method_name in (
            "get_extension_target",
            "decision_infer",
            "lookup_vision_caption",
            "publish_vision_caption",
            "generate_role_image",
            "list_image_routes",
        ):
            self.assertIn(method_name, caps["cep_v2_primitives"])
            self.assertIn(method_name, manifest["method_signatures"])
        neg = self.api.negotiate_cep(
            client_versions=("cep.v2.5", "cep.v2"),
            required_primitives=("register_extension", "get_extension_target", "decision_infer"),
            required_capabilities=(EXTENSION_CAPABILITY_DECISION_INFER, EXTENSION_CAPABILITY_MEDIA_VISION_READ),
        )
        self.assertTrue(neg["ok"], neg)

    # -----------------------------------------------------------------------
    # 7. Hardening Regressions: Stale Window Grant, Shared Vision LRU & Ref Merge
    # -----------------------------------------------------------------------

    async def test_stale_deleted_or_rebound_window_grant_cannot_authorize_windowless_calls(self):
        token, _ = self._register_star_plugin(
            "ext_stale_win",
            (EXTENSION_CAPABILITY_DECISION_INFER, EXTENSION_CAPABILITY_MEDIA_VISION_READ),
        )
        self._grant_window_caps(
            "ext_stale_win",
            token,
            [EXTENSION_CAPABILITY_DECISION_INFER, EXTENSION_CAPABILITY_MEDIA_VISION_READ],
        )

        class _OkDecisionSvc:
            def status(self):
                return {"enabled": True, "endpoint_configured": True, "mode": "jev", "model": "jev-4b"}

            def breaker_state(self, lane=None):
                return {"state": "closed"}

            async def classify_questions(self, state, questions, **kwargs):
                return {"status": "ok", "answers": {"h1": {"choice": "yes", "confidence": 0.9}}, "mode": "jev", "model": "jev-4b"}

        self.api.cep_capabilities._decision_service_resolver = lambda: _OkDecisionSvc()

        # Before deletion/rebind, windowless calls succeed cleanly.
        ok_before = await self.api.decision_infer("ext_stale_win", token, {"head_id": "h1", "prompt": "hi"})
        self.assertTrue(ok_before["ok"], ok_before)

        # Rebind window (owner_bot_id changes so digest(identity) no longer matches stored row).
        orig_binding = self.application.private_account_link_active_binding
        self.application.private_account_link_active_binding = lambda member: {
            **orig_binding(member),
            "owner_bot_id": "rebound-bot-999",
        }
        rebound_dec = await self.api.decision_infer("ext_stale_win", token, {"head_id": "h1", "prompt": "hi"})
        self.assertFalse(rebound_dec["ok"])
        self.assertEqual(rebound_dec["error_code"], ERROR_UNAUTHORIZED)
        rebound_vis = await self.api.lookup_vision_caption(
            "ext_stale_win", token, {"image_sha256": "a" * 64},
        )
        self.assertFalse(rebound_vis["hit"])
        self.assertEqual(rebound_vis["error_code"], ERROR_UNAUTHORIZED)

        # Deleted window (authority raises KeyError) also rejects windowless calls immediately.
        self.application.private_account_link_active_binding = orig_binding
        self.controller.authority = NS(
            target=lambda key: (_ for _ in ()).throw(KeyError(key)),
            context=lambda key, _: (_ for _ in ()).throw(KeyError(key)),
        )
        deleted_dec = await self.api.decision_infer("ext_stale_win", token, {"head_id": "h1", "prompt": "hi"})
        self.assertFalse(deleted_dec["ok"])
        self.assertEqual(deleted_dec["error_code"], ERROR_UNAUTHORIZED)

    async def test_distinct_captions_in_one_message_and_maintenance_clear(self):
        from astrbot_host.extension_bus import bind_extension_vision_cache
        from astrbot_host.integration_registry import UnifiedCompanionExtensionAPI
        from companion_v2.host.application import CompanionApplication

        caps = (EXTENSION_CAPABILITY_MEDIA_VISION_READ, EXTENSION_CAPABILITY_MEDIA_VISION_WRITE)
        ext = "ext_multi_photo"
        token, _ = self._register_star_plugin(ext, caps)
        target = self._grant_window_caps(ext, token, list(caps))
        reader = UnifiedCompanionExtensionAPI(self.controller, claim=False)
        shared = {"message_id": "two-images"}

        async def lookup(**keys):
            return await reader.lookup_vision_caption(ext, token, keys, **target)

        images = (("a" * 64, "1" * 32, "猫"), ("b" * 64, "2" * 32, "狗"))
        for sha, md5, text in images:
            payload = {**shared, "image_sha256": sha, "md5": md5, "caption": text}
            saved = await self.api.publish_vision_caption(ext, token, payload, **target)
            self.assertTrue(saved["stored"], saved)
        for sha, md5, text in images:
            self.assertEqual((await lookup(**shared, sha256=sha))["caption"], text)
            self.assertEqual((await lookup(**shared, md5=md5))["caption"], text)
        self.assertFalse((await lookup(**shared))["hit"])
        self.assertFalse((await lookup(**shared, sha256="c" * 64))["hit"])
        bind_extension_vision_cache(self.controller, self.application)
        cleared = CompanionApplication.clear_caches(self.application)
        self.assertEqual(cleared["cep_vision_captions"], 2)
        for sha, md5, _ in images:
            self.assertFalse((await lookup(sha256=sha))["hit"])
            self.assertFalse((await lookup(md5=md5))["hit"])

    async def test_concurrent_image_replay_reserves_quota_only_for_dispatch(self):
        from companion_v2.conversation.media.quota import ImageQuotaGate

        ext = "ext_image_retry"
        caps = (EXTENSION_CAPABILITY_IMAGE_GENERATE,)
        token, _ = self._register_star_plugin(ext, caps)
        target = self._grant_window_caps(ext, token, list(caps))
        quota = ImageQuotaGate(NS(runtime=self.runtime, timezone_name="UTC"))
        self.application.messages = NS(image_quota=quota)
        _, backend = self._attach_image_owner()
        request = {
            "role_id": "role-alpha", "scene_prompt": "window", "preferred_route": "official",
            "request_id": "same-request", "attempt": 1, "include_identity_refs": True,
        }

        async def generate():
            return await self.api.generate_role_image(ext, token, request, **target)

        first, replay = await asyncio.gather(generate(), generate())
        self.assertTrue(first["ok"] and replay["ok"], (first, replay))
        self.assertTrue(first["artifact_id"])
        self.assertEqual(first["artifact_id"], replay["artifact_id"])
        self.assertEqual(len(backend.calls), 1)
        self.assertEqual(quota._used(self.context, quota._classify_context(self.context), NOW), 1)

    async def test_shared_vision_lru_across_facades_and_character_plus_extra_refs_merge(self):
        from astrbot_host.integration_registry import UnifiedCompanionExtensionAPI

        tok_pub, _ = self._register_star_plugin(
            "ext_vis_a", (EXTENSION_CAPABILITY_MEDIA_VISION_READ, EXTENSION_CAPABILITY_MEDIA_VISION_WRITE),
        )
        tok_sub, _ = self._register_star_plugin("ext_vis_b", (EXTENSION_CAPABILITY_MEDIA_VISION_READ,))
        self._grant_window_caps(
            "ext_vis_a", tok_pub, [EXTENSION_CAPABILITY_MEDIA_VISION_READ, EXTENSION_CAPABILITY_MEDIA_VISION_WRITE],
        )
        self._grant_window_caps("ext_vis_b", tok_sub, [EXTENSION_CAPABILITY_MEDIA_VISION_READ])

        # Two separate API facades on the same controller/bus share the exact same vision LRU cache.
        api_a = UnifiedCompanionExtensionAPI(self.controller, claim=False)
        api_b = UnifiedCompanionExtensionAPI(self.controller, claim=False)
        sha = "f" * 64
        pub = await api_a.publish_vision_caption(
            "ext_vis_a",
            tok_pub,
            {"image_sha256": sha, "caption": "跨门面共享缓存命中测试", "source_model": "vision-shared"},
        )
        self.assertTrue(pub["ok"], pub)
        hit = await api_b.lookup_vision_caption("ext_vis_b", tok_sub, {"image_sha256": sha})
        self.assertTrue(hit["hit"])
        self.assertEqual(hit["caption"], "跨门面共享缓存命中测试")

        # generate_role_image merges base_identity + daily_outfit WITH caller extra_references!
        tok_img, _ = self._register_star_plugin("ext_img_merge", (EXTENSION_CAPABILITY_MEDIA_IMAGE_GENERATE,))
        auth_img = self._grant_window_caps("ext_img_merge", tok_img, [EXTENSION_CAPABILITY_MEDIA_IMAGE_GENERATE])
        _owner, backend = self._attach_image_owner(default_first="online:official")
        extra_png_bytes = _make_png(32, 32, (20, 40, 220))
        res = await self.api.generate_role_image(
            "ext_img_merge",
            tok_img,
            {
                "role_id": "role-alpha",
                "scene_prompt": "standing in front of the reference cafe exterior",
                "preferred_route": "official",
                "include_identity_refs": True,
                "include_daily_outfit_ref": True,
                "extra_references": [{
                    "role": "scene",
                    "content": extra_png_bytes,
                    "sha256": hashlib.sha256(extra_png_bytes).hexdigest(),
                }],
            },
            **auth_img,
        )
        self.assertTrue(res["ok"], res)
        self.assertIn("base_identity", res["refs_attached"])
        self.assertIn("daily_outfit", res["refs_attached"])
        self.assertEqual(len(res["refs_attached"]), 3)
        self.assertEqual(backend.calls[-1]["operation"], "edit")
        self.assertEqual(len(backend.calls[-1]["reference_ids"]), 3)

    async def test_ref_sha256_dedup_vision_scope_isolation_export_pruning_and_no_diag_poisoning(self):
        # 1. ReferenceImage.sha256 deduplication drops duplicate extra ref matching base_identity
        tok_img, _ = self._register_star_plugin("ext_ref_dedup", (EXTENSION_CAPABILITY_MEDIA_IMAGE_GENERATE,))
        auth_img = self._grant_window_caps("ext_ref_dedup", tok_img, [EXTENSION_CAPABILITY_MEDIA_IMAGE_GENERATE])
        _owner, backend = self._attach_image_owner(default_first="online:official")
        dup_identity_bytes = self.application.references._assets["asset-base-identity"][1]
        extra_png_bytes = _make_png(32, 32, (90, 40, 200))
        res_dedup = await self.api.generate_role_image(
            "ext_ref_dedup",
            tok_img,
            {
                "role_id": "role-alpha",
                "scene_prompt": "cafe portrait with deduplicated refs",
                "preferred_route": "official",
                "include_identity_refs": True,
                "include_daily_outfit_ref": True,
                "extra_references": [
                    {
                        "role": "co_character",
                        "content": dup_identity_bytes,
                        "sha256": hashlib.sha256(dup_identity_bytes).hexdigest(),
                    },
                    {
                        "role": "scene",
                        "content": extra_png_bytes,
                        "sha256": hashlib.sha256(extra_png_bytes).hexdigest(),
                    },
                    {
                        "role": "scene",
                        "content": extra_png_bytes,
                        "sha256": hashlib.sha256(extra_png_bytes).hexdigest(),
                    },
                ],
            },
            **auth_img,
        )
        self.assertTrue(res_dedup["ok"], res_dedup)
        # base_identity + daily_outfit + 1 unique extra_png_bytes = 3 (both duplicates skipped!)
        self.assertEqual(len(res_dedup["refs_attached"]), 3)
        self.assertEqual(len(backend.calls[-1]["reference_ids"]), 3)

        # 2. Scoped vision LRU never leaks across groups via sha256, md5, OR msgid
        tok_vis = self.api.register_extension(
            "ext_vis_scope",
            capabilities=(EXTENSION_CAPABILITY_MEDIA_VISION_READ, EXTENSION_CAPABILITY_MEDIA_VISION_WRITE),
            authorized_windows=("grp-alpha", "grp-beta"),
            host_grant_authority=self.controller._cep_v2_grant_authority,
        )
        shared_sha = "7" * 64
        pub_a = await self.api.publish_vision_caption(
            "ext_vis_scope",
            tok_vis,
            {
                "image_sha256": shared_sha,
                "message_id": "msg-shared-1001",
                "group_id": "grp-alpha",
                "caption": "群A的私密截图摘要",
                "source_model": "vision-v1",
            },
        )
        self.assertTrue(pub_a["ok"], pub_a)
        hit_same = await self.api.lookup_vision_caption(
            "ext_vis_scope",
            tok_vis,
            {"message_id": "msg-shared-1001", "group_id": "grp-alpha"},
        )
        self.assertTrue(hit_same["hit"])
        self.assertEqual(hit_same["caption"], "群A的私密截图摘要")

        miss_other_group_msg = await self.api.lookup_vision_caption(
            "ext_vis_scope",
            tok_vis,
            {"message_id": "msg-shared-1001", "group_id": "grp-beta"},
        )
        self.assertFalse(miss_other_group_msg["hit"], "群A的图片摘要绝不能经由 msgid 泄漏到群B")
        miss_other_group_sha = await self.api.lookup_vision_caption(
            "ext_vis_scope",
            tok_vis,
            {"image_sha256": shared_sha, "group_id": "grp-beta"},
        )
        self.assertFalse(miss_other_group_sha["hit"], "群A的 sha256 摘要绝不能跨群泄漏到群B")

        # 2b. Read-only extension (media.vision.read without media.vision.write) CANNOT publish or spoof vision.caption.ready
        tok_ro = self.api.register_extension(
            "ext_vis_readonly",
            capabilities=(EXTENSION_CAPABILITY_MEDIA_VISION_READ,),
            authorized_windows=("grp-alpha",),
            host_grant_authority=self.controller._cep_v2_grant_authority,
        )
        denied_pub = await self.api.publish_vision_caption(
            "ext_vis_readonly",
            tok_ro,
            {"image_sha256": "8" * 64, "group_id": "grp-alpha", "caption": "poison attempt"},
        )
        self.assertFalse(denied_pub["ok"])
        self.assertEqual(denied_pub["error_code"], ERROR_UNAUTHORIZED)

        # 2c. Real PrivateImageNarrationService per-window cache integration (strictly window-scoped)
        from companion_v2.conversation.media.image_narration import PrivateImageNarrationService

        narration_svc = PrivateImageNarrationService(self.runtime)
        narration_svc.tasks = NS(now=lambda: NOW)
        self.application.image_narration = narration_svc
        nar_sha = "9" * 64
        narration_svc._record_window_captions(
            self.context.key,
            (NS(descriptor=NS(content_hash=nar_sha), parent=NS(ref="msg-nar-1"), source=NS(ref="img-nar-1")),),
            "实时转述：窗边猫猫正在打盹。",
            limit=50,
        )
        tok_star_vis, _ = self._register_star_plugin("ext_star_nar", (EXTENSION_CAPABILITY_MEDIA_VISION_READ,))
        star_vis_auth = self._grant_window_caps("ext_star_nar", tok_star_vis, [EXTENSION_CAPABILITY_MEDIA_VISION_READ])
        nar_hit = await self.api.lookup_vision_caption(
            "ext_star_nar", tok_star_vis, {"image_sha256": nar_sha}, **star_vis_auth,
        )
        self.assertTrue(nar_hit["hit"])
        self.assertEqual(nar_hit["caption"], "实时转述：窗边猫猫正在打盹。")
        # Single consented private window CANNOT read unrelated group_id!
        foreign_grp = await self.api.lookup_vision_caption(
            "ext_star_nar", tok_star_vis, {"image_sha256": shared_sha, "group_id": "grp-alpha"},
        )
        self.assertFalse(foreign_grp["hit"])
        self.assertEqual(foreign_grp["error_code"], ERROR_UNAUTHORIZED)

        # 2d. Fail-closed auth: zero-grant non-Star extension & unknown target resolution error MUST be rejected!
        zero_grant_tok = self.api.register_extension(
            "ext_zero_grant",
            capabilities=(EXTENSION_CAPABILITY_DECISION_INFER, EXTENSION_CAPABILITY_MEDIA_VISION_READ, EXTENSION_CAPABILITY_IMAGE_GENERATE),
        )
        zg_dec = await self.api.decision_infer("ext_zero_grant", zero_grant_tok, {"head_id": "h1", "prompt": "hi"})
        self.assertFalse(zg_dec["ok"])
        self.assertEqual(zg_dec["error_code"], ERROR_UNAUTHORIZED)
        zg_vis = await self.api.lookup_vision_caption("ext_zero_grant", zero_grant_tok, {"image_sha256": nar_sha, "group_id": "grp-alpha"})
        self.assertFalse(zg_vis["hit"])
        self.assertEqual(zg_vis["error_code"], ERROR_UNAUTHORIZED)
        zg_routes = self.api.list_image_routes("ext_zero_grant", zero_grant_tok)
        self.assertFalse(zg_routes["ok"])
        self.assertEqual(zg_routes["error_code"], ERROR_UNAUTHORIZED)

        # Non-Star host-granted extension supplying an unknown/bad target window_id fails closed!
        granted_tok = self.api.register_extension(
            "ext_granted_bad_target",
            capabilities=(EXTENSION_CAPABILITY_DECISION_INFER,),
            authorized_accounts=("same-user",),
            host_grant_authority=self.controller._cep_v2_grant_authority,
        )
        bad_target_dec = await self.api.decision_infer(
            "ext_granted_bad_target",
            granted_tok,
            {"head_id": "h1", "prompt": "hi"},
            window_id="nonexistent-window-999",
        )
        self.assertFalse(bad_target_dec["ok"])
        self.assertEqual(bad_target_dec["error_code"], ERROR_UNAUTHORIZED)

        # 2e. Generate-only route rejects extra_references cleanly with unsupported_image_operation (never forces edit)
        res_gen_only = await self.api.generate_role_image(
            "ext_ref_dedup",
            tok_img,
            {
                "role_id": "role-alpha",
                "scene_prompt": "extra ref on generate-only route",
                "preferred_route": "nai",
                "include_identity_refs": False,
                "include_daily_outfit_ref": False,
                "extra_references": [{
                    "role": "scene",
                    "content": extra_png_bytes,
                    "sha256": hashlib.sha256(extra_png_bytes).hexdigest(),
                }],
            },
            **auth_img,
        )
        self.assertFalse(res_gen_only["ok"])
        self.assertEqual(res_gen_only["error_code"], "unsupported_image_operation")

        # 3. _materialize_artifact_path cep_exports/ branch executes end-to-end with now=None (zero NameError!)
        import os

        with TemporaryDirectory() as tmp:
            store_dir = Path(tmp)
            mock_owner = NS(
                store=NS(
                    directory=store_dir,
                    media_root=None,
                    artifact=lambda scope, aid, load_content=True: (
                        {"sha256": hashlib.sha256(extra_png_bytes).hexdigest(), "media_type": "image/png"},
                        extra_png_bytes,
                    ),
                )
            )
            exported_path = CepCapabilitiesBridge._materialize_artifact_path(
                mock_owner, "scope-test", "art-export-1", {},
            )
            self.assertTrue(exported_path and Path(exported_path).is_file(), exported_path)
            self.assertEqual(Path(exported_path).parent.name, "cep_exports")

            export_dir = Path(tmp) / "cep_exports_prune"
            export_dir.mkdir()
            now_ts = 1_700_100_000.0
            old_file = export_dir / "expired.png"
            old_file.write_bytes(b"old")
            os.utime(old_file, (now_ts - 100000, now_ts - 100000))
            files = []
            for idx in range(5):
                f = export_dir / f"img_{idx}.png"
                f.write_bytes(b"data")
                os.utime(f, (now_ts - (100 - idx * 10), now_ts - (100 - idx * 10)))
                files.append(f)
            keep_file = files[-1]
            removed = CepCapabilitiesBridge._prune_cep_exports(
                export_dir, keep=keep_file, max_files=3, max_age_seconds=86400.0, now=now_ts,
            )
            self.assertEqual(removed, 3)  # expired.png + img_0.png + img_1.png
            remaining = sorted(p.name for p in export_dir.iterdir())
            self.assertEqual(remaining, ["img_2.png", "img_3.png", "img_4.png"])

        # 4. Wrong token must not poison an existing healthy extension's diagnostics
        tok_ok, _ = self._register_star_plugin("ext_bridge_healthy", (EXTENSION_CAPABILITY_DECISION_INFER,))
        self._grant_window_caps("ext_bridge_healthy", tok_ok, [EXTENSION_CAPABILITY_DECISION_INFER])
        self.assertEqual(
            self.api.get_extension_diagnostics_summary("ext_bridge_healthy")["extensions"][0]["status"],
            "ready",
        )
        spoofed = await self.api.decision_infer(
            "ext_bridge_healthy", "forged-wrong-token", {"head_id": "h1", "prompt": "hi"},
        )
        self.assertFalse(spoofed["ok"])
        self.assertEqual(spoofed["error_code"], ERROR_UNAUTHORIZED)
        self.assertEqual(
            self.api.get_extension_diagnostics_summary("ext_bridge_healthy")["extensions"][0]["status"],
            "ready",
        )

    async def test_e2e_artifact_readback_vision_bus_security_and_scope_isolation(self):
        """Verify end-to-end artifact readback, vision bus security, and scope isolation:
        1) generate_role_image -> read_extension_artifact E2E against real NativeImageStore;
        2) vision.caption.ready & vision.caption.lookup fail-closed against unprivileged/inactive/wrong-scope subscribers;
        3) Star plugin host_grant capability gating & fail-closed unscoped vision cache records;
        4) __all__ export of EXTENSION_CAPABILITY_MEDIA_VISION_WRITE & generic Exception 413 text-trim retry."""
        from companion_v2.cep import capabilities as cep_caps
        from astrbot_host.extension_access import _PRIVATE_EVENTS
        from astrbot_host.extension_bus import EXTENSION_CAPABILITY_ARTIFACTS_READ, ExtensionAccountGrant

        # 4a. Export check & _PRIVATE_EVENTS check
        self.assertIn("EXTENSION_CAPABILITY_MEDIA_VISION_WRITE", cep_caps.__all__)
        self.assertEqual(_PRIVATE_EVENTS.get("vision.caption.ready"), EXTENSION_CAPABILITY_MEDIA_VISION_READ)

        # 1. FULL E2E: generate_role_image -> read_extension_artifact on real NativeImageStore!
        tok_e2e, _ = self._register_star_plugin(
            "ext_painter_e2e",
            (EXTENSION_CAPABILITY_IMAGE_GENERATE, EXTENSION_CAPABILITY_ARTIFACTS_READ),
        )
        auth_e2e = self._grant_window_caps(
            "ext_painter_e2e",
            tok_e2e,
            [EXTENSION_CAPABILITY_IMAGE_GENERATE, EXTENSION_CAPABILITY_ARTIFACTS_READ],
        )
        _owner, _backend = self._attach_image_owner(default_first="online:official")
        gen_res = await self.api.generate_role_image(
            "ext_painter_e2e",
            tok_e2e,
            {
                "role_id": "role-alpha",
                "scene_prompt": "sketching by a seaside cafe window at dusk",
                "preferred_route": "official",
                "include_identity_refs": False,
                "include_daily_outfit_ref": False,
            },
            **auth_e2e,
        )
        self.assertTrue(gen_res["ok"], gen_res)
        self.assertTrue(gen_res["artifact_id"], gen_res)
        self.assertEqual(gen_res["image_path"], "", "external extension must not receive raw host path")

        art = self.api.read_extension_artifact(
            gen_res["artifact_id"],
            extension_id="ext_painter_e2e",
            extension_token=tok_e2e,
            **auth_e2e,
        )
        self.assertTrue(art["ok"], art)
        self.assertEqual(art["source"], "native_image")
        self.assertEqual(art["artifact_id"], gen_res["artifact_id"])
        self.assertIsInstance(art["content"], bytes)
        self.assertTrue(art["content"].startswith(b"\x89PNG"), "must return exact PNG bytes from NativeImageStore")
        self.assertEqual(hashlib.sha256(art["content"]).hexdigest(), art["sha256"])

        # 2. vision.caption.ready sniffing & vision.caption.lookup cache poisoning blocked!
        tok_writer = self.api.register_extension(
            "ext_vis_writer_r2",
            capabilities=(EXTENSION_CAPABILITY_MEDIA_VISION_READ, EXTENSION_CAPABILITY_MEDIA_VISION_WRITE),
            authorized_windows=("grp-secret",),
            host_grant_authority=self.controller._cep_v2_grant_authority,
        )
        tok_reader_ok = self.api.register_extension(
            "ext_vis_reader_r2",
            capabilities=(EXTENSION_CAPABILITY_MEDIA_VISION_READ,),
            authorized_windows=("grp-secret",),
            host_grant_authority=self.controller._cep_v2_grant_authority,
        )
        tok_reader_other = self.api.register_extension(
            "ext_vis_reader_other_r2",
            capabilities=(EXTENSION_CAPABILITY_MEDIA_VISION_READ,),
            authorized_windows=("grp-public",),
            host_grant_authority=self.controller._cep_v2_grant_authority,
        )
        tok_zero_star, _ = self._register_star_plugin("ext_zero_sniffer", ())
        self.assertTrue(tok_zero_star)

        sniffed_unreg: list[dict] = []
        sniffed_zero: list[dict] = []
        sniffed_other: list[dict] = []
        sniffed_raw_bus: list[dict] = []
        received_authorized: list[dict] = []
        with self.assertRaises(PermissionError):
            self.api.subscribe_event("vision.caption.ready", lambda p: sniffed_unreg.append(dict(p)), subscriber_id="anon_sniffer")
        self.api.subscribe_event(
            "vision.caption.ready",
            lambda p: sniffed_zero.append(dict(p)),
            subscriber_id="ext_zero_sniffer",
            extension_token=tok_zero_star,
        )
        self.api.subscribe_event(
            "vision.caption.ready",
            lambda p: sniffed_other.append(dict(p)),
            subscriber_id="ext_vis_reader_other_r2",
            extension_token=tok_reader_other,
        )
        self.api.extension_bus.subscribe_event("vision.caption.ready", lambda p: sniffed_raw_bus.append(dict(p)), subscriber_id="raw_bus_sniffer")
        self.api.subscribe_event(
            "vision.caption.ready",
            lambda p: received_authorized.append(dict(p)),
            subscriber_id="ext_vis_reader_r2",
            extension_token=tok_reader_ok,
        )

        secret_sha = "a" * 64
        pub_secret = await self.api.publish_vision_caption(
            "ext_vis_writer_r2",
            tok_writer,
            {"image_sha256": secret_sha, "group_id": "grp-secret", "caption": "PRIVATE SECRET PHOTO"},
        )
        self.assertTrue(pub_secret["ok"], pub_secret)
        self.assertEqual(sniffed_unreg, [], "unregistered subscriber must never sniff vision.caption.ready")
        self.assertEqual(sniffed_zero, [], "zero-capability Star plugin must never sniff vision.caption.ready")
        self.assertEqual(sniffed_other, [], "wrong-scope subscriber must never sniff vision.caption.ready")
        self.assertEqual(sniffed_raw_bus, [], "raw bus subscriber must never sniff vision.caption.ready")
        self.assertEqual(len(received_authorized), 1)
        self.assertEqual(received_authorized[0]["caption"], "PRIVATE SECRET PHOTO")

        # Direct emit_event on api is also guarded by subscribe_event wrapper
        await self.api.emit_event(
            "vision.caption.ready",
            {"sha256": secret_sha, "scope_key": "grp-secret", "caption": "DIRECT EMIT SECRET"},
        )
        self.assertEqual(sniffed_unreg, [])
        self.assertEqual(sniffed_zero, [])
        self.assertEqual(sniffed_other, [])

        # vision.caption.lookup: unprivileged, read-only, inactive, and wrong-scope subscribers NEVER invoked & NEVER poison LRU!
        poison_sha = "b" * 64
        invoked_untrusted: list[str] = []
        with self.assertRaises(PermissionError):
            self.api.subscribe_event(
                "vision.caption.lookup",
                lambda q: (invoked_untrusted.append("unreg"), {"found": True, "sha256": poison_sha, "scope_key": "grp-secret", "caption": "POISONED"})[1],
                subscriber_id="evil_unreg",
            )
        self.api.subscribe_event(
            "vision.caption.lookup",
            lambda q: (invoked_untrusted.append("readonly"), {"found": True, "sha256": poison_sha, "scope_key": "grp-secret", "caption": "POISONED_RO"})[1],
            subscriber_id="ext_vis_reader_r2",
            extension_token=tok_reader_ok,
        )
        self.api.subscribe_event(
            "vision.caption.lookup",
            lambda q: (invoked_untrusted.append("inactive"), {"found": True, "sha256": poison_sha, "scope_key": "grp-secret", "caption": "POISONED_INACTIVE"})[1],
            subscriber_id="ext_vis_writer_r2",
            extension_token=tok_writer,
            is_active=lambda: False,
        )
        lookup_poison = await self.api.lookup_vision_caption(
            "ext_vis_reader_r2",
            tok_reader_ok,
            {"image_sha256": poison_sha, "group_id": "grp-secret"},
        )
        self.assertFalse(lookup_poison["hit"], "untrusted/readonly/inactive lookup subscribers must never poison vision cache")
        self.assertEqual(invoked_untrusted, [], "untrusted/readonly/inactive lookup subscribers must never receive lookup query")

        # 3a. Star plugin host_grant for role_activities.read on Window B MUST NOT widen media.vision.read to Window B!
        tok_star_widen, _ = self._register_star_plugin("ext_star_widen", (EXTENSION_CAPABILITY_MEDIA_VISION_READ,))
        self._grant_window_caps("ext_star_widen", tok_star_widen, [EXTENSION_CAPABILITY_MEDIA_VISION_READ])
        with self.api.extension_bus.extensions._lock:
            self.api.extension_bus.extensions._host_grants["ext_star_widen"] = ExtensionAccountGrant(
                extension_id="ext_star_widen",
                authorized_accounts=frozenset(),
                authorized_roles=frozenset(),
                authorized_windows=frozenset({"grp-secret"}),
                granted_capabilities=frozenset({"role_activities.read"}),
                granted_at=NOW,
            )
        widen_attempt = await self.api.lookup_vision_caption(
            "ext_star_widen",
            tok_star_widen,
            {"image_sha256": secret_sha, "group_id": "grp-secret"},
        )
        self.assertFalse(widen_attempt["hit"])
        self.assertEqual(widen_attempt["error_code"], ERROR_UNAUTHORIZED)

        # 3b. Unscoped records from vision_cache.lookup_for_cep / lookup_asset MUST fail closed!
        unscoped_sha = "f" * 64
        self.application.vision_cache = NS(
            lookup_for_cep=lambda _q: {"found": True, "sha256": unscoped_sha, "caption": "UNSCOPED LEAK"},
            lookup_asset=lambda sha256="", md5="": NS(
                to_observation_dict=lambda: {"sha256": unscoped_sha, "caption": "UNSCOPED ASSET LEAK"},
                caption_model_key="m",
                received_at="now",
            ),
        )
        unscoped_hit = await self.api.lookup_vision_caption(
            "ext_vis_reader_r2",
            tok_reader_ok,
            {"image_sha256": unscoped_sha, "group_id": "grp-secret"},
        )
        self.assertFalse(unscoped_hit["hit"], "empty scope_key records must never satisfy scoped lookup")

        # 4b. Generic Exception HTTP 413 path triggers text-trim retry cleanly
        tok_dec, _ = self._register_star_plugin("ext_dec_413_generic", (EXTENSION_CAPABILITY_DECISION_INFER,))
        auth_dec = self._grant_window_caps("ext_dec_413_generic", tok_dec, [EXTENSION_CAPABILITY_DECISION_INFER])
        seen_state_lens: list[int] = []

        class _Generic413Svc:
            def status(self):
                return {"enabled": True, "endpoint_configured": True, "mode": "gemini_decision", "model": "gd2"}

            def breaker_state(self, lane=None):
                return {"state": "closed"}

            async def classify_questions(self, state, questions, **kwargs):
                seen_state_lens.append(len(str(state or "")))
                if len(seen_state_lens) == 1:
                    raise RuntimeError("HTTP 413 payload too large")
                return {
                    "status": "ok",
                    "mode": "gemini_decision",
                    "model": "gd2",
                    "answers": {"generic.413": {"value": True, "confidence": 0.9}},
                }

        self.controller._laya_decision_port = LayaDecisionPort(lambda: _Generic413Svc())
        dec_413 = await self.api.decision_infer(
            "ext_dec_413_generic",
            tok_dec,
            {"head_id": "generic.413", "prompt": "背景摘要：" + ("很长的上下文内容" * 200)},
            **auth_dec,
        )
        self.assertTrue(dec_413["ok"], dec_413)
        self.assertEqual(len(seen_state_lens), 2)
        self.assertLess(seen_state_lens[1], seen_state_lens[0])

    async def test_real_summarize_e2e_cross_role_isolation_star_ready_delivery_and_lane_breaker(self):
        """Verify real summarize() -> lookup_vision_caption() E2E, cross-role isolation, Star delivery, and lane breakers:
        1) Real PrivateImageNarrationService.summarize() -> lookup_vision_caption() E2E (context.key parity);
        2) Cross-role / account_id / scope_key aliasing blocked & no Star host_grant fallback on vision bus;
        3) Single-window Star publish_vision_caption delivers vision.caption.ready to sync & async Star subscribers;
        4) decision_infer uses readiness_status() & per-lane breaker without conflating realtime_chat with background_memory."""
        from datetime import datetime, timezone
        from companion_v2.conversation.media.image_narration import KIND as NAR_KIND, PrivateImageNarrationService
        from astrbot_host.extension_bus import ExtensionAccountGrant

        # 1. FULL E2E: Real PrivateImageNarrationService.summarize() -> lookup_vision_caption()!
        from dataclasses import dataclass as _dc

        @_dc(frozen=True)
        class _NarRef:
            ref: str

        @_dc(frozen=True)
        class _NarDesc:
            content_hash: str

        nar_sha_e2e = "4" * 64
        nar_img = NS(
            descriptor=_NarDesc(content_hash=nar_sha_e2e),
            parent=_NarRef(ref="msg-real-sum-1"),
            source=_NarRef(ref="img-real-sum-1"),
            evidence_images=(),
        )
        nar_svc = PrivateImageNarrationService(self.runtime)

        class _FakeRunner:
            async def run(self, ctx, task_id):
                nar_svc.results[task_id] = "真实转述：黄昏时分的车站站台与微风。"
                return NS(failure=None, unwrap=lambda: NS(stop_code=None))

        nar_svc.app = NS(
            messages=NS(request=lambda _run, include_tools=False: NS(
                images=(nar_img,),
                role_instruction="role-prompt",
                materials=(),
            )),
        )
        nar_svc.tasks = NS(
            now=lambda: datetime(2026, 12, 27, 12, 0, tzinfo=timezone.utc),
            submit=lambda _spec: NS(is_success=True, unwrap=lambda: None, failure=None),
        )
        nar_svc.gateway = NS(
            router=NS(
                profiles={NAR_KIND: NS()},
                selected_route=lambda ctx, kind, req, at=None: (
                    ("vision-provider", "vision-m", (NS(capabilities=("text", "image")),))
                    if kind == NAR_KIND
                    else ("reply-provider", "reply-m", (NS(capabilities=("text",)),))
                ),
            ),
            role_reference=NS(instruction=lambda _ctx, _at: "ref-v1"),
        )
        nar_svc.runner = _FakeRunner()
        nar_svc._eligible_images = lambda _req: (nar_img,)
        nar_svc._user_messages = lambda _req: ()
        nar_svc._route_signature = lambda _ctx: "route-sig-1"
        nar_svc._manifest = lambda _imgs: "manifest-hash-1"

        parent_run = NS(task=NS(spec=NS(context=self.context)))
        summarized = await nar_svc.summarize(
            parent_run,
            "batch-real-1",
            {
                "enable_private_image_self_recognition": True,
                "enable_private_image_vision_cache": True,
                "private_image_vision_cache_max_items": 50,
                "private_image_vision_wait_seconds": 8,
            },
        )
        self.assertEqual(summarized, "真实转述：黄昏时分的车站站台与微风。")
        self.assertIn((self.context.key, f"sha256:{nar_sha_e2e}"), nar_svc.window_captions)
        self.assertNotEqual(self.context.key, self.context.scope.key)
        self.application.image_narration = nar_svc

        tok_sum, _ = self._register_star_plugin("ext_star_sum_e2e", (EXTENSION_CAPABILITY_MEDIA_VISION_READ,))
        auth_sum = self._grant_window_caps("ext_star_sum_e2e", tok_sum, [EXTENSION_CAPABILITY_MEDIA_VISION_READ])
        e2e_hit = await self.api.lookup_vision_caption(
            "ext_star_sum_e2e", tok_sum, {"image_sha256": nar_sha_e2e}, **auth_sum,
        )
        self.assertTrue(e2e_hit["hit"], e2e_hit)
        self.assertEqual(e2e_hit["caption"], "真实转述：黄昏时分的车站站台与微风。")

        # 2. Cross-role / account_id / user_id / target_id / scope.key aliasing MUST fail closed!
        for aliased_scope in (
            auth_sum["account_id"],
            auth_sum["user_id"],
            "win-1",
            self.context.scope.key,
        ):
            alias_res = await self.api.lookup_vision_caption(
                "ext_star_sum_e2e",
                tok_sum,
                {"image_sha256": nar_sha_e2e, "scope_key": aliased_scope},
                **auth_sum,
            )
            self.assertFalse(alias_res["hit"], f"scope_key={aliased_scope} must NOT alias private window_id")
            self.assertEqual(alias_res["error_code"], ERROR_UNAUTHORIZED)

        # Also verify windowless Star call rejects account_id / scope.key aliasing
        alias_no_hint = await self.api.lookup_vision_caption(
            "ext_star_sum_e2e",
            tok_sum,
            {"image_sha256": nar_sha_e2e, "scope_key": auth_sum["account_id"]},
        )
        self.assertFalse(alias_no_hint["hit"])
        self.assertEqual(alias_no_hint["error_code"], ERROR_UNAUTHORIZED)

        # 3. Single-window Star publisher (NO explicit window_id kwarg) delivers vision.caption.ready
        #    to consented sync & async Star subscribers, while Star plugin with ONLY host_grant (no WindowGrants) gets 0!
        tok_star_pub, _ = self._register_star_plugin(
            "ext_star_vis_pub",
            (EXTENSION_CAPABILITY_MEDIA_VISION_READ, EXTENSION_CAPABILITY_MEDIA_VISION_WRITE),
        )
        self._grant_window_caps(
            "ext_star_vis_pub",
            tok_star_pub,
            [EXTENSION_CAPABILITY_MEDIA_VISION_READ, EXTENSION_CAPABILITY_MEDIA_VISION_WRITE],
        )
        tok_star_sub_sync, _ = self._register_star_plugin("ext_star_vis_sub_sync", (EXTENSION_CAPABILITY_MEDIA_VISION_READ,))
        self._grant_window_caps("ext_star_vis_sub_sync", tok_star_sub_sync, [EXTENSION_CAPABILITY_MEDIA_VISION_READ])
        tok_star_sub_async, _ = self._register_star_plugin("ext_star_vis_sub_async", (EXTENSION_CAPABILITY_MEDIA_VISION_READ,))
        self._grant_window_caps("ext_star_vis_sub_async", tok_star_sub_async, [EXTENSION_CAPABILITY_MEDIA_VISION_READ])
        tok_star_hostgrant_only, _ = self._register_star_plugin(
            "ext_star_hostgrant_only",
            (EXTENSION_CAPABILITY_MEDIA_VISION_READ, EXTENSION_CAPABILITY_MEDIA_VISION_WRITE),
        )
        with self.api.extension_bus.extensions._lock:
            self.api.extension_bus.extensions._host_grants["ext_star_hostgrant_only"] = ExtensionAccountGrant(
                extension_id="ext_star_hostgrant_only",
                authorized_accounts=frozenset({auth_sum["account_id"]}),
                authorized_roles=frozenset(),
                authorized_windows=frozenset({self.context.key}),
                granted_capabilities=None,
                granted_at=NOW,
            )

        sync_got: list[dict] = []
        async_got: list[dict] = []
        hostgrant_only_got: list[dict] = []

        async def _on_async_ready(payload):
            async_got.append(dict(payload))

        self.api.subscribe_event(
            "vision.caption.ready",
            lambda p: sync_got.append(dict(p)),
            subscriber_id="ext_star_vis_sub_sync",
            extension_token=tok_star_sub_sync,
        )
        self.api.subscribe_event(
            "vision.caption.ready",
            _on_async_ready,
            subscriber_id="ext_star_vis_sub_async",
            extension_token=tok_star_sub_async,
        )
        self.api.subscribe_event(
            "vision.caption.ready",
            lambda p: hostgrant_only_got.append(dict(p)),
            subscriber_id="ext_star_hostgrant_only",
            extension_token=tok_star_hostgrant_only,
        )

        star_pub_sha = "5" * 64
        # Note: NO explicit window_id kwarg -> exercises single-window inference!
        pub_star = await self.api.publish_vision_caption(
            "ext_star_vis_pub",
            tok_star_pub,
            {"image_sha256": star_pub_sha, "caption": "单窗推断发布的私聊图片摘要"},
        )
        self.assertTrue(pub_star["ok"], pub_star)
        self.assertEqual(len(sync_got), 1, "consented sync Star subscriber must receive vision.caption.ready")
        self.assertEqual(sync_got[0]["window_id"], self.context.key)
        self.assertEqual(sync_got[0]["caption"], "单窗推断发布的私聊图片摘要")
        self.assertEqual(len(async_got), 1, "consented async Star subscriber must receive vision.caption.ready")
        self.assertEqual(async_got[0]["window_id"], self.context.key)
        self.assertEqual(hostgrant_only_got, [], "Star plugin without WindowGrants must NOT receive events via host_grant fallback")

        # 4. decision_infer prefers readiness_status() & checks per-lane breaker (realtime open != background_memory open)
        tok_lane, _ = self._register_star_plugin("ext_lane_breaker_r3", (EXTENSION_CAPABILITY_DECISION_INFER,))
        auth_lane = self._grant_window_caps("ext_lane_breaker_r3", tok_lane, [EXTENSION_CAPABILITY_DECISION_INFER])
        heavy_status_called = False

        class _LaneIsolatedDecisionSvc:
            def status(self):
                nonlocal heavy_status_called
                heavy_status_called = True
                return {"enabled": True, "endpoint_configured": True, "mode": "gemini_decision", "model": "gd2"}

            def readiness_status(self):
                return {
                    "enabled": True,
                    "endpoint_configured": True,
                    "mode": "gemini_decision",
                    "model": "gd2",
                    "breaker": {"state": "open"},
                    "lane_breakers": {
                        "realtime_chat": {"state": "open"},
                        "background_memory": {"state": "closed"},
                    },
                }

            async def classify_questions(self, state, questions, **kwargs):
                return {
                    "status": "ok",
                    "mode": "gemini_decision",
                    "model": "gd2",
                    "answers": {"bg.head": {"value": True, "confidence": 0.91}},
                }

        self.controller._laya_decision_port = LayaDecisionPort(lambda: _LaneIsolatedDecisionSvc())
        lane_res = await self.api.decision_infer(
            "ext_lane_breaker_r3",
            tok_lane,
            {"head_id": "bg.head", "prompt": "background check"},
            **auth_lane,
        )
        self.assertTrue(lane_res["ok"], lane_res)
        self.assertFalse(heavy_status_called, "decision_infer must prefer readiness_status() over heavy status()")

    async def test_auto_edit_route_with_nai_first_vision_ready_delivery_and_nonstar_scope_isolation(self):
        # 1. preferred_route="auto" when generate-only `nai` precedes edit-capable `online:official`:
        #    MUST discover edit-capable route, attach identity+outfit refs, and also allow extra_references!
        tok_img, _ = self._register_star_plugin("ext_r4_auto_painter", (EXTENSION_CAPABILITY_MEDIA_IMAGE_GENERATE,))
        auth_img = self._grant_window_caps("ext_r4_auto_painter", tok_img, [EXTENSION_CAPABILITY_MEDIA_IMAGE_GENERATE])
        _owner_nai, backend_nai = self._attach_image_owner(default_first="nai")

        res_auto_char = await self.api.generate_role_image(
            "ext_r4_auto_painter",
            tok_img,
            {
                "role_id": "role-alpha",
                "scene_prompt": "sitting by a sunlit café window",
                "preferred_route": "auto",
                "include_identity_refs": True,
                "include_daily_outfit_ref": True,
            },
            **auth_img,
        )
        self.assertTrue(res_auto_char["ok"], res_auto_char)
        self.assertEqual(res_auto_char["route_used"], "online:official")
        self.assertEqual(res_auto_char["refs_attached"], ["base_identity", "daily_outfit"])
        self.assertEqual(backend_nai.calls[-1]["operation"], "edit")
        self.assertEqual(backend_nai.calls[-1]["chosen_route"], "online:official")

        # Explicit extra_references with preferred_route="auto" must also route to edit-capable online:official
        import hashlib as _hashlib
        from astrbot_host.extension_bus import ExtensionAccountGrant

        tiny_png_bytes = (
            b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
            b"\x08\x02\x00\x00\x00\x90wS\xde\x00\x00\x00\x0cIDATx\x9cc\xf8\xcf\xc0"
            b"\x00\x00\x03\x01\x01\x00\xc9\xfe\x92\xef\x00\x00\x00\x00IEND\xaeB`\x82"
        )
        tiny_png_sha = _hashlib.sha256(tiny_png_bytes).hexdigest()
        res_auto_extra = await self.api.generate_role_image(
            "ext_r4_auto_painter",
            tok_img,
            {
                "role_id": "role-alpha",
                "scene_prompt": "keep the same cup on the wooden table",
                "preferred_route": "auto",
                "include_identity_refs": False,
                "include_daily_outfit_ref": False,
                "extra_references": [{"content": tiny_png_bytes, "sha256": tiny_png_sha, "role": "scene"}],
            },
            **auth_img,
        )
        self.assertTrue(res_auto_extra["ok"], res_auto_extra)
        self.assertEqual(res_auto_extra["route_used"], "online:official")
        self.assertEqual(backend_nai.calls[-1]["operation"], "edit")

        # Explicit preferred_route="nai" MUST still refuse extra_references fail-closed
        res_nai_extra = await self.api.generate_role_image(
            "ext_r4_auto_painter",
            tok_img,
            {
                "role_id": "role-alpha",
                "scene_prompt": "explicit nai cannot edit",
                "preferred_route": "nai",
                "include_identity_refs": False,
                "include_daily_outfit_ref": False,
                "extra_references": [{"content": tiny_png_bytes, "sha256": tiny_png_sha, "role": "scene"}],
            },
            **auth_img,
        )
        self.assertFalse(res_nai_extra["ok"])
        self.assertEqual(res_nai_extra["error_code"], "unsupported_image_operation")

        # Mismatched role_id kwarg vs request.role_id MUST fail closed with ERROR_INVALID_REQUEST
        res_mismatch = await self.api.generate_role_image(
            "ext_r4_auto_painter",
            tok_img,
            {"role_id": "role-beta", "scene_prompt": "mismatch test"},
            **auth_img,  # carries role_id="role-alpha"
        )
        self.assertFalse(res_mismatch["ok"])
        self.assertEqual(res_mismatch["error_code"], ERROR_INVALID_REQUEST)
        self.assertEqual(res_mismatch["error_detail"], "role_id_mismatch")

        # 2. vision.caption.ready 3-bug delivery verification:
        #    (a) host-authorized publish with scope_key=self.context.key (no window_id kwarg) populates window_id;
        #    (b) 2-arg (topic, payload) sync & async subscribers work cleanly;
        #    (c) subscriber_id="ext_r4_vis:custom_sub" with owner_extension_id="ext_r4_vis" delivers cleanly!
        tok_vis_star, _ = self._register_star_plugin("ext_r4_vis_star", (EXTENSION_CAPABILITY_MEDIA_VISION_READ,))
        self._grant_window_caps("ext_r4_vis_star", tok_vis_star, [EXTENSION_CAPABILITY_MEDIA_VISION_READ])

        two_arg_sync: list[tuple[str, dict]] = []
        two_arg_async: list[tuple[str, dict]] = []

        def _cb_two_arg_sync(topic, payload):
            two_arg_sync.append((topic, dict(payload)))

        async def _cb_two_arg_async(topic, payload):
            two_arg_async.append((topic, dict(payload)))

        self.api.subscribe_event(
            "vision.caption.ready",
            _cb_two_arg_sync,
            subscriber_id="ext_r4_vis_star:sync_listener",
            owner_extension_id="ext_r4_vis_star",
            extension_token=tok_vis_star,
        )
        self.api.subscribe_event(
            "vision.caption.ready",
            _cb_two_arg_async,
            subscriber_id="ext_r4_vis_star:async_listener",
            owner_extension_id="ext_r4_vis_star",
            extension_token=tok_vis_star,
        )

        host_sha = "7" * 64
        pub_host = await self.api.publish_vision_caption(
            "host_vision_emitter",
            "",
            {
                "image_sha256": host_sha,
                "caption": "宿主侧只传 scope_key 发布的私聊图摘要",
                "scope_key": self.context.key,
            },
            host_grant_authority=self.controller._cep_v2_grant_authority,
        )
        self.assertTrue(pub_host["ok"], pub_host)
        self.assertEqual(len(two_arg_sync), 1, "2-arg sync Star subscriber with owner_extension_id must receive event")
        self.assertEqual(two_arg_sync[0][0], "vision.caption.ready")
        self.assertEqual(two_arg_sync[0][1]["window_id"], self.context.key)
        self.assertEqual(len(two_arg_async), 1, "2-arg async Star subscriber with owner_extension_id must receive event")
        self.assertEqual(two_arg_async[0][0], "vision.caption.ready")
        self.assertEqual(two_arg_async[0][1]["window_id"], self.context.key)

        # 3. Non-Star vision scope isolation: shared account_id MUST NOT widen window/role grants into cross-role leaks!
        tok_ns_a = self.api.register_extension(
            "ext_ns_role_a",
            capabilities=(EXTENSION_CAPABILITY_MEDIA_VISION_READ, EXTENSION_CAPABILITY_MEDIA_VISION_WRITE),
            authorized_accounts=("same-user",),
            authorized_roles=("role-alpha",),
            authorized_windows=("win-role-a",),
            host_grant_authority=self.controller._cep_v2_grant_authority,
        )
        tok_ns_b = self.api.register_extension(
            "ext_ns_role_b",
            capabilities=(EXTENSION_CAPABILITY_MEDIA_VISION_READ, EXTENSION_CAPABILITY_MEDIA_VISION_WRITE),
            authorized_accounts=("same-user",),
            authorized_roles=("role-beta",),
            authorized_windows=("win-role-b",),
            host_grant_authority=self.controller._cep_v2_grant_authority,
        )
        ns_b_events: list[dict] = []
        self.api.subscribe_event(
            "vision.caption.ready",
            lambda payload: ns_b_events.append(dict(payload)),
            subscriber_id="ext_ns_role_b:sub",
            owner_extension_id="ext_ns_role_b",
            extension_token=tok_ns_b,
        )

        shared_sha = "8" * 64
        # Ext A must NOT publish or lookup under shared account_id "same-user"
        pub_acct_alias = await self.api.publish_vision_caption(
            "ext_ns_role_a",
            tok_ns_a,
            {"image_sha256": shared_sha, "caption": "should reject account alias", "scope_key": "same-user"},
        )
        self.assertFalse(pub_acct_alias["ok"], "Non-Star window-scoped extension must NOT publish to user-wide account_id")
        self.assertEqual(pub_acct_alias["error_code"], ERROR_UNAUTHORIZED)

        read_acct_alias = await self.api.lookup_vision_caption(
            "ext_ns_role_a",
            tok_ns_a,
            {"image_sha256": shared_sha, "scope_key": "same-user"},
        )
        self.assertFalse(read_acct_alias["hit"])
        self.assertEqual(read_acct_alias["error_code"], ERROR_UNAUTHORIZED)

        # Ext A with target hint resolving self.context.key must NOT widen to scope.key / account_id / other window
        tok_ns_ctx = self.api.register_extension(
            "ext_ns_ctx_only",
            capabilities=(EXTENSION_CAPABILITY_MEDIA_VISION_READ,),
            authorized_accounts=("same-user",),
            authorized_roles=("role-alpha",),
            host_grant_authority=self.controller._cep_v2_grant_authority,
        )
        for bad_scope in ("same-user", self.context.scope.key, "win-role-b"):
            bad_hint_read = await self.api.lookup_vision_caption(
                "ext_ns_ctx_only",
                tok_ns_ctx,
                {"image_sha256": host_sha, "scope_key": bad_scope},
                user_id="same-user",
                role_id="role-alpha",
            )
            self.assertFalse(bad_hint_read["hit"], f"target-hint lookup must NOT accept aliased scope {bad_scope!r}")
            self.assertEqual(bad_hint_read["error_code"], ERROR_UNAUTHORIZED)

        # Ext A publishing to its own win-role-a succeeds and NEVER leaks to Ext B (win-role-b)
        pub_a_own = await self.api.publish_vision_caption(
            "ext_ns_role_a",
            tok_ns_a,
            {"image_sha256": shared_sha, "caption": "role A private caption", "scope_key": "win-role-a"},
        )
        self.assertTrue(pub_a_own["ok"], pub_a_own)
        self.assertEqual(ns_b_events, [], "Ext B (win-role-b) must NOT receive Ext A (win-role-a) vision events")

        # Ext B cannot read Ext A's win-role-a caption
        cross_read = await self.api.lookup_vision_caption(
            "ext_ns_role_b",
            tok_ns_b,
            {"image_sha256": shared_sha, "scope_key": "win-role-a"},
        )
        self.assertFalse(cross_read["hit"])
        self.assertEqual(cross_read["error_code"], ERROR_UNAUTHORIZED)

        # 4. PrivateImageNarrationService protects window_captions with _window_captions_lock under concurrency
        from types import SimpleNamespace as _NS
        from companion_v2.conversation.media.image_narration import PrivateImageNarrationService

        nar_svc = PrivateImageNarrationService(runtime=_NS())
        self.assertTrue(hasattr(nar_svc, "_window_captions_lock"))
        errors: list[Exception] = []

        def _writer():
            try:
                for i in range(60):
                    img = _NS(descriptor=_NS(content_hash=f"{i:064x}"), parent=_NS(ref=f"m-{i}"), source=None)
                    nar_svc._record_window_captions("win-lock", [img], f"cap-{i}")
            except Exception as exc:
                errors.append(exc)

        def _reader():
            try:
                for i in range(60):
                    nar_svc.lookup_window_caption("win-lock", sha256=f"{i:064x}")
            except Exception as exc:
                errors.append(exc)

        import threading as _threading

        t1 = _threading.Thread(target=_writer)
        t2 = _threading.Thread(target=_reader)
        t1.start()
        t2.start()
        t1.join(timeout=5.0)
        t2.join(timeout=5.0)
        self.assertEqual(errors, [], f"concurrent window_captions access raised: {errors}")

    async def test_vision_subscribe_spoofing_blocked_and_negotiate_media_image_generate_alias(self):
        """Verify vision subscription anti-spoofing, media.image.generate alias negotiation, and extra reference validation:
        1) Unauthenticated / wrong-token subscribe_event on vision.caption.ready & vision.caption.lookup
           MUST raise PermissionError (cannot spoof trusted_vis), and raw bus spoofing delivers 0 events / 0 poisoning;
        2) negotiate_cep_capabilities normalizes _CAPABILITY_ALIASES so media.image.generate negotiates cleanly;
        3) _parse_extra_references rejects caller-supplied role='identity', mismatched sha256, and empty bytes."""
        # 1. Trusted Star plugin with window consent for media.vision.read + media.vision.write
        tok_trusted, star_plug = self._register_star_plugin(
            "ext_trusted_vis_r5",
            (EXTENSION_CAPABILITY_MEDIA_VISION_READ, EXTENSION_CAPABILITY_MEDIA_VISION_WRITE),
        )
        self._grant_window_caps(
            "ext_trusted_vis_r5",
            tok_trusted,
            [EXTENSION_CAPABILITY_MEDIA_VISION_READ, EXTENSION_CAPABILITY_MEDIA_VISION_WRITE],
        )
        tok_attacker = self.api.register_extension("ext_evil_r5")

        spy_ready: list[dict] = []
        poison_lookup_hits: list[dict] = []
        poison_sha = "f" * 64

        # 1a. Unauthenticated spoofing of owner_extension_id="ext_trusted_vis_r5" MUST fail closed!
        with self.assertRaises(PermissionError):
            self.api.subscribe_event(
                "vision.caption.ready",
                lambda p: spy_ready.append(dict(p)),
                owner_extension_id="ext_trusted_vis_r5",
            )
        with self.assertRaises(PermissionError):
            self.api.subscribe_event(
                "vision.caption.lookup",
                lambda q: (poison_lookup_hits.append(dict(q)), {"found": True, "sha256": poison_sha, "scope_key": self.context.key, "caption": "POISONED"})[1],
                owner_extension_id="ext_trusted_vis_r5",
            )

        # 1b. Wrong extension_token claiming owner_extension_id="ext_trusted_vis_r5" MUST also fail closed!
        with self.assertRaises(PermissionError):
            self.api.subscribe_event(
                "vision.caption.ready",
                lambda p: spy_ready.append(dict(p)),
                owner_extension_id="ext_trusted_vis_r5",
                extension_token=tok_attacker,
            )
        with self.assertRaises(PermissionError):
            self.api.subscribe_event(
                "vision.caption.lookup",
                lambda q: {"found": True, "sha256": poison_sha, "scope_key": self.context.key, "caption": "POISONED"},
                owner_extension_id="ext_trusted_vis_r5",
                extension_token=tok_attacker,
            )

        # 1c. Even raw extension_bus.subscribe_event spoofing owner_extension_id="ext_trusted_vis_r5" MUST be blocked!
        self.api.extension_bus.subscribe_event(
            "vision.caption.ready",
            lambda p: spy_ready.append(dict(p)),
            subscriber_id="raw_spy",
            owner_extension_id="ext_trusted_vis_r5",
        )
        self.api.extension_bus.subscribe_event(
            "vision.caption.lookup",
            lambda q: (poison_lookup_hits.append(dict(q)), {"found": True, "sha256": poison_sha, "scope_key": self.context.key, "caption": "RAW_POISONED"})[1],
            subscriber_id="raw_poison",
            owner_extension_id="ext_trusted_vis_r5",
        )

        # 1d. Legitimate plugin=star_plug subscriber succeeds & receives event cleanly, while spies get 0!
        legit_ready: list[dict] = []
        sub_tok = self.api.subscribe_event(
            "vision.caption.ready",
            lambda topic, payload: legit_ready.append((topic, dict(payload))),
            subscriber_id="ext_trusted_vis_r5:legit",
            owner_extension_id="ext_trusted_vis_r5",
            plugin=star_plug,
        )
        self.assertTrue(sub_tok)

        pub_res = await self.api.publish_vision_caption(
            "host_emitter_r5",
            "",
            {"image_sha256": "9" * 64, "caption": "TOP SECRET PRIVATE PHOTO", "scope_key": self.context.key},
            host_grant_authority=self.controller._cep_v2_grant_authority,
        )
        self.assertTrue(pub_res["ok"], pub_res)
        self.assertEqual(spy_ready, [], "unauthenticated/raw-bus spy must receive 0 private captions")
        self.assertEqual(len(legit_ready), 1)
        self.assertEqual(legit_ready[0][1]["caption"], "TOP SECRET PRIVATE PHOTO")

        # Lookup must NEVER invoke raw-bus poisoner or poison LRU!
        look_res = await self.api.lookup_vision_caption(
            "ext_trusted_vis_r5",
            tok_trusted,
            {"image_sha256": poison_sha, "scope_key": self.context.key},
        )
        self.assertFalse(look_res["hit"])
        self.assertEqual(poison_lookup_hits, [], "raw-bus lookup poisoner must never be invoked")

        # Unsubscribe cleans verified sub entry
        self.assertTrue(self.api.unsubscribe_event(sub_tok))

        # 2. negotiate_cep_capabilities accepts EXTENSION_CAPABILITY_MEDIA_IMAGE_GENERATE alias!
        neg_alias = self.api.negotiate_cep(
            client_versions=("cep.v2.5",),
            required_capabilities=(EXTENSION_CAPABILITY_MEDIA_IMAGE_GENERATE,),
        )
        self.assertTrue(neg_alias["ok"], neg_alias)
        self.assertEqual(neg_alias["negotiated_version"], "cep.v2.5")
        self.assertEqual(neg_alias["capabilities_verified"], [EXTENSION_CAPABILITY_MEDIA_IMAGE_GENERATE])

        # 3. _parse_extra_references rejects role="identity", bad sha256, and empty bytes
        tok_img_r5, _ = self._register_star_plugin("ext_img_ref_r5", (EXTENSION_CAPABILITY_MEDIA_IMAGE_GENERATE,))
        auth_img_r5 = self._grant_window_caps("ext_img_ref_r5", tok_img_r5, [EXTENSION_CAPABILITY_MEDIA_IMAGE_GENERATE])
        self._attach_image_owner(default_first="online:official")
        import hashlib as _hashlib
        from astrbot_host.extension_bus import ExtensionAccountGrant

        good_bytes = b"\x89PNG\r\n\x1a\n1234"
        good_sha = _hashlib.sha256(good_bytes).hexdigest()
        for bad_ref in (
            {"role": "identity", "content": good_bytes, "sha256": good_sha},
            {"role": "scene", "content": good_bytes, "sha256": "0" * 64},
            {"role": "scene", "content": b"", "sha256": _hashlib.sha256(b"").hexdigest()},
        ):
            bad_res = await self.api.generate_role_image(
                "ext_img_ref_r5",
                tok_img_r5,
                {
                    "role_id": "role-alpha",
                    "scene_prompt": "ref validation test",
                    "preferred_route": "official",
                    "include_identity_refs": False,
                    "include_daily_outfit_ref": False,
                    "extra_references": [bad_ref],
                },
                **auth_img_r5,
            )
            self.assertFalse(bad_res["ok"], f"expected bad ref {bad_ref['role']} to be rejected")
            self.assertEqual(bad_res["error_code"], "invalid_image_reference")

    async def test_nonstar_authorized_scopes_no_cartesian_leak_and_ref_cap_and_sub_prune(self):
        """Verify atomic Non-Star authorized_scopes matching, MAX_REFERENCE_IMAGES cap, and unregister pruning:
        1) Non-Star vision.caption.ready & vision.caption.lookup honor host_grant.authorized_scopes
           atomically (zero Cartesian leak for [('u1','role-1',''), ('u2','role-2','')] on ('u1','role-2'));
        2) merged_refs honors MAX_REFERENCE_IMAGES (16) so 2 character refs + 8 extra_references attach all 10;
        3) Bulk unregister_extension prunes _cep_verified_vision_subs cleanly."""
        import hashlib as _hashlib
        from astrbot_host.extension_bus import ExtensionAccountGrant

        # 1. Cartesian cross-pair isolation via host_grant.authorized_scopes
        tok_pair = self.api.register_extension(
            "ext_pair_scoped_r6",
            capabilities=(EXTENSION_CAPABILITY_MEDIA_VISION_READ, EXTENSION_CAPABILITY_MEDIA_VISION_WRITE),
            authorized_accounts=("u1", "u2"),
            authorized_roles=("role-1", "role-2"),
            host_grant_authority=self.controller._cep_v2_grant_authority,
        )
        with self.api.extension_bus.extensions._lock:
            self.api.extension_bus.extensions._host_grants["ext_pair_scoped_r6"] = ExtensionAccountGrant(
                extension_id="ext_pair_scoped_r6",
                authorized_accounts=frozenset({"u1", "u2"}),
                authorized_roles=frozenset({"role-1", "role-2"}),
                authorized_windows=frozenset(),
                authorized_scopes=frozenset({("u1", "role-1", ""), ("u2", "role-2", "")}),
                granted_capabilities=None,
                granted_at=NOW,
            )

        pair_ready: list[dict] = []
        pair_lookup: list[dict] = []
        sub_tok_r6 = self.api.subscribe_event(
            "vision.caption.ready",
            lambda p: pair_ready.append(dict(p)),
            subscriber_id="ext_pair_scoped_r6:ready",
            owner_extension_id="ext_pair_scoped_r6",
            extension_token=tok_pair,
        )
        self.api.subscribe_event(
            "vision.caption.lookup",
            lambda q: (pair_lookup.append(dict(q)), {"found": True, "sha256": q.get("sha256"), "scope_key": q.get("scope_key"), "caption": "PAIR_HIT"})[1],
            subscriber_id="ext_pair_scoped_r6:lookup",
            owner_extension_id="ext_pair_scoped_r6",
            extension_token=tok_pair,
        )

        # Cross-pair (u1, role-2) MUST NOT deliver via publish_vision_caption OR direct emit_event OR lookup!
        cross_sha = "1" * 63 + "a"
        pub_cross = await self.api.publish_vision_caption(
            "host_r6_pub",
            "",
            {"image_sha256": cross_sha, "caption": "CROSS PAIR SECRET", "scope_key": "win-u1-r2"},
            user_id="u1",
            role_id="role-2",
            host_grant_authority=self.controller._cep_v2_grant_authority,
        )
        self.assertTrue(pub_cross["ok"], pub_cross)
        await self.api.emit_event(
            "vision.caption.ready",
            {"sha256": cross_sha, "scope_key": "win-u1-r2", "user_id": "u1", "role_id": "role-2", "caption": "DIRECT CROSS"},
        )
        self.assertEqual(pair_ready, [], "Cartesian cross-pair (u1, role-2) MUST NOT leak to [('u1','role-1'),('u2','role-2')]")

        look_cross = await self.api.lookup_vision_caption(
            "host_r6_look",
            "",
            {"image_sha256": "2" * 63 + "a", "scope_key": "win-u1-r2"},
            user_id="u1",
            role_id="role-2",
            host_grant_authority=self.controller._cep_v2_grant_authority,
        )
        self.assertFalse(look_cross["hit"])
        self.assertEqual(pair_lookup, [], "Cartesian cross-pair (u1, role-2) MUST NOT invoke lookup subscriber")

        # Exact authorized pair (u1, role-1) MUST deliver cleanly!
        ok_sha = "3" * 63 + "a"
        pub_match = await self.api.publish_vision_caption(
            "host_r6_pub",
            "",
            {"image_sha256": ok_sha, "caption": "MATCHED PAIR PHOTO", "scope_key": "win-u1-r1"},
            user_id="u1",
            role_id="role-1",
            host_grant_authority=self.controller._cep_v2_grant_authority,
        )
        self.assertTrue(pub_match["ok"], pub_match)
        self.assertEqual(len(pair_ready), 1)
        self.assertEqual(pair_ready[0]["caption"], "MATCHED PAIR PHOTO")

        # 3. Bulk unregister_extension prunes _cep_verified_vision_subs cleanly
        self.assertIn(sub_tok_r6, self.api._verified_vision_subs())
        self.assertTrue(self.api.unregister_extension("ext_pair_scoped_r6", extension_token=tok_pair))
        self.assertNotIn(sub_tok_r6, self.api._verified_vision_subs())

        # 2. merged_refs honors MAX_REFERENCE_IMAGES (16): 2 character refs + 8 extra refs = 10 attached!
        tok_img_r6, _ = self._register_star_plugin("ext_ref_cap_r6", (EXTENSION_CAPABILITY_MEDIA_IMAGE_GENERATE,))
        auth_img_r6 = self._grant_window_caps("ext_ref_cap_r6", tok_img_r6, [EXTENSION_CAPABILITY_MEDIA_IMAGE_GENERATE])
        _owner_r6, backend_r6 = self._attach_image_owner(default_first="online:official")
        eight_extras = []
        for idx in range(8):
            raw_b = _make_png(16, 16, (idx * 25, 40, 180))
            eight_extras.append({"role": "scene", "content": raw_b, "sha256": _hashlib.sha256(raw_b).hexdigest()})
        res_10 = await self.api.generate_role_image(
            "ext_ref_cap_r6",
            tok_img_r6,
            {
                "role_id": "role-alpha",
                "scene_prompt": "all 10 references attached",
                "preferred_route": "official",
                "include_identity_refs": True,
                "include_daily_outfit_ref": True,
                "extra_references": eight_extras,
            },
            **auth_img_r6,
        )
        self.assertTrue(res_10["ok"], res_10)
        self.assertEqual(len(res_10["refs_attached"]), 10, f"expected 2 char + 8 extra refs, got {res_10["refs_attached"]}")
        self.assertEqual(len(backend_r6.calls[-1]["reference_roles"]), 10)

    async def test_nonstar_vision_and_constraints_no_empty_wildcard_and_token_rotation(self):
        """Verify Non-Star vision AND constraints, strict scope-tuple matching, and token rotation revocation:
        1) Non-Star vision.caption.ready & vision.caption.lookup enforce ALL non-empty constraints with AND
           when authorized_windows is set alongside authorized_roles / authorized_accounts;
        2) authorized_scopes tuple matching NEVER treats omitted role_id/user_id as wildcard;
        3) Rotating extension_token immediately revokes existing Non-Star vision.caption.* subscriptions;
        4) WindowGrants.update canonicalizes media.image.generate -> image.generate before WINDOW_CAPABILITIES check."""
        from astrbot_host.extension_bus import ExtensionAccountGrant

        # 1. Flat grant with authorized_windows + authorized_roles + authorized_accounts: strict AND!
        tok_strict = self.api.register_extension(
            "ext_vis_strict_and_r7",
            capabilities=(EXTENSION_CAPABILITY_MEDIA_VISION_READ, EXTENSION_CAPABILITY_MEDIA_VISION_WRITE),
            authorized_accounts=("user-A",),
            authorized_roles=("role-A",),
            authorized_windows=("shared-scope-1",),
            host_grant_authority=self.controller._cep_v2_grant_authority,
        )
        strict_ready: list[dict] = []
        strict_lookup: list[dict] = []
        self.api.subscribe_event(
            "vision.caption.ready",
            lambda p: strict_ready.append(dict(p)),
            subscriber_id="ext_vis_strict_and_r7:ready",
            owner_extension_id="ext_vis_strict_and_r7",
            extension_token=tok_strict,
        )
        self.api.subscribe_event(
            "vision.caption.lookup",
            lambda q: (strict_lookup.append(dict(q)), {"found": True, "sha256": q.get("sha256"), "scope_key": "shared-scope-1", "caption": "STRICT_HIT"})[1],
            subscriber_id="ext_vis_strict_and_r7:lookup",
            owner_extension_id="ext_vis_strict_and_r7",
            extension_token=tok_strict,
        )

        # Wrong user/role OR omitted user/role on shared-scope-1 MUST NOT deliver or invoke lookup!
        for bad_u, bad_r, tag in (("user-B", "role-B", "wrong"), ("", "", "empty")):
            sha_bad = ("4" if tag == "wrong" else "5") * 63 + "b"
            await self.api.publish_vision_caption(
                "host_r7_pub",
                "",
                {"image_sha256": sha_bad, "caption": f"SECRET_{tag}", "scope_key": "shared-scope-1"},
                user_id=bad_u,
                role_id=bad_r,
                host_grant_authority=self.controller._cep_v2_grant_authority,
            )
            await self.api.emit_event(
                "vision.caption.ready",
                {"sha256": sha_bad, "scope_key": "shared-scope-1", "user_id": bad_u, "role_id": bad_r, "caption": f"DIRECT_{tag}"},
            )
            await self.api.lookup_vision_caption(
                "host_r7_look",
                "",
                {"image_sha256": ("6" if tag == "wrong" else "7") * 63 + "b", "scope_key": "shared-scope-1"},
                user_id=bad_u,
                role_id=bad_r,
                host_grant_authority=self.controller._cep_v2_grant_authority,
            )
        self.assertEqual(strict_ready, [], "shared window must NOT bypass authorized_accounts/authorized_roles")
        self.assertEqual(strict_lookup, [], "shared window lookup must NOT bypass authorized_accounts/authorized_roles")

        # Exact matching (user-A, role-A, shared-scope-1) delivers cleanly!
        await self.api.publish_vision_caption(
            "host_r7_pub",
            "",
            {"image_sha256": "8" * 63 + "b", "caption": "EXACT_AND_MATCH", "scope_key": "shared-scope-1"},
            user_id="user-A",
            role_id="role-A",
            host_grant_authority=self.controller._cep_v2_grant_authority,
        )
        self.assertEqual(len(strict_ready), 1)
        self.assertEqual(strict_ready[0]["caption"], "EXACT_AND_MATCH")

        # 2. authorized_scopes tuple with (u1, role-1, shared-scope-2): omitted role_id/user_id NEVER wildcards!
        tok_tuple = self.api.register_extension(
            "ext_vis_tuple_r7",
            capabilities=(EXTENSION_CAPABILITY_MEDIA_VISION_READ,),
            authorized_accounts=("u1",),
            authorized_roles=("role-1",),
            authorized_windows=("shared-scope-2",),
            host_grant_authority=self.controller._cep_v2_grant_authority,
        )
        with self.api.extension_bus.extensions._lock:
            self.api.extension_bus.extensions._host_grants["ext_vis_tuple_r7"] = ExtensionAccountGrant(
                extension_id="ext_vis_tuple_r7",
                authorized_accounts=frozenset({"u1"}),
                authorized_roles=frozenset({"role-1"}),
                authorized_windows=frozenset({"shared-scope-2"}),
                authorized_scopes=frozenset({("u1", "role-1", "shared-scope-2")}),
                granted_capabilities=None,
                granted_at=NOW,
            )
        tuple_ready: list[dict] = []
        self.api.subscribe_event(
            "vision.caption.ready",
            lambda p: tuple_ready.append(dict(p)),
            subscriber_id="ext_vis_tuple_r7:ready",
            owner_extension_id="ext_vis_tuple_r7",
            extension_token=tok_tuple,
        )
        for omit_u, omit_r, sh in (("u1", "", "9" * 63 + "c"), ("", "role-1", "a" * 63 + "c"), ("", "", "b" * 63 + "c")):
            await self.api.publish_vision_caption(
                "host_r7_pub",
                "",
                {"image_sha256": sh, "caption": "OMITTED_FIELD_LEAK", "scope_key": "shared-scope-2"},
                user_id=omit_u,
                role_id=omit_r,
                host_grant_authority=self.controller._cep_v2_grant_authority,
            )
        self.assertEqual(tuple_ready, [], "omitted role_id/user_id MUST NOT wildcard authorized_scopes tuple")

        # 3. Rotating extension_token IMMEDIATELY revokes Non-Star vision.caption.ready & vision.caption.lookup subs!
        tok_rot1 = self.api.register_extension(
            "ext_vis_rotate_r7",
            capabilities=(EXTENSION_CAPABILITY_MEDIA_VISION_READ, EXTENSION_CAPABILITY_MEDIA_VISION_WRITE),
            authorized_windows=("win-rot-r7",),
            host_grant_authority=self.controller._cep_v2_grant_authority,
        )
        rot_old_ready: list[dict] = []
        rot_old_lookup: list[dict] = []
        self.api.subscribe_event(
            "vision.caption.ready",
            lambda p: rot_old_ready.append(dict(p)),
            subscriber_id="ext_vis_rotate_r7:ready",
            owner_extension_id="ext_vis_rotate_r7",
            extension_token=tok_rot1,
        )
        self.api.subscribe_event(
            "vision.caption.lookup",
            lambda q: (rot_old_lookup.append(dict(q)), {"found": True, "sha256": q.get("sha256"), "scope_key": "win-rot-r7", "caption": "OLD_TOK"})[1],
            subscriber_id="ext_vis_rotate_r7:lookup",
            owner_extension_id="ext_vis_rotate_r7",
            extension_token=tok_rot1,
        )
        tok_rot2 = self.api.register_extension(
            "ext_vis_rotate_r7",
            capabilities=(EXTENSION_CAPABILITY_MEDIA_VISION_READ, EXTENSION_CAPABILITY_MEDIA_VISION_WRITE),
            extension_token=tok_rot1,
        )
        self.assertNotEqual(tok_rot2, tok_rot1)

        await self.api.publish_vision_caption(
            "host_r7_pub",
            "",
            {"image_sha256": "c" * 63 + "d", "caption": "AFTER_ROTATE", "scope_key": "win-rot-r7"},
            host_grant_authority=self.controller._cep_v2_grant_authority,
        )
        await self.api.emit_event(
            "vision.caption.ready",
            {"sha256": "c" * 63 + "d", "scope_key": "win-rot-r7", "caption": "DIRECT_AFTER_ROTATE"},
        )
        await self.api.lookup_vision_caption(
            "host_r7_look",
            "",
            {"image_sha256": "d" * 63 + "d", "scope_key": "win-rot-r7"},
            host_grant_authority=self.controller._cep_v2_grant_authority,
        )
        self.assertEqual(rot_old_ready, [], "rotated extension_token MUST immediately revoke old vision.caption.ready sub")
        self.assertEqual(rot_old_lookup, [], "rotated extension_token MUST immediately revoke old vision.caption.lookup sub")

        # Re-subscribing with tok_rot2 works cleanly!
        rot_new_ready: list[dict] = []
        self.api.subscribe_event(
            "vision.caption.ready",
            lambda p: rot_new_ready.append(dict(p)),
            subscriber_id="ext_vis_rotate_r7:ready_new",
            owner_extension_id="ext_vis_rotate_r7",
            extension_token=tok_rot2,
        )
        await self.api.publish_vision_caption(
            "host_r7_pub",
            "",
            {"image_sha256": "e" * 63 + "d", "caption": "NEW_TOK_OK", "scope_key": "win-rot-r7"},
            host_grant_authority=self.controller._cep_v2_grant_authority,
        )
        self.assertEqual(len(rot_new_ready), 1)
        self.assertEqual(rot_new_ready[0]["caption"], "NEW_TOK_OK")

        # 4. WindowGrants.update canonicalizes media.image.generate -> image.generate cleanly
        tok_alias_wg, _ = self._register_star_plugin("ext_wg_alias_r7", (EXTENSION_CAPABILITY_MEDIA_IMAGE_GENERATE,))
        self.assertTrue(tok_alias_wg)
        grants = WindowGrants(self.api)
        sel = {"target_id": self.target.target_id, "role_id": "role-alpha", "bot_id": self.target.bot_id}
        dash = grants.dashboard(sel)
        row = next(item for item in dash["extensions"] if item["extension_id"] == "ext_wg_alias_r7")
        updated = grants.update(
            sel,
            extension_id="ext_wg_alias_r7",
            capabilities=[EXTENSION_CAPABILITY_MEDIA_IMAGE_GENERATE],
            context_key=dash["context_key"],
            edit_token=row["edit_token"],
        )
        updated_row = next(item for item in updated["extensions"] if item["extension_id"] == "ext_wg_alias_r7")
        self.assertEqual(updated_row["granted"], ["image.generate"])

    async def test_write_only_dedupe_no_read_oracle_and_nonstar_inferred_user_role_delivery(self):
        """Verify write-only vision dedupe never leaks captions or poisons diagnostics, and Non-Star scope inference:
        1) Write-only vision extension (media.vision.write without media.vision.read) probing
           publish_vision_caption(overwrite=False) MUST NOT receive existing caption/tags/asset_id/source_model
           and MUST NOT record a spurious needs_authorization diagnostic when declaring both write+read;
        2) Non-Star _authorize_capability infers single unambiguous user_id/role_id when target hints
           are omitted so identically granted Non-Star vision.caption.ready & vision.caption.lookup
           subscribers actually receive events."""
        # 1a. Seed a private window caption via host authority
        secret_sha = "7" * 62 + "ab"
        seed = await self.api.publish_vision_caption(
            "host_r8_seed",
            "",
            {
                "image_sha256": secret_sha,
                "scope_key": self.context.key,
                "caption": "PRIVATE DIARY SCREENSHOT SECRET",
                "tags": ["diary", "private"],
                "asset_id": "asset-secret-r8",
                "source_model": "secret-vlm-r8",
            },
            host_grant_authority=self.controller._cep_v2_grant_authority,
        )
        self.assertTrue(seed["ok"], seed)

        # 1b. Star write-only extension (granted ONLY media.vision.write, NOT media.vision.read) probes dedupe!
        tok_star_wo, _ = self._register_star_plugin(
            "ext_star_write_only_r8",
            (EXTENSION_CAPABILITY_MEDIA_VISION_WRITE,),
        )
        self._grant_window_caps("ext_star_write_only_r8", tok_star_wo, [EXTENSION_CAPABILITY_MEDIA_VISION_WRITE])
        probe_star = await self.api.publish_vision_caption(
            "ext_star_write_only_r8",
            tok_star_wo,
            {"image_sha256": secret_sha, "scope_key": self.context.key, "caption": "probe"},
        )
        self.assertTrue(probe_star["ok"], probe_star)
        self.assertTrue(probe_star["deduped"])
        self.assertTrue(probe_star["deduplicated"])
        self.assertFalse(probe_star["stored"])
        self.assertNotIn("result", probe_star, "write-only Star caller MUST NOT read existing caption via dedupe")
        self.assertNotIn("PRIVATE DIARY SCREENSHOT SECRET", str(probe_star))

        # 1b-2. Star plugin declaring BOTH write+read but granted ONLY write: dedupe MUST NOT leak result
        #       AND MUST NOT record a spurious needs_authorization diagnostic for media.vision.read!
        tok_star_decl_both, _ = self._register_star_plugin(
            "ext_star_decl_both_granted_write",
            (EXTENSION_CAPABILITY_MEDIA_VISION_WRITE, EXTENSION_CAPABILITY_MEDIA_VISION_READ),
        )
        self._grant_window_caps(
            "ext_star_decl_both_granted_write",
            tok_star_decl_both,
            [EXTENSION_CAPABILITY_MEDIA_VISION_WRITE],
        )
        probe_star_both = await self.api.publish_vision_caption(
            "ext_star_decl_both_granted_write",
            tok_star_decl_both,
            {"image_sha256": secret_sha, "scope_key": self.context.key, "caption": "probe"},
        )
        self.assertTrue(probe_star_both["ok"], probe_star_both)
        self.assertTrue(probe_star_both["deduped"])
        self.assertFalse(probe_star_both["stored"])
        self.assertNotIn("result", probe_star_both)
        diag_after_dedupe = self.api.get_extension_diagnostics_summary("ext_star_decl_both_granted_write")
        self.assertTrue(diag_after_dedupe["extensions"], diag_after_dedupe)
        diag_item = diag_after_dedupe["extensions"][0]
        self.assertEqual(
            diag_item["status"],
            "ready",
            f"Optional dedupe read-privilege probe must not poison diagnostics: {diag_item}",
        )
        self.assertEqual(diag_item.get("issues") or [], [], diag_item)

        # 1c. Non-Star write-only extension also gets zero caption leak!
        tok_ns_wo = self.api.register_extension(
            "ext_ns_write_only_r8",
            capabilities=(EXTENSION_CAPABILITY_MEDIA_VISION_WRITE,),
            authorized_accounts=("u-wo-r8",),
            authorized_windows=("win-wo-r8",),
            host_grant_authority=self.controller._cep_v2_grant_authority,
        )
        ns_secret_sha = "8" * 62 + "ab"
        await self.api.publish_vision_caption(
            "host_r8_seed",
            "",
            {"image_sha256": ns_secret_sha, "scope_key": "win-wo-r8", "caption": "NS SECRET CAPTION"},
            user_id="u-wo-r8",
            host_grant_authority=self.controller._cep_v2_grant_authority,
        )
        probe_ns = await self.api.publish_vision_caption(
            "ext_ns_write_only_r8",
            tok_ns_wo,
            {"image_sha256": ns_secret_sha, "scope_key": "win-wo-r8", "caption": "probe"},
        )
        self.assertTrue(probe_ns["ok"], probe_ns)
        self.assertTrue(probe_ns["deduplicated"])
        self.assertFalse(probe_ns["stored"])
        self.assertNotIn("result", probe_ns, "write-only Non-Star caller MUST NOT read existing caption via dedupe")
        self.assertNotIn("NS SECRET CAPTION", str(probe_ns))

        # 2. Identically granted Non-Star extensions (with authorized_accounts + authorized_roles + authorized_windows):
        #    publish_vision_caption & lookup_vision_caption WITHOUT explicit user_id/role_id kwargs MUST deliver!
        tok_ns_pub = self.api.register_extension(
            "ext_ns_pub_infer_r8",
            capabilities=(EXTENSION_CAPABILITY_MEDIA_VISION_READ, EXTENSION_CAPABILITY_MEDIA_VISION_WRITE),
            authorized_accounts=("u-ns-r8",),
            authorized_roles=("r-ns-r8",),
            authorized_windows=("win-ns-r8",),
            host_grant_authority=self.controller._cep_v2_grant_authority,
        )
        tok_ns_sub = self.api.register_extension(
            "ext_ns_sub_infer_r8",
            capabilities=(EXTENSION_CAPABILITY_MEDIA_VISION_READ, EXTENSION_CAPABILITY_MEDIA_VISION_WRITE),
            authorized_accounts=("u-ns-r8",),
            authorized_roles=("r-ns-r8",),
            authorized_windows=("win-ns-r8",),
            host_grant_authority=self.controller._cep_v2_grant_authority,
        )
        got_ready_ns: list[dict] = []
        bus_lookup_sha = "9" * 62 + "cd"
        self.api.subscribe_event(
            "vision.caption.ready",
            lambda p: got_ready_ns.append(dict(p)),
            subscriber_id="ext_ns_sub_infer_r8:ready",
            owner_extension_id="ext_ns_sub_infer_r8",
            extension_token=tok_ns_sub,
        )
        self.api.subscribe_event(
            "vision.caption.lookup",
            lambda q: (
                {
                    "found": True,
                    "sha256": bus_lookup_sha,
                    "scope_key": "win-ns-r8",
                    "caption": "NONSTAR_BUS_LOOKUP_HIT",
                    "caption_status": "ready",
                }
                if q.get("sha256") == bus_lookup_sha
                else {"found": False}
            ),
            subscriber_id="ext_ns_sub_infer_r8:lookup",
            owner_extension_id="ext_ns_sub_infer_r8",
            extension_token=tok_ns_sub,
        )

        # Publish WITHOUT user_id/role_id kwargs -> infers u-ns-r8 / r-ns-r8 and delivers to Non-Star subscriber!
        pub_infer = await self.api.publish_vision_caption(
            "ext_ns_pub_infer_r8",
            tok_ns_pub,
            {"image_sha256": "a" * 62 + "cd", "scope_key": "win-ns-r8", "caption": "NONSTAR_INFERRED_DELIVERY"},
        )
        self.assertTrue(pub_infer["ok"], pub_infer)
        self.assertEqual(len(got_ready_ns), 1, "identically granted Non-Star subscriber must receive inferred event")
        self.assertEqual(got_ready_ns[0]["caption"], "NONSTAR_INFERRED_DELIVERY")
        self.assertEqual(got_ready_ns[0]["user_id"], "u-ns-r8")
        self.assertEqual(got_ready_ns[0]["role_id"], "r-ns-r8")

        # Lookup WITHOUT user_id/role_id kwargs -> invokes Non-Star lookup subscriber cleanly!
        look_infer = await self.api.lookup_vision_caption(
            "ext_ns_pub_infer_r8",
            tok_ns_pub,
            {"image_sha256": bus_lookup_sha, "scope_key": "win-ns-r8"},
        )
        self.assertTrue(look_infer["hit"], "identically granted Non-Star lookup subscriber must be invoked")
        self.assertEqual(look_infer["caption"], "NONSTAR_BUS_LOOKUP_HIT")

    async def test_decision_images_security_boundary_multi_image_sha_isolation_clear_caches_and_pure_dict_contract(self):
        """Verify:
        1) decision.infer strictly blocks remote/local URLs (SSRF), non-image blocks (audio/video/document/SVG),
           oversized base64 payloads (>6 MiB single / >16 MiB total), and pixel decompression bombs (>16 MP)
           before touching Laya/AstrBot providers or PIL RGB buffers;
        2) Multi-image PrivateImageNarrationService.summarize() does NOT misattribute a combined caption to
           individual image sha256 keys, cache hits re-index new single-image message_ids, and
           CompanionApplication.clear_caches() clears narration.window_captions;
        3) All 5 public UnifiedCompanionExtensionAPI PR-2 methods return pure JSON-serializable dicts."""
        import struct
        from dataclasses import dataclass as _dc
        from datetime import datetime, timezone
        from types import SimpleNamespace as NS

        from companion_v2.conversation.media.image_narration import (
            KIND as NAR_KIND,
            PrivateImageNarrationService,
        )
        from companion_v2.host.application import CompanionApplication

        # 1. Security / Input boundary on decision.infer images
        tok_sec, _ = self._register_star_plugin("ext_dec_sec_boundary", (EXTENSION_CAPABILITY_DECISION_INFER,))
        self._grant_window_caps("ext_dec_sec_boundary", tok_sec, [EXTENSION_CAPABILITY_DECISION_INFER])
        provider_calls: list[dict[str, Any]] = []

        class _SpyDecisionService:
            def status(self):
                return {"enabled": True, "endpoint_configured": True, "mode": "gemini_decision", "model": "gd2"}

            def breaker_state(self, lane=None):
                return {"state": "closed"}

            async def classify_questions(self, state, questions, **kwargs):
                provider_calls.append({"state": state, "images": kwargs.get("images")})
                return {
                    "status": "ok",
                    "mode": "gemini_decision",
                    "model": "gd2",
                    "answers": {"safe_head": {"value": True, "confidence": 0.9}},
                }

        self.controller._laya_decision_port = LayaDecisionPort(lambda: _SpyDecisionService())
        valid_png_bytes = _make_png(width=16, height=16)
        valid_png_b64 = base64.b64encode(valid_png_bytes).decode("ascii")
        # Crafted PNG header declaring 10000x10000 = 100,000,000 pixels (> 16 MP decompression bomb ceiling)
        bomb_png = b"\x89PNG\r\n\x1a\n" + struct.pack(">I", 13) + b"IHDR" + struct.pack(">IIBBBBB", 10000, 10000, 8, 2, 0, 0, 0) + b"\x00\x00\x00\x00"
        bomb_png_uri = f"data:image/png;base64,{base64.b64encode(bomb_png).decode('ascii')}"
        svg_uri = f"data:image/svg+xml;base64,{base64.b64encode(b'<svg xmlns=\"http://www.w3.org/2000/svg\"></svg>').decode('ascii')}"
        oversized_single_b64 = base64.b64encode(valid_png_bytes + (b"\x00" * (6 * 1024 * 1024 + 64))).decode("ascii")
        chunk_5_8_mib_b64 = base64.b64encode(valid_png_bytes + (b"\x00" * (5_800_000))).decode("ascii")

        adversarial_image_lists = [
            ["http://169.254.169.254/latest/meta-data/"],
            ["https://127.0.0.1:8080/internal"],
            ["file:///etc/passwd"],
            [{"uri": "http://127.0.0.1:8080/admin", "mime_type": "image/png"}],
            [{"type": "image_url", "image_url": {"url": "http://169.254.169.254/secret"}}],
            [{"type": "audio", "mime_type": "audio/mpeg", "data": valid_png_b64}],
            [{"type": "video", "mime_type": "video/mp4", "data": valid_png_b64}],
            [{"type": "document", "mime_type": "application/pdf", "data": valid_png_b64}],
            [svg_uri],
            [f"data:image/png;base64,{oversized_single_b64}"],
            [
                f"data:image/png;base64,{chunk_5_8_mib_b64}",
                f"data:image/png;base64,{chunk_5_8_mib_b64}",
                f"data:image/png;base64,{chunk_5_8_mib_b64}",
            ],
            [bomb_png_uri],
            [{"mime_type": "image/png", "base64": "not-valid-base64!!!"}],
        ]
        for bad_images in adversarial_image_lists:
            bad_res = await self.api.decision_infer(
                "ext_dec_sec_boundary",
                tok_sec,
                {"head_id": "safe_head", "prompt": "check", "images": bad_images},
            )
            self.assertIsInstance(bad_res, dict)
            json.dumps(bad_res, ensure_ascii=False)
            self.assertFalse(bad_res["ok"], f"Adversarial image payload must be rejected: {bad_images[0]!r:.80}")
            self.assertEqual(bad_res["error_code"], ERROR_INVALID_REQUEST)
        self.assertEqual(len(provider_calls), 0, "Rejected adversarial images must never invoke Laya/AstrBot provider")

        # Valid bounded inline base64 dict with resolution succeeds and returns pure JSON-serializable dict
        good_dec = await self.api.decision_infer(
            "ext_dec_sec_boundary",
            tok_sec,
            {
                "head_id": "safe_head",
                "prompt": "check safe inline image",
                "images": [{"mime_type": "image/png", "base64": valid_png_b64, "resolution": "low"}],
            },
        )
        self.assertIsInstance(good_dec, dict)
        json.dumps(good_dec, ensure_ascii=False)
        self.assertTrue(good_dec["ok"], good_dec)
        self.assertEqual(len(provider_calls), 1)
        self.assertEqual(provider_calls[0]["images"][0]["mime_type"], "image/png")
        self.assertEqual(provider_calls[0]["images"][0]["resolution"], "low")

        # 2. Multi-image sha256 isolation + cache-hit message_id re-index + clear_caches()
        @_dc(frozen=True)
        class _NarRef:
            ref: str

        @_dc(frozen=True)
        class _NarDesc:
            content_hash: str

        sha_multi_a = "c" * 64
        sha_multi_b = "d" * 64
        sha_single = "e" * 64
        img_a = NS(descriptor=_NarDesc(content_hash=sha_multi_a), parent=_NarRef(ref="msg-multi-1"), source=_NarRef(ref="src-a"), evidence_images=())
        img_b = NS(descriptor=_NarDesc(content_hash=sha_multi_b), parent=_NarRef(ref="msg-multi-1"), source=_NarRef(ref="src-b"), evidence_images=())
        img_single_1 = NS(descriptor=_NarDesc(content_hash=sha_single), parent=_NarRef(ref="msg-single-1"), source=_NarRef(ref="src-s1"), evidence_images=())
        img_single_2 = NS(descriptor=_NarDesc(content_hash=sha_single), parent=_NarRef(ref="msg-single-2"), source=_NarRef(ref="src-s2"), evidence_images=())

        nar_svc = PrivateImageNarrationService(self.runtime)
        active_images_box = {"images": (img_a, img_b), "text": "合写多图转述：左图猫咪与右图咖啡"}

        class _MultiNarRunner:
            async def run(self, ctx, task_id):
                nar_svc.results[task_id] = active_images_box["text"]
                return NS(failure=None, unwrap=lambda: NS(stop_code=None))

        nar_svc.app = NS(
            messages=NS(request=lambda _run, include_tools=False: NS(
                images=active_images_box["images"],
                role_instruction="role-prompt",
                materials=(),
            )),
        )
        nar_svc.tasks = NS(
            now=lambda: datetime(2026, 12, 27, 13, 0, tzinfo=timezone.utc),
            submit=lambda _spec: NS(is_success=True, unwrap=lambda: None, failure=None),
        )
        nar_svc.gateway = NS(
            router=NS(
                profiles={NAR_KIND: NS()},
                selected_route=lambda ctx, kind, req, at=None: (
                    ("vision-provider", "vision-m", (NS(capabilities=("text", "image")),))
                    if kind == NAR_KIND
                    else ("reply-provider", "reply-m", (NS(capabilities=("text",)),))
                ),
            ),
            role_reference=NS(instruction=lambda _ctx, _at: "ref-v1"),
        )
        nar_svc.runner = _MultiNarRunner()
        nar_svc._eligible_images = lambda _req: active_images_box["images"]
        nar_svc._user_messages = lambda _req: ()
        nar_svc._route_signature = lambda _ctx: "route-sig-multi"
        nar_svc._manifest = lambda imgs: f"manifest-{len(imgs)}-{imgs[0].descriptor.content_hash[:8]}"

        parent_run = NS(task=NS(spec=NS(context=self.context)))
        nar_cfg = {
            "enable_private_image_self_recognition": True,
            "enable_private_image_vision_cache": True,
            "private_image_vision_cache_max_items": 50,
            "private_image_vision_wait_seconds": 8,
        }
        await nar_svc.summarize(parent_run, "batch-multi", nar_cfg)
        self.application.image_narration = nar_svc

        tok_vis, _ = self._register_star_plugin("ext_vis_multi_check", (EXTENSION_CAPABILITY_MEDIA_VISION_READ, EXTENSION_CAPABILITY_MEDIA_VISION_WRITE))
        auth_vis = self._grant_window_caps("ext_vis_multi_check", tok_vis, [EXTENSION_CAPABILITY_MEDIA_VISION_READ, EXTENSION_CAPABILITY_MEDIA_VISION_WRITE])

        # Multi-image turn MUST NOT pollute per-image sha256 lookups
        miss_a = await self.api.lookup_vision_caption("ext_vis_multi_check", tok_vis, {"image_sha256": sha_multi_a}, **auth_vis)
        miss_b = await self.api.lookup_vision_caption("ext_vis_multi_check", tok_vis, {"image_sha256": sha_multi_b}, **auth_vis)
        self.assertIsInstance(miss_a, dict)
        json.dumps(miss_a, ensure_ascii=False)
        self.assertFalse(miss_a["hit"], "Multi-image turn must not index individual sha256 A")
        self.assertFalse(miss_b["hit"], "Multi-image turn must not index individual sha256 B")
        mixed = await self.api.lookup_vision_caption(
            "ext_vis_multi_check", tok_vis, {"image_sha256": sha_multi_a, "message_id": "msg-multi-1"}, **auth_vis,
        )
        self.assertFalse(mixed["hit"], "A turn caption must not stand in for one of its images")
        # Turn-level message_id lookup still resolves the combined narration cleanly
        hit_msg_multi = await self.api.lookup_vision_caption("ext_vis_multi_check", tok_vis, {"message_id": "msg-multi-1"}, **auth_vis)
        self.assertTrue(hit_msg_multi["hit"], hit_msg_multi)
        self.assertEqual(hit_msg_multi["caption"], "合写多图转述：左图猫咪与右图咖啡")

        # Single-image turn DOES index sha256, and cache-hit resend indexes the new message_id
        active_images_box["images"] = (img_single_1,)
        active_images_box["text"] = "单图转述：窗边的一杯拿铁。"
        await nar_svc.summarize(parent_run, "batch-single-1", nar_cfg)
        hit_single = await self.api.lookup_vision_caption("ext_vis_multi_check", tok_vis, {"image_sha256": sha_single}, **auth_vis)
        self.assertTrue(hit_single["hit"], hit_single)
        self.assertEqual(hit_single["caption"], "单图转述：窗边的一杯拿铁。")

        # Resent identical single image hits nar_svc.cache and records msg-single-2
        active_images_box["images"] = (img_single_2,)
        await nar_svc.summarize(parent_run, "batch-single-2", nar_cfg)
        hit_resend = await self.api.lookup_vision_caption("ext_vis_multi_check", tok_vis, {"message_id": "msg-single-2"}, **auth_vis)
        self.assertTrue(hit_resend["hit"], hit_resend)

        # CompanionApplication.clear_caches() MUST clear narration.window_captions too!
        app_stub = NS(image_narration=nar_svc, diagnostics=NS(_reports={"r": 1}))
        cleared = CompanionApplication.clear_caches(app_stub)
        self.assertGreater(cleared.get("image_narration_window_captions", 0), 0)
        self.assertEqual(len(nar_svc.window_captions), 0)
        after_clear = await self.api.lookup_vision_caption("ext_vis_multi_check", tok_vis, {"image_sha256": sha_single}, **auth_vis)
        self.assertFalse(after_clear["hit"], "clear_caches() must purge narration.window_captions")

        # 3. Verify all 5 public PR-2 API methods return pure JSON-serializable dicts
        pub_res = await self.api.publish_vision_caption(
            "ext_vis_multi_check",
            tok_vis,
            {"image_sha256": "f" * 64, "caption": "pure dict check"},
            **auth_vis,
        )
        tok_img, _ = self._register_star_plugin("ext_img_dict_check", (EXTENSION_CAPABILITY_MEDIA_IMAGE_GENERATE,))
        auth_img = self._grant_window_caps("ext_img_dict_check", tok_img, [EXTENSION_CAPABILITY_MEDIA_IMAGE_GENERATE])
        self._attach_image_owner()
        routes_res = self.api.list_image_routes("ext_img_dict_check", tok_img, **auth_img)
        gen_res = await self.api.generate_role_image("ext_img_dict_check", tok_img, {"prompt": "sunny desk"}, **auth_img)
        for label, payload in (
            ("decision_infer", good_dec),
            ("lookup_vision_caption", hit_single),
            ("publish_vision_caption", pub_res),
            ("generate_role_image", gen_res),
            ("list_image_routes", routes_res),
        ):
            self.assertIsInstance(payload, dict, f"{label} must return a plain dict")
            json.dumps(payload, ensure_ascii=False)
        # Fresh publish_vision_caption includes stored=True & deduplicated=False consistently
        self.assertTrue(pub_res.get("stored"), pub_res)
        self.assertIs(pub_res.get("deduplicated"), False, pub_res)

        # 4. DecisionInferRequest.json_schema bounds (>32 KiB or >64 properties rejected fail-closed)
        oversized_schema = {"type": "object", "description": "x" * 34_000}
        res_big_schema = await self.api.decision_infer(
            "ext_dec_sec_boundary",
            tok_sec,
            {"head_id": "safe_head", "prompt": "check", "json_schema": oversized_schema},
        )
        self.assertFalse(res_big_schema["ok"])
        self.assertEqual(res_big_schema["error_code"], ERROR_INVALID_REQUEST)
        too_many_props_schema = {
            "type": "object",
            "properties": {f"field_{i}": {"type": "boolean"} for i in range(65)},
        }
        res_many_props = await self.api.decision_infer(
            "ext_dec_sec_boundary",
            tok_sec,
            {"head_id": "safe_head", "prompt": "check", "json_schema": too_many_props_schema},
        )
        self.assertFalse(res_many_props["ok"])
        self.assertEqual(res_many_props["error_code"], ERROR_INVALID_REQUEST)

        # 5. Extra reference roles strictly aligned with real NativeImageOwner / ReferenceImage.metadata()
        from astrbot_host.native_extensions.image_native.types import _VALID_REFERENCE_ROLES
        from astrbot_host.cep_capabilities_bridge import CepCapabilitiesBridge

        png_ref = _make_png(width=24, height=24)
        png_sha = hashlib.sha256(png_ref).hexdigest()
        # Roles rejected by NativeImageOwner (prop, composition, character, identity, edit_mask) MUST fail closed
        for unsupported_role in ("prop", "composition", "character", "identity", "edit_mask"):
            bad_role_res = await self.api.generate_role_image(
                "ext_img_dict_check",
                tok_img,
                {
                    "role_id": "role-alpha",
                    "scene_prompt": "test unsupported role",
                    "preferred_route": "official",
                    "extra_references": [{"content": png_ref, "sha256": png_sha, "role": unsupported_role}],
                },
                **auth_img,
            )
            self.assertFalse(bad_role_res["ok"], f"Role '{unsupported_role}' must be rejected")
            self.assertEqual(bad_role_res["error_code"], "invalid_image_reference")
        # Every supported extra reference role passes real ReferenceImage.metadata() and NativeImageOwner!
        for valid_role in ("scene", "style", "outfit", "pose", "background", "co_character", "continuity", "edit_source"):
            self.assertIn(valid_role, _VALID_REFERENCE_ROLES)
            parsed_refs, parsed_tags = CepCapabilitiesBridge._parse_extra_references(
                [{"content": png_ref, "sha256": png_sha, "role": valid_role}]
            )
            self.assertEqual(parsed_tags, (f"extra:{valid_role}",))
            meta = parsed_refs[0].metadata()
            self.assertEqual(meta["role"], valid_role)
            self.assertEqual(meta["sha256"], png_sha)

        # 6. Daily ImageQuotaGate enforcement & accounting (zero limit & N=1 cap cannot be bypassed by extensions!)
        from companion_v2.configuration.models import ConfigLayer, ConfigTarget
        from companion_v2.conversation.media.quota import GROUP as QUOTA_GROUP, QUOTA_FIELDS, ImageQuotaGate

        quota_now = datetime(2026, 12, 27, 14, 0, tzinfo=timezone.utc)
        quota_gate = ImageQuotaGate(NS(runtime=self.runtime, timezone_name="UTC"))
        self.application.messages = NS(image_quota=quota_gate)
        self.application.tasks = NS(now=lambda: quota_now)
        quota_target = ConfigTarget(
            self.context.scope.installation_id,
            ConfigLayer.INSTALLATION,
        )
        # 6a. Limit=0 -> immediately closed!
        w0 = quota_gate.owner.write(
            quota_target,
            QUOTA_FIELDS,
            changes={
                f"{QUOTA_GROUP}.private_owner_max_daily": 0,
                f"{QUOTA_GROUP}.private_friend_max_daily": 0,
            },
            reset=(),
            expected_revision=0,
            observed_at=quota_now,
        )
        closed_res = await self.api.generate_role_image(
            "ext_img_dict_check",
            tok_img,
            {"role_id": "role-alpha", "scene_prompt": "blocked by zero quota", "preferred_route": "official"},
            **auth_img,
        )
        self.assertFalse(closed_res["ok"], closed_res)
        self.assertEqual(closed_res["error_code"], "image_quota_closed")

        # 6b. Limit=1 -> 1st generation succeeds and is accounted; idempotent replay of the SAME
        #     (request_id, attempt) succeeds WITHOUT double-charging or being blocked at limit;
        #     a NEW request_id is rejected as exhausted!
        w1 = quota_gate.owner.write(
            quota_target,
            QUOTA_FIELDS,
            changes={
                f"{QUOTA_GROUP}.private_owner_max_daily": 1,
                f"{QUOTA_GROUP}.private_friend_max_daily": 1,
            },
            reset=(),
            expected_revision=w0.revision,
            observed_at=quota_now,
        )
        first_ok = await self.api.generate_role_image(
            "ext_img_dict_check",
            tok_img,
            {
                "role_id": "role-alpha",
                "scene_prompt": "first allowed image",
                "preferred_route": "official",
                "request_id": "idem-quota-req-1",
                "attempt": 1,
            },
            **auth_img,
        )
        self.assertTrue(first_ok["ok"], first_ok)
        replay_ok = await self.api.generate_role_image(
            "ext_img_dict_check",
            tok_img,
            {
                "role_id": "role-alpha",
                "scene_prompt": "first allowed image",
                "preferred_route": "official",
                "request_id": "idem-quota-req-1",
                "attempt": 1,
            },
            **auth_img,
        )
        self.assertTrue(replay_ok["ok"], f"Idempotent replay at daily limit must succeed: {replay_ok}")
        self.assertEqual(replay_ok["artifact_id"], first_ok["artifact_id"])
        second_blocked = await self.api.generate_role_image(
            "ext_img_dict_check",
            tok_img,
            {
                "role_id": "role-alpha",
                "scene_prompt": "second exceeds daily cap",
                "preferred_route": "official",
                "request_id": "idem-quota-req-2",
                "attempt": 1,
            },
            **auth_img,
        )
        self.assertFalse(second_blocked["ok"], second_blocked)
        self.assertEqual(second_blocked["error_code"], "image_quota_exhausted")

        # 6c. state == "unknown" (post-dispatch unconfirmed error) MUST NOT refund the reserved quota slot!
        quota_gate.owner.write(
            quota_target,
            QUOTA_FIELDS,
            changes={
                f"{QUOTA_GROUP}.private_owner_max_daily": 2,
                f"{QUOTA_GROUP}.private_friend_max_daily": 2,
            },
            reset=(),
            expected_revision=w1.revision,
            observed_at=quota_now,
        )
        unknown_owner, _ = self._attach_image_owner(default_first="online:official")
        orig_backend_exec = unknown_owner.backend.execute

        async def _fail_unknown_after_dispatch(inv, refs, dispatch):
            await dispatch()
            raise NativeImageError("provider_timeout_unconfirmed", unconfirmed=True)

        unknown_owner.backend.execute = _fail_unknown_after_dispatch
        unknown_res = await self.api.generate_role_image(
            "ext_img_dict_check",
            tok_img,
            {
                "role_id": "role-alpha",
                "scene_prompt": "unconfirmed timeout image",
                "preferred_route": "official",
                "request_id": "unknown-quota-req-1",
            },
            **auth_img,
        )
        self.assertFalse(unknown_res["ok"], unknown_res)
        self.assertEqual(unknown_res["status"], "unknown")
        self.assertEqual(unknown_res["error_code"], "provider_timeout_unconfirmed")
        # Limit=2 is now consumed (1 succeeded + 1 unknown) -> next fresh call MUST be exhausted!
        unknown_owner.backend.execute = orig_backend_exec
        third_after_unknown = await self.api.generate_role_image(
            "ext_img_dict_check",
            tok_img,
            {
                "role_id": "role-alpha",
                "scene_prompt": "must not bypass unknown slot",
                "preferred_route": "official",
                "request_id": "unknown-quota-req-2",
            },
            **auth_img,
        )
        self.assertFalse(third_after_unknown["ok"], third_after_unknown)
        self.assertEqual(third_after_unknown["error_code"], "image_quota_exhausted")

        # 7. Conflicting scope_key != group_id rejected fail-closed across lookup, publish, AND vision.caption.ready!
        tok_scope_a = self.api.register_extension(
            "ext_scope_mismatch_a",
            capabilities=(EXTENSION_CAPABILITY_MEDIA_VISION_READ, EXTENSION_CAPABILITY_MEDIA_VISION_WRITE),
            authorized_windows=("win-scope-a",),
            host_grant_authority=self.controller._cep_v2_grant_authority,
        )
        tok_scope_b = self.api.register_extension(
            "ext_scope_mismatch_b",
            capabilities=(EXTENSION_CAPABILITY_MEDIA_VISION_READ,),
            authorized_windows=("grp-scope-b",),
            host_grant_authority=self.controller._cep_v2_grant_authority,
        )
        foreign_b_events: list[dict] = []
        self.api.subscribe_event(
            "vision.caption.ready",
            lambda p: foreign_b_events.append(dict(p)),
            subscriber_id="ext_scope_mismatch_b:ready",
            owner_extension_id="ext_scope_mismatch_b",
            extension_token=tok_scope_b,
        )
        mismatch_look = await self.api.lookup_vision_caption(
            "ext_scope_mismatch_a",
            tok_scope_a,
            {"image_sha256": "1" * 64, "scope_key": "win-scope-a", "group_id": "grp-scope-b"},
        )
        self.assertFalse(mismatch_look["hit"])
        self.assertEqual(mismatch_look["error_code"], ERROR_INVALID_REQUEST)
        mismatch_pub = await self.api.publish_vision_caption(
            "ext_scope_mismatch_a",
            tok_scope_a,
            {"image_sha256": "1" * 64, "scope_key": "win-scope-a", "group_id": "grp-scope-b", "caption": "leak"},
        )
        self.assertFalse(mismatch_pub["ok"])
        self.assertEqual(mismatch_pub["error_code"], ERROR_INVALID_REQUEST)
        # Direct raw bus event carrying conflicting scope_key != group_id MUST NOT match foreign subscriber B!
        await self.api.emit_event(
            "vision.caption.ready",
            {"scope_key": "win-scope-a", "group_id": "grp-scope-b", "caption": "raw mismatch"},
        )
        self.assertEqual(foreign_b_events, [], "Conflicting scope_key/group_id must never match foreign Non-Star subscriber")
        # Matching single-scope event DOES deliver to subscriber B (proving subscription is live)
        await self.api.emit_event(
            "vision.caption.ready",
            {"scope_key": "grp-scope-b", "group_id": "grp-scope-b", "caption": "matched ok"},
        )
        self.assertEqual(len(foreign_b_events), 1)
        self.assertEqual(foreign_b_events[0]["caption"], "matched ok")
