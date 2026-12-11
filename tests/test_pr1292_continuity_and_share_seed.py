"""Tests for PR #1292 remaining delta: single-partner cross-day continuity guard and end-to-end share_seed."""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timedelta, timezone
import json
from types import SimpleNamespace
import unittest
from zoneinfo import ZoneInfo

from companion_v2.agenda.models import Schedule
from companion_v2.agenda.planning_inputs import (
    _has_single_private_partner,
    _is_journal_continuity_sources,
    _role_continuity_summary,
)
from companion_v2.agenda.planning_output import (
    _normalize_share_seed,
    parse_intervention,
    parse_output,
)
from companion_v2.execution.models import encode
from companion_v2.foundation.refs import (
    AudienceRef,
    RoleOwnerRef,
    ScopeKind,
    ScopeRef,
    SourceRef,
    SubjectKind,
    SubjectRef,
    VersionRef,
)
from companion_v2.proactive.calendar_events import CalendarContactEvents, SOURCE_OWNER as CALENDAR_OWNER
from companion_v2.proactive.material_pool import _record_projection
from companion_v2.role_work.journal import (
    JournalContext,
    JournalDerivatives,
    JournalDraft,
    JournalKey,
    JournalKind,
    JournalRef,
)
from companion_v2.sources.models import SourceRecord
from tests.test_host_application import HostFixture
from tests.test_management_access import NOW, ROLE, SCOPE


SHANGHAI = ZoneInfo("Asia/Shanghai")


def _context(scope: ScopeRef, role_id: str = ROLE.subject_id):
    return SimpleNamespace(
        scope=scope,
        role_binding=SimpleNamespace(role=SimpleNamespace(subject_id=role_id)),
    )


class SinglePartnerContinuityTests(HostFixture, unittest.IsolatedAsyncioTestCase):
    async def test_single_private_partner_projects_sanitized_continuity_while_multi_window_or_group_excludes_it(self):
        host = await self.start(self.host())
        app = host.application
        batch = host.receive(self.event("m1", text="你好")).unwrap()
        ctx = self.context(app, batch)
        app.state_maintenance.bind(ctx, "角色设定")
        owner = RoleOwnerRef(ctx.scope.installation_id, ctx.scope.bot_id, ctx.role_binding.role.subject_id)

        day = NOW.astimezone(SHANGHAI).date()
        yesterday = (day - timedelta(days=1)).isoformat()

        conv_src = SourceRef(
            "conv-turn-1", "conversation.history", ctx.scope, VersionRef("conv-turn-1", 1), NOW - timedelta(hours=4),
        )
        app.messages.sources.publish(
            SourceRecord(conv_src, ctx.audience, "h-conv-1", "私聊原始消息"),
            observed_at=NOW - timedelta(hours=4),
        ).unwrap()

        self.assertTrue(_is_journal_continuity_sources((conv_src,)))

        diary_key = JournalKey(owner, JournalKind.DIARY, yesterday)
        saved = app.role_journal.save(
            JournalDraft(
                context=JournalContext(diary_key, ctx.scope, "Asia/Shanghai"),
                body="今天在阳台听雨，想到明天想把画框擦干净。",
                summary="不该绕过衍生直接暴露的正文摘要",
                afterglow="",
                sources=(conv_src,),
            ),
            expected_revision=0,
            operation_id="single-partner-diary",
            observed_at=NOW - timedelta(hours=3),
        )
        app.role_journal.save_derivatives(
            JournalDerivatives(
                JournalRef(diary_key, saved.head.revision),
                summary="阳台听雨后的轻快余绪",
                continuity="明天想把书桌和画框一起收拾清爽",
            ),
            operation_id="single-partner-deriv",
            observed_at=NOW - timedelta(hours=2),
        )

        # 1. Verified single private partner (and zero group windows): sanitized derivative continuity enters planning!
        cont_single = _role_continuity_summary(app, ctx, NOW, SHANGHAI)
        self.assertIsNotNone(cont_single)
        afterglows = cont_single.get("recent_journal_afterglow") or []
        self.assertEqual(len(afterglows), 1)
        self.assertEqual(afterglows[0]["afterglow"], "明天想把书桌和画框一起收拾清爽")
        self.assertEqual(cont_single["yesterday_rhythm_residue"]["lingering_thought"], "明天想把书桌和画框一起收拾清爽")

        # 2. Adding a second private partner binding on the same role immediately blocks conversation-backed diaries!
        second_peer_scope = replace(
            ctx.scope,
            kind=ScopeKind.PRIVATE,
            native_scope_id="second-user-999",
            conversation_id="conv-second-999",
            session_id="sess-second-999",
        )
        second_ctx = _context(second_peer_scope, role_id=owner.persona_id)
        app.state_maintenance.bindings["second-peer"] = (second_ctx, "角色设定")
        self.assertFalse(_has_single_private_partner(app, ctx, owner, []))
        self.assertIsNone(_role_continuity_summary(app, ctx, NOW, SHANGHAI))

        # 3. Replacing second private peer with a group window sharing the role also blocks conversation-backed diaries!
        del app.state_maintenance.bindings["second-peer"]
        group_scope = replace(
            ctx.scope,
            kind=ScopeKind.GROUP,
            native_scope_id="group-shared-888",
            conversation_id="conv-group-888",
            session_id="sess-group-888",
        )
        group_ctx = _context(group_scope, role_id=owner.persona_id)
        app.state_maintenance.bindings["shared-group"] = (group_ctx, "角色设定")
        self.assertFalse(_has_single_private_partner(app, ctx, owner, []))
        self.assertIsNone(_role_continuity_summary(app, ctx, NOW, SHANGHAI))


