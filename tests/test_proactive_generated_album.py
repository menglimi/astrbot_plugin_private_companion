"""Regression tests for #1510: proactive generated image album projection, GC safety & purge."""

from __future__ import annotations

import base64
from datetime import datetime, timedelta, timezone
import hashlib
from io import BytesIO
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
import unittest
import zipfile

from PIL import Image

from companion_v2.conversation.media.generated import GeneratedImages
from companion_v2.conversation.media.models import ImageDescriptor, PromptImage
from companion_v2.conversation.media.proactive_generated_album import (
    ACTION as PROACTIVE_ACTION,
    INVOCATION_PREFIX as PROACTIVE_PREFIX,
    ORIGIN_KIND as PROACTIVE_ORIGIN_KIND,
)
from companion_v2.delivery.media import image_manifest, manifest_hash
from companion_v2.execution.models import (
    SideEffect,
    TaskContext,
    TaskError,
    TaskSpec,
    digest,
    encode,
    stamp,
)
from companion_v2.foundation.refs import AudienceRef, ScopeKind, ScopeRef, SourceRef, SubjectKind, SubjectRef, VersionRef
from companion_v2.identity_policy.models import (
    AuthenticatedHostPrincipal,
    ResolvedIdentity,
    RoleBinding,
)
from companion_v2.references.management import ReferenceMaterialManagement
from companion_v2.references.repositories import ReferenceAssetRepository
from companion_v2.storage.album_gc import conversation_refs, preview_or_purge_album_images
from companion_v2.storage.album_retention import audit_three_image_stores, sweep_image_store_orphans
from companion_v2.storage.image_payloads import (
    image_root,
    is_purged_marker,
    load_image,
    marker_filename,
    store_image,
)
from companion_v2.storage.runtime import StorageRuntime


def _make_png(color: tuple[int, int, int], size: tuple[int, int] = (64, 96)) -> bytes:
    buf = BytesIO()
    Image.new("RGB", size, color).save(buf, format="PNG")
    return buf.getvalue()


UTC = timezone.utc
NOW = datetime(2026, 12, 23, 16, 0, tzinfo=UTC)
PNG_1 = _make_png((220, 140, 100))
PNG_2 = _make_png((100, 160, 210))
PNG_OTHER_ROLE = _make_png((140, 110, 180))
PNG_OUTFIT = _make_png((120, 190, 130))


def _make_context(
    *,
    role_id: str = "role-alpha",
    native_scope_id: str = "user-100",
    binding_revision: int = 1,
    bot_id: str = "bot-1",
    account_id: str = "acc-1",
    kind: ScopeKind = ScopeKind.PRIVATE,
) -> TaskContext:
    scope = ScopeRef(
        installation_id="inst-1510",
        platform="onebot",
        kind=kind,
        native_scope_id=native_scope_id,
        bot_id=bot_id,
        account_id=account_id,
        conversation_id=f"conv-{native_scope_id}",
        session_id=f"sess-{native_scope_id}",
    )
    user = SubjectRef("inst-1510", SubjectKind.HUMAN, native_scope_id)
    role = SubjectRef("inst-1510", SubjectKind.BOT, role_id)
    principal = AuthenticatedHostPrincipal("inst-1510", "host-1", "onebot", native_scope_id)
    actor = ResolvedIdentity(principal, user, f"bind-{native_scope_id}", binding_revision, 1)
    binding = RoleBinding(scope, role, binding_revision)
    return TaskContext(actor, binding, AudienceRef(scope, (user,)))


def _descriptor(payload: bytes, *, width: int = 64, height: int = 96) -> ImageDescriptor:
    return ImageDescriptor(
        position=0,
        mime_type="image/png",
        width=width,
        height=height,
        byte_count=len(payload),
        content_hash=hashlib.sha256(payload).hexdigest(),
    )


