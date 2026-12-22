"""Unit and integration tests for co_character references and subject_label binding."""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
import hashlib
from io import BytesIO
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock, patch

from PIL import Image

from tests import astrbot_data_root  # noqa: F401
from astrbot_host.core_reply_image_prompt import (
    _identity_reference_guidance_static,
    resolve_identity_reference_call,
)
from astrbot_host.native_extensions.image_native.adapter import NativeImageProvider, REFERENCE_ROLES
from astrbot_host.native_extensions.image_native.backends import _REFERENCE_ROLE_PRIORITY
from astrbot_host.native_extensions.image_native.image_preparation_task import (
    REFERENCE_ROLES as PREP_REFERENCE_ROLES,
)
from astrbot_host.native_extensions.image_native.output_routing import (
    OnlineImageBackend,
    _CO_CHARACTER_LOCKED_OUTFIT_INSTRUCTION,
    _REFERENCE_ROLE_INSTRUCTIONS,
    _prompt_with_reference_roles,
)
from astrbot_host.native_extensions.image_native.owner import NativeImageOwner
from astrbot_host.native_extensions.image_native.references import EDIT_REFERENCE_ROLES
from astrbot_host.native_extensions.image_native.types import (
    BackendResult,
    ImageInvocation,
    MAX_SUBJECT_LABEL,
    NativeImageError,
    ReferenceImage,
    ReferenceOffer,
    document,
    fingerprint,
)
from astrbot_host.native_extensions.images import (
    IMAGE_REFERENCE_ROLES,
    ImageReferenceLease,
    _role_reference_subject_label,
)
from companion_v2.execution.models import TaskContext, TaskError
from companion_v2.foundation.refs import (
    AudienceRef,
    ScopeKind,
    ScopeRef,
    SubjectKind,
    SubjectRef,
)
from companion_v2.identity_policy.models import AuthenticatedHostPrincipal, ResolvedIdentity, RoleBinding
from companion_v2.references.daily_outfit import DailyOutfitPhotos
from companion_v2.references.management import IMAGE_ROLES
from companion_v2.references.models import (
    ContentDigest,
    ReferenceAsset,
    ReferenceKind,
    ReferenceRole,
    ReferenceSource,
)
from companion_v2.references.prompts import IMAGE_REFERENCE_INSTRUCTION, image_reference_instruction
from companion_v2.references.repositories import ReferenceAssetRepository
from companion_v2.references.service import OWNED_REFERENCE_PREFIX, ReferenceAssetService, owner_key
from companion_v2.references.usage import (
    MAX_SUBJECT_ALIASES,
    MAX_SUBJECT_NAME,
    MAX_SUBJECT_RELATION,
    default_usage,
    validate_usage,
)
from companion_v2.storage.runtime import StorageRuntime


def _png_bytes(color: str = "#5b8a72") -> bytes:
    stream = BytesIO()
    Image.new("RGB", (24, 24), color).save(stream, format="PNG")
    return stream.getvalue()


def _make_context(scope_kind: ScopeKind = ScopeKind.PRIVATE, *, scope_id: str = "chat-cochar-1") -> TaskContext:
    inst = "inst-cochar-test"
    bot = "bot-cochar-test"
    role = SubjectRef(inst, SubjectKind.BOT, "role-main")
    human = SubjectRef(inst, SubjectKind.HUMAN, "human-1")
    scope = ScopeRef(inst, "qq-test", scope_kind, scope_id, bot_id=bot, account_id="acct-1",
                     conversation_id=f"conv-{scope_id}", session_id=f"sess-{scope_id}")
    principal = AuthenticatedHostPrincipal(inst, "host-1", "qq-test", "native-acct-1", bot_id=bot, account_id="acct-1")
    actor = ResolvedIdentity(principal, human, "binding-1", 1, 1)
    audience = AudienceRef(scope, (human,))
    binding = RoleBinding(scope, role, 1)
    return TaskContext(actor, binding, audience)


class _SettingsStub:
    def __init__(self, *, enabled: bool = True, group_enabled: bool = False):
        self.options = {
            "enabled": enabled,
            "group_enabled": group_enabled,
            "daily_outfit_enabled": False,
            "daily_outfit_rotation_days": 14,
        }

    def read(self, _context, _now):
        return dict(self.options)


class _TasksStub:
    def __init__(self, runtime: StorageRuntime):
        self.runtime = runtime
        self._now = datetime(2026, 10, 12, 8, 30, tzinfo=timezone.utc)

    def now(self):
        return self._now


class CoCharacterDomainTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="companion-cochar-")
        self.addCleanup(self.tmp.cleanup)
        self.runtime = StorageRuntime.open(data_root=Path(self.tmp.name), installation_id="inst-cochar-test")
        self.addCleanup(self.runtime.close)
        self.tasks = _TasksStub(self.runtime)
        self.private_ctx = _make_context(ScopeKind.PRIVATE)
        self.group_ctx = _make_context(ScopeKind.GROUP, scope_id="group-cochar-1")
        self.owner = owner_key(self.private_ctx)
        self.settings = _SettingsStub(enabled=True, group_enabled=True)
        self.service = ReferenceAssetService(
            self.runtime,
            self.tasks,
            settings=self.settings,
            authorize=lambda _ctx, **_kw: True,
        )

    def _register(self, asset_id: str, role: ReferenceRole, *, label: str = "", color: str = "#5b8a72") -> tuple[ReferenceAsset, bytes]:
        raw = _png_bytes(color)
        outcome = self.service.register_asset(
            self.private_ctx,
            asset_id=asset_id,
            kind=ReferenceKind.REFERENCE_IMAGE,
            role=role,
            content_hash=hashlib.sha256(raw).hexdigest(),
            size_bytes=len(raw),
            mime_type="image/png",
            media_ref=f"{OWNED_REFERENCE_PREFIX}test:{asset_id}",
            source=ReferenceSource.OPERATOR,
            label=label,
            payload=raw,
        )
        return outcome.unwrap(), raw

    def test_role_vocabularies_include_co_character(self):
        self.assertEqual(ReferenceRole.CO_CHARACTER.value, "co_character")
        self.assertIn("co_character", IMAGE_ROLES)
        self.assertIn("co_character", IMAGE_REFERENCE_ROLES)
        self.assertIn("co_character", EDIT_REFERENCE_ROLES)
        self.assertIn("co_character", REFERENCE_ROLES)
        self.assertIn("co_character", PREP_REFERENCE_ROLES)
        self.assertIn("co_character", _REFERENCE_ROLE_INSTRUCTIONS)
        self.assertIn("co_character", _REFERENCE_ROLE_PRIORITY)

    def test_usage_backward_compat_and_subject_bounds(self):
        legacy = {
            "base_identity": True,
            "outfit_category": "daily",
            "outfit_lock": "request",
            "preferred_scene": "",
            "scenes": ["客厅"],
            "times": ["傍晚"],
            "excluded_scenes": [],
            "excluded_times": [],
        }
        upgraded = validate_usage(legacy)
        self.assertEqual(upgraded["subject_name"], "")
        self.assertEqual(upgraded["subject_aliases"], [])
        self.assertEqual(upgraded["subject_relation"], "")
        self.assertTrue(upgraded["base_identity"])

        valid = {
            **default_usage(),
            "subject_name": "陆沉舟",
            "subject_aliases": ["沉舟", "阿舟", "Chenzhou"],
            "subject_relation": "挚友",
        }
        self.assertEqual(validate_usage(valid), valid)

        invalid_cases = [
            {**default_usage(), "subject_name": "a" * (MAX_SUBJECT_NAME + 1)},
            {**default_usage(), "subject_name": " 陆沉舟 "},
            {**default_usage(), "subject_name": "陆\n沉舟"},
            {**default_usage(), "subject_relation": "r" * (MAX_SUBJECT_RELATION + 1)},
            {**default_usage(), "subject_aliases": [f"alias-{i}" for i in range(MAX_SUBJECT_ALIASES + 1)]},
            {**default_usage(), "subject_aliases": ["阿舟", "阿舟"]},
            {**default_usage(), "subject_aliases": [""]},
            {**default_usage(), "subject_aliases": ["x" * 41]},
            {**default_usage(), "unexpected_key": "nope"},
        ]
        for bad in invalid_cases:
            with self.subTest(bad=bad):
                with self.assertRaises(TaskError) as caught:
                    validate_usage(bad)
                self.assertEqual(caught.exception.code, "reference_usage_invalid")

    def test_legacy_db_row_loads_defaults_and_co_character_cannot_be_base_identity(self):
        co_asset, _ = self._register("co-char-1", ReferenceRole.CO_CHARACTER, label="陆沉舟站姿")
        # Simulate a legacy 8-key usage row in SQLite before the 3 subject fields existed.
        legacy_json = json.dumps({
            "base_identity": False,
            "outfit_category": "",
            "outfit_lock": "request",
            "preferred_scene": "",
            "scenes": [],
            "times": [],
            "excluded_scenes": [],
            "excluded_times": [],
        })
        with self.runtime.transaction() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO reference_asset_usage VALUES (?, ?, ?)",
                (self.owner, co_asset.asset_id, legacy_json),
            )
        loaded = self.service.assets.usage_of(self.owner, co_asset.asset_id)
        self.assertEqual(loaded, default_usage())

        for roles in ((ReferenceRole.CO_CHARACTER,), (ReferenceRole.IDENTITY, ReferenceRole.CO_CHARACTER)):
            with self.subTest(roles=roles):
                with self.assertRaises(TaskError) as caught:
                    self.service.assets.update_registration(
                        self.owner,
                        co_asset.asset_id,
                        label="陆沉舟",
                        roles=roles,
                        expected_revision=1,
                        updated_at=self.tasks.now(),
                        usage={**default_usage(), "base_identity": True, "subject_name": "陆沉舟"},
                    )
                self.assertEqual(caught.exception.code, "reference_usage_invalid")

        subject_usage = {
            **default_usage(),
            "subject_name": "陆沉舟",
            "subject_aliases": ["阿舟", "陆哥"],
            "subject_relation": "挚友",
        }
        updated = self.service.assets.update_registration(
            self.owner,
            co_asset.asset_id,
            label="陆沉舟官方立绘",
            roles=(ReferenceRole.CO_CHARACTER,),
            expected_revision=1,
            updated_at=self.tasks.now(),
            usage=subject_usage,
        )
        self.assertEqual(updated.revision, 2)
        reopened = StorageRuntime.open(data_root=Path(self.tmp.name), installation_id="inst-cochar-test")
        self.addCleanup(reopened.close)
        self.assertEqual(ReferenceAssetRepository(reopened).usage_of(self.owner, co_asset.asset_id), subject_usage)

    def test_legacy_v69_sqlite_check_constraint_migrates_idempotently_preserving_children(self):
        # Register an existing identity asset with payload, usage, and wardrobe child row.
        main_asset, _ = self._register("legacy-main", ReferenceRole.IDENTITY, label="林小满常服")
        self.service.assets.update_registration(
            self.owner,
            main_asset.asset_id,
            label="林小满常服",
            roles=(ReferenceRole.IDENTITY, ReferenceRole.OUTFIT),
            expected_revision=1,
            updated_at=self.tasks.now(),
            usage={**default_usage(), "base_identity": True},
        )
        self.service.register_item(
            self.private_ctx,
            item_id="wardrobe-1",
            name="深蓝毛衣",
            description="室内居家毛衣",
            asset_id=main_asset.asset_id,
        )
        self.runtime.close()

        # Simulate a pre-PR-1 v69 database whose reference_assets/reference_asset_roles CHECK
        # constraints do not yet include 'co_character'.
        import sqlite3
        db_path = Path(self.tmp.name) / "companion-v2.sqlite3"
        old_roles = (
            "'identity', 'outfit', 'pose', 'scene', 'style', "
            "'background', 'continuity', 'edit_source', 'edit_mask'"
        )
        conn = sqlite3.connect(str(db_path))
        try:
            conn.execute("PRAGMA foreign_keys = OFF")
            with conn:
                conn.execute(f"""CREATE TABLE reference_assets_old_chk (
                    owner_key TEXT NOT NULL, asset_id TEXT NOT NULL,
                    kind TEXT NOT NULL CHECK(kind IN ('reference_image', 'wardrobe_item')),
                    role TEXT NOT NULL CHECK(role IN ({old_roles})),
                    label TEXT NOT NULL DEFAULT '',
                    content_hash TEXT NOT NULL CHECK(length(content_hash) = 64),
                    size_bytes INTEGER NOT NULL CHECK(size_bytes > 0 AND size_bytes <= 20971520),
                    mime_type TEXT NOT NULL, media_ref TEXT NOT NULL,
                    source TEXT NOT NULL CHECK(source IN ('operator', 'provider')),
                    state TEXT NOT NULL CHECK(state IN ('active', 'withdrawn')),
                    revision INTEGER NOT NULL DEFAULT 1,
                    created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
                    position INTEGER NOT NULL DEFAULT 0 CHECK(position >= 0),
                    PRIMARY KEY(owner_key, asset_id)
                )""")
                conn.execute("INSERT INTO reference_assets_old_chk SELECT * FROM reference_assets")
                conn.execute("DROP TABLE reference_assets")
                conn.execute("ALTER TABLE reference_assets_old_chk RENAME TO reference_assets")
                conn.execute("CREATE INDEX reference_assets_kind_idx ON reference_assets(owner_key, kind, state, updated_at)")
                conn.execute("CREATE INDEX reference_assets_hash_idx ON reference_assets(owner_key, content_hash)")
                conn.execute("CREATE INDEX reference_assets_gallery_order_idx ON reference_assets(owner_key, state, position, asset_id)")
                conn.execute(f"""CREATE TABLE reference_asset_roles_old_chk (
                    owner_key TEXT NOT NULL, asset_id TEXT NOT NULL,
                    role TEXT NOT NULL CHECK(role IN ({old_roles})),
                    created_at TEXT NOT NULL,
                    PRIMARY KEY(owner_key, asset_id, role),
                    FOREIGN KEY(owner_key, asset_id) REFERENCES reference_assets(owner_key, asset_id)
                )""")
                conn.execute("INSERT INTO reference_asset_roles_old_chk SELECT * FROM reference_asset_roles")
                conn.execute("DROP TABLE reference_asset_roles")
                conn.execute("ALTER TABLE reference_asset_roles_old_chk RENAME TO reference_asset_roles")
                conn.execute("CREATE INDEX reference_asset_roles_role_idx ON reference_asset_roles(owner_key, role, asset_id)")
        finally:
            conn.close()

        # Reopen migrates seamlessly, keeps all child rows intact, and allows co_character writes.
        migrated = StorageRuntime.open(data_root=Path(self.tmp.name), installation_id="inst-cochar-test")
        self.addCleanup(migrated.close)
        self.runtime = migrated
        self.tasks = _TasksStub(migrated)
        self.service = ReferenceAssetService(
            migrated, self.tasks, settings=self.settings, authorize=lambda _ctx, **_kw: True,
        )
        self.assertIsNotNone(self.service.assets.get(self.owner, main_asset.asset_id))
        self.assertIsNotNone(self.service.assets.get_payload(self.owner, main_asset.asset_id))
        self.assertTrue(self.service.assets.usage_of(self.owner, main_asset.asset_id)["base_identity"])
        self.assertEqual(self.service.assets.get_item(self.owner, "wardrobe-1").asset_id, main_asset.asset_id)

        # Register multiple co_character assets for the same subject_name (different occasions).
        co_winter, _ = self._register("co-winter", ReferenceRole.CO_CHARACTER, label="陆沉舟冬日大衣", color="#445566")
        co_home, _ = self._register("co-home", ReferenceRole.CO_CHARACTER, label="陆沉舟居家毛衣", color="#556644")
        self.service.assets.update_registration(
            self.owner, co_winter.asset_id, label="陆沉舟冬日大衣", roles=(ReferenceRole.CO_CHARACTER,),
            expected_revision=1, updated_at=self.tasks.now(),
            usage={**default_usage(), "subject_name": "陆沉舟", "scenes": ["冬季外出"]},
        )
        self.service.assets.update_registration(
            self.owner, co_home.asset_id, label="陆沉舟居家毛衣", roles=(ReferenceRole.CO_CHARACTER,),
            expected_revision=1, updated_at=self.tasks.now(),
            usage={**default_usage(), "subject_name": "陆沉舟", "scenes": ["室内居家"]},
        )
        reopened_again = StorageRuntime.open(data_root=Path(self.tmp.name), installation_id="inst-cochar-test")
        self.addCleanup(reopened_again.close)
        co_list = ReferenceAssetRepository(reopened_again).list(self.owner, role=ReferenceRole.CO_CHARACTER)
        self.assertEqual([a.asset_id for a in co_list], ["co-winter", "co-home"])

    def test_co_character_is_isolated_from_daily_outfit_and_auto_base_identity(self):
        co_asset, _ = self._register("co-only", ReferenceRole.CO_CHARACTER, label="陆沉舟立绘")
        self.service.assets.update_registration(
            self.owner,
            co_asset.asset_id,
            label="陆沉舟立绘",
            roles=(ReferenceRole.CO_CHARACTER,),
            expected_revision=1,
            updated_at=self.tasks.now(),
            usage={**default_usage(), "subject_name": "陆沉舟"},
        )

        # DailyOutfitPhotos._identity() must NEVER select a co_character asset.
        coordinator = DailyOutfitPhotos.__new__(DailyOutfitPhotos)
        coordinator.app = NS(
            reference_settings=_SettingsStub(enabled=True),
            references=self.service,
        )
        self.assertIsNone(coordinator._identity(self.private_ctx, self.tasks.now()))

        # resolve_identity_reference_call() must NEVER inject co_character as base_identity.
        session_co_only = NS(
            application=NS(native_tool_port=None),
            state={
                "_image_reference_material": {
                    "references": [
                        {
                            "id": co_asset.asset_id,
                            "label": "陆沉舟立绘",
                            "roles": ("co_character",),
                            "usage": {**default_usage(), "subject_name": "陆沉舟"},
                        },
                    ],
                },
            },
            catalog=lambda: (NS(spec=NS(action="image.generate")), NS(spec=NS(action="image.edit"))),
        )
        args = {"prompt": "窗边喝咖啡"}
        self.assertEqual(
            resolve_identity_reference_call(session_co_only, "image.generate", args),
            ("image.generate", args),
        )

        # Explicit opt-out of main identity while using co_character alone must succeed.
        session_with_main = NS(
            application=NS(native_tool_port=None),
            state={
                "_image_reference_material": {
                    "references": [
                        {
                            "id": "main-face",
                            "label": "林小满",
                            "roles": ("identity",),
                            "usage": {**default_usage(), "base_identity": True},
                        },
                        {
                            "id": co_asset.asset_id,
                            "label": "陆沉舟立绘",
                            "roles": ("co_character",),
                            "usage": {**default_usage(), "subject_name": "陆沉舟"},
                        },
                    ],
                },
            },
            catalog=lambda: (NS(spec=NS(action="image.generate")), NS(spec=NS(action="image.edit"))),
        )
        co_solo_args = {
            "prompt": "陆沉舟单人肖像",
            "use_identity_reference": False,
            "reference_ids": [co_asset.asset_id],
            "reference_indices": [],
            "reference_roles": ["co_character"],
        }
        self.assertEqual(
            resolve_identity_reference_call(session_with_main, "image.edit", co_solo_args),
            ("image.edit", co_solo_args),
        )

    def test_prompt_material_exposes_co_character_in_private_and_enabled_group(self):
        main_asset, _ = self._register("main-1", ReferenceRole.IDENTITY, label="林小满", color="#446688")
        co_asset, _ = self._register("co-1", ReferenceRole.CO_CHARACTER, label="陆沉舟立绘", color="#775544")
        self.service.assets.update_registration(
            self.owner,
            main_asset.asset_id,
            label="林小满",
            roles=(ReferenceRole.IDENTITY,),
            expected_revision=1,
            updated_at=self.tasks.now(),
            usage={**default_usage(), "base_identity": True, "subject_name": "林小满"},
        )
        self.service.assets.update_registration(
            self.owner,
            co_asset.asset_id,
            label="陆沉舟立绘",
            roles=(ReferenceRole.CO_CHARACTER,),
            expected_revision=1,
            updated_at=self.tasks.now(),
            usage={
                **default_usage(),
                "subject_name": "陆沉舟",
                "subject_aliases": ["阿舟", "沉舟"],
                "subject_relation": "挚友",
            },
        )

        for ctx in (self.private_ctx, self.group_ctx):
            material = self.service.prompt_material(ctx, local_date="2026-10-12")
            by_id = {item["id"]: item for item in material["references"]}
            self.assertIn(main_asset.asset_id, by_id)
            self.assertIn(co_asset.asset_id, by_id)
            co_entry = by_id[co_asset.asset_id]
            self.assertEqual(co_entry["roles"], ("co_character",))
            self.assertEqual(co_entry["usage"]["subject_name"], "陆沉舟")
            self.assertEqual(co_entry["usage"]["subject_aliases"], ["阿舟", "沉舟"])
            self.assertEqual(co_entry["usage"]["subject_relation"], "挚友")
            self.assertFalse(co_entry["usage"]["base_identity"])

        # Prompt text carries semantic co_character and recomposition guidance.
        rendered = image_reference_instruction(material)
        self.assertIn("co_character", rendered)
        self.assertIn("reference_indices=[]", rendered)
        self.assertIn("co_character", IMAGE_REFERENCE_INSTRUCTION)
        static_guidance = _identity_reference_guidance_static(reference_limit=4)
        self.assertIn("co_character", static_guidance)
        self.assertIn('reference_roles=["identity","co_character"]', static_guidance)
        self.assertIn("reference_indices=[]", static_guidance)
        self.assertEqual(static_guidance, _identity_reference_guidance_static(reference_limit=4))

        # Group switch off still blocks group prompt material.
        self.settings.options["group_enabled"] = False
        with self.assertRaises(TaskError) as blocked:
            self.service.prompt_material(self.group_ctx, local_date="2026-10-12")
        self.assertEqual(blocked.exception.code, "photo_reference_group_disabled")


class NativeImageSubjectLabelPipelineTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="companion-cochar-pipe-")
        self.addCleanup(self.tmp.cleanup)

    def test_role_reference_subject_label_priority_fallback_and_truncation(self):
        repo = NS(usage_of=lambda _owner, asset_id: {"subject_name": "陆沉舟"} if asset_id == "a1" else {"subject_name": ""})
        refs = NS(assets=repo, owner=lambda _ctx: "owner-1")
        ctx = object()

        self.assertEqual(
            _role_reference_subject_label(refs, ctx, NS(asset_id="a1", label="长备注名称")),
            "陆沉舟",
        )
        self.assertEqual(
            _role_reference_subject_label(refs, ctx, NS(asset_id="a2", label="  林小满  常服  ")),
            "林小满 常服",
        )
        long_label = "名" * 80
        truncated = _role_reference_subject_label(refs, ctx, NS(asset_id="a2", label=long_label))
        self.assertEqual(len(truncated), MAX_SUBJECT_LABEL)
        self.assertEqual(truncated, "名" * MAX_SUBJECT_LABEL)

    def test_prompt_with_reference_roles_formats_subject_labels_and_keeps_single_clean(self):
        raw_a = _png_bytes("#335577")
        raw_b = _png_bytes("#775533")
        ref_main = ReferenceImage("id-1", raw_a, "src-1", hashlib.sha256(raw_a).hexdigest(), "identity", "林小满")
        ref_co = ReferenceImage("id-2", raw_b, "src-2", hashlib.sha256(raw_b).hexdigest(), "co_character", "陆沉舟")
        ref_inbound = ReferenceImage("in-1", raw_a, "src-in", hashlib.sha256(raw_a).hexdigest(), "pose")

        # Single image stays zero-redundancy regardless of label.
        self.assertEqual(_prompt_with_reference_roles("海边散步", (ref_inbound,)), "海边散步")
        self.assertEqual(_prompt_with_reference_roles("海边散步", (ref_main,)), "海边散步")

        # Dual character references bind exact image order, lock-face-not-clothes default, and subject labels.
        dual_prompt = _prompt_with_reference_roles("两人并肩看雪", (ref_main, ref_co))
        self.assertIn("image 1 = identity (character identity and fixed appearance only; subject: 林小满)", dual_prompt)
        self.assertIn(
            f"image 2 = co_character ({_REFERENCE_ROLE_INSTRUCTIONS['co_character']}; subject: 陆沉舟)",
            dual_prompt,
        )
        self.assertIn("follow the prompt for clothing/outfit rather than copying the reference outfit", dual_prompt)
        self.assertTrue(dual_prompt.endswith("User request:\n两人并肩看雪"))

        # Explicit outfit_lock="reference" on co_character locks its reference outfit as requested.
        ref_co_locked = ReferenceImage(
            "id-2-lock", raw_b, "src-2", hashlib.sha256(raw_b).hexdigest(),
            "co_character", "陆沉舟", outfit_lock="reference",
        )
        locked_prompt = _prompt_with_reference_roles("礼服合影", (ref_main, ref_co_locked))
        self.assertIn(
            f"image 2 = co_character ({_CO_CHARACTER_LOCKED_OUTFIT_INSTRUCTION}; subject: 陆沉舟)",
            locked_prompt,
        )

        # Mixed inbound (no subject_label) + co_character (with subject_label): no empty subject suffix.
        mixed_prompt = _prompt_with_reference_roles("模仿动作合影", (ref_inbound, ref_co))
        self.assertIn("image 1 = pose (body pose, gestures and framing reference only)", mixed_prompt)
        self.assertNotIn("image 1 = pose (body pose, gestures and framing reference only; subject:", mixed_prompt)
        self.assertIn(
            f"image 2 = co_character ({_REFERENCE_ROLE_INSTRUCTIONS['co_character']}; subject: 陆沉舟)",
            mixed_prompt,
        )

    def test_reference_types_and_host_references_validate_subject_label(self):
        raw = _png_bytes("#446655")
        digest_hex = hashlib.sha256(raw).hexdigest()

        offer_empty = ReferenceOffer("r1", "s1", digest_hex, "identity")
        self.assertNotIn("subject_label", offer_empty.metadata())

        offer_labeled = ReferenceOffer("r2", "s2", digest_hex, "co_character", "陆沉舟")
        self.assertEqual(offer_labeled.metadata()["subject_label"], "陆沉舟")
        self.assertEqual(offer_labeled.metadata()["role"], "co_character")

        img_labeled = ReferenceImage("r2", raw, "s2", digest_hex, "co_character", "陆沉舟")
        self.assertEqual(img_labeled.metadata()["subject_label"], "陆沉舟")

        with self.assertRaises(NativeImageError) as too_long_offer:
            ReferenceOffer("r3", "s3", digest_hex, "co_character", "x" * (MAX_SUBJECT_LABEL + 1)).metadata()
        self.assertEqual(too_long_offer.exception.code, "invalid_reference_offer")

        with self.assertRaises(NativeImageError) as bad_host:
            NativeImageProvider._host_references((
                {
                    "reference_handle": "h1",
                    "reference_id": "r1",
                    "source_key": "s1",
                    "content_hash": digest_hex,
                    "position": 0,
                    "roles": ("co_character",),
                    "subject_label": "bad\nlabel",
                },
            ))
        self.assertEqual(bad_host.exception.code, "native_references_invalid")

    async def test_lease_offers_and_provider_execute_propagate_subject_label_end_to_end(self):
        raw_main = _png_bytes("#334466")
        raw_co = _png_bytes("#664433")
        raw_inbound = _png_bytes("#999999")
        sha_main = hashlib.sha256(raw_main).hexdigest()
        sha_co = hashlib.sha256(raw_co).hexdigest()
        sha_in = hashlib.sha256(raw_inbound).hexdigest()

        # Construct ImageReferenceLease with 1 inbound + 2 role references (identity & co_character).
        lease = ImageReferenceLease.__new__(ImageReferenceLease)
        lease.invocation = NS(
            descriptor=NS(tool=NS(action="image.edit")),
            arguments_json=json.dumps({
                "prompt": "双人雪夜散步",
                "reference_indices": [],
                "reference_ids": ["asset-main", "asset-co"],
                "reference_roles": ["identity", "co_character"],
            }),
        )
        lease.messages = object()
        lease.registry = NS(now=lambda: "now")
        lease._tickets = [
            {
                "reference_handle": "h-in",
                "reference_id": "inbound-image-1",
                "source_key": "inbound:1",
                "content_hash": sha_in,
                "position": 0,
                "used": False,
                "image": NS(content=raw_inbound),
            },
            {
                "reference_handle": "h-main",
                "reference_id": "asset-main",
                "source_key": "role-reference:asset-main:1",
                "content_hash": sha_main,
                "position": 1,
                "used": False,
                "image": NS(content=raw_main),
                "roles": ("identity",),
                "registered_asset": NS(asset_id="asset-main"),
                "subject_label": "林小满",
            },
            {
                "reference_handle": "h-co",
                "reference_id": "asset-co",
                "source_key": "role-reference:asset-co:1",
                "content_hash": sha_co,
                "position": 2,
                "used": False,
                "image": NS(content=raw_co),
                "roles": ("co_character",),
                "registered_asset": NS(asset_id="asset-co"),
                "subject_label": "陆沉舟",
            },
        ]
        lease._by_handle = {item["reference_handle"]: item for item in lease._tickets}
        lease._used = []
        lease._recheck = lambda _ticket, _at: None

        offers = lease.offers
        self.assertNotIn("subject_label", offers[0])
        self.assertEqual(offers[1]["subject_label"], "林小满")
        self.assertEqual(offers[2]["subject_label"], "陆沉舟")
        self.assertEqual(offers[2]["roles"], ("co_character",))

        captured = []

        class _CapturingBackend:
            operations = ("generate", "edit")
            revision = "capturing-cochar-v1"
            config = {}

            async def execute(self, invocation, references, dispatch):
                await dispatch()
                captured.append((invocation, references))
                return BackendResult(images=(_png_bytes("#22aa88"),), receipt={"backend": {"ok": True}})

        owner = NativeImageOwner(Path(self.tmp.name) / "native-store", _CapturingBackend())
        provider = NativeImageProvider(owner, package_version="0.5.1")
        self.addAsyncCleanup(provider.close)

        arguments = {
            "prompt": "双人雪夜散步",
            "reference_indices": [],
            "reference_ids": ["asset-main", "asset-co"],
            "reference_roles": ["identity", "co_character"],
        }
        request = {
            "schema": "companion.native-provider.v1",
            "invocation_id": "inv-cochar-1",
            "parent_task_id": "task-cochar-1",
            "tool_call_id": "call-cochar-1",
            "action": "image.edit",
            "origin_key": "origin-cochar-1",
            "context": {"scope": {"id": "private-1"}, "actor": {"id": "user-1"}},
            "binding": {
                "provider": "image.native",
                "version": "0.5.1",
                "generation": owner.generation,
                "capability": "image.edit",
            },
            "arguments": arguments,
            "arguments_hash": fingerprint(arguments),
            "deadline_at": "2099-01-01T00:00:00Z",
        }

        async def fetch_ref(handle, sha, *, role):
            return lease.fetch(handle, sha, role=role)

        result = await provider.execute(
            request,
            before_dispatch=lambda: True,
            host_references=offers,
            fetch_reference=fetch_ref,
        )
        self.assertEqual(result["state"], "succeeded")
        self.assertEqual(len(captured), 1)
        _inv, resolved_refs = captured[0]
        self.assertEqual(
            [(ref.reference_id, ref.role, ref.subject_label) for ref in resolved_refs],
            [("asset-main", "identity", "林小满"), ("asset-co", "co_character", "陆沉舟")],
        )

        # Verify OnlineImageBackend injects the labeled role header into multipart prompt.
        online = OnlineImageBackend({
            "id": "ep-1",
            "enabled": True,
            "platform": "openai",
            "base_url": "https://api.example.test/v1",
            "api_key": "sk-test-placeholder",
            "model": "gpt-image-1",
            "width": 1024,
            "height": 1024,
            "max_reference_images": 4,
        })
        sent_prompts = []

        class _FakeContent:
            def __init__(self, payload: bytes):
                self._payload = payload

            async def iter_chunked(self, _size):
                yield self._payload

        class _FakeResponse:
            status = 200
            headers = {"Content-Type": "application/json"}

            def __init__(self):
                import base64
                payload = json.dumps({
                    "data": [{"b64_json": base64.b64encode(_png_bytes("#88aa22")).decode("ascii")}],
                }).encode("utf-8")
                self.content = _FakeContent(payload)

            async def __aenter__(self):
                return self

            async def __aexit__(self, *_args):
                return False

        class _FakeSession:
            async def __aenter__(self):
                return self

            async def __aexit__(self, *_args):
                return False

            def post(self, _url, **kwargs):
                form = kwargs["data"]
                for field_opts, _headers, value in form._fields:
                    if field_opts.get("name") == "prompt":
                        sent_prompts.append(value)
                return _FakeResponse()

        inv = ImageInvocation(
            "scope-1",
            "req-1",
            "inv-1",
            "origin-1",
            "edit",
            "图一林小满和图二陆沉舟在雪夜路灯下拥抱",
            reference_ids=("asset-main", "asset-co"),
        )
        with patch("astrbot_host.native_extensions.image_native.output_routing.aiohttp.ClientSession", return_value=_FakeSession()):
            out = await online.execute(inv, resolved_refs, AsyncMock())
        self.assertEqual(len(out.images), 1)
        self.assertEqual(len(sent_prompts), 1)
        self.assertIn("image 1 = identity (character identity and fixed appearance only; subject: 林小满)", sent_prompts[0])
        self.assertIn(
            f"image 2 = co_character ({_REFERENCE_ROLE_INSTRUCTIONS['co_character']}; subject: 陆沉舟)",
            sent_prompts[0],
        )


