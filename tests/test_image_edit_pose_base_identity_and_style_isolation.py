"""Regression tests for pose/attachment base_identity auto-binding and style isolation."""

from types import SimpleNamespace as NS
import unittest
from unittest.mock import patch

from tests import astrbot_data_root  # noqa: F401
from astrbot_host.core_reply_image_prompt import resolve_identity_reference_call
from astrbot_host.native_extensions.image_native.output_routing import (
    _REFERENCE_ROLE_INSTRUCTIONS,
    _prompt_with_reference_roles,
)
from astrbot_host.native_extensions.image_native.references import (
    edit_role,
    select_edit_tickets,
)
from astrbot_host.native_extensions.image_native.types import ReferenceImage
from companion_v2.execution.models import TaskError


def _make_session(*, has_base: bool = True, face_mismatch: bool = False):
    refs = (
        [{"id": "base-face", "roles": ["identity"], "usage": {"base_identity": True}}]
        if has_base
        else [{"id": "outfit-only", "roles": ["outfit"], "usage": {}}]
    )
    state = {"_image_reference_material": {"references": refs}}
    if face_mismatch:
        state["_image_face_mismatch"] = {"detected": True, "omit_artifact_id": True}
    return NS(
        application=NS(native_tool_port=None),
        state=state,
        catalog=lambda: (
            NS(spec=NS(action="image.generate")),
            NS(spec=NS(action="image.edit")),
        ),
    )


