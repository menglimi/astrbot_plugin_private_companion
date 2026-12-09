"""Fixed system prompt overrides: catalog, config contract and TTS wiring."""

from types import SimpleNamespace

import pytest

from companion_v2.foundation.refs import SubjectKind
from companion_v2.system_prompts import catalog, configuration
from companion_v2.system_prompts.context import SystemPromptContext


def test_catalog_has_bounded_defaults_for_every_editable_block():
    keys = {entry.key for entry in catalog.ENTRIES}
    assert keys == {"voice_rules", "voice_drama", "voice_s3_pro", "voice_indextts", "voice_breeze",
                    "background", "relationship", "knowledge", "memory", "reply_style", "reply_time_style",
                    "reply_policy", "reply_cycle", "reply_life", "contact_compose", "contact_continuity", "contact_plan", "contact_write", "contact_image",
                    "contact_greeting", "contact_night_greeting", "proactive_judge",
                    "state_maintenance", "state_expression", "state_cycle", "state_mood",
                    "journal_common", "journal_diary", "journal_dream", "journal_derivatives"}
    assert set(catalog.FIELD_DEFAULTS) == keys
    assert all(isinstance(value, str) and value.strip() for value in catalog.FIELD_DEFAULTS.values())
    assert "<pc_tts>" in catalog.VOICE_RULES
    assert "[singing]" in catalog.DRAMA_DIRECTION
    assert "官方标签表" in catalog.DRAMA_DIRECTION


def test_configuration_contract_requires_every_field_and_bounds_text():
    configuration.validate_values(dict(catalog.FIELD_DEFAULTS))
    with pytest.raises(configuration.ConfigurationError):
        configuration.validate_values({"voice_drama": "only one"})
    with pytest.raises(configuration.ConfigurationError):
        configuration.validate_values({**catalog.FIELD_DEFAULTS, "voice_drama": "x" * (configuration.MAX_PROMPT_CHARS + 1)})
    fields = configuration.configuration_fields()
    assert {field.field_id for field in fields} == {
        f"system.prompts.{key}" for key in catalog.FIELD_DEFAULTS}
    assert all(field.default == catalog.FIELD_DEFAULTS[field.field_id.split(".", 2)[-1]] for field in fields)


def test_context_returns_only_non_default_overrides(monkeypatch):
    context = SimpleNamespace(
        scope=SimpleNamespace(installation_id="install", bot_id="bot"),
        role_binding=SimpleNamespace(role=SimpleNamespace(kind=SubjectKind.BOT, subject_id="role-a")),
    )
    values = dict(catalog.FIELD_DEFAULTS)
    values["voice_drama"] = "自定义 Drama 规则"
    values["knowledge"] = ""
    values["reply_style"] = "  "
    values["reply_time_style"] = "自定义时间表达"
    snapshot = SimpleNamespace(fields={
        f"system.prompts.{key}": SimpleNamespace(value=value) for key, value in values.items()
    })
    prompts = SystemPromptContext(runtime=SimpleNamespace(configuration_store=object()))
    monkeypatch.setattr("companion_v2.system_prompts.context.target_for", lambda context: object())
    monkeypatch.setattr(prompts.owner, "read", lambda target, fields: snapshot)
    assert prompts.overrides(context) == {
        "voice_drama": "自定义 Drama 规则",
        "reply_style": "",
        "reply_time_style": "自定义时间表达",
    }


def test_voice_rules_override_keeps_the_runtime_limits():
    from companion_v2.conversation.voice_reply import VoiceReplyPolicy
    from astrbot_host.core_reply_voice import voice_prompt_instruction

    policy = VoiceReplyPolicy(generation_mode="model_tag", trigger_mode="always",
                              max_speech_chars=240)
    text = policy.instruction_with_rules("自定义标签规则")
    assert text.startswith("本轮采用语音回复")
    assert "自定义标签规则" in text
    assert "每段朗读控制在 240 字以内" in text
    assert "<pc_tts>" not in text
    assert "<pc_tts>" in policy.instruction
    integrated = voice_prompt_instruction(policy, "供应商指令", "自定义标签规则")
    assert "自定义标签规则" in integrated
    assert "供应商指令" in integrated
    assert "每段朗读控制在 240 字以内" in integrated


