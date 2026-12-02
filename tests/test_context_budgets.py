"""Configurable context budgets for foreground reply modules and state maintenance."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
from types import SimpleNamespace
import pytest

from companion_v2.configuration.models import ConfigurationError
from companion_v2.conversation import (
    awareness_context,
    growth_context,
    open_items_context,
    perception_settings,
    private_reply_context,
    relationship_context,
    self_review_context,
)
from companion_v2.conversation.foreground import PromptMaterial, SealedForegroundContext
from companion_v2.execution.models import Outcome, encode, stamp
from companion_v2.foundation.refs import RoleOwnerRef, ScopeKind, SubjectKind, SubjectRef
from companion_v2.proactive import configuration as proactive_config
from companion_v2.proactive import inspirations, staged_prompts
from companion_v2.role_work.state import configuration as state_config
from companion_v2.role_work.state import maintenance_context


NOW = datetime(2026, 11, 30, 12, 0, tzinfo=timezone.utc)


def test_perception_settings_expose_and_bound_all_seven_foreground_context_budgets():
    expected_limits = {
        "private_reply_before_turns": private_reply_context.BEFORE_TURNS,
        "private_reply_after_turns": private_reply_context.AFTER_TURNS,
        "private_reply_before_chars": private_reply_context.BEFORE_CHARS,
        "private_reply_after_chars": private_reply_context.AFTER_CHARS,
        "relationship_context_limit": relationship_context.MAX_MEMORIES,
        "relationship_context_max_chars": relationship_context.MAX_PAYLOAD_CHARS,
        "growth_context_limit": growth_context.MAX_GROWTH_RECORDS,
        "growth_context_max_chars": growth_context.MAX_PAYLOAD_CHARS,
        "self_review_context_limit": self_review_context.MAX_ITEMS,
        "self_review_context_max_chars": self_review_context.MAX_PAYLOAD_CHARS,
        "open_items_context_limit": open_items_context.MAX_ITEMS,
        "open_items_context_max_chars": open_items_context.MAX_PAYLOAD_CHARS,
        "awareness_context_limit": awareness_context.MAX_ITEMS,
        "awareness_context_max_chars": awareness_context.MAX_PAYLOAD_CHARS,
        "inspirations_context_limit": inspirations.MAX_ITEMS,
        "inspirations_context_max_chars": inspirations.MAX_CHARS,
    }
    fields = {field.field_id: field for field in perception_settings.configuration_fields()}
    for name, maximum in expected_limits.items():
        assert perception_settings.DEFAULTS[name] == maximum
        assert perception_settings.CONTEXT_LIMITS[name] == maximum
        field = fields[f"conversation.perception.{name}"]
        assert field.default == maximum
        assert field.minimum == 0
        assert field.maximum == maximum

    # Zero disables cleanly and negative / over-cap values fail validation.
    zeroed = {**perception_settings.DEFAULTS, **{name: 0 for name in expected_limits}}
    assert perception_settings.validate(zeroed) == zeroed
    assert perception_settings.validate_snapshot({"calendar_enabled": True})["relationship_context_limit"] == 8

    for name, maximum in expected_limits.items():
        with pytest.raises(ConfigurationError):
            perception_settings.validate({**perception_settings.DEFAULTS, name: -1})
        with pytest.raises(ConfigurationError):
            perception_settings.validate({**perception_settings.DEFAULTS, name: maximum + 1})

    # Option helpers return explicit defaults normally and empty dicts with non_default_only=True.
    defaults = perception_settings.DEFAULTS
    assert perception_settings.private_reply_context_options(defaults, non_default_only=True) == {}
    assert perception_settings.relationship_context_options(defaults, non_default_only=True) == {}
    assert perception_settings.growth_context_options(defaults, non_default_only=True) == {}
    assert perception_settings.self_review_context_options(defaults, non_default_only=True) == {}
    assert perception_settings.open_items_context_options(defaults, non_default_only=True) == {}
    assert perception_settings.awareness_context_options(defaults, non_default_only=True) == {}
    assert perception_settings.inspirations_context_options(defaults, non_default_only=True) == {}
    assert perception_settings.relationship_context_options(
        {**defaults, "relationship_context_limit": 2}, non_default_only=True
    ) == {"limit": 2}


def test_private_reply_context_honors_before_after_turn_budgets(monkeypatch):
    scope = SimpleNamespace(kind=ScopeKind.PRIVATE)
    context = SimpleNamespace(scope=scope)
    native_input = SimpleNamespace(text="现在这条", at=NOW - timedelta(minutes=1), event_id="ev-cur")
    messages = SimpleNamespace(tasks=SimpleNamespace(authorize_context=lambda *a, **kw: Outcome.success(True)))

    # 0/0 disables private_reply_context completely without hitting dialogue storage.
    called = []
    monkeypatch.setattr(private_reply_context, "dialogue", lambda *a, **kw: called.append(kw) or ())
    assert private_reply_context.capture_private_reply_context(
        messages, context, native_input, at=NOW, before_turns=0, after_turns=0
    ) is None
    assert called == []

    earlier_rows = [
        {"speaker": "user", "text": f"旧话-{i}", "at": stamp(NOW - timedelta(minutes=10 - i)),
         "turn_id": f"t-{i}", "event_id": f"ev-{i}"}
        for i in range(5)
    ]
    later_rows = [
        {"speaker": "assistant", "text": f"后续回复-{i}", "at": stamp(NOW - timedelta(seconds=30 - i * 5)),
         "turn_id": f"a-{i}", "event_id": f"ev-a-{i}"}
        for i in range(4)
    ]

    def fake_dialogue(_messages, _ctx, _now, *, start=None, end=None, max_chars, **_kw):
        called.append(max_chars)
        return later_rows if start is not None else earlier_rows

    monkeypatch.setattr(private_reply_context, "dialogue", fake_dialogue)
    result = private_reply_context.capture_private_reply_context(
        messages, context, native_input, at=NOW, before_turns=2, after_turns=1,
        before_chars=300, after_chars=90,
    )
    assert called == [300, 90]
    assert len(result["before_input"]) == 2
    assert [row["turn_id"] for row in result["before_input"]] == ["t-3", "t-4"]
    assert len(result["after_input"]) == 1
    assert result["after_input"][0]["turn_id"] == "a-3"

    called.clear()
    before_only = private_reply_context.capture_private_reply_context(
        messages, context, native_input, at=NOW, before_chars=300, after_chars=0
    )
    assert called == [300]
    assert before_only["after_input"] == []
    assert before_only["current_inputs"][0]["text"] == native_input.text


def test_relationship_growth_self_review_and_open_items_capture_budgets():
    scope = SimpleNamespace(
        kind=ScopeKind.PRIVATE, installation_id="install", bot_id="bot",
        platform="qq", account_id="acc", native_scope_id="u1",
        conversation_id="c1", session_id="s1", is_resolved=True,
    )
    subject = SubjectRef("install", SubjectKind.HUMAN, "user-1")
    role = SubjectRef("install", SubjectKind.BOT, "role-1")
    context = SimpleNamespace(
        key="ctx-1", scope=scope,
        actor=SimpleNamespace(subject=subject),
        audience=SimpleNamespace(recipients=(subject,)),
        role_binding=SimpleNamespace(role=role),
    )

    # 1. RelationshipContext
    owner_ref = RoleOwnerRef("install", "bot", "role-1")
    memories = [
        SimpleNamespace(
            memory_id=f"rel-{i}", revision=1, owner=owner_ref, subject=subject, scope=scope,
            sources=(), kind=SimpleNamespace(value="habit"), interpretation=f"解读-{i}-" + ("甲" * 40),
            emotion_subject=None, observed_at=NOW,
        )
        for i in range(5)
    ]
    rel_ctx = relationship_context.RelationshipContext(
        SimpleNamespace(adopted_for_relationship=lambda **_kw: Outcome.success(memories))
    )
    assert rel_ctx.capture(context, NOW, limit=0)["references"] == []
    assert rel_ctx.capture(context, NOW, max_chars=0)["references"] == []
    capped = rel_ctx.capture(context, NOW, limit=2)
    assert len(capped["references"]) == 2 and capped["truncated"] is True
    one_size = len(rel_ctx._payload(memories[0]))
    char_capped = rel_ctx.capture(context, NOW, limit=5, max_chars=one_size + 5)
    assert len(char_capped["references"]) == 1 and char_capped["truncated"] is True

    # 2. ConversationRoleGrowthContext
    growth_items = [
        SimpleNamespace(reference={"growth_id": f"g-{i}", "revision": 1}, payload="x" * 100)
        for i in range(5)
    ]
    growth_ctx = growth_context.ConversationRoleGrowthContext(
        SimpleNamespace(candidates=lambda *_a: SimpleNamespace(items=growth_items, truncated=False, skipped=0))
    )
    assert growth_ctx.capture(context, NOW, limit=0)["references"] == []
    assert len(growth_ctx.capture(context, NOW, limit=2)["references"]) == 2
    assert len(growth_ctx.capture(context, NOW, limit=5, max_chars=250)["references"]) == 2

    # 3. ConversationSelfReviewContext
    fake_runtime = SimpleNamespace(read_one=lambda *_a: None)
    sr_ctx = self_review_context.ConversationSelfReviewContext(SimpleNamespace(runtime=fake_runtime))
    sr_refs = [{"item_id": f"sr-{i}", "run_id": "run-1"} for i in range(4)]
    sr_ctx._active = lambda *_a: list(sr_refs)
    sr_ctx._material = lambda ref, *_a: json.dumps({"id": ref["item_id"], "text": "y" * 80})
    assert sr_ctx.capture(context, NOW, limit=0)["references"] == []
    assert len(sr_ctx.capture(context, NOW, limit=2)["references"]) == 2
    sr_char_capped = sr_ctx.capture(context, NOW, limit=4, max_chars=150)
    assert len(sr_char_capped["references"]) == 1 and sr_char_capped["truncated"] is True

    # 4. OpenItemsReader / ConversationOpenItems
    memos = [
        SimpleNamespace(
            memo_id=f"m-{i}", revision=1, title=f"事项-{i}", body="内容" * 20,
            expires_at=None, schedule=None, sequence=0, completion_count=0,
            last_followup_at=None, followup_count=0, last_context_at=None,
            context_count=0, pinned=False, created_at=NOW - timedelta(minutes=i),
            expired=lambda _at: False,
        )
        for i in range(4)
    ]
    shared_rt = object()
    reader = open_items_context.OpenItemsReader(
        SimpleNamespace(runtime=shared_rt, list_memos=lambda *_a, **_kw: Outcome.success(memos)),
        SimpleNamespace(runtime=shared_rt),
    )
    open_ctx = open_items_context.ConversationOpenItems(reader)
    assert open_ctx.capture(context, NOW, limit=0)["references"] == []
    assert len(open_ctx.capture(context, NOW, limit=1)["references"]) == 1
    first_len = len(open_items_context._material(memos[0], at=NOW))
    open_char_capped = open_ctx.capture(context, NOW, limit=3, max_chars=first_len + 10)
    assert len(open_char_capped["references"]) == 1 and open_char_capped["truncated"] is True


def test_awareness_context_enforces_item_and_char_budgets_and_remains_valid():
    scope = SimpleNamespace(kind=ScopeKind.PRIVATE)
    context = SimpleNamespace(key="ctx-aw", scope=scope)
    payload = {
        "recent_group_activity": [
            {"at": stamp(NOW - timedelta(minutes=i)), "group_id": "g1", "topic": f"话题-{i}-" + ("话" * 30), "peers": 2}
            for i in range(5)
        ],
        "recent_window_transition": True,
    }
    aw = awareness_context.ConversationAwarenessContext(SimpleNamespace(snapshot=lambda *_a, **_kw: payload))
    assert aw.capture(context, NOW, max_items=0)["payload"] is None
    assert aw.capture(context, NOW, max_chars=0)["payload"] is None

    limited = aw.capture(context, NOW, max_items=2)
    awareness_context.ConversationAwarenessContext.validate_snapshot(limited, context)
    assert len(limited["payload"]["recent_group_activity"]) == 2

    tight = aw.capture(context, NOW, max_items=5, max_chars=220)
    awareness_context.ConversationAwarenessContext.validate_snapshot(tight, context)
    assert tight["payload"] is not None
    assert len(encode(tight["payload"])) <= 220


def test_inspirations_enforces_zero_and_reduced_budgets():
    scope = SimpleNamespace(kind=ScopeKind.PRIVATE)
    context = SimpleNamespace(key="ctx-insp", scope=scope)
    calls = []

    class DummyCM:
        def __enter__(self):
            return self
        def __exit__(self, *_a):
            return False

    runtime = SimpleNamespace(
        read_snapshot=lambda: DummyCM(),
        read_all=lambda sql, params=(): calls.append((sql, params)) or [],
    )
    history = SimpleNamespace(_authorize=lambda *_a: None, validation_scope=lambda: DummyCM())
    insp = inspirations.ProactiveInspirations(SimpleNamespace(runtime=runtime, history=history))

    assert insp.capture(context, NOW, limit=0)["entries"] == []
    assert insp.capture_contribution(context, NOW, max_chars=0) is None
    assert calls == []

    insp.capture(context, NOW, limit=3, max_chars=500)
    assert len(calls) == 1
    assert calls[0][1][-1] == 3


def test_state_maintenance_context_budgets_and_plan_history_limit(monkeypatch):
    # State maintenance context config fields & validation
    fields = {field.field_id: field for field in state_config.configuration_fields()}
    assert fields["role.state.maintenance_dialogue_lookback_days"].default == 3
    assert (fields["role.state.maintenance_dialogue_lookback_days"].minimum,
            fields["role.state.maintenance_dialogue_lookback_days"].maximum) == (1, 14)
    assert fields["role.state.maintenance_dialogue_limit"].default == 32
    assert (fields["role.state.maintenance_dialogue_limit"].minimum,
            fields["role.state.maintenance_dialogue_limit"].maximum) == (0, 64)
    assert fields["role.state.maintenance_dialogue_max_chars"].default == 10000
    assert (fields["role.state.maintenance_dialogue_max_chars"].minimum,
            fields["role.state.maintenance_dialogue_max_chars"].maximum) == (0, 20000)

    state_config.validate_maintenance_context(dict(state_config.DEFAULTS))
    with pytest.raises(ConfigurationError):
        state_config.validate_maintenance_context({**state_config.DEFAULTS, "maintenance_dialogue_lookback_days": 0})
    with pytest.raises(ConfigurationError):
        state_config.validate_maintenance_context({**state_config.DEFAULTS, "maintenance_dialogue_limit": 65})
    with pytest.raises(ConfigurationError):
        state_config.validate_maintenance_context({**state_config.DEFAULTS, "maintenance_dialogue_max_chars": 20001})

    # Runtime dialogue_start / recent_dialogue budget behavior
    ctx = SimpleNamespace(key="ctx-state")
    maint = SimpleNamespace(
        runtime=SimpleNamespace(read_one=lambda *_a: None),
        app=SimpleNamespace(messages=object()),
    )
    assert maintenance_context.dialogue_start(maint, ctx, NOW, lookback_days=7) == stamp(NOW - timedelta(days=7))

    captured_args = []
    monkeypatch.setattr(
        maintenance_context, "dialogue",
        lambda _msgs, _c, _at, **kw: captured_args.append(kw) or ({"at": stamp(NOW), "text": "hi"},),
    )
    assert maintenance_context.recent_dialogue(maint, ctx, NOW, start=stamp(NOW - timedelta(days=1)),
                                               end=stamp(NOW), limit=0) == ()
    assert captured_args == []
    items = maintenance_context.recent_dialogue(maint, ctx, NOW, start=stamp(NOW - timedelta(days=1)),
                                                end=stamp(NOW), limit=10, max_chars=2048)
    assert len(items) == 1
    assert captured_args[0]["limit"] == 10
    assert captured_args[0]["max_chars"] == 2048

    # Confirm planning_history_material_limit is registered and respected by plan_request_for.
    proactive_fields = {field.field_id: field for field in proactive_config.configuration_fields()}
    plan_field = proactive_fields["proactive.contact.planning_history_material_limit"]
    assert (plan_field.default, plan_field.minimum, plan_field.maximum) == (3, 0, 24)

    materials = tuple(
        PromptMaterial("delivery.history", "confirmed_background_message", json.dumps({"i": i}))
        for i in range(6)
    )
    base = SimpleNamespace(context=SealedForegroundContext(materials, (), ()))
    assert len(staged_prompts._compact_materials(base, history_count=0)) == 0
    assert len(staged_prompts._compact_materials(base, history_count=2)) == 2


def test_core_reply_prompt_forwards_non_default_foreground_budgets():
    from astrbot_host.core_reply_context import build_core_reply_prompt

    recorded = {}

    def recorder(name):
        def _capture(*_a, **kw):
            recorded[name] = kw
            return {}
        return _capture

    def make_owner(name):
        return SimpleNamespace(capture=recorder(name), contributions=lambda *_a: ())

    messages = SimpleNamespace(
        role_profile_context=None,
        acquaintance=SimpleNamespace(card_contribution=lambda *_a, **_kw: None),
        cross_window_context=SimpleNamespace(contribution=lambda *_a, **kw: recorded.__setitem__("awareness", kw) or None),
        knowledge=None,
        proactive_inspirations=SimpleNamespace(capture_contribution=lambda *_a, **kw: recorded.__setitem__("inspirations", kw) or None),
        relationship_profile_context=None,
        memory_context=None,
        relationship_context=make_owner("relationship"),
        life_context=None,
        role_growth_context=make_owner("growth"),
        role_self_review_context=make_owner("self_review"),
        open_items_context=make_owner("open_items"),
        role_state_context=None,
        expression_style_context=None,
    )
    custom_settings = {
        **perception_settings.DEFAULTS,
        "calendar_enabled": False,
        "awareness_context_limit": 2,
        "awareness_context_max_chars": 900,
        "relationship_context_limit": 3,
        "relationship_context_max_chars": 2048,
        "growth_context_limit": 4,
        "growth_context_max_chars": 1800,
        "self_review_context_limit": 2,
        "self_review_context_max_chars": 1200,
        "open_items_context_limit": 1,
        "open_items_context_max_chars": 1500,
        "inspirations_context_limit": 5,
        "inspirations_context_max_chars": 1600,
    }
    app = SimpleNamespace(
        messages=messages,
        perception_settings=SimpleNamespace(capture=lambda *_a: {"settings": custom_settings}),
        router=SimpleNamespace(profiles={}),
        tools=SimpleNamespace(),
    )
    context = SimpleNamespace(
        scope=SimpleNamespace(kind=ScopeKind.PRIVATE),
        actor=SimpleNamespace(),
        role_binding=SimpleNamespace(role=SimpleNamespace()),
        key="budget-forward-test",
    )
    build_core_reply_prompt(app, context, SimpleNamespace(text="hello", event_id="ev-1"), at=NOW)

    assert recorded["awareness"]["max_items"] == 2
    assert recorded["awareness"]["max_chars"] == 900
    assert recorded["relationship"] == {"limit": 3, "max_chars": 2048}
    assert recorded["growth"] == {"limit": 4, "max_chars": 1800}
    assert recorded["self_review"] == {"limit": 2, "max_chars": 1200}
    assert recorded["open_items"] == {"limit": 1, "max_chars": 1500}
    assert recorded["inspirations"] == {"limit": 5, "max_chars": 1600}