class CompanionSceneImageReferenceTests(unittest.TestCase):
    def test_render_companion_scene_preserves_base_identity_and_all_co_characters_outside_cue_limit(self):
        from astrbot.core.provider.entities import ProviderRequest
        from astrbot_host.core_reply_image_prompt import inject_core_image_prompt
        from astrbot_host.core_reply_zone_c_delta import render_companion_scene
        from companion_v2.conversation.media.output_settings import DEFAULTS

        # Build a 19-reference gallery with R1 at position 0, C1 at position 10, C2 at position 18.
        refs = [
            {
                "id": "ref_r1_base_identity",
                "label": "核心底图·日常常服",
                "roles": ("identity", "outfit", "style"),
                "usage": {**default_usage(), "base_identity": True, "outfit_lock": "request"},
            },
        ]
        for idx in range(1, 10):
            refs.append({
                "id": f"ref_extra_{idx:02d}",
                "label": f"场景穿搭素材{idx}",
                "roles": ("outfit",) if idx < 6 else ("scene",),
                "usage": {**default_usage(), "scenes": [f"场景{idx}"]},
            })
        refs.append({
            "id": "ref_c1_cochar_pos10",
            "label": "陆沉舟·锁脸不锁衣（黑短发暗棕眸无眼镜，室内毛衣）<safe>",
            "roles": ("co_character",),
            "usage": {
                **default_usage(),
                "outfit_lock": "request",
                "subject_name": "陆沉舟",
                "subject_aliases": ["沉舟", "阿舟", "Chenzhou"],
                "subject_relation": "伴侣",
            },
        })
        for idx in range(11, 18):
            refs.append({
                "id": f"ref_extra_{idx:02d}",
                "label": f"扩展素材{idx}",
                "roles": ("outfit",),
                "usage": {**default_usage(), "outfit_lock": "reference"},
            })
        refs.append({
            "id": "ref_c2_cochar_pos18",
            "label": "沈知行·校园制服",
            "roles": ("co_character",),
            "usage": {
                **default_usage(),
                "outfit_lock": "reference",
                "subject_name": "沈知行",
                "subject_aliases": ["老沈"],
                "subject_relation": "学长",
                "scenes": ["校园"],
            },
        })
        self.assertEqual(len(refs), 19)

        # Pack 5 other cue_bits so cue_bits[:4] would have evicted image_reference_material previously.
        details = {
            "original_current_message": {"text": "和阿舟在家穿毛衣拍张合照给我看看"},
            "emoji_expression": True,
            "expression_guidance": "保持克制自然语气",
            "reply_format_guidance": "短句分段回复",
            "image_reference_material": {
                "references": tuple(refs),
                "wardrobe": None,
                "daily_outfit": {"name": "米白针织毛衣", "asset_id": "ref_extra_01"},
            },
        }
        scene = render_companion_scene(
            details,
            turn_notes={"image": "本轮用户文本已命中图片请求规则。"},
        )

        # Dedicated [生图参考] block exists outside [表现提示] and is never dropped by cue_bits[:4].
        self.assertIn("[生图参考]", scene)
        self.assertIn("[表现提示]", scene)
        ref_section = scene.split("[生图参考]\n", 1)[1]
        self.assertIn("主身份(base_identity): ref_r1_base_identity", ref_section)
        self.assertIn("roles=identity,outfit,style", ref_section)
        self.assertIn("outfit_lock=request", ref_section)

        # C1 (pos=10) and C2 (pos=18) are both preserved with full subject metadata & lock mode.
        self.assertIn("关联人物(co_character): ref_c1_cochar_pos10", ref_section)
        self.assertIn("subject=陆沉舟(伴侣, 别名:沉舟/阿舟/Chenzhou)", ref_section)
        self.assertIn("关联人物(co_character): ref_c2_cochar_pos18", ref_section)
        self.assertIn("subject=沈知行(学长, 别名:老沈)", ref_section)
        self.assertIn("outfit_lock=reference", ref_section)
        self.assertIn("scenes=校园", ref_section)
        # Angle brackets inside labels are escaped so <companion_scene> cannot be spoofed.
        self.assertNotIn("<safe>", ref_section)
        self.assertIn(r"\u003csafe>", ref_section)
        # Other outfit/scene references keep id|role|label metadata instead of bare ref_ids[:4].
        self.assertIn("ref_extra_01|outfit|场景穿搭素材1", ref_section)
        self.assertIn("今日穿搭: 米白针织毛衣", ref_section)

        # Zone A/B system prompt prefix stays byte-identical across turns when image_reference_material changes.
        offered = (NS(spec=NS(action="image.generate")), NS(spec=NS(action="image.edit")))
        app = NS(runtime=object(), tasks=NS(now=lambda: datetime(2026, 10, 12, 8, 30, tzinfo=timezone.utc)),
                 messages=NS(reference_materials=None, timezone_name="Asia/Shanghai"))
        ctx = _make_context(ScopeKind.GROUP, scope_id="grp-kv-check")
        hashes = []
        for mat in (details["image_reference_material"], {"references": (), "wardrobe": None, "daily_outfit": None}):
            sess = NS(application=app, context=ctx, prepared={"context": ctx, "native_input": NS(text="你好")}, state={})
            req = ProviderRequest(prompt="你好", system_prompt="角色人格。")
            inject_core_image_prompt(sess, req, offered, DEFAULTS, precomputed_reference_material=mat)
            self.assertIn("[生图参考]", req.system_prompt)
            hashes.append(hashlib.sha256(req.system_prompt.encode("utf-8")).hexdigest())
        self.assertEqual(len(set(hashes)), 1)


if __name__ == "__main__":
    unittest.main()