class PoseBaseIdentityBindingTests(unittest.TestCase):
    def test_attachment_pose_without_reference_ids_auto_binds_base_identity_in_exact_order(self):
        session = _make_session()
        for raw_ids in (None, [], "OMIT"):
            original = {
                "prompt": "角色摆出相同动作站在夕阳天台",
                "reference_indices": [0],
                "reference_roles": ["pose"],
            }
            if raw_ids != "OMIT":
                original["reference_ids"] = raw_ids

            with self.subTest(reference_ids=raw_ids):
                action, resolved = resolve_identity_reference_call(session, "image.edit", original)
                self.assertEqual(action, "image.edit")
                self.assertEqual(resolved["reference_indices"], [0])
                self.assertEqual(resolved["reference_ids"], ["base-face"])
                self.assertEqual(resolved["reference_roles"], ["pose", "identity"])
                if raw_ids == "OMIT":
                    self.assertNotIn("reference_ids", original)

                # Verify end-to-end ticket assembly and role alignment in image_native.
                inbound = ({"reference_id": "inbound-0", "source_key": "in:0", "content_hash": "a" * 64},)
                saved_by_id = {
                    "base-face": {
                        "reference_id": "base-face",
                        "source_key": "role:base-face",
                        "content_hash": "b" * 64,
                        "roles": ("identity",),
                    },
                }
                selected = select_edit_tickets(resolved, inbound, saved_by_id)
                self.assertEqual([t["reference_id"] for t in selected], ["inbound-0", "base-face"])
                bound_roles = [edit_role(resolved, selected, ticket) for ticket in selected]
                self.assertEqual(bound_roles, ["pose", "identity"])

    def test_auxiliary_attachment_roles_and_multi_attachments_auto_bind_base_identity(self):
        session = _make_session()
        cases = (
            ([0], ["style"], ["style", "identity"]),
            ([0], ["background"], ["background", "identity"]),
            ([0], ["scene"], ["scene", "identity"]),
            ([0], ["outfit"], ["outfit", "identity"]),
            ([0, 1], ["pose", "background"], ["pose", "background", "identity"]),
        )
        inbound = (
            {"reference_id": "inbound-0", "source_key": "in:0", "content_hash": "1" * 64},
            {"reference_id": "inbound-1", "source_key": "in:1", "content_hash": "2" * 64},
        )
        saved_by_id = {
            "base-face": {
                "reference_id": "base-face",
                "source_key": "role:base-face",
                "content_hash": "3" * 64,
                "roles": ("identity",),
            },
        }
        for indices, roles, expected_roles in cases:
            with self.subTest(indices=indices, roles=roles):
                args = {
                    "prompt": "角色参考附图构图与背景拍摄新照片",
                    "reference_indices": list(indices),
                    "reference_roles": list(roles),
                }
                action, resolved = resolve_identity_reference_call(session, "image.edit", args)
                self.assertEqual(action, "image.edit")
                self.assertEqual(resolved["reference_ids"], ["base-face"])
                self.assertEqual(resolved["reference_roles"], expected_roles)

                selected = select_edit_tickets(resolved, inbound, saved_by_id)
                expected_ids = [f"inbound-{i}" for i in indices] + ["base-face"]
                self.assertEqual([t["reference_id"] for t in selected], expected_ids)
                self.assertEqual(
                    [edit_role(resolved, selected, ticket) for ticket in selected],
                    expected_roles,
                )

    def test_source_preserving_edit_roles_never_inject_base_identity(self):
        session = _make_session()
        for indices, roles in (
            ([0], ["edit_source"]),
            ([0], ["edit_mask"]),
            ([0], ["continuity"]),
            ([0, 1], ["pose", "edit_source"]),
            ([0, 1], ["edit_mask", "pose"]),
        ):
            with self.subTest(roles=roles):
                args = {
                    "prompt": "给原图换个天空颜色",
                    "reference_indices": indices,
                    "reference_roles": roles,
                }
                self.assertEqual(
                    resolve_identity_reference_call(session, "image.edit", args),
                    ("image.edit", args),
                )

    def test_non_character_subject_mode_and_opt_out_never_inject_base_identity(self):
        session = _make_session()
        cases = (
            {
                "prompt": "夕阳海边风景",
                "subject_mode": "scene_only",
                "reference_indices": [0],
                "reference_roles": ["style"],
            },
            {
                "prompt": "保留画面色调",
                "subject_mode": "edit_preserve",
                "reference_indices": [0],
                "reference_roles": ["style"],
            },
            {
                "prompt": "无人物的纯风景山谷",
                "reference_indices": [0],
                "reference_roles": ["background"],
            },
            {
                "prompt": "新陌生角色模仿该姿势",
                "use_identity_reference": False,
                "reference_indices": [0],
                "reference_roles": ["pose"],
            },
        )
        for args in cases:
            with self.subTest(args=args):
                self.assertEqual(
                    resolve_identity_reference_call(session, "image.edit", args),
                    ("image.edit", args),
                )

    def test_existing_reference_ids_not_duplicated_and_non_base_saved_ref_still_appends_base(self):
        session = _make_session()
        already_bound = {
            "prompt": "模仿图一姿势",
            "reference_indices": [0],
            "reference_ids": ["base-face"],
            "reference_roles": ["pose", "identity"],
        }
        self.assertEqual(
            resolve_identity_reference_call(session, "image.edit", already_bound),
            ("image.edit", already_bound),
        )

        with_outfit = {
            "prompt": "按图一姿势穿图二衣服",
            "reference_indices": [0],
            "reference_ids": ["outfit-1"],
            "reference_roles": ["pose", "outfit"],
        }
        action, resolved = resolve_identity_reference_call(session, "image.edit", with_outfit)
        self.assertEqual(action, "image.edit")
        self.assertEqual(resolved["reference_ids"], ["outfit-1", "base-face"])
        self.assertEqual(resolved["reference_roles"], ["pose", "outfit", "identity"])

    def test_single_slot_route_degrades_gracefully_for_attachment_only_calls(self):
        session = _make_session()
        attachment_only = {
            "prompt": "模仿姿势",
            "reference_indices": [0],
            "reference_roles": ["pose"],
        }
        saved_full = {
            "prompt": "穿这件衣服自拍",
            "reference_indices": [],
            "reference_ids": ["outfit-1"],
            "reference_roles": ["outfit"],
        }
        with patch("astrbot_host.model_route_material.image_edit_reference_limit", return_value=1):
            self.assertEqual(
                resolve_identity_reference_call(session, "image.edit", attachment_only),
                ("image.edit", attachment_only),
            )
            with self.assertRaises(TaskError) as error:
                resolve_identity_reference_call(session, "image.edit", saved_full)
            self.assertEqual(error.exception.code, "image_identity_reference_limit")

    def test_ambiguous_malformed_or_missing_base_calls_stay_unchanged_and_reanchor_aligns(self):
        session = _make_session()
        for args in (
            {"prompt": "模仿姿势", "reference_roles": ["pose"]},
            {"prompt": "模仿姿势", "reference_indices": [], "reference_roles": ["pose"]},
            {"prompt": "模仿姿势", "reference_indices": [0], "reference_roles": ["pose", "scene"]},
            {"prompt": "模仿姿势", "reference_indices": [0, 0], "reference_roles": ["pose", "scene"]},
            {"prompt": "修原图"},
        ):
            with self.subTest(args=args):
                self.assertEqual(
                    resolve_identity_reference_call(session, "image.edit", args),
                    ("image.edit", args),
                )

        no_base_session = _make_session(has_base=False)
        pose_args = {"prompt": "模仿姿势", "reference_indices": [0], "reference_roles": ["pose"]}
        self.assertEqual(
            resolve_identity_reference_call(no_base_session, "image.edit", pose_args),
            ("image.edit", pose_args),
        )

        reanchor_session = _make_session(face_mismatch=True)
        action, resolved = resolve_identity_reference_call(reanchor_session, "image.edit", pose_args)
        self.assertEqual(action, "image.edit")
        self.assertEqual(resolved["reference_ids"], ["base-face"])
        self.assertEqual(resolved["reference_roles"], ["pose", "identity"])


