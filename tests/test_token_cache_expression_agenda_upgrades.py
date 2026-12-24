"""Unit tests for Deliverable 6B: deferred image guide, midnight calendar cache fix, state.maintain pre-busy, 64MiB VisualByteCache + layered history decay, StyleVectorIndex persistence/drift/poison, retired feedback regex, and agenda speaker-arrival trigger."""

from __future__ import annotations

import asyncio
import base64
from datetime import datetime, timedelta, timezone
import io
import json
from pathlib import Path
from types import SimpleNamespace as NS

import pytest
from PIL import Image

from astrbot.core.agent.message import ImageURLPart, Message, TextPart
from astrbot_host.core_reply_context import DAILY_CALENDAR_PIN_HEADER, build_core_reply_prompt
from astrbot_host.core_reply_image_prompt import inject_core_image_prompt
from astrbot_host.core_reply_media import (
    LayeredImageBudgetPolicy,
    VISUAL_BYTE_CACHE_MAX_BYTES,
    VisualByteCache,
)
from astrbot_host.core_reply_wire_projection import project_wire_messages
from companion_v2.agenda.models import AgendaTarget, Frequency, Schedule
from companion_v2.agenda.repository import AgendaRepository
from companion_v2.agenda.service import AgendaService
from companion_v2.conversation.agenda_tools import TOOL_FIELDS, resolve_agenda_action
from companion_v2.conversation.tool_loop import consolidated_agenda_specs
from companion_v2.expression import feedback
from companion_v2.expression.style_vector_index import (
    StyleRuleDescriptor,
    StyleVectorIndex,
)
from companion_v2.foundation.refs import OperationRef, ScopeKind, SubjectKind, SubjectRef, VersionRef
from companion_v2.identity_policy.models import AuthenticatedHostPrincipal, ResolvedIdentity
from companion_v2.storage.runtime import StorageRuntime
from tests.test_management_access import INSTALLATION, ROLE, SCOPE


def _make_png_data_url(width: int = 160, height: int = 160, color=(120, 180, 220)) -> str:
    img = Image.new("RGB", (width, height), color)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii")


def test_deferred_image_guide_slims_system_prompt_and_loads_on_demand():
    offered = (
        NS(spec=NS(action="image.generate")),
        NS(spec=NS(action="image.edit")),
    )
    values = {
        "trigger_mode": "rules",
        "image_delivery_mode": "auto_send",
        "deferred_image_guide_enabled": True,
    }
    app = NS(messages=NS(reference_materials=None), native_tool_port=None)

    # Casual non-image turn: system_prompt gets compact index (<600 chars) & turn_note is empty!
    req_casual = NS(system_prompt="人格前缀")
    sess_casual = NS(
        application=app,
        state={"_turn_notes": {}},
        prepared={"native_input": NS(text="今天晚饭吃什么", images=())},
    )
    inject_core_image_prompt(
        sess_casual, req_casual, offered, values, precomputed_reference_material=None,
    )
    assert "【图片能力索引】" in req_casual.system_prompt
    assert len(req_casual.system_prompt) < 700
    assert sess_casual.state["_turn_notes"]["image"] == ""

    # Image-intent turn: system_prompt stays BYTE-IDENTICAL (KV-cache preserved!) while full guide loads into turn_note!
    req_img = NS(system_prompt="人格前缀")
    sess_img = NS(
        application=app,
        state={"_turn_notes": {}},
        prepared={
            "native_input": NS(text="给我画一张雪夜琴房", images=()),
            "laya_turn_bundle": NS(media_request="image_gen", tool_need="image"),
        },
    )
    inject_core_image_prompt(
        sess_img, req_img, offered, values, precomputed_reference_material=None,
    )
    assert req_img.system_prompt == req_casual.system_prompt  # 100% invariant!
    assert "image_reference_material" in sess_img.state["_turn_notes"]["image"]