def test_tts_provider_direction_uses_the_role_override():
    from astrbot_host.fish_audio import _direction_for

    policy = SimpleNamespace(direction_mode="fishaudio")
    assert _direction_for(policy, "fishaudio_tts_api", "drama-3",
                          {"voice_drama": "只读自定义 Drama"}) == "只读自定义 Drama"
    assert _direction_for(policy, "fishaudio_tts_api", "drama-3",
                          {"voice_indextts": "不应生效"}) == catalog.DRAMA_DIRECTION
    policy = SimpleNamespace(direction_mode="indextts2")
    assert _direction_for(policy, "t2s_index", "indextts2",
                          {"voice_indextts": "自定义情绪"}) == "自定义情绪"


def test_reply_policy_override_replaces_editable_body_while_keeping_private_reply_protocol():
    from astrbot_host.core_reply import CORE_REPLY_CONTEXT_EXTRA
    from astrbot_host.core_reply_perception import (
        SLIM_PRIVATE_REPLY_INSTRUCTION,
        inject_core_reply_perception_policy,
    )

    def run_inject(perception_policy, *, channel="private"):
        extra = {CORE_REPLY_CONTEXT_EXTRA: {"prepared": {"perception_policy": perception_policy, "channel": channel}}}
        event = SimpleNamespace(get_extra=lambda key, default=None: extra.get(key, default))
        request = SimpleNamespace(system_prompt="base")
        inject_core_reply_perception_policy(event, request)
        return request.system_prompt

    default_prompt = run_inject(None)
    assert catalog.CORE_REPLY_POLICY in default_prompt
    assert SLIM_PRIVATE_REPLY_INSTRUCTION in default_prompt

    custom_prompt = run_inject("自定义感知与媒体边界")
    assert "自定义感知与媒体边界" in custom_prompt
    assert catalog.CORE_REPLY_POLICY not in custom_prompt
    assert SLIM_PRIVATE_REPLY_INSTRUCTION in custom_prompt

    disabled_prompt = run_inject("")
    assert catalog.CORE_REPLY_POLICY not in disabled_prompt
    assert SLIM_PRIVATE_REPLY_INSTRUCTION in disabled_prompt

    group_prompt = run_inject(None, channel="group")
    assert catalog.CORE_REPLY_POLICY in group_prompt
    assert SLIM_PRIVATE_REPLY_INSTRUCTION not in group_prompt


def test_proactive_judge_prompt_includes_anti_boilerplate_rewrite_and_honors_override():
    from datetime import datetime, timezone
    from companion_v2.proactive import persona_judge
    from companion_v2.system_prompts import background_rules

    assert "不用急着回" in background_rules.PROACTIVE_JUDGE_GUIDANCE
    assert "看到再回" in background_rules.PROACTIVE_JUDGE_GUIDANCE
    assert "rewrite" in background_rules.PROACTIVE_JUDGE_GUIDANCE
    assert "不用急着回" in persona_judge.INSTRUCTION
    assert background_rules.PROACTIVE_JUDGE_FORMAT in persona_judge.INSTRUCTION

    now = datetime(2026, 11, 30, 12, 0, tzinfo=timezone.utc)
    scope = SimpleNamespace(
        installation_id="install", platform="qq", bot_id="bot", account_id="acc", is_resolved=True,
    )
    principal = SimpleNamespace(
        installation_id="install", platform="qq", bot_id="bot", account_id="acc",
    )
    job = {
        "purpose": "chat",
        "body": "刚路过花店，顺手拍了一枝桔梗给你看，不用急着回哦。",
        "at": "2026-11-30T12:00:00+00:00",
        "local": {"local_now": "2026-11-30T20:00:00+08:00", "local_time": "20:00",
                  "period": "晚上", "weekday": "星期一"},
        "confidence": 0.85,
        "note": "",
        "role_instruction": "温柔伙伴",
        "observed_at": now,
        "cause_id": "judge-task-1",
        "context": SimpleNamespace(
            actor=SimpleNamespace(principal=principal),
            scope=scope,
            role_binding=SimpleNamespace(
                role=SimpleNamespace(kind=SubjectKind.BOT, subject_id="role-a"),
                scope=scope,
            ),
        ),
    }
    default_req = persona_judge.judge_request(job)
    assert "不用急着回" in default_req.user_instruction
    assert background_rules.PROACTIVE_JUDGE_FORMAT in default_req.user_instruction

    custom_req = persona_judge.judge_request(
        job,
        prompt_overrides={"proactive_judge": "自定义自检准则", "contact_continuity": "自定义话题承接"},
    )
    assert "自定义自检准则" in custom_req.user_instruction
    assert "自定义话题承接" in custom_req.user_instruction
    assert "替这个角色对已写好的主动消息做一次发送前自检" not in custom_req.user_instruction
    assert background_rules.PROACTIVE_JUDGE_FORMAT in custom_req.user_instruction

    disabled_req = persona_judge.judge_request(job, prompt_overrides={"proactive_judge": ""})
    assert "替这个角色对已写好的主动消息做一次发送前自检" not in disabled_req.user_instruction
    assert background_rules.PROACTIVE_JUDGE_FORMAT in disabled_req.user_instruction


