"""Regression: 7.6.11 voice_prosody_* fields must be overridable per private member.

PR #1585 added 15 ``voice_prosody_*`` reply fields (`VoiceReplyPolicy` /
`reply_settings.py`) and registered them as role/window shared fields, but the
private-member override layer (`PRIVATE_REPLY_FIELDS`, consumed by
`member_settings` / `configure_member` / account-link reply catalog) was not
updated. A member could neither see nor override/reset prosody settings and
`configure_member` rejected them with ``reply_configuration_invalid``.

This test pins both halves: the frozenset itself and the real
`AcquaintanceWebAPI.member_settings` / `configure_member` round trip.
"""

import json
import unittest
from types import SimpleNamespace as NS
from unittest.mock import patch

from astrbot_host.acquaintance_api import AcquaintanceWebAPI
from companion_v2.conversation.reply_settings import GROUP as REPLY_GROUP
from companion_v2.relationships.private_management import PRIVATE_REPLY_FIELDS
from tests.multi_host_support import MultiFixture
from tests.test_person_authorization import _Query, _body

PROSODY_FIELDS = (
    "voice_prosody_enabled", "voice_prosody_rhythm", "voice_prosody_tidy",
    "voice_prosody_shape_enabled", "voice_prosody_emotion_shape",
    "voice_prosody_extension_id",
    "voice_prosody_zh_pitch", "voice_prosody_zh_tempo", "voice_prosody_zh_eq",
    "voice_prosody_ja_pitch", "voice_prosody_ja_tempo", "voice_prosody_ja_eq",
    "voice_prosody_en_pitch", "voice_prosody_en_tempo", "voice_prosody_en_eq",
)


class PrivateReplyProsodyFieldSetTests(unittest.TestCase):
    def test_all_prosody_fields_are_private_reply_overridable(self):
        missing = [field for field in PROSODY_FIELDS if field not in PRIVATE_REPLY_FIELDS]
        self.assertEqual(missing, [], "PRIVATE_REPLY_FIELDS missing voice_prosody_* fields")
        self.assertEqual(len(PROSODY_FIELDS), 15)

    def test_prosody_fields_exist_in_reply_contract(self):
        from companion_v2.conversation.reply_settings import configuration_fields
        from companion_v2.conversation.segmentation import SegmentationPolicy

        fields = configuration_fields(SegmentationPolicy(), False, 0)
        declared = {field.field_id.removeprefix(REPLY_GROUP + ".") for field in fields}
        missing = [field for field in PROSODY_FIELDS if field not in declared]
        self.assertEqual(missing, [], "reply contract missing voice_prosody_* fields")


class PrivateReplyProsodyMemberApiTests(MultiFixture, unittest.IsolatedAsyncioTestCase):
    async def ready(self):
        app = await self.start_host()
        await self.controller.receive_claimed(self.event("first", "first-input"))
        self.api = AcquaintanceWebAPI(self.controller)
        return app

    def person(self, target="first"):
        context = self.controller.authority.context(target, "role-a")
        return {"subject_id": context.actor.subject.subject_id,
                "route": {"platform": context.scope.platform, "bot_id": context.scope.bot_id,
                          "account_id": context.scope.account_id, "role_id": context.role_binding.role.subject_id}}

    async def send(self, action, *, person=None, command=None, username="member-admin"):
        person = person or self.person()
        query = "&".join(key + "=" + value for key, value in
                         {"subject_id": person["subject_id"], **person["route"]}.items()) if command is None else ""
        payload = json.dumps(command or {}, ensure_ascii=False).encode("utf-8")
        with patch("astrbot_host.acquaintance_api.request",
                   NS(username=username, query=_Query(query), body=_body(payload))):
            return await getattr(self.api, action)()

    async def test_member_settings_expose_and_override_reset_prosody_fields(self):
        await self.ready()
        person = self.person()
        listed = await self.send("member_settings", person=person)
        self.assertEqual(listed["status"], "ok", listed)
        reply = listed["data"]["sections"]["reply"]
        for field in PROSODY_FIELDS:
            self.assertIn(field, reply["editable_fields"])
            self.assertIn(field, reply["settings"])
            self.assertIn(field, reply["fields"])

        saved = await self.send("configure_member", command={**person, "operation_key": "probe-prosody-pitch",
            "sections": {"reply": {"edit_token": reply["edit_token"],
                                    "changes": {"voice_prosody_zh_pitch": 1.02}}}})
        self.assertEqual(saved["status"], "ok", saved)
        reply_after = saved["data"]["sections"]["reply"]
        self.assertEqual(reply_after["settings"]["voice_prosody_zh_pitch"], 1.02)
        self.assertTrue(reply_after["provenance"]["voice_prosody_zh_pitch"]["explicit"])

        reset = await self.send("configure_member", command={**person, "operation_key": "probe-prosody-reset",
            "sections": {"reply": {"edit_token": reply_after["edit_token"], "changes": {},
                                    "reset_to_inherit": ["voice_prosody_zh_pitch"]}}})
        self.assertEqual(reset["status"], "ok", reset)
        restored = reset["data"]["sections"]["reply"]
        self.assertEqual(restored["settings"]["voice_prosody_zh_pitch"], 1.0)
        self.assertFalse(restored["provenance"]["voice_prosody_zh_pitch"]["explicit"])

    async def test_account_link_reply_catalog_exposes_prosody_fields(self):
        from companion_v2.relationships.account_link_settings import catalog

        reply_fields = catalog()["reply"]
        missing = [field for field in PROSODY_FIELDS if REPLY_GROUP + "." + field not in reply_fields]
        self.assertEqual(missing, [], "account-link reply catalog missing voice_prosody_* fields")

    async def test_member_can_override_and_reset_prosody_enabled_with_normal_voice_field(self):
        await self.ready()
        person = self.person()
        listed = await self.send("member_settings", person=person)
        self.assertEqual(listed["status"], "ok", listed)
        reply = listed["data"]["sections"]["reply"]
        saved = await self.send("configure_member", command={**person, "operation_key": "probe-prosody-mixed",
            "sections": {"reply": {"edit_token": reply["edit_token"],
                                    "changes": {"voice_enabled": True, "voice_prosody_enabled": True}}}})
        self.assertEqual(saved["status"], "ok", saved)
        reply_after = saved["data"]["sections"]["reply"]
        self.assertTrue(reply_after["settings"]["voice_prosody_enabled"])
        self.assertTrue(reply_after["settings"]["voice_enabled"])

        reset = await self.send("configure_member", command={**person, "operation_key": "probe-prosody-mixed-reset",
            "sections": {"reply": {"edit_token": reply_after["edit_token"], "changes": {},
                                    "reset_to_inherit": ["voice_prosody_enabled"]}}})
        self.assertEqual(reset["status"], "ok", reset)
        restored = reset["data"]["sections"]["reply"]
        self.assertFalse(restored["settings"]["voice_prosody_enabled"])
        self.assertTrue(restored["settings"]["voice_enabled"])


if __name__ == "__main__":
    unittest.main()