def test_midnight_calendar_moved_out_of_static_system_prompt_prefix():
    app = NS(
        runtime=None,
        background_history=None,
        messages=NS(
            role_profile_context=None,
            acquaintance=NS(card_contribution=lambda *_a, **_kw: None),
            knowledge=None,
            proactive_inspirations=None,
            relationship_profile_context=None,
            memory_context=None,
            relationship_context=None,
            life_context=None,
            role_growth_context=None,
            role_self_review_context=None,
            open_items_context=None,
            role_state_context=None,
            expression_style_context=None,
            group_context=NS(authorize=lambda *_a: None),
            group_network=NS(contribution=lambda *_a, **_kw: None),
            group_memory=NS(context=NS(capture=lambda *_a: {}, contributions=lambda *_a: ())),
        ),
        perception_settings=NS(capture=lambda *_a: {"settings": {
            "guidance": "",
            "calendar_enabled": True,
            "current_time_enabled": True,
            "holiday_enabled": True,
            "holiday_country": "CN",
            "lunar_enabled": True,
            "almanac_enabled": False,
            "automatic_solar_terms_enabled": True,
            "calendar_timezone": "Asia/Shanghai",
            "platform_enabled": False,
            "model_route_enabled": False,
            "configured_modalities_enabled": False,
        }}),
        router=NS(profiles={}),
    )
    ctx = NS(
        scope=NS(kind=ScopeKind.PRIVATE, installation_id="inst-1", platform="qq", key="priv-1"),
        key="priv-ctx",
        actor=NS(principal="user-1"),
        role_binding=NS(role="role-a"),
    )
    # 2026-12-22 23:55 Asia/Shanghai (冬至) vs 2026-12-23 00:05 Asia/Shanghai (next day)
    before_midnight = datetime(2026, 12, 22, 15, 55, tzinfo=timezone.utc)
    after_midnight = datetime(2026, 12, 22, 16, 5, tzinfo=timezone.utc)
    p1 = build_core_reply_prompt(app, ctx, NS(text="晚安", event_id="e1"), at=before_midnight)
    p2 = build_core_reply_prompt(app, ctx, NS(text="还没睡", event_id="e2"), at=after_midnight)

    # DAILY_CALENDAR_PIN_HEADER is NEVER pinned into static system_prompt prefix!
    assert DAILY_CALENDAR_PIN_HEADER not in p1.stable_instruction
    assert DAILY_CALENDAR_PIN_HEADER not in p2.stable_instruction
    assert p1.stable_instruction == p2.stable_instruction
    # Calendar context stays cleanly in dynamic perception_context tail!
    assert "local_calendar_context" in p1.perception_context
    assert "local_calendar_context" in p2.perception_context


def test_state_maintain_pre_busy_check_defers_before_prepare_or_llm():
    from companion_v2.role_work.state.maintenance import StateMaintenance

    now = datetime(2026, 12, 23, 2, 0, tzinfo=timezone.utc)
    prepare_called = []

    class _StubMaint(StateMaintenance):
        def __init__(self):
            self.closed = False
            self.runtime = NS(read_one=lambda *_a, **_kw: None)
            self.tasks = NS(now=lambda: now)
            self.gateway = NS(ledger=NS(background_deferral=lambda *_a, **_kw: None))
            self.bindings = {"ctx-1": (None, "persona-inst", None)}

        def foreground_busy(self, _context):
            return True

        def prepare(self, *_a, **_kw):
            prepare_called.append(True)
            raise AssertionError("prepare() must NOT run when foreground is busy!")

    maint = _StubMaint()
    ctx = NS(key="ctx-1", scope=NS(key="s1"), role_binding=NS(role="r1"))
    res = asyncio.run(maint.run(ctx, "persona-inst", "req-busy-1"))
    assert res["state"] == "deferred"
    assert res["reason"] == "state_foreground_busy"
    assert prepare_called == []