class ReferenceRoleStyleIsolationTests(unittest.TestCase):
    def test_prompt_with_reference_roles_locks_identity_style_and_isolates_pose_style(self):
        pose_ref = ReferenceImage("in-0", b"pose-bytes", "in:0", "a" * 64, "pose")
        id_ref = ReferenceImage("base-face", b"id-bytes", "role:base-face", "b" * 64, "identity")

        bound_prompt = _prompt_with_reference_roles("standing on a rooftop at sunset", (pose_ref, id_ref))
        self.assertIn("Reference images are uploaded in this exact order:", bound_prompt)
        pose_line = f"image 1 = pose ({_REFERENCE_ROLE_INSTRUCTIONS['pose']})"
        id_line = f"image 2 = identity ({_REFERENCE_ROLE_INSTRUCTIONS['identity']})"
        self.assertIn(pose_line, bound_prompt)
        self.assertIn(id_line, bound_prompt)
        self.assertLess(bound_prompt.index(pose_line), bound_prompt.index(id_line))

        # Identity locks facial/hair appearance + original art style, linework, and cel/shading texture.
        id_lower = _REFERENCE_ROLE_INSTRUCTIONS["identity"].lower()
        for keyword in ("identity", "art style", "linework", "shading"):
            self.assertIn(keyword, id_lower)

        # Pose extracts pose/action/expression/framing only and explicitly forbids copying style/face/palette/outlines.
        pose_lower = _REFERENCE_ROLE_INSTRUCTIONS["pose"].lower()
        for keyword in ("pose", "action", "expression", "framing", "do not copy", "art style", "face", "color palette", "outlines"):
            self.assertIn(keyword, pose_lower)

        # Single reference stays clean without multi-image preamble.
        self.assertEqual(_prompt_with_reference_roles("solo portrait", (id_ref,)), "solo portrait")


