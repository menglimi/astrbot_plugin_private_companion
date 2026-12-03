"""Default base identity selection remains an authorized reference-backed call."""
from types import SimpleNamespace as NS
import unittest

from tests import astrbot_data_root  # noqa: F401
from astrbot_host.core_reply_image_prompt import resolve_identity_reference_call
from companion_v2.conversation.media.output_settings import resolve_image_subject_intent
from companion_v2.execution.models import TaskError


class BaseIdentityPolicyTests(unittest.TestCase):
    def setUp(self):
        self.session = NS(application=NS(native_tool_port=None), state={"_image_reference_material": {
            "references": [{"id": "base-face", "roles": ["identity"], "usage": {"base_identity": True}}]}},
            catalog=lambda: (NS(spec=NS(action="image.generate")), NS(spec=NS(action="image.edit"))))

    def test_generate_promotes_to_real_reference_edit(self):
        original = {"prompt": "角色自拍", "aspect_ratio": "3:4"}
        action, args = resolve_identity_reference_call(self.session, "image.generate", original)
        self.assertEqual(action, "image.edit")
        self.assertEqual(args["reference_ids"], ["base-face"])
        self.assertEqual(args["reference_indices"], [])
        self.assertEqual(args["reference_roles"], ["identity"])
        self.assertNotIn("reference_ids", original)
        self.assertEqual(args["aspect_ratio"], "3:4")

    def test_explicit_opt_out_stays_generate_and_disables_nai_fallback(self):
        original = {"prompt": "新人物肖像", "use_identity_reference": False}
        self.assertEqual(resolve_identity_reference_call(self.session, "image.generate", original),
                         ("image.generate", original))
        self.assertFalse(resolve_image_subject_intent(original, "image.generate")["allow_fallback_references"])

    def test_scene_or_existing_edit_does_not_acquire_identity(self):
        for action, args in (("image.generate", {"prompt": "无人物的纯风景"}),
                             ("image.generate", {"prompt": "海边", "subject_mode": "scene_only"}),
                             ("image.edit", {"prompt": "微调", "artifact_id": "existing"}),
                             ("image.edit", {"prompt": "修原图"}),
                             ("image.mask_edit", {"prompt": "蒙版内改动"})):
            with self.subTest(action=action, args=args):
                self.assertEqual(resolve_identity_reference_call(self.session, action, args), (action, args))

    def test_reference_based_role_picture_adds_base(self):
        args = {"prompt": "穿搭自拍", "reference_ids": ["outfit"], "reference_indices": [],
                "reference_roles": ["outfit"]}
        action, result = resolve_identity_reference_call(self.session, "image.edit", args)
        self.assertEqual(action, "image.edit")
        self.assertEqual(result["reference_ids"], ["outfit", "base-face"])
        self.assertEqual(result["reference_roles"], ["outfit", "identity"])

    def test_opt_out_with_selected_identity_is_rejected_before_upload(self):
        with self.assertRaises(TaskError) as error:
            resolve_identity_reference_call(self.session, "image.edit", {
                "prompt": "不要人设图", "use_identity_reference": False,
                "reference_ids": ["base-face"], "reference_roles": ["identity"], "reference_indices": []})
        self.assertEqual(error.exception.code, "image_identity_reference_conflict")

    def test_no_registered_base_or_edit_route_keeps_text_generation(self):
        args = {"prompt": "自拍"}
        self.session.catalog = lambda: (NS(spec=NS(action="image.generate")),)
        self.assertEqual(resolve_identity_reference_call(self.session, "image.generate", args), ("image.generate", args))
        self.session.state = {}
        self.assertEqual(resolve_identity_reference_call(self.session, "image.generate", args), ("image.generate", args))