def _seed_proactive_contact(
    runtime: StorageRuntime,
    context: TaskContext,
    *,
    contact_id: str,
    payload: bytes,
    created_at: datetime,
    include_task: bool = True,
    include_marker: bool = True,
    prompt_in_generated: str | None = None,
    thought_summary: str = "窗外下雪了，拍一张书桌热茶照片分享",
    body: str = "刚泡了杯热茶，顺手拍给你看",
) -> tuple[str, bytes | None]:
    desc = _descriptor(payload)
    marker = store_image(runtime.data_root, payload, mime_type="image/png") if include_marker else None
    source_id = contact_id + "-generated-image"
    source = SourceRef(source_id, "conversation.image", context.scope, VersionRef(source_id, 1), created_at)
    parent = SourceRef("native-parent-" + contact_id, "image", context.scope, VersionRef("native-parent-" + contact_id, 1), created_at)
    img = PromptImage(source, parent, desc, base64.b64encode(payload).decode("ascii"))
    manifest = image_manifest(img)
    generated_doc: dict[str, object] = {"manifest": manifest}
    if marker is not None:
        generated_doc["marker"] = marker.decode("ascii")
    if prompt_in_generated is not None:
        generated_doc["prompt"] = prompt_in_generated
    p_hash = manifest_hash(body, (manifest,))
    record_doc = {
        "decision": "send",
        "purpose": "chat",
        "thought_summary": thought_summary,
        "generated_image": generated_doc,
        "parts": [
            {"text": body, "payload_hash": manifest_hash(body, ())},
            {"text": "", "payload_hash": manifest_hash("", (manifest,))},
        ],
        "image_sequence": 1,
    }
    task_id = "proactive-task-" + contact_id
    op_id = "save-" + contact_id
    created_iso = stamp(created_at)
    with runtime.transaction() as conn:
        conn.execute(
            """INSERT INTO operations(
                   operation_id, owner, installation_id, platform, scope_kind, native_scope_id,
                   bot_id, account_id, conversation_id, session_id,
                   lineage_id, operation_revision, idempotency_key, parameter_hash,
                   state, commit_state, created_at, updated_at
               ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                op_id,
                "proactive.contact",
                context.scope.installation_id,
                context.scope.platform,
                context.scope.kind.value,
                context.scope.native_scope_id,
                context.scope.bot_id or "",
                context.scope.account_id or "",
                context.scope.conversation_id or "",
                context.scope.session_id or "",
                contact_id,
                1,
                contact_id,
                digest(contact_id),
                "completed",
                "committed",
                created_iso,
                created_iso,
            ),
        )
        if include_task:
            spec = TaskSpec(
                task_id=task_id,
                context=context,
                kind="proactive.compose",
                request_ref=contact_id,
                idempotency_key="idem-" + contact_id,
                not_before=created_at,
                deadline_at=created_at + timedelta(minutes=5),
            )
            task_record = {"spec": json.loads(encode(spec)), "state": "succeeded"}
            conn.execute(
                """INSERT INTO execution_tasks(
                       task_id, origin_key, kind, lane, dedupe_key, request_hash, revision,
                       state, generation, attempt_no, attempt_id, next_run_at, deadline_at,
                       created_at, updated_at, record_json
                   ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    task_id,
                    context.key,
                    "proactive.compose",
                    "background",
                    "dedupe-" + contact_id,
                    digest("req-" + contact_id),
                    1,
                    "succeeded",
                    1,
                    1,
                    "att-" + contact_id,
                    created_iso,
                    stamp(created_at + timedelta(minutes=5)),
                    created_iso,
                    created_iso,
                    json.dumps(task_record, ensure_ascii=False),
                ),
            )
        conn.execute(
            """INSERT INTO proactive_contacts(
                   contact_id, task_id, origin_key, record_json, body, payload_hash, operation_id, created_at
               ) VALUES (?,?,?,?,?,?,?,?)""",
            (
                contact_id,
                task_id,
                context.key,
                json.dumps(record_doc, ensure_ascii=False, separators=(",", ":")),
                body,
                p_hash,
                op_id,
                created_iso,
            ),
        )
    return f"generated-image:{PROACTIVE_PREFIX}{contact_id}:0", marker