def test_visual_byte_cache_64mib_lru_and_layered_history_decay_fixes_acp_skip():
    assert VISUAL_BYTE_CACHE_MAX_BYTES == 64 * 1024 * 1024
    cache = VisualByteCache(max_bytes=2048, max_entries=10)
    cache[("k1", 128)] = ("x" * 900, 128, 128, 900)
    cache[("k2", 128)] = ("y" * 900, 128, 128, 900)
    assert len(cache) == 2
    assert cache.current_bytes == 1800
    # Touch k1 so k2 becomes LRU; adding k3 (900B) evicts k2 to stay <= 2048B!
    assert cache.get(("k1", 128)) is not None
    cache[("k3", 128)] = ("z" * 900, 128, 128, 900)
    assert cache.get(("k2", 128)) is None
    assert cache.get(("k1", 128)) is not None
    assert cache.current_bytes <= 2048

    # ACP history-image skip fix: 8 historical images (> total_image_limit=6) MUST decay/evict
    # even when preserve_history_images=True!
    messages = []
    for idx in range(8):
        url = _make_png_data_url(300, 300, (idx * 25, 100, 200))
        messages.append(Message(role="user", content=[
            TextPart(text=f"第 {idx + 1} 张历史图"),
            ImageURLPart(image_url=ImageURLPart.ImageURL(url=url)),
        ]))
        messages.append(Message(role="assistant", content=f"看到了第 {idx + 1} 张"))
    messages.append(Message(role="user", content="现在聊聊别的"))

    policy = LayeredImageBudgetPolicy(enabled=True, active_image_limit=3, thumbnail_image_limit=3)
    extras: dict = {"_companion_v2_core_reply_context": {"prepared": {"channel": "group", "event_ref": "ev-layered-hist"}}}
    ev = NS(get_extra=lambda k, d=None: extras.get(k, d), set_extra=lambda k, v: extras.__setitem__(k, v))
    projected, stats = project_wire_messages(
        messages,
        event=ev,
        preserve_history_images=True,
        layered_image_budget=policy,
    )
    assert stats.layered_images_evicted == 2
    assert stats.layered_images_decayed == 3


def test_style_vector_index_persistence_3probe_drift_guard_and_poison_isolation(tmp_path: Path):
    index = StyleVectorIndex()
    rules = [
        StyleRuleDescriptor("sig-1", "run-1", "situation: 晚安 | pattern: 简短道晚安"),
        StyleRuleDescriptor("sig-2", "run-1", "situation: 吐槽 | pattern: 轻快反问"),
        StyleRuleDescriptor("sig-3", "run-1", "situation: 提醒 | pattern: 直接提醒别忘"),
    ]
    vecs = [
        (1.0, 0.0, 0.0),
        (0.0, 1.0, 0.0),
        (0.0, 0.0, 1.0),
    ]
    fp = index.put_vectors("owner-a", rules, vecs, binding="embed-v1")

    # 1. Atomic disk float32 persistence roundtrip!
    disk_path = tmp_path / "style_vec.json"
    assert index.save_to_file(disk_path, "owner-a") is True
    restored = StyleVectorIndex()
    assert restored.load_from_file(disk_path, "owner-a", expected_fingerprint=fp, expected_binding="embed-v1") is True
    assert len(restored.probe_texts_for("owner-a")) == 3
    hits = restored.rank_candidates("owner-a", (1.0, 0.0, 0.0), min_similarity=0.5)
    assert hits and hits[0].signal_id == "sig-1"

    # 2. SQLite runtime_metadata persistence roundtrip!
    rt = StorageRuntime.open(data_root=tmp_path / "rt", installation_id=INSTALLATION)
    try:
        assert restored.save_to_runtime(rt, "owner-a") is True
        restored_rt = StyleVectorIndex()
        assert restored_rt.load_from_runtime(rt, "owner-a", expected_fingerprint=fp, expected_binding="embed-v1") is True
        assert restored_rt.has_index("owner-a", expected_fingerprint=fp)

        # 3. 3-probe drift guard: 1st & 2nd drift keep index alive; healthy check resets streak;
        #    3 consecutive drift confirmations invalidate bucket for rebuild!
        drifted_probes = [(0.5, 0.5, 0.5), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0)]
        d1 = restored_rt.check_embedding_drift("owner-a", drifted_probes)
        assert d1["drifted"] is True and d1["confirmed"] is False and d1["streak"] == 1
        healthy = restored_rt.check_embedding_drift("owner-a", vecs)
        assert healthy["drifted"] is False and healthy["streak"] == 0
        for expected_streak in (1, 2):
            step = restored_rt.check_embedding_drift("owner-a", drifted_probes)
            assert step["confirmed"] is False and step["streak"] == expected_streak
        step3 = restored_rt.check_embedding_drift("owner-a", drifted_probes)
        assert step3["confirmed"] is True and step3["streak"] == 3
        assert restored_rt.has_index("owner-a") is False
    finally:
        rt.close()

    # 4. 24h poison-item isolation after 3 consecutive embed failures!
    t0 = 1_700_000_000.0
    assert index.record_embed_failure("owner-a", "poison-sig", now=t0) is False
    assert index.record_embed_failure("owner-a", "poison-sig", now=t0 + 10) is False
    assert index.record_embed_failure("owner-a", "poison-sig", now=t0 + 20) is True
    assert index.is_poison_quarantined("owner-a", "poison-sig", now=t0 + 3600) is True
    assert index.is_poison_quarantined("owner-a", "poison-sig", now=t0 + 90000) is False


