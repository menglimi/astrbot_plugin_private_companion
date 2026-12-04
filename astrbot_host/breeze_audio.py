"""Breeze TTS model capabilities at the native Provider boundary.

Breeze Blue 的线上 API 与本地部署共用内核同一个 Provider 类型，只差
provider_config 里的 api_base，所以能力判定不区分部署形态。
"""

from companion_v2.system_prompts.catalog import (
    BREEZE_DIRECTION,
    BREEZE_FALLBACK_INSTRUCTION,
)

BREEZE_PROVIDER_TYPE = "breezeblue_tts_api"


def is_breeze(provider_type):
    """Return True for the shared Breeze online/local TTS Provider type."""
    return str(provider_type or "").strip() == BREEZE_PROVIDER_TYPE


def breeze_direction(overrides=None):
    """Return the Breeze direction block, letting a dashboard override win."""
    overrides = overrides if isinstance(overrides, dict) else {}
    return str(overrides.get("voice_breeze") or "").strip() or BREEZE_DIRECTION