class ProactiveGeneratedAlbumTests(unittest.TestCase):
    def setUp(self):
        self._tmp = TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.runtime = StorageRuntime.open(data_root=self.root, installation_id="inst-1510")
        self.messages = NS(
            runtime=self.runtime,
            authorize=lambda ctx, at: None,
        )
        self.album = GeneratedImages(self.messages)

    def tearDown(self):
        self.runtime.close()
        self._tmp.cleanup()

    def _manager(self, context: TaskContext, *, references_enabled: bool = True) -> ReferenceMaterialManagement:
        repo = ReferenceAssetRepository(self.runtime)
        app = NS(
            runtime=self.runtime,
            messages=NS(generated_images=self.album),
            references=NS(
                owner=lambda ctx: f"role:{ctx.role_binding.role.subject_id}",
                assets=repo,
                options=lambda ctx: {
                    "enabled": references_enabled,
                    "group_enabled": False,
                    "daily_outfit_enabled": False,
                    "daily_outfit_rotation_days": 14,
                },
                wardrobe_options=lambda ctx: {"enabled": False},
            ),
            now=lambda: NOW,
        )
        mgr = ReferenceMaterialManagement(app)
        mgr._admit = lambda operator, ctx, at: f"role:{ctx.role_binding.role.subject_id}"
        mgr._settings = lambda ctx: (
            {"enabled": references_enabled, "group_enabled": False, "daily_outfit_enabled": False, "daily_outfit_rotation_days": 14},
            {"enabled": False},
        )
        return mgr

    def test_historical_proactive_images_project_without_migration_and_isolate_roles(self):
        ctx_old_rev = _make_context(role_id="role-alpha", native_scope_id="user-100", binding_revision=1)
        ctx_new_rev = _make_context(role_id="role-alpha", native_scope_id="user-100", binding_revision=2)
        ctx_other_role = _make_context(role_id="role-beta", native_scope_id="user-100", binding_revision=1)

        img_id_1, _ = _seed_proactive_contact(
            self.runtime,
            ctx_old_rev,
            contact_id="contact-hist-1",
            payload=PNG_1,
            created_at=NOW - timedelta(hours=2),
            include_task=True,
            thought_summary="下午阳光洒在钢琴键上",
        )
        img_id_2, _ = _seed_proactive_contact(
            self.runtime,
            ctx_new_rev,
            contact_id="contact-hist-2",
            payload=PNG_2,
            created_at=NOW - timedelta(hours=1),
            include_task=False,  # Simulates pruned execution_tasks; matched via origin_key.
            prompt_in_generated="warm desk lamp with hot tea and open notebook",
        )
        # Daily-outfit attachment without live marker must NOT duplicate into proactive album.
        _seed_proactive_contact(
            self.runtime,
            ctx_new_rev,
            contact_id="contact-outfit-reuse",
            payload=PNG_OUTFIT,
            created_at=NOW - timedelta(minutes=30),
            include_task=True,
            include_marker=False,
        )
        # Another role on the same bot/account must remain strictly isolated.
        other_id, _ = _seed_proactive_contact(
            self.runtime,
            ctx_other_role,
            contact_id="contact-other-role",
            payload=PNG_OTHER_ROLE,
            created_at=NOW - timedelta(minutes=10),
            include_task=True,
        )

        # Verify partial index exists.
        idx = self.runtime.read_one(
            "SELECT name FROM sqlite_master WHERE type='index' AND name='idx_proactive_contacts_generated_image'",
            (),
        )
        self.assertIsNotNone(idx)

        # Page all -> sees both role-alpha proactive images in newest-first order.
        page_all = self.album.album_page(ctx_new_rev, NOW, limit=10)
        self.assertEqual([item.image_id for item in page_all["items"]], [img_id_2, img_id_1])
        self.assertEqual(page_all["items"][0].action, PROACTIVE_ACTION)
        self.assertEqual(page_all["items"][0].origin_kind, PROACTIVE_ORIGIN_KIND)
        self.assertEqual(page_all["items"][0].content, PNG_2)
        self.assertIsNone(page_all["next_cursor"])

        # Origin filters work cleanly.
        page_proactive = self.album.album_page(ctx_new_rev, NOW, limit=10, origin_kind="proactive")
        self.assertEqual([item.image_id for item in page_proactive["items"]], [img_id_2, img_id_1])
        page_private = self.album.album_page(ctx_new_rev, NOW, limit=10, origin_kind="private")
        self.assertEqual(page_private["items"], ())
        self.assertEqual(self.album.album_count(ctx_new_rev, NOW, origin_kind="proactive"), 2)
        self.assertEqual(self.album.album_count(ctx_new_rev, NOW, origin_kind="all"), 2)

        # Cursor pagination with limit=1 yields exact non-overlapping pages.
        p1 = self.album.album_page(ctx_new_rev, NOW, limit=1, origin_kind="proactive")
        self.assertEqual([item.image_id for item in p1["items"]], [img_id_2])
        self.assertIsNotNone(p1["next_cursor"])
        p2 = self.album.album_page(ctx_new_rev, NOW, limit=1, cursor=p1["next_cursor"], origin_kind="proactive")
        self.assertEqual([item.image_id for item in p2["items"]], [img_id_1])
        self.assertIsNone(p2["next_cursor"])

        # Direct album_image lookup & prompt excerpts work; cross-role lookup denied.
        loaded = self.album.album_image(ctx_new_rev, NOW, img_id_1)
        self.assertEqual(loaded.content, PNG_1)
        self.assertEqual(self.album.album_prompt_excerpt(ctx_new_rev, NOW, img_id_1), "下午阳光洒在钢琴键上")
        self.assertEqual(
            self.album.album_prompt_excerpt(ctx_new_rev, NOW, img_id_2),
            "warm desk lamp with hot tea and open notebook",
        )
        with self.assertRaises(TaskError) as cross_err:
            self.album.album_image(ctx_new_rev, NOW, other_id)
        self.assertEqual(cross_err.exception.code, "generated_image_missing")

    def test_register_from_album_and_hide_work_for_proactive_images(self):
        ctx = _make_context(role_id="role-alpha")
        img_id, _ = _seed_proactive_contact(
            self.runtime,
            ctx,
            contact_id="contact-ref-1",
            payload=PNG_1,
            created_at=NOW - timedelta(minutes=15),
        )
        mgr = self._manager(ctx)

        listing = mgr.album(ctx.actor, ctx, at=NOW, origin_kind="proactive")
        self.assertEqual(listing["total"], 1)
        self.assertEqual(listing["items"][0]["image_id"], img_id)
        self.assertEqual(listing["items"][0]["origin_kind"], "proactive")
        self.assertEqual(listing["items"][0]["action"], PROACTIVE_ACTION)

        registered = mgr.register_from_album(
            ctx.actor,
            ctx,
            at=NOW,
            image_id=img_id,
            label="主动消息窗边茶杯",
            roles=["scene"],
            operation_key="op-reg-proactive-1",
        )
        self.assertEqual(registered["label"], "主动消息窗边茶杯")
        self.assertEqual(tuple(registered["roles"]), ("scene",))

        exported = mgr.export_album(ctx.actor, ctx, at=NOW, image_ids=[img_id])
        self.assertEqual(exported["count"], 1)
        self.assertEqual(exported["mime_type"], "application/zip")
        raw_zip = base64.b64decode(exported["data_url"].split(",", 1)[1])
        with zipfile.ZipFile(BytesIO(raw_zip), "r") as zf:
            names = zf.namelist()
            self.assertEqual(len(names), 1)
            self.assertTrue(names[0].endswith(".png"))
            self.assertEqual(zf.read(names[0]), PNG_1)

        # Hiding removes it from visible listing and direct fetch.
        mgr.hide_album_images(ctx.actor, ctx, at=NOW, image_ids=[img_id])
        after_hide = mgr.album(ctx.actor, ctx, at=NOW, origin_kind="proactive")
        self.assertEqual(after_hide["items"], [])
        self.assertEqual(after_hide["total"], 0)
        with self.assertRaises(TaskError) as hidden_err:
            mgr.album_image(ctx.actor, ctx, at=NOW, image_id=img_id)
        self.assertEqual(hidden_err.exception.code, "generated_image_missing")

    def test_orphan_audit_and_sweep_never_delete_active_proactive_images(self):
        ctx = _make_context(role_id="role-alpha")
        _, marker = _seed_proactive_contact(
            self.runtime,
            ctx,
            contact_id="contact-gc-keep",
            payload=PNG_1,
            created_at=NOW - timedelta(hours=3),
        )
        assert marker is not None
        fname = marker_filename(marker)
        assert fname is not None
        file_path = image_root(self.root) / fname
        # Backdate mtime beyond DEFAULT_ORPHAN_GRACE_SECONDS (300s).
        old_ts = (NOW - timedelta(hours=2)).timestamp()
        os.utime(file_path, (old_ts, old_ts))

        refs = conversation_refs(self.runtime)
        self.assertEqual(refs[fname], 1)

        audit = audit_three_image_stores(
            self.runtime,
            owner="role:role-alpha",
            role_id="role-alpha",
            native=NS(root=None, references=lambda: set()),
            today="2026-12-23",
            min_age_seconds=0.0,
        )
        self.assertTrue(audit["complete"])
        self.assertEqual(audit["stores"]["conversation_images"]["orphan_files"], 0)

        preview = sweep_image_store_orphans(
            self.runtime,
            scope_key="scope-gc",
            owner="role:role-alpha",
            role_id="role-alpha",
            native=NS(root=None, references=lambda: set()),
            today="2026-12-23",
            min_age_seconds=0.0,
        )
        self.assertEqual(preview["orphan_files"], 0)
        self.assertIsNone(preview["confirmation_token"])
        self.assertTrue(file_path.is_file())
        self.assertEqual(load_image(self.root, marker), PNG_1)

    def test_two_step_purge_tombstones_proactive_marker_and_preserves_contact_text(self):
        ctx = _make_context(role_id="role-alpha")
        img_id, marker = _seed_proactive_contact(
            self.runtime,
            ctx,
            contact_id="contact-purge-1",
            payload=PNG_2,
            created_at=NOW - timedelta(minutes=20),
            body="保留这条主动联系文字",
        )
        assert marker is not None
        fname = marker_filename(marker)
        assert fname is not None
        file_path = image_root(self.root) / fname
        self.assertTrue(file_path.is_file())

        before_row = self.runtime.read_one(
            "SELECT body, payload_hash FROM proactive_contacts WHERE contact_id = ?",
            ("contact-purge-1",),
        )
        assert before_row is not None

        resolver = lambda candidate_id: self.album.album_image(ctx, NOW, candidate_id)
        preview = preview_or_purge_album_images(
            self.runtime,
            ctx,
            owner="role:role-alpha",
            role_id="role-alpha",
            scope_key="scope-purge-1",
            image_ids=[img_id],
            resolver=resolver,
            at=NOW,
            today_iso="2026-12-23",
        )
        assert preview is not None
        self.assertEqual(preview["mode"], "preview")
        self.assertEqual(preview["purgeable_ids"], [img_id])
        self.assertEqual(preview["stores"]["conversation_images"]["files"], 1)
        token = preview["confirmation_token"]
        self.assertTrue(token)

        purged = preview_or_purge_album_images(
            self.runtime,
            ctx,
            owner="role:role-alpha",
            role_id="role-alpha",
            scope_key="scope-purge-1",
            image_ids=[img_id],
            resolver=resolver,
            at=NOW,
            today_iso="2026-12-23",
            confirmation_token=token,
        )
        assert purged is not None
        self.assertEqual(purged["mode"], "purged")
        self.assertEqual(purged["purged_ids"], [img_id])
        self.assertEqual(purged["tombstoned_rows"], 1)
        self.assertEqual(purged["stores"]["conversation_images"]["files"], 1)
        self.assertFalse(file_path.exists())

        # Contact text and payload_hash stay intact while marker is tombstoned.
        after_row = self.runtime.read_one(
            "SELECT body, payload_hash, record_json FROM proactive_contacts WHERE contact_id = ?",
            ("contact-purge-1",),
        )
        assert after_row is not None
        self.assertEqual(after_row["body"], before_row["body"])
        self.assertEqual(after_row["payload_hash"], before_row["payload_hash"])
        after_doc = json.loads(after_row["record_json"])
        self.assertTrue(is_purged_marker(after_doc["generated_image"]["marker"].encode("ascii")))

        # No longer returned by album page/count/image.
        self.assertEqual(self.album.album_page(ctx, NOW, limit=10)["items"], ())
        self.assertEqual(self.album.album_count(ctx, NOW), 0)
        with self.assertRaises(TaskError):
            self.album.album_image(ctx, NOW, img_id)

    def test_two_step_purge_retains_shared_file_when_another_proactive_contact_references_it(self):
        ctx = _make_context(role_id="role-alpha")
        img_id_a, marker_a = _seed_proactive_contact(
            self.runtime,
            ctx,
            contact_id="contact-shared-a",
            payload=PNG_1,
            created_at=NOW - timedelta(minutes=25),
        )
        img_id_b, _ = _seed_proactive_contact(
            self.runtime,
            ctx,
            contact_id="contact-shared-b",
            payload=PNG_1,
            created_at=NOW - timedelta(minutes=20),
        )
        assert marker_a is not None
        fname = marker_filename(marker_a)
        assert fname is not None
        file_path = image_root(self.root) / fname

        resolver = lambda candidate_id: self.album.album_image(ctx, NOW, candidate_id)
        preview = preview_or_purge_album_images(
            self.runtime,
            ctx,
            owner="role:role-alpha",
            role_id="role-alpha",
            scope_key="scope-shared",
            image_ids=[img_id_a],
            resolver=resolver,
            at=NOW,
            today_iso="2026-12-23",
        )
        assert preview is not None
        self.assertEqual(preview["stores"]["conversation_images"]["files"], 0)
        self.assertEqual(preview["stores"]["conversation_images"]["shared_retained"], 1)

        purged = preview_or_purge_album_images(
            self.runtime,
            ctx,
            owner="role:role-alpha",
            role_id="role-alpha",
            scope_key="scope-shared",
            image_ids=[img_id_a],
            resolver=resolver,
            at=NOW,
            today_iso="2026-12-23",
            confirmation_token=preview["confirmation_token"],
        )
        assert purged is not None
        self.assertTrue(file_path.is_file())
        self.assertEqual(self.album.album_image(ctx, NOW, img_id_b).content, PNG_1)


if __name__ == "__main__":
    unittest.main()