def test_build_role_preview_resolves_live_overrides_conditions_and_char_token_breakdown():
    from companion_v2.system_prompts.preview import build_preview, build_role_preview, estimate_tokens

    assert estimate_tokens("") == 0
    assert estimate_tokens("你好世界") > 0
    assert estimate_tokens("hello world") > 0

    static_scenes = {scene["key"]: scene for scene in build_preview()}
    assert "reply" in static_scenes
    assert "proactive-judge" in static_scenes
    assert any(block.get("key") == "reply_policy" for block in static_scenes["reply"]["blocks"])
    assert any(block.get("key") == "proactive_judge" for block in static_scenes["proactive-judge"]["blocks"])

    values = dict(catalog.FIELD_DEFAULTS)
    values["reply_policy"] = "精简后的自定义感知边界"
    values["reply_style"] = ""
    scenes = {
        scene["key"]: scene
        for scene in build_role_preview(
            values,
            perception_values={"current_time_enabled": False},
            proactive_values={"enable_llm_proactive_persona_judge": False, "enable_daily_greetings": True},
            state_values={"cycle_enabled": False, "mood_enabled": True, "energy_expression_prompt": ""},
        )
    }
    reply_blocks = {block.get("key") or block["label"]: block for block in scenes["reply"]["blocks"]}
    assert reply_blocks["reply_policy"]["state"] == "custom"
    assert reply_blocks["reply_policy"]["active"] is True
    assert reply_blocks["reply_policy"]["chars"] == len("精简后的自定义感知边界")
    assert reply_blocks["reply_policy"]["estimated_tokens"] == estimate_tokens("精简后的自定义感知边界")
    assert reply_blocks["reply_policy"]["edit_target"] == "system.prompts.reply_policy"

    assert reply_blocks["reply_style"]["state"] == "disabled"
    assert reply_blocks["reply_style"]["active"] is False
    assert reply_blocks["reply_style"]["chars"] == 0

    assert reply_blocks["reply_time_style"]["active"] is False
    assert reply_blocks["reply_time_style"]["feature_active"] is False
    assert "当前时间" in reply_blocks["reply_time_style"]["inactive_reason"]

    expected_chars = sum(
        b["chars"] for b in scenes["reply"]["blocks"] if b["active"] and b["kind"] != "placeholder"
    )
    expected_tokens = sum(
        b["estimated_tokens"] for b in scenes["reply"]["blocks"] if b["active"] and b["kind"] != "placeholder"
    )
    assert scenes["reply"]["summary"]["active_chars"] == expected_chars
    assert scenes["reply"]["summary"]["active_estimated_tokens"] == expected_tokens
    assert scenes["reply"]["summary"]["customized_count"] == 1
    assert scenes["reply"]["summary"]["disabled_count"] == 1
    assert scenes["reply"]["summary"]["inactive_count"] == 3

    judge_blocks = {block.get("key") or block["label"]: block for block in scenes["proactive-judge"]["blocks"]}
    assert judge_blocks["proactive_judge"]["active"] is False
    assert "人格自检" in judge_blocks["proactive_judge"]["inactive_reason"]

    state_blocks = {block.get("key") or block["label"]: block for block in scenes["state"]["blocks"]}
    assert state_blocks["state_cycle"]["active"] is False
    assert state_blocks["周期输出协议"]["active"] is False
    assert state_blocks["state_mood"]["active"] is True
    assert state_blocks["state_expression"]["active"] is False
