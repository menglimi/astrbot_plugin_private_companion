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


if __name__ == "__main__":
    unittest.main()