def test_agenda_reminder_speaker_arrival_trigger_and_schema(tmp_path: Path):
    # Tool schema & resolver accept trigger_on_speaker_id cleanly.
    assert "trigger_on_speaker_id" in TOOL_FIELDS["reminder.create"][1]
    canonical, payload = resolve_agenda_action("agenda.reminder", {
        "action": "create",
        "message": "记得把谱子发群里",
        "trigger_on_speaker_id": "202",
        "schedule": {"anchor": "2026-12-23T09:00:00+08:00", "timezone_name": "Asia/Shanghai"},
    })
    assert canonical == "reminder.create"
    assert payload["trigger_on_speaker_id"] == "202"
    specs = consolidated_agenda_specs(("reminder.create", "reminder.list"))
    rem_schema = json.loads(specs[0].parameters_json)
    assert "trigger_on_speaker_id" in rem_schema["properties"]

    # Service persists & matches ONLY the exact verified speaker_id without schema migration!
    rt = StorageRuntime.open(data_root=tmp_path / "agenda", installation_id=INSTALLATION)
    try:
        from companion_v2.identity_policy.models import AuthorizationTier
        svc = AgendaService(rt)
        svc.policy = NS(
            authorize=lambda *_a, **_kw: NS(is_success=True, failure=None, unwrap=lambda: NS(tier=AuthorizationTier.CORE), value=NS(tier=AuthorizationTier.CORE)),
            feature_access=lambda *_a, **_kw: NS(is_success=True, failure=None, unwrap=lambda: NS(tier=AuthorizationTier.CORE), value=NS(tier=AuthorizationTier.CORE)),
            register_object=lambda *_a, **_kw: None,
        )
        svc.identity = NS(
            resolve_role=lambda *_a, **_kw: NS(is_success=True, failure=None, unwrap=lambda: NS(role=ROLE, revision=1), value=NS(role=ROLE, revision=1)),
        )
        owner = SubjectRef(INSTALLATION, SubjectKind.HUMAN, "human-1")
        principal = AuthenticatedHostPrincipal(
            installation_id=INSTALLATION,
            host_id="host-1",
            platform="onebot",
            native_account_id="native-1",
            bot_id=SCOPE.bot_id,
            account_id=SCOPE.account_id,
        )
        actor = ResolvedIdentity(principal, owner, "bind-1", 1, 1)
        target = AgendaTarget(SCOPE, ROLE, owner)
        now = datetime(2026, 12, 23, 1, 0, tzinfo=timezone.utc)
        op = OperationRef("op-spk-1", "agenda", SCOPE, VersionRef("op-spk-1", 1), "op-spk-1")
        sched = Schedule(anchor=now, timezone_name="Asia/Shanghai", frequency=Frequency.ONCE)

        outcome = svc.create_reminder(
            actor,
            target=target,
            reminder_id="rem-speaker-202",
            operation=op,
            expected_role_revision=1,
            observed_at=now,
            schedule=sched,
            message="小白金一冒泡就提醒他交谱子",
            trigger_on_speaker_id="202",
        )
        assert outcome.is_success

        saved = svc.repository.reminder("rem-speaker-202")
        assert saved is not None
        assert saved.trigger_on_speaker_id == "202"

        # Wrong speaker does NOT trigger!
        assert svc.match_speaker_arrival_reminders(target=target, speaker_id="999", observed_at=now) == ()
        # Exact verified speaker triggers cleanly and completes once!
        hits = svc.match_speaker_arrival_reminders(
            target=target, speaker_id="202", observed_at=now + timedelta(minutes=5), mark_triggered=True,
        )
        assert len(hits) == 1
        assert hits[0].reminder_id == "rem-speaker-202"
        # Second arrival does not double-fire!
        assert svc.match_speaker_arrival_reminders(
            target=target, speaker_id="202", observed_at=now + timedelta(minutes=6),
        ) == ()
    finally:
        rt.close()