class PrimaryEditRouteLimitAndNaiFallbackTests(unittest.IsolatedAsyncioTestCase):
    def _make_port(self, edit_routes, endpoints, *, nai_available=True):
        api = NS(output_configuration=lambda: {
            "settings": {
                "enabled": True,
                "operation_routes": {"generate": list(edit_routes), "edit": list(edit_routes)},
                "endpoints": list(endpoints),
            },
            "nai": {"available": nai_available, "operations": ["generate", "edit"]},
        })
        return NS(image_extension_api=lambda: api)

    def test_edit_reference_limit_follows_primary_active_route_not_low_limit_backup(self):
        from astrbot_host.model_route_material import image_edit_reference_limit

        endpoints = [
            {"id": "disabled", "enabled": False, "base_url": "https://disabled.example",
             "platform": "openai", "model": "x", "max_reference_images": 2},
            {"id": "primary", "enabled": True, "base_url": "https://primary.example",
             "platform": "openai", "model": "img-a", "max_reference_images": 4},
            {"id": "backup", "enabled": True, "base_url": "https://backup.example",
             "platform": "openai", "model": "img-b", "max_reference_images": 1},
        ]

        port_online_first = self._make_port(["online:primary", "online:backup", "nai"], endpoints)
        self.assertEqual(image_edit_reference_limit(port_online_first), 4)

        port_skip_disabled = self._make_port(["online:disabled", "online:primary", "nai"], endpoints)
        self.assertEqual(image_edit_reference_limit(port_skip_disabled), 4)

        port_nai_first = self._make_port(["nai", "online:primary"], endpoints)
        self.assertEqual(image_edit_reference_limit(port_nai_first), 1)

        # resolve_identity_reference_call uses the primary route limit (4) rather than backup nai (1).
        session = _make_session()
        session.application.native_tool_port = port_online_first
        action, resolved = resolve_identity_reference_call(session, "image.edit", {
            "prompt": "角色模仿附图动作",
            "reference_indices": [0],
            "reference_roles": ["pose"],
        })
        self.assertEqual(action, "image.edit")
        self.assertEqual(resolved["reference_ids"], ["base-face"])
        self.assertEqual(resolved["reference_roles"], ["pose", "identity"])

    async def test_primary_keeps_multi_refs_and_nai_fallback_gracefully_trims_to_core_ref(self):
        import io
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from PIL import Image as PilImage

        from astrbot_host.native_extensions.image_native import output_routing
        from astrbot_host.native_extensions.image_native.nai_backend import NAIImageBackend
        from astrbot_host.native_extensions.image_native.types import BackendResult, ImageInvocation

        def _png(color):
            buf = io.BytesIO()
            PilImage.new("RGB", (8, 8), color).save(buf, format="PNG")
            return buf.getvalue()

        pose_bytes = _png((20, 180, 60))
        id_bytes = _png((120, 40, 200))
        edit_bytes = _png((220, 60, 40))
        mask_bytes = _png((255, 255, 255))
        out_bytes = _png((30, 90, 220))

        pose_ref = ReferenceImage("in-0", pose_bytes, "in:0", "a" * 64, "pose")
        id_ref = ReferenceImage("base-face", id_bytes, "role:base-face", "b" * 64, "identity")
        co_ref = ReferenceImage("co-1", edit_bytes, "role:co-1", "c" * 64, "outfit")
        edit_ref = ReferenceImage("src-0", edit_bytes, "in:src", "d" * 64, "edit_source")
        mask_ref = ReferenceImage("mask-0", mask_bytes, "in:mask", "e" * 64, "edit_mask")

        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            out_file = root / "nai_out.png"
            out_file.write_bytes(out_bytes)
            nai_requests = []

            class FakeNaiApi:
                def status(self):
                    return {"call_mode": "openai", "operations": ["generate", "edit", "mask_edit"]}

                def capability_status(self, _owner):
                    return {"available": True, "operations": ["generate", "edit", "mask_edit"]}

                async def generate_for_companion(self, _owner, req):
                    snapshot = dict(req)
                    snapshot["ref_bytes"] = [
                        Path(p).read_bytes() for p in (req.get("reference_image_paths") or ())
                    ]
                    nai_requests.append(snapshot)
                    return {"handled": True, "image_path": str(out_file)}

            fake_api = FakeNaiApi()
            fake_star = NS(activated=True, star_cls=NS(extension_api=fake_api))
            fake_ctx = NS(get_registered_star=lambda _name: fake_star)
            settings = {
                "enabled": True,
                "backend": "auto",
                "operation_routes": {"generate": ["online:primary", "nai"], "edit": ["online:primary", "nai"]},
                "endpoints": [{
                    "id": "primary", "enabled": True, "base_url": "https://primary.example",
                    "platform": "openai", "model": "img-a", "max_reference_images": 4,
                }],
            }
            router = output_routing.OutputRoutingBackend(settings, root / "routes", context=fake_ctx)
            inv = ImageInvocation(
                scope_key="test:scope",
                request_id="req-1",
                invocation_id="inv-1",
                origin_key="origin-1",
                operation="edit",
                prompt="character posing in sunset light",
                negative_prompt="",
                parameters={},
                reference_ids=("in-0", "base-face"),
                envelope={"arguments": {"subject_mode": "character"}},
            )

            # 1) When primary (limit=4) succeeds, it receives ALL references untrimmed.
            seen_primary = []

            async def _primary_ok(_self, _inv, refs, dispatch):
                await dispatch()
                seen_primary.append(tuple(r.role for r in refs))
                return BackendResult(images=(out_bytes,), receipt={"backend": "online", "endpoint_id": "primary"})

            with patch.object(output_routing.OnlineImageBackend, "execute", _primary_ok):
                res_ok = await router.execute(inv, (pose_ref, id_ref), lambda: None)
            self.assertEqual(res_ok.receipt["endpoint_id"], "primary")
            self.assertEqual(seen_primary, [("pose", "identity")])

            # 2) When primary fails (429) and falls back to NAI (limit=1), NAI keeps identity & logs info.
            async def _primary_429(_self, _inv, _refs, _dispatch):
                raise output_routing.Rejected(
                    "backend_rate_limited", endpoint_id="primary", reason="http_429",
                    detail="rate limited", switchable=True,
                    kind=output_routing.REJECTED_RATE, scope=output_routing.SCOPE_ENDPOINT,
                )

            with patch.object(output_routing.OnlineImageBackend, "execute", _primary_429), \
                    self.assertLogs("astrbot_host.native_extensions.image_native.nai_backend", level="INFO") as logs:
                res_fb = await router.execute(inv, (pose_ref, id_ref), lambda: None)

            self.assertEqual(res_fb.receipt["backend"], "nai")
            self.assertEqual(res_fb.receipt["references_trimmed"], {"provided": 2, "kept": 1, "kept_role": "identity"})
            self.assertEqual(nai_requests[-1]["reference_roles"], ["identity"])
            self.assertEqual(nai_requests[-1]["ref_bytes"], [id_bytes])
            self.assertTrue(any("edit reference limit trimmed references" in line for line in logs.output))

            # 3) Direct NAI edit with (identity, outfit) keeps identity; (pose, edit_source) keeps edit_source;
            #    mask_edit NEVER trims and keeps both edit_source + edit_mask.
            nai_backend = NAIImageBackend(fake_ctx, root / "nai-direct")
            await nai_backend.execute(inv, (id_ref, co_ref), lambda: None)
            self.assertEqual(nai_requests[-1]["reference_roles"], ["identity"])
            self.assertEqual(nai_requests[-1]["ref_bytes"], [id_bytes])

            await nai_backend.execute(inv, (pose_ref, edit_ref), lambda: None)
            self.assertEqual(nai_requests[-1]["reference_roles"], ["edit_source"])
            self.assertEqual(nai_requests[-1]["ref_bytes"], [edit_bytes])

            mask_inv = ImageInvocation(
                scope_key="test:scope",
                request_id="req-2",
                invocation_id="inv-2",
                origin_key="origin-1",
                operation="mask_edit",
                prompt="replace sky",
                negative_prompt="",
                parameters={},
                reference_ids=("src-0", "mask-0"),
                envelope={},
            )
            await nai_backend.execute(mask_inv, (edit_ref, mask_ref), lambda: None)
            self.assertEqual(nai_requests[-1]["reference_roles"], ["edit_source", "edit_mask"])
            self.assertEqual(nai_requests[-1]["ref_bytes"], [edit_bytes, mask_bytes])


if __name__ == "__main__":
    unittest.main()
