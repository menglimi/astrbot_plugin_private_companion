"""Shared background model task profile for text-to-image prompt authoring."""

from companion_v2.model_gateway.models import Lane, ModelTaskProfile

KIND = "image.prompt_authoring"


def image_prompt_authoring_profile(provider: str, *, max_output_tokens: int = 2048) -> ModelTaskProfile:
    """Register the shared ``image.prompt_authoring`` route for Companion & Map Companion."""
    return ModelTaskProfile(
        KIND,
        Lane.BACKGROUND,
        provider,
        "将场景意图润色为自然、准确、无污染的文生图画面描述与提示词，保持角色视觉一致性。",
        max_output_tokens=max_output_tokens,
    )
