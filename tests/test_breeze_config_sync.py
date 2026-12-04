"""Schema, dashboard and policy stay in sync for the new direction mode."""

import asyncio
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_schema_offers_breeze_and_keeps_auto_default():
    schema = json.loads((ROOT / "_conf_schema.json").read_text(encoding="utf-8"))
    block = schema["voice_reply"]["items"]["direction_mode"]
    assert block["options"] == ["off", "auto", "indextts2", "fishaudio", "breeze"]
    assert block["default"] == "auto"


def test_dashboard_dropdown_lists_breeze():
    page = (ROOT / "pages" / "陪伴小屋" / "reply-page.js").read_text(encoding="utf-8")
    line = next(item for item in page.splitlines() if "voice_direction_mode: {off:" in item)
    assert "breeze" in line and "Breeze" in line


def test_prompt_catalog_registers_breeze_entry():
    from companion_v2.system_prompts.catalog import BREEZE_DIRECTION, ENTRY_BY_KEY

    entry = ENTRY_BY_KEY["voice_breeze"]
    assert entry.default == BREEZE_DIRECTION
    assert entry.group == "语音规则"


def test_preview_reply_scene_lists_breeze_block():
    # 按 preview.py 的真实入口断言，避免管理页预览缺块。
    from companion_v2.system_prompts.preview import build_preview

    reply = next(scene for scene in build_preview() if scene["key"] == "reply")
    assert "voice_breeze" in [block.get("key") for block in reply["blocks"]]


def test_forced_indextts2_mode_is_silent_for_breeze_provider():
    # 强制档只对目标引擎开口：indextts2 档遇到 Breeze Provider 必须沉默。
    from astrbot_host.breeze_audio import BREEZE_PROVIDER_TYPE
    from astrbot_host.fish_audio import provider_direction
    from companion_v2.conversation.voice_reply import VoiceReplyPolicy

    class _Provider:
        def __init__(self):
            self.provider_config = {"type": BREEZE_PROVIDER_TYPE, "model": "breeze-tts-2"}

        def get_model(self):
            return self.provider_config["model"]

    class _Context:
        def __init__(self):
            self.provider = _Provider()

        def get_all_tts_providers(self):
            return [self.provider]

        async def get_using_tts_provider_async(self, _umo):
            return self.provider

    policy = VoiceReplyPolicy(generation_mode="model_tag", direction_mode="indextts2")
    assert asyncio.run(provider_direction(_Context(), policy, "fake:FriendMessage:1")) == ""