class ShareSeedProducerAndConsumerTests(unittest.TestCase):
    def _daily_job(self):
        at = datetime(2026, 12, 11, 9, 0, tzinfo=SHANGHAI)
        end = datetime(2026, 12, 12, 0, 0, tzinfo=SHANGHAI)
        return {
            "mode": "daily",
            "slot": "daily:Asia/Shanghai:2026-12-11",
            "at": at,
            "end": end,
            "settings": {"planning_timezone": "Asia/Shanghai", "planning_max_items": 8},
            "goal_refs": {},
            "calendar_refs": {},
            "existing": set(),
            "occupied_intervals": (),
        }

    def test_normalize_share_seed_and_parse_output_and_intervention(self):
        self.assertEqual(_normalize_share_seed(None), "")
        self.assertEqual(_normalize_share_seed("  风吹过来把书页掀乱了 \n "), "风吹过来把书页掀乱了")
        self.assertEqual(len(_normalize_share_seed("念" * 80)), 48)
        with self.assertRaises(ValueError):
            _normalize_share_seed(123)

        job = self._daily_job()
        accepted, rejected = parse_output(
            json.dumps({
                "items": [
                    {
                        "title": "阳台泡茶看书",
                        "start": "2026-12-11T14:00:00+08:00",
                        "minutes": 45,
                        "detail": "泡一壶乌龙，翻两章小说",
                        "presence": "看书中",
                        "interruptibility": "free",
                        "share_seed": "刚翻到好笑的一段差点喷茶",
                    }
                ]
            }, ensure_ascii=False),
            job,
        )
        self.assertEqual(rejected, ())
        self.assertEqual(len(accepted), 1)
        _event, basis = accepted[0]
        self.assertEqual(basis["share_seed"], "刚翻到好笑的一段差点喷茶")

        # Intervention create also preserves share_seed
        inter_job = {
            **job,
            "material": {"calendar": []},
        }
        changes, inter_rejected = parse_intervention(
            {
                "changes": [
                    {
                        "action": "create",
                        "title": "下楼买热可可",
                        "start": "2026-12-11T16:00:00+08:00",
                        "minutes": 25,
                        "detail": "顺路去街角便利店买一杯热可可",
                        "share_seed": "冷风一吹突然好想喝热可可",
                    }
                ]
            },
            inter_job,
        )
        self.assertEqual(inter_rejected, ())
        self.assertEqual(len(changes), 1)
        self.assertEqual(changes[0]["share_seed"], "冷风一吹突然好想喝热可可")

    def test_proactive_calendar_events_and_material_pool_consume_share_seed(self):
        due = datetime(2026, 12, 11, 14, 0, tzinfo=SHANGHAI)
        record = {
            "id": "plan-1",
            "revision": 1,
            "kind": "role_plan",
            "state": "accepted",
            "title": "阳台泡茶看书",
            "detail": "泡一壶乌龙，翻两章小说",
            "presence": "看书中",
            "duration_minutes": 45,
            "schedule": json.loads(encode(Schedule(due, "Asia/Shanghai"))),
            "planning": {"mode": "daily", "share_seed": "刚翻到好笑的一段差点喷茶"},
            "updated_at": due.astimezone(timezone.utc).isoformat(),
        }
        material = CalendarContactEvents._material(record, 0, due, phase="role_plan_finished")
        self.assertEqual(material["event"], "role_plan_window_concluded")
        self.assertEqual(material["share_seed"], "刚翻到好笑的一段差点喷茶")

        # Without share_seed, key is omitted cleanly
        record_no_seed = {**record, "planning": {"mode": "daily"}}
        material_no_seed = CalendarContactEvents._material(record_no_seed, 0, due, phase="role_plan_finished")
        self.assertNotIn("share_seed", material_no_seed)

        # Proactive material pool renders share_seed into note
        ref = SourceRef("cal-src-1", CALENDAR_OWNER, SCOPE, VersionRef("cal-src-1", 1), due.astimezone(timezone.utc))
        src_rec = SourceRecord(
            ref,
            AudienceRef(SCOPE, (SubjectRef(SCOPE.installation_id, SubjectKind.HUMAN, "u1"),)),
            "h-cal-1",
            json.dumps(material, ensure_ascii=False),
        )
        projected = _record_projection(src_rec, {}, due.astimezone(timezone.utc) + timedelta(minutes=50))
        self.assertIsNotNone(projected)
        self.assertEqual(projected["note"], "随口想分享的小念头：刚翻到好笑的一段差点喷茶")


if __name__ == "__main__":
    unittest.main()
