"""Natural-language image requests in AstrBot's existing core tool loop."""

from collections.abc import Mapping
import asyncio
from datetime import datetime
import json
import logging
import re
from types import SimpleNamespace
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from companion_v2.conversation.media.generated import IMAGE_ACTIONS
from companion_v2.conversation.media.output_settings import (
    DEFAULTS as IMAGE_OUTPUT_DEFAULTS,
    SUBJECT_MODES, effective_settings, image_request_denial, is_rule_image_request, prompt_instruction,
)
from companion_v2.execution.models import TaskError
from companion_v2.references.photo_wardrobe_resolver import (
    detect_mirror_selfie,
    mirror_selfie_guidance,
    strip_conflicting_garment_phrases,
)
from companion_v2.references.prompts import (
    DAILY_OUTFIT_REFERENCE_INSTRUCTION,
    IMAGE_REFERENCE_INSTRUCTION,
    TEXT_WARDROBE_INSTRUCTION,
    text_wardrobe_material,
)

from .native_extensions.image_native.adapter import PREFERRED_ROUTE_DESCRIPTION
from .native_extensions.request_context import set_system_instruction

_EXPECTED_REFERENCE_DISABLED_CODES = frozenset({
    "photo_reference_disabled",
    "photo_reference_group_disabled",
})


def _record_turn_note(session, text):
    """Keep the per-turn image hint out of the system prompt."""
    state = getattr(session, "state", None)
    if not isinstance(state, dict):
        return
    notes = state.setdefault("_turn_notes", {})
    if isinstance(notes, dict):
        notes["image"] = text


logger = logging.getLogger(__name__)
MODEL_REVIEW_MAX_REDRAWS_PER_TURN = 1
_PURPOSES = {
    "image.generate": "仅在没有底图和参考图、需要从零生成全新图片时使用（包括全新角色、普通场景与无身份锚点的自拍）；修改本轮附图、引用图或刚发出的图片时不要使用此工具",
    "image.edit": "修改已有图片或保持人物/参考一致时优先使用（依据本轮附图、引用图、当前会话最近生成的图、已保存产物或角色参考素材改图；改表情、换装、换背景或微调细节时，针对本轮附图或刚生成的图只需传 prompt 即可自动选图）",
    "image.mask_edit": "使用明确底图和蒙版做局部编辑",
}
def _effective_model_review_redraw_limit(values) -> int:
    if isinstance(values, Mapping):
        raw = values.get("max_calls_per_turn")
        if type(raw) is int and 0 <= raw <= 1:
            return 0
    return MODEL_REVIEW_MAX_REDRAWS_PER_TURN


def _delivery_instruction_for_model_review(values) -> str:
    allowed_redraws = _effective_model_review_redraw_limit(values)
    raw_max = values.get("max_calls_per_turn") if isinstance(values, Mapping) else None
    if allowed_redraws > 0:
        review_rule = (
            "收到 ok=true 或 state=succeeded 的生图/改图回执后，请结合返回的成图核查质量："
            "画面正常可用时直接用 send_message_to_user 投递，不要无故重画；"
            "仅当明确发现严重构图或生成故障（如明显多格分镜/拼图裂屏、人物崩坏/多手或肢体严重错位、人物身份彻底错误、黑图或花图）时，"
            f"允许调整 prompt 或参考图参数后安全重画，且单轮最多重画 {allowed_redraws} 次"
            "（重画后请直接择优投递或如实说明，不得反复循环重画）；"
        )
    elif type(raw_max) is int and raw_max == 0:
        review_rule = (
            "当前配置单轮生图上限为 0 次，请勿调用生图工具；"
        )
    else:
        review_rule = (
            "收到 ok=true 或 state=succeeded 的生图/改图回执后请结合返回的成图核查质量并直接择优投递或如实说明，"
            "当前配置单轮生图上限为 1 次，不要再次调用生图工具；"
        )
    return (
        "生成工具返回的图片由 AstrBot 缓存供查看，生成成功与已经发给对方是两个步骤。"
        "图片符合请求时，使用 send_message_to_user 投递工具返回的缓存原路径（session 留空，messages 仅含图片项），"
        "需要说的话在最终文本回复中自然说明即可；图片投递成功后自然收住，不要重复发送同一张图。"
        + review_rule
        + "若返回 image_turn_limit_reached 表示本轮生图次数已达上限，请直接结束生图并基于已有结果回复。"
        "根据工具结果说明实际进展：没有成功结果时不声称已生成或送达；unknown 时（如接口超时）不会自动补推延迟结果，"
        "应直接告知用户本次调用结果未确认且不再等待，并询问是否需要重新发起，不要承诺“还在等那边确认”或私自换编号重做。"
        "图片错误码 host_image_limit 表示宿主本地图片处理预算超限（字节数、尺寸或张数），"
        "reference_image_limit 表示已保存参考素材超出原生图像输入上限；两者都不是服务商日额度错误。"
        "没有明确的服务商额度回执时，不要声称今天的生图额度已用完。"
        "短文字可以表达角色语气，但发起图片请求后的核心动作仍是完成图片生成与投递。"
    )


_DELIVERY = _delivery_instruction_for_model_review(None)
_DELIVERY_AUTO_SEND = (
    "生图或改图工具成功后，程序会自动把成图安全投递给当前会话（群聊自动过安全审核），"
    "回执中 delivered=true 表示图片已发出，请直接用自然语言配文回应，不要再重复调用生图工具或 send_message_to_user；"
    "若回执显示 blocked_by_image_review=true 表示该图未通过群聊安全审核已被拦截，请如实说明且不要尝试通过其他工具重发。"
    "若返回 image_turn_limit_reached 表示本轮生图次数已达上限，请直接基于已有结果回复。"
    "unknown 表示结果未确认且不会自动补推，请如实告知用户并询问是否重试。"
    "host_image_limit 与 reference_image_limit 属于本地/参考图输入上限，不是服务商日额度用完。"
)


_COMPACT_TOOL_PURPOSES = {
    "image.generate": "无底图时从零生图；改图不要使用此工具。",
    "image.edit": "改图或按参考生图；改本轮或最近生成的图只需传 prompt。",
    "image.mask_edit": "按底图与蒙版局部编辑。",
}


_NAI5_MODEL_RE = re.compile(r"^nai(?:-diffusion)?-?5\b", re.IGNORECASE)


_DEFAULT_NEG_TOKENS = frozenset(
    token.strip().casefold()
    for key in ("text2img_negative_prompt", "selfie_negative_prompt", "edit_negative_prompt")
    for token in str(IMAGE_OUTPUT_DEFAULTS.get(key) or "").split(",")
    if token.strip()
)


def _extract_role_negative_guidance(image_values, action):
    """Collect role-specific negative tags beyond built-in default placeholders."""
    if not isinstance(image_values, Mapping):
        return ""
    keys = (
        ("negative_prompt", "text2img_negative_prompt", "selfie_negative_prompt")
        if action == "image.generate"
        else ("negative_prompt", "edit_negative_prompt")
    )
    seen = set()
    ordered = []
    for key in keys:
        raw = str(image_values.get(key) or "").strip()
        if not raw:
            continue
        for chunk in re.split(r"[,，]", raw):
            token = " ".join(chunk.split()).strip()
            if not token:
                continue
            low = token.casefold()
            if low in _DEFAULT_NEG_TOKENS or low in seen:
                continue
            seen.add(low)
            ordered.append(token)
    return ", ".join(ordered)


def fixed_prompt_guidance(action, values):
    if action == "image.edit":
        detail = values.get("edit_fixed_prompt", "").strip()
        return f"角色改图固定提示词参考：{detail}（按改图目标选用，保留原图时沿用原有细节）。" if detail else ""
    if action != "image.generate":
        return ""
    normal = values.get("text2img_fixed_prompt", "").strip()
    selfie = values.get("selfie_fixed_prompt", "").strip()
    if not normal and not selfie:
        return ""
    detail = f"常规：{normal}；自拍：{selfie}" if normal and selfie and normal != selfie else normal or selfie
    return (
        f"角色出镜固定提示词参考：{detail}。"
        "结合视角、穿搭与动作取用入镜角色的可见细节，纯景物或无关人物省略。"
    )


def core_image_tool_contract(action, description, parameters, *, reference_limit=None, image_values=None):
    """Annotate only the request-local schema; leave the provider catalog intact."""
    if action not in _COMPACT_TOOL_PURPOSES:
        return description, parameters
    description = _COMPACT_TOOL_PURPOSES[action]
    has_limit = action == "image.edit" and type(reference_limit) is int and reference_limit > 0
    if has_limit:
        description += f"最多接收 {reference_limit} 张参考图。"
    properties = parameters.get("properties", {})
    settings = image_values if isinstance(image_values, Mapping) else {}
    route = settings.get("tool_prompt_routes", {}).get(action, settings)
    nai_model = route.get("nai_model", "")
    prompt_format = route.get("prompt_format", "traditional")
    is_nai = bool(route.get("nai_backend"))
    is_nai5_tag = bool(is_nai and prompt_format == "nai" and _NAI5_MODEL_RE.match(nai_model))
    supports_characters = (
        action == "image.generate" and is_nai and route.get("nai_characters_supported") is True
        and isinstance(properties.get("characters"), dict)
    )
    if not supports_characters:
        properties.pop("characters", None)
    if is_nai5_tag and supports_characters:
        items_props = (properties["characters"].get("items") or {}).get("properties")
        if isinstance(items_props, dict) and isinstance(items_props.get("prompt"), dict):
            items_props["prompt"]["description"] = (
                "该角色的英文标签描述（可用 1.3::tag:: 权重及 source#动作 / target#动作 互动语法）。"
            )
    prompt = properties.get("prompt")
    if isinstance(prompt, dict):
        if action == "image.edit":
            prompt_desc = (
                "画面或修改描述；多参考图按顺序写明图一、图二等用途；"
                "模仿附图姿势时实际选择该图并赋予 pose，不能只转述姿势后省略图片。"
            )
            if is_nai5_tag:
                prompt_desc += (
                    "\n后端为 NovelAI Diffusion V5（后端按当前模板处理画风），"
                    "请输出英文逗号分隔标签，权重用 NAI 原生 1.3::tag:: / -2::tag::（勿用 (tag:1.3) 旧语法）。"
                )
        elif action == "image.mask_edit":
            prompt_desc = "局部修改描述。"
        elif is_nai5_tag:
            prompt_desc = (
                "后端为 NovelAI Diffusion V5（后端按当前模板处理画风）。"
                "请输出英文逗号分隔标签，按场景需要注明时段和光影；"
                "权重语法使用 NAI 原生 1.3::tag:: 强化、-2::tag:: 局部抑制（勿用 (tag:1.3) 旧括号语法）。"
            )
        else:
            prompt_desc = "画面描述。"
        if supports_characters:
            prompt_desc += (
                "\n多人同框可用 characters 数组分区描述角色和站位。全局提示词写人数、构图、环境和光影，"
                "角色外貌、穿搭与动作写在各自的分区。"
            )
        if settings.get("fixed_prompt_mode") == "guide":
            fixed = fixed_prompt_guidance(action, settings)
            if fixed:
                prompt_desc += "\n" + fixed
        prompt["description"] = prompt_desc
    neg_prop = properties.get("negative_prompt")
    if settings and isinstance(neg_prop, dict) and action in ("image.generate", "image.edit"):
        neg_mode = settings.get("negative_mode", "safe_default")
        is_tag_fmt = prompt_format in {"nai", "traditional"}
        if neg_mode != "replace":
            neg_desc = "后端按当前设置处理默认排除项。可补充当前画面特有的排除项"
            neg_desc += "，英文逗号分隔。" if is_tag_fmt else "。"
        else:
            neg_desc = "当前为完全替换模式。角色自定义负面词与本次填写的排除项共同生效"
            neg_desc += "（英文逗号分隔）。" if is_tag_fmt else "。"
        if settings.get("fixed_prompt_mode") == "guide":
            role_neg = _extract_role_negative_guidance(settings, action)
            if role_neg:
                neg_desc += f"\n角色负面排除参考：{role_neg}（按当前画面视角选用）。"
        neg_prop["description"] = neg_desc
    if action == "image.edit" and isinstance(properties.get("reference_indices"), dict):
        properties["reference_indices"]["description"] = (
            "0起附图索引；省则自动回退当前会话最近生成的图；仅用reference_ids传[]。"
        )
    if action == "image.edit" and isinstance(properties.get("reference_ids"), dict):
        if has_limit:
            properties["reference_ids"]["description"] = (
                f"角色素材ID(最多{reference_limit}张，优先用户指向的附图与identity)。"
            )
        else:
            properties["reference_ids"]["description"] = "角色素材ID列表。"
    elif action == "image.mask_edit" and isinstance(properties.get("reference_ids"), dict):
        properties["reference_ids"]["description"] = "角色素材ID(须声明edit_source/edit_mask)。"
    if action == "image.edit" and isinstance(properties.get("reference_roles"), dict):
        properties["reference_roles"]["description"] = "按参考图顺序写用途。"
    if action == "image.edit" and isinstance(properties.get("artifact_id"), dict):
        properties["artifact_id"]["description"] = "产物ID；不要传空字符串。"
    if isinstance(properties.get("aspect_ratio"), dict):
        properties["aspect_ratio"]["description"] = "比例(默认留空;横3:2/16:9,竖2:3/9:16,方1:1)。"
    if action in ("image.generate", "image.edit") and isinstance(properties.get("preferred_route"), dict):
        route_desc = PREFERRED_ROUTE_DESCRIPTION
        available = route.get("available_routes")
        if isinstance(available, (list, tuple)):
            valid_routes = [item for item in available if isinstance(item, str) and item.strip()]
            if len(valid_routes) > 1:
                listed = "、".join(
                    f"{item}（默认）" if idx == 0 else item
                    for idx, item in enumerate(valid_routes)
                )
                route_desc += f" 当前已启用路线：{listed}。"
            elif len(valid_routes) == 1:
                route_desc += f" 当前仅启用单一路线：{valid_routes[0]}（留空即可）。"
        properties["preferred_route"]["description"] = route_desc
    if isinstance(properties.get("use_identity_reference"), dict):
        properties["use_identity_reference"]["description"] = "传人设图(默认true;新人物false)。"
    if action in ("image.generate", "image.edit"):
        if isinstance(properties.get("subject_mode"), dict):
            properties["subject_mode"]["type"] = "string"
            properties["subject_mode"]["enum"] = list(SUBJECT_MODES)
            properties["subject_mode"]["description"] = (
                "主体:character=角色,scene_only=纯景,edit_preserve=保原主体。"
            )
        else:
            properties["subject_mode"] = {
                "type": "string",
                "enum": list(SUBJECT_MODES),
                "description": "主体:character=角色,scene_only=纯景,edit_preserve=保原主体。",
            }
        if not isinstance(properties.get("explicit_scene_override"), dict):
            properties["explicit_scene_override"] = {
                "type": "boolean",
                "description": "若prompt已明确指定时间/光线/天气/纯色背景或异地场景，设true跳过默认本地时段与天气补充。",
            }
        required = parameters.get("required")
        if isinstance(required, list):
            if "subject_mode" not in required:
                required.append("subject_mode")
        else:
            parameters["required"] = ["prompt", "subject_mode"]
    elif isinstance(properties.get("subject_mode"), dict):
        properties["subject_mode"]["type"] = "string"
        properties["subject_mode"]["enum"] = list(SUBJECT_MODES)
        properties["subject_mode"]["description"] = (
            "主体:character=角色,scene_only=纯景,edit_preserve=保原主体。"
        )
    if action == "image.mask_edit":
        if isinstance(properties.get("source_index"), dict):
            properties["source_index"]["description"] = "底图序号(先附图后素材)。"
        if isinstance(properties.get("mask_index"), dict):
            properties["mask_index"]["description"] = "蒙版序号(先附图后素材)。"
    return description, parameters


def _configured_available_routes(settings, endpoints, routes, *, nai, operation):
    """Return static config-level enabled route tokens in configured priority order."""
    available = []
    seen = set()
    for route in routes:
        if not isinstance(route, str) or route in seen:
            continue
        if route.startswith("online:"):
            endpoint = endpoints.get(route[7:])
            if isinstance(endpoint, Mapping) and endpoint.get("enabled") is True:
                available.append(route)
                seen.add(route)
        elif route == "nai":
            if (isinstance(nai, Mapping) and nai.get("available") is True
                    and operation in (nai.get("operations") or ("generate", "edit"))):
                available.append(route)
                seen.add(route)
        elif route in ("comfyui", "sd_webui"):
            cfg = settings.get(route) if isinstance(settings, Mapping) else None
            if isinstance(cfg, Mapping) and str(cfg.get("base_url") or "").strip():
                available.append(route)
                seen.add(route)
    return available


def core_image_tools(session, offered):
    """Keep role-disabled image tools out of this request's private ToolSet."""
    present = [item.spec.action for item in offered if item.spec.action in IMAGE_ACTIONS]
    if not present:
        # A conversation switch can create an exact scope the normal provisioning
        # missed. Provision only missing rows, then re-read the catalogue once;
        # explicit revocations are still respected by the repository consent read.
        from .image_access import provision_private_image_consent
        if provision_private_image_consent(session.application.runtime, session.context,
                                           observed_at=session.application.tasks.now()):
            offered = tuple(session.catalog())
            present = [item.spec.action for item in offered if item.spec.action in IMAGE_ACTIONS]
    if not present:
        denial = None
        try:
            values = effective_settings(session.application.runtime, session.context)
            denial = image_request_denial(session.application.runtime, session.context, values)
        except Exception:
            denial = None
        logger.debug("[CompanionV2][image] stage=catalog offered=%s image_actions=0 denial=%s scope=%s",
                     len(offered), denial[0] if denial else "",
                     getattr(getattr(session.context, "scope", None), "kind", None))
        return offered, None
    try:
        values = effective_settings(session.application.runtime, session.context)
        from . import model_route_material
        reader = getattr(model_route_material, "_image_configuration", None)
        try:
            configuration = (reader(getattr(session.application, "native_tool_port", None))
                             if callable(reader) else None)
        except Exception:
            configuration = None
        if configuration:
            nai = configuration.get("nai") or {}
            config_settings = configuration.get("settings") or {}
            route_settings = {}
            for action in ("image.generate", "image.edit"):
                operation = action.removeprefix("image.")
                endpoints, routes = model_route_material._image_routes(config_settings, operation)
                current = {"prompt_format": values["prompt_format"]}
                available_routes = _configured_available_routes(
                    config_settings, endpoints, routes, nai=nai, operation=operation,
                )
                if available_routes:
                    current["available_routes"] = available_routes
                if (routes and routes[0] == "nai" and nai.get("available")
                        and operation in (nai.get("operations") or ("generate", "edit"))):
                    current.update(
                        nai_backend=True,
                        nai_model=str(nai.get("default_model") or "").strip(),
                        nai_characters_supported=(
                            nai.get("characters_supported") is True
                            or nai.get("supports_multi_char") is True
                        ),
                    )
                    mode = nai.get("prompt_format")
                    if mode in {"nai", "natural"}:
                        current["prompt_format"] = mode
                route_settings[action] = current
            values = {**values, **route_settings["image.generate"], "tool_prompt_routes": route_settings}
        denial = image_request_denial(session.application.runtime, session.context, values)
    except Exception as error:
        logger.warning("[CompanionV2] 核心生图偏好暂不可用 error_type=%s", type(error).__name__)
        return tuple(item for item in offered if item.spec.action not in IMAGE_ACTIONS), None
    if denial is not None:
        logger.info("[CompanionV2][image] stage=policy denial=%s actions=%s kept=0",
                    denial[0], present)
        return tuple(item for item in offered if item.spec.action not in IMAGE_ACTIONS), None
    logger.info("[CompanionV2][image] stage=keep mode=%s actions=%s", values["trigger_mode"], present)
    return offered, values


_REFERENCE_DRIVEN_EDIT_ROLES = frozenset({
    "pose",
    "edit_source",
    "edit_mask",
    "style",
    "composition",
    "scene",
    "continuity",
    "background",
    "layout",
    "reference",
})


def _parse_iso_timestamp(value):
    """Parse an aware ISO-8601 timestamp safely on Python 3.10+ (including 'Z')."""
    if not isinstance(value, str):
        raise ValueError("invalid_timestamp")
    raw = value.strip()
    if not raw:
        raise ValueError("invalid_timestamp")
    if raw.endswith(("Z", "z")):
        raw = raw[:-1] + "+00:00"
    parsed = datetime.fromisoformat(raw)
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError("naive_timestamp")
    return parsed


# Exact-boundary fallback scene detectors (used only when LLM omits `explicit_scene_override`).
# Avoids `\w*` prefix wildcards so words like sunflower/sunglasses/nightgown/rainbow/mooncake never misfire.
_EXPLICIT_TIME_LIGHTING_RE = re.compile(
    r"\b(?:night|nighttime|midnight|evening|sunset|dusk|dawn|sunrise|morning|noon|midday|afternoon|"
    r"daytime|daylight|sunlight|sunlit|golden\s+hour|moonlight|moonlit|starry|"
    r"lighting|backlight(?:ing)?|rim\s+light(?:ing)?|dramatic\s+light(?:ing)?|"
    r"studio\s+light(?:ing)?|neon\s+light(?:ing)?|candlelight|warm\s+light(?:ing)?|"
    r"cool\s+light(?:ing)?|natural\s+light(?:ing)?|ambient\s+light(?:ing)?)\b"
    r"|夜晚|夜间|晚上|深夜|凌晨|夜空|夜景|夜色|午夜|半夜|黑夜|黄昏|傍晚|日落|夕阳|清晨|早上|早晨|上午|中午|正午|下午|午后|白天|日间|日光|阳光|大太阳|月光|星空"
    r"|未开灯|开灯|逆光|背光|侧光|柔光|暖光|冷光|霓虹|影棚光",
    re.IGNORECASE,
)
_EXPLICIT_WEATHER_RE = re.compile(
    r"\b(?:rain|rainy|raining|raindrops|drizzle|downpour|snow|snowy|snowing|blizzard|"
    r"fog|foggy|mist|misty|overcast|cloudy|storm|stormy|thunderstorm|sunny|"
    r"clear\s+sky|cloudy\s+sky|stormy\s+sky|dramatic\s+sky)\b"
    r"|下雨|雨天|雨中|小雨|大雨|暴雨|阵雨|雨滴|下雪|雪天|雪花|小雪|大雪|暴雪|阴天|多云|大雾|雾天|薄雾|雾霾|起雾|晴天|晴朗|雷暴|暴风",
    re.IGNORECASE,
)
_EXPLICIT_BACKDROP_RE = re.compile(
    r"\b(?:outdoors?|simple\s+background|white\s+background|plain\s+background|solid\s+background|"
    r"transparent\s+background|gradient\s+background|black\s+background|"
    r"cloudy\s+sky|stormy\s+sky|blue\s+sky|night\s+sky|starry\s+sky|dramatic\s+sky)\b"
    r"|室外|户外|纯色背景|白底|黑底|透明背景",
    re.IGNORECASE,
)


def _scene_override_dims(
    arguments: Mapping | None,
    *,
    explicit_override: bool | None = None,
) -> tuple[bool, bool, bool]:
    """Return ``(override_time_or_lighting, override_weather, override_setting)``.

    Explicit boolean ``arguments["explicit_scene_override"]`` always takes precedence.
    """
    if isinstance(explicit_override, bool):
        return explicit_override, explicit_override, explicit_override
    if not isinstance(arguments, Mapping):
        return False, False, False
    flag = arguments.get("explicit_scene_override")
    if isinstance(flag, bool):
        return flag, flag, flag
    prompt = arguments.get("prompt")
    if not isinstance(prompt, str) or not prompt.strip():
        return False, False, False
    return (
        bool(_EXPLICIT_TIME_LIGHTING_RE.search(prompt)),
        bool(_EXPLICIT_WEATHER_RE.search(prompt)),
        bool(_EXPLICIT_BACKDROP_RE.search(prompt)),
    )


def _has_explicit_scene_override(arguments: Mapping | None) -> bool:
    """Honor explicit ``explicit_scene_override`` flag; fall back to exact-boundary dimension check."""
    has_time, has_weather, has_setting = _scene_override_dims(arguments)
    return has_time or has_weather or has_setting


def _is_reference_driven_image_edit(action, arguments):
    """Return True when image.edit targets an existing artifact or user reference image."""
    if action != "image.edit" or not isinstance(arguments, Mapping):
        return False
    if arguments.get("artifact_id"):
        return True
    if str(arguments.get("subject_mode") or "").strip().lower() == "edit_preserve":
        return True
    ref_indices = arguments.get("reference_indices")
    if isinstance(ref_indices, (list, tuple)) and len(ref_indices) > 0:
        return True
    ref_roles = arguments.get("reference_roles")
    if isinstance(ref_roles, (list, tuple, set)):
        for raw_role in ref_roles:
            role = str(getattr(raw_role, "value", raw_role) or "").strip().lower()
            if role in _REFERENCE_DRIVEN_EDIT_ROLES:
                return True
    return False


def scene_time_constraint(clock):
    text = ("当前拍摄时段（除非用户明确指定其他时间）：" + clock["local_datetime"] + " [" +
            clock["timezone"] + "]，" + clock["period"] + "。用户指定拍摄时间优先；回忆、虚构、异地场景按其场景设定。"
            "不得为了表现时间画出日期数字、钟表文字、窗户或天空；刚醒不等于清晨。")
    if clock["night"]:
        return text + "若用户未另行指定其他时间，当前为夜间场景，窗外/室外背景应为夜晚；室内可开灯，但不要加入日光或阳光。"
    return text + "用户未指定其他时间时，场景光线符合当前本地时段；天气晴朗不代表白天。"


def scene_weather_constraint(weather, at):
    if not isinstance(weather, dict):
        return ""
    try:
        if (weather.get("basis") != "external_current_observation"
                or _parse_iso_timestamp(weather["valid_until"]) <= at
                or _parse_iso_timestamp(weather["observed_at"]) > at):
            return ""
    except (KeyError, ValueError, TypeError):
        return ""
    selected = {key: weather[key] for key in
                ("role_location", "condition", "temperature_c", "humidity_pct", "wind_kph",
                 "observed_at", "valid_until") if key in weather}
    return ("当前角色地点天气（仅作背景资料）：" + json.dumps(selected, ensure_ascii=False) +
            "。仅用于该角色地点的当下场景，不用于旅行地、回忆或虚构场景。按字段分别处理用户要求："
            "用户指定天气优先于天气资料，指定时间优先于当前时间，指定服装优先于温度建议。"
            "未指定户外服装时按气温选择保暖程度，约10°C需合理叠穿，不用单薄夏装；室内可考虑暖气和居家服，"
            "不要因室外低温强制穿厚外套。不要为展示天气强加窗户、天空、雨具或文字标签。")


def _positive_weather_visual_cue(weather, *, night=False):
    if not isinstance(weather, Mapping):
        return ""
    condition = str(weather.get("condition") or "").strip().lower()
    if not condition:
        return ""
    if any(token in condition for token in ("雷", "暴", "storm", "thunder")):
        return "dramatic stormy atmosphere"
    if any(token in condition for token in ("雨", "rain", "drizzle", "shower")):
        return "soft rainy atmosphere"
    if any(token in condition for token in ("雪", "snow", "sleet")):
        return "soft snowy atmosphere"
    if any(token in condition for token in ("雾", "霾", "fog", "mist", "haze")):
        return "soft misty atmosphere"
    if any(token in condition for token in ("阴", "云", "overcast", "cloud")):
        return "soft overcast ambient light"
    if any(token in condition for token in ("晴", "clear", "sun")):
        return "" if night else "clear natural daylight"
    return ""


def scene_visual_hint(clock, weather=None, *, include_time=True, include_weather=True):
    """Build concise, positive-only visual cues safe for diffusion/image models."""
    cues = []
    night = bool(isinstance(clock, Mapping) and clock.get("night"))
    if include_time and isinstance(clock, Mapping):
        period = str(clock.get("period") or "")
        time_cues = {
            "夜间": "nighttime, ambient evening lighting",
            "清晨": "early morning, soft dawn light",
            "上午": "morning natural light",
            "中午": "midday natural light",
            "下午": "afternoon natural light",
            "傍晚": "late afternoon, golden hour lighting",
        }
        cue = time_cues.get(period) or ("nighttime, ambient evening lighting" if night else "")
        if cue:
            cues.append(cue)
    if include_weather:
        weather_cue = _positive_weather_visual_cue(weather, night=night)
        if weather_cue:
            cues.append(weather_cue)
    return ", ".join(cues)


def should_attach_image_scene_context(action, arguments):
    """Skip scene lookup & hints for mask edits, artifact edits, and reference-driven edits."""
    if action not in {"image.generate", "image.edit"} or not isinstance(arguments, dict):
        return False
    if _is_reference_driven_image_edit(action, arguments):
        return False
    return True


def is_effective_image_request(text, *, command=None, has_images=False, turn_intent_bundle=None):
    """Decide whether a turn is an active image request with bundle precedence.

    Priority:
    1. Explicit ``/`` slash image commands (e.g. ``/陪伴画图 ...``) always win.
    2. Authoritative Laya ``bundle.media_request == "text_only"`` suppresses
       non-slash ``functional_command`` image intents and rule regexes.
    3. Non-slash ``functional_command`` image intents (``image_generate`` /
       ``image_edit``) when not overridden by ``text_only``.
    4. ``is_rule_image_request(...)`` (which itself prioritizes active bundle
       ``media_request`` before regex fallback).
    """
    from companion_v2.decision.turn_intent_bundle import coerce_turn_intent_bundle

    command_is_image = getattr(command, "intent", None) in {"image_generate", "image_edit"}
    explicit_slash = command_is_image and (
        bool(getattr(command, "is_slash", False))
        or (isinstance(text, str) and text.lstrip().startswith("/"))
    )
    if explicit_slash:
        return True
    bundle = coerce_turn_intent_bundle(turn_intent_bundle)
    if (bundle is not None and bundle.is_laya_bundle
            and bundle.has_head("media_request") and bundle.media_request == "text_only"):
        return False
    if command_is_image:
        return True
    image_kwargs = {"has_images": bool(has_images)}
    if bundle is not None:
        image_kwargs["turn_intent_bundle"] = bundle
    return is_rule_image_request(text, **image_kwargs)


def image_scene_context_requested(session):
    """Prefetch weather only for a clear, currently permitted image request."""
    state = getattr(session, "state", None)
    prepared = getattr(session, "prepared", None)
    original = prepared.get("native_input") if isinstance(prepared, Mapping) else None
    if not isinstance(state, dict) or original is None:
        return False
    command = state.get("functional_command")
    bundle = prepared.get("laya_turn_bundle") if isinstance(prepared, Mapping) else None
    if is_effective_image_request(
        getattr(original, "text", ""),
        command=command,
        has_images=bool(getattr(original, "images", ())),
        turn_intent_bundle=bundle,
    ):
        try:
            values = effective_settings(session.application.runtime, session.context)
            return image_request_denial(session.application.runtime, session.context, values) is None
        except Exception:
            return False
    return False


async def prefetch_image_scene_context(session):
    """Read local clock and verified role-weather observation without mutating ``session.state``."""
    state = getattr(session, "state", None)
    if not isinstance(state, Mapping):
        return None
    app = session.application
    at = app.tasks.now()
    timezone_name = getattr(getattr(app, "messages", None), "timezone_name", None) or "Asia/Shanghai"
    settings = getattr(app, "perception_settings", None)
    if settings is not None:
        try:
            timezone_name = settings.capture(session.context, at)["settings"].get("calendar_timezone") or timezone_name
        except Exception:
            pass
    try:
        from companion_v2.role_work.life.timezone_policy import effective_conversation_timezone

        timezone_name = effective_conversation_timezone(
            getattr(app, "runtime", None), timezone_name, context=session.context)
    except Exception:
        pass
    try:
        local = at.astimezone(ZoneInfo(timezone_name))
    except (ZoneInfoNotFoundError, ValueError, TypeError):
        timezone_name = "Asia/Shanghai"
        local = at.astimezone(ZoneInfo(timezone_name))
    hour = local.hour
    night = hour >= 20 or hour < 5
    period = ("夜间" if night else "清晨" if hour < 8 else "上午" if hour < 12
              else "中午" if hour < 14 else "下午" if hour < 18 else "傍晚")
    clock = {
        "timezone": timezone_name,
        "local_datetime": local.isoformat(timespec="seconds"),
        "period": period,
        "night": night,
    }
    parts = [scene_time_constraint(clock)]
    valid_weather = None
    weather_tool = getattr(getattr(app, "tools", None), "weather", None)
    if weather_tool is not None:
        try:
            class WeatherRead:
                def validate(self):
                    session.assert_current()
                    from companion_v2.execution.models import require
                    require(app.tasks.check_context_access(session.context, action="conversation.reply", observed_at=app.tasks.now()))
            result = await asyncio.wait_for(weather_tool.execute(WeatherRead(), session.context, {}, observed_at=at), timeout=8)
            payload = result.get("payload") if isinstance(result, dict) and result.get("state") == "succeeded" else None
            constraint = scene_weather_constraint(payload, at)
            if constraint:
                valid_weather = payload
                parts.append(constraint)
        except asyncio.CancelledError:
            raise
        except Exception as error:
            logger.info("[CompanionV2][image] current weather unavailable error_type=%s", type(error).__name__)
    guidance = " ".join(parts)
    visual_hint = scene_visual_hint(clock, valid_weather)
    extension_visual_brief = ""
    from companion_v2.foundation.refs import ScopeKind
    from .extension_bus import extension_bus_for
    ext_bus = (
        extension_bus_for(state.get("astrbot_context"))
        or extension_bus_for(getattr(session, "native_context", None))
        or extension_bus_for(app)
    )
    ctx_providers = getattr(ext_bus, "context_providers", None)
    ext_states = getattr(ext_bus, "external_states", None)
    has_ext_providers = bool(
        ctx_providers is not None
        and callable(getattr(ctx_providers, "has_providers", None))
        and ctx_providers.has_providers()
    )
    has_ext_states = bool(
        ext_states is not None
        and callable(getattr(ext_states, "has_states", None))
        and ext_states.has_states()
    )
    if ext_bus is not None and (has_ext_providers or has_ext_states):
        try:
            ctx = getattr(session, "context", None)
            scope_kind = getattr(getattr(ctx, "scope", None), "kind", None)
            ext_scope = "group" if scope_kind is ScopeKind.GROUP else "private"
            ext_role_id = str(
                getattr(getattr(getattr(ctx, "role_binding", None), "role", None), "subject_id", "") or ""
            ).strip()
            ext_user_id = str(
                getattr(getattr(ctx, "scope", None), "native_scope_id", "")
                or getattr(getattr(getattr(ctx, "actor", None), "principal", None), "native_account_id", "")
                or ""
            ).strip() if ext_scope == "private" else ""
            cmd = state.get("functional_command")
            cmd_intent = str(getattr(cmd, "intent", "") or "").strip().lower()
            action_tags = ["image.edit"] if cmd_intent == "image_edit" else ["image.generate"]
            state["_image_scene_ext_bus_ref"] = {
                "bus": ext_bus,
                "scope": ext_scope,
                "role_id": ext_role_id,
                "user_id": ext_user_id,
            }
            brief_req = {
                "context": ctx,
                "scope": ext_scope,
                "scope_kind": ext_scope,
                "role_id": ext_role_id,
                "user_id": ext_user_id,
            }
            collect_v2 = getattr(ext_bus, "collect_visual_brief_v2", None)
            if callable(collect_v2):
                ext_brief = await collect_v2(
                    brief_req,
                    scope=ext_scope,
                    user_id=ext_user_id,
                    role_id=ext_role_id,
                    action=action_tags,
                    max_chars=160,
                )
            elif ctx_providers is not None and callable(getattr(ctx_providers, "collect_visual_brief", None)):
                ext_brief = await ctx_providers.collect_visual_brief(
                    brief_req,
                    scope=ext_scope,
                    max_chars=160,
                )
            else:
                ext_brief = ""
            if ext_brief:
                extension_visual_brief = ext_brief
                guidance = (
                    f"{guidance} 当前默认位置氛围参考（仅适用于角色当下日常自拍，"
                    f"用户附图改图/Cosplay 或已指定其他场景时不要套用）：{ext_brief}"
                ).strip()
                has_brief_time = bool(
                    _EXPLICIT_TIME_LIGHTING_RE.search(ext_brief) or _EXPLICIT_BACKDROP_RE.search(ext_brief)
                )
                has_brief_weather = bool(_EXPLICIT_WEATHER_RE.search(ext_brief))
                compat_visual_hint = scene_visual_hint(
                    clock,
                    valid_weather,
                    include_time=not has_brief_time,
                    include_weather=not has_brief_weather,
                )
                visual_hint = f"{compat_visual_hint}, {ext_brief}" if compat_visual_hint else ext_brief
        except asyncio.CancelledError:
            raise
        except Exception as error:
            logger.debug("[CompanionV2][image] extension visual brief skipped error_type=%s", type(error).__name__)
    return {
        "clock": clock,
        "weather": valid_weather,
        "context": guidance,
        "visual_hint": visual_hint,
        "extension_visual_brief": extension_visual_brief,
    }


def apply_image_scene_context(state, prefetched) -> str:
    """Deterministically apply prefetched image scene context onto ``state``."""
    if not isinstance(state, dict) or not isinstance(prefetched, Mapping):
        return ""
    if prefetched.get("weather") is not None:
        state["_image_scene_weather"] = prefetched["weather"]
    guidance = str(prefetched.get("context") or "")
    state["_image_scene_clock"] = prefetched.get("clock")
    state["_image_scene_context"] = guidance
    state["_image_scene_visual_hint"] = prefetched.get("visual_hint")
    extension_visual_brief = str(prefetched.get("extension_visual_brief") or "").strip()
    if extension_visual_brief:
        state["_image_scene_extension_visual_brief"] = extension_visual_brief
    else:
        state.pop("_image_scene_extension_visual_brief", None)
    state["_image_scene_turn_note_delivered"] = False
    return guidance


async def prepare_image_scene_context(session):
    """Snapshot current local time and one verified role-weather observation per turn."""
    state = getattr(session, "state", None)
    if not isinstance(state, dict):
        return ""
    prefetched = await prefetch_image_scene_context(session)
    return apply_image_scene_context(state, prefetched)


def _active_daily_outfit_slots(state, arguments, prompt: str) -> dict[str, Mapping]:
    """Return active daily-outfit slot dict when this image call explicitly uses today's outfit."""
    material = state.get("_image_reference_material") if isinstance(state, Mapping) else None
    if not isinstance(material, Mapping):
        return {}
    daily = material.get("daily_outfit")
    if not isinstance(daily, Mapping):
        return {}
    slot = str(daily.get("slot") or "").strip().lower()
    if slot not in {"whole", "lower"}:
        return {}
    ref_ids = arguments.get("reference_ids") or ()
    daily_photo = material.get("daily_outfit_photo")
    outfit_photo_id = daily_photo.get("id") if isinstance(daily_photo, Mapping) else None
    daily_asset_id = daily.get("asset_id")
    daily_name = str(daily.get("name") or "").strip()
    references_daily = (
        (isinstance(outfit_photo_id, str) and outfit_photo_id in ref_ids)
        or (isinstance(daily_asset_id, str) and daily_asset_id in ref_ids)
        or (bool(daily_name) and daily_name in prompt)
    )
    if not references_daily:
        return {}
    return {slot: daily}


def append_image_scene_context(session, action, arguments):
    """Strip garment contradictions on daily-outfit calls and attach fallback visual cues."""
    # Always consume the host-only `explicit_scene_override` hint before any early return
    # so it can never leak into strict provider schemas (e.g. ImageNativeAdapter).
    explicit_override = (
        arguments.pop("explicit_scene_override", None)
        if isinstance(arguments, dict)
        else None
    )
    if not should_attach_image_scene_context(action, arguments):
        return
    state = getattr(session, "state", None)
    if not isinstance(state, Mapping):
        return
    prompt = arguments.get("prompt")
    if not isinstance(prompt, str) or not prompt.strip():
        return
    active_slots = _active_daily_outfit_slots(state, arguments, prompt)
    if active_slots:
        stripped = strip_conflicting_garment_phrases(prompt, active_slots)
        if stripped:
            prompt = stripped
            arguments["prompt"] = prompt
    # When the chat LLM already received the full Chinese scene guidance in its
    # per-turn note, it already applied time/weather, mirror framing, and user overrides.
    if state.get("_image_scene_turn_note_delivered"):
        return
    # Implicit inbound-attachment image.edit (prompt-only edit with attached images
    # and no saved reference_ids) edits the user's picture directly; never inject
    # ambient room/time/weather cues into it.
    if (
        action == "image.edit"
        and arguments.get("reference_indices") is None
        and not arguments.get("reference_ids")
        and bool(getattr(session, "image_locators", ()))
    ):
        return
    cues = []
    if state.get("_image_mirror_selfie") or detect_mirror_selfie(prompt):
        mirror_cue = "full-length mirror selfie framing, phone held cleanly without covering face"
        if "mirror selfie" not in prompt.lower() and "镜" not in prompt:
            cues.append(mirror_cue)
    # Never blindly splice raw extension location briefs (e.g. extension-provided
    # default room descriptions) onto backend image prompts: they belong exclusively
    # in the LLM turn-note guidance so the model can translate or ignore them when
    # authoring outdoor, fictional, cosplay, or custom-scene prompts.
    # Honor explicit structured `explicit_scene_override` parameter first; otherwise
    # check independent time/lighting, weather, and setting dimensions without false positives.
    override_time, override_weather, override_setting = _scene_override_dims(
        arguments,
        explicit_override=explicit_override if isinstance(explicit_override, bool) else None,
    )
    clock = state.get("_image_scene_clock")
    weather = state.get("_image_scene_weather")
    if not override_setting and (isinstance(clock, Mapping) or isinstance(weather, Mapping)):
        scene_cue = scene_visual_hint(
            clock,
            weather,
            include_time=not override_time,
            include_weather=not (override_weather or override_time),
        )
        if scene_cue:
            cues.append(scene_cue)
    hint = ", ".join(cues)
    if not hint:
        return
    cleaned = prompt.rstrip(" ,，。\n")
    if hint.lower() not in cleaned.lower():
        arguments["prompt"] = f"{cleaned}, {hint}"


def _reference_date(session):
    prepared = session.prepared
    original = prepared.get("native_input") if isinstance(prepared, Mapping) else None
    at = getattr(original, "at", None) or session.application.tasks.now()
    timezone_name = getattr(session.application.messages, "timezone_name", "Asia/Shanghai")
    snapshot = prepared.get("perception_context") if isinstance(prepared, Mapping) else None
    if isinstance(snapshot, str):
        try:
            snapshot = json.loads(snapshot)
        except ValueError:
            snapshot = None
    clock = (snapshot.get("current_local_time") or snapshot.get("local_calendar_context")
             if isinstance(snapshot, Mapping) else None)
    if isinstance(clock, Mapping):
        timezone_name = clock.get("timezone") or timezone_name
    return at.astimezone(ZoneInfo(timezone_name)).date().isoformat()


def resolve_identity_reference_call(session, action, arguments, *, catalog=None):
    """Turn a new role portrait into a reference-backed call before admission.

    Source edits retain their source; only new pictures, role-reference edits,
    and explicit face-mismatch retries receive/prioritize the registered base
    identity. The normal edit lease still authorizes and reads the bytes at
    dispatch time.
    """
    if action not in {"image.generate", "image.edit"} or not isinstance(arguments, dict):
        return action, arguments
    if arguments.get("use_identity_reference") is False:
        if "identity" in (arguments.get("reference_roles") or ()):
            raise TaskError("image_identity_reference_conflict", "identity opt-out cannot select an identity reference")
        return action, arguments
    state = getattr(session, "state", None)
    state_map = state if isinstance(state, Mapping) else {}
    material = state_map.get("_image_reference_material") or {}
    references = material.get("references", ()) if isinstance(material, Mapping) else ()
    base = next((item.get("id") for item in references if isinstance(item, Mapping)
                 and item.get("usage", {}).get("base_identity") is True
                 and "identity" in item.get("roles", ()) and item.get("id")), None)
    face_mismatch = state_map.get("_image_face_mismatch")
    reanchor_face = bool(
        isinstance(face_mismatch, Mapping)
        and face_mismatch.get("omit_artifact_id")
        and base
    )
    working_args = arguments
    omitted_stale_artifact = False
    if working_args.get("artifact_id"):
        roles_existing = working_args.get("reference_roles") or ()
        if not reanchor_face or any(role in {"edit_source", "edit_mask"} for role in roles_existing):
            return action, arguments
        working_args = {k: v for k, v in working_args.items() if k != "artifact_id"}
        omitted_stale_artifact = True
    from companion_v2.conversation.media.output_settings import resolve_image_subject_intent
    roles = list(working_args.get("reference_roles") or ())
    intent = resolve_image_subject_intent(working_args, action, reference_roles=roles)
    if intent["subject_mode"] != "character":
        return action, arguments
    if not base:
        return action, working_args
    if action == "image.edit":
        if any(role in {"edit_source", "edit_mask", "continuity"} for role in roles):
            return action, arguments
        identifiers = list(working_args.get("reference_ids") or ())
        if omitted_stale_artifact and not identifiers and not roles:
            return action, {**working_args, "reference_ids": [base],
                            "reference_indices": [], "reference_roles": ["identity"]}
        indices = working_args.get("reference_indices")
        has_explicit_attachment = (
            isinstance(indices, list)
            and bool(indices)
            and all(type(index) is int and index >= 0 for index in indices)
            and len(set(indices)) == len(indices)
        )
        if (not identifiers and not has_explicit_attachment) or not roles:
            return action, arguments
    if action == "image.generate":
        if "characters" in working_args:
            raw_characters = working_args["characters"]
            if type(raw_characters) is list and not raw_characters:
                working_args = {k: v for k, v in working_args.items() if k != "characters"}
            else:
                return action, working_args
        offered_items = catalog if catalog is not None else session.catalog()
        if not any(item.spec.action == "image.edit" for item in offered_items):
            return action, working_args
        return "image.edit", {**working_args, "reference_ids": [base],
                              "reference_indices": [], "reference_roles": ["identity"]}
    identifiers = list(working_args.get("reference_ids") or ())
    indices = working_args.get("reference_indices")
    if base in identifiers and "identity" in roles:
        if (reanchor_face and isinstance(indices, list)
                and len(roles) == len(indices) + len(identifiers)):
            base_pos = identifiers.index(base)
            role_pos = len(indices) + base_pos
            if base_pos > 0:
                reordered_ids = [base, *[item for i, item in enumerate(identifiers) if i != base_pos]]
                reordered_roles = [
                    *roles[:len(indices)],
                    roles[role_pos],
                    *[r for i, r in enumerate(roles[len(indices):]) if i != base_pos],
                ]
                return action, {**working_args, "reference_ids": reordered_ids,
                                "reference_roles": reordered_roles}
        return action, working_args
    # Without an explicit inbound selection the number/order is ambiguous. Do
    # not invent roles or displace a user-provided reference to fit the budget.
    if not isinstance(indices, list) or len(roles) != len(indices) + len(identifiers):
        return action, working_args
    from .model_route_material import image_edit_reference_limit
    limit = image_edit_reference_limit(getattr(session.application, "native_tool_port", None))
    if len(roles) >= (limit or 8):
        if not identifiers:
            return action, working_args
        raise TaskError("image_identity_reference_limit", "no reference slot remains for the base identity; explicitly opt out or free one slot")
    if reanchor_face:
        return action, {
            **working_args,
            "reference_ids": [base, *identifiers],
            "reference_roles": [*roles[:len(indices)], "identity", *roles[len(indices):]],
        }
    return action, {**working_args, "reference_ids": [*identifiers, base],
                    "reference_roles": [*roles, "identity"]}


def _identity_reference_guidance_static(reference_limit=None):
    """Static conditional identity guidance that stays invariant across turns."""
    if reference_limit == 1:
        attachment_route = (
            "当前改图路线只有一张参考图额度：用户指向本轮附图时，"
            "用 reference_indices 选中该附图，reference_roles 写附图用途，把角色固定外貌写进 prompt；"
            "用户没有指向附图、只要求角色自拍或穿搭时，才用 reference_ids 的 identity。"
        )
    else:
        attachment_route = (
            "用户本轮附了图，并说“这个/这张/照这个/同款/按这张来”时，附图本身也是改图依据："
            "用 reference_indices 选中对应附图，reference_roles 先写附图的用途"
            "（scene、style、pose、outfit 等），再按顺序追加 reference_ids 的 identity；"
            "不要用 reference_indices=[] 把本轮附图排除。"
            "只有用户没有指向本轮附图、或明确只要角色自己的新图时，"
            "才用 reference_indices=[] 只选身份参考。"
        )
    return (
        "当 companion_v2_context.image_reference_material（或 [生图参考]）提供可用的 identity 身份参考时，"
        "其中标注 base_identity 的素材应作为主身份锚点。"
        "角色新图默认实际上传这张基础人设图；宿主会将遗漏身份图的 image.generate 转成已授权的 image.edit。"
        "若本次明确不应上传人设图（例如全新人物或用户要求不用人设图），设置 use_identity_reference=false，"
        "并不要再手动选择 identity 素材；纯场景设置 subject_mode=scene_only。"
        "角色本人自拍、穿搭照或需要保持人物一致时，"
        "优先调用 image.edit，使用 companion_v2_context 中对应的 reference_ids，"
        "并按所选顺序填写 reference_roles，省略 artifact_id。"
        + attachment_route +
        "只有没有可用身份参考，或用户明确要求全新角色时才使用 image.generate。"
        "选用身份参考后，prompt 只写动作、镜头、场景、光线和用户明确要求的变化；"
        "不要重复发色、眼睛、脸型、发饰等已由参考图提供的固定外貌，也不要无故换脸。"
        "若画面需要与参考资料中声明了 co_character 的关联人物同框（匹配 subject_name/subject_aliases），"
        "额度允许时同时把主角色 base_identity 与该 co_character 放入 reference_ids，"
        "对应填写 reference_roles=[\"identity\",\"co_character\"]，并在 prompt 按顺序指明图一、图二对应的人物，不要凭空脑补对方发色或眼镜。"
        "关联人物素材默认锁脸不锁衣（outfit_lock=request），同框时按季节、室内外场景或用户要求在 prompt 为对方自然换装，勿照抄参考图旧外衣；同一人物有多张不同场合素材时按场景优先选用。"
        "从单人特写或旧图切换为全新双人互动或大姿势重排（如拥抱、公主抱、全景）且无需延续旧近景时，"
        "应显式传 reference_indices=[] 仅用角色与服装参考图重新构图，避免省略 reference_indices 误锁上一张近景。"
    )


def _attachment_guidance(session):
    """Name this turn's attachments and distinguish QQ stickers from photos."""
    from companion_v2.adapters.astrbot.native import NativeImageLocator
    locators = getattr(session, "image_locators", ()) or ()
    entries: list[bool] = []
    for item in locators:
        if isinstance(item, NativeImageLocator):
            entries.append(bool(getattr(item, "is_sticker", False)))
        elif hasattr(item, "images"):
            quoted_images = getattr(item, "images", ()) or ()
            for quoted_item in quoted_images:
                entries.append(bool(getattr(quoted_item, "is_sticker", False)))
    count = len(entries)
    if count == 0:
        return ""
    sticker_indices = [idx for idx, flag in enumerate(entries) if flag]
    photo_indices = [idx for idx, flag in enumerate(entries) if not flag]
    if not sticker_indices:
        indices = "0" if count == 1 else f"0 到 {count - 1}"
        return (
            f"本轮用户随消息附了 {count} 张图（按顺序对应 reference_indices 的 {indices}）。"
            "如果这轮要改图、且用户指着附图说“这个/这张/改这张/换表情/照这个/同款/按这张来”，"
            "必须调用改图工具（image.edit），不要误走从零生成（image.generate）；仅基于附图直接改图可只传 prompt，"
            "需要精确挑图或叠加角色身份时，附图就是改图依据：reference_indices 选中对应序号，"
            "reference_roles 先写附图用途（scene、style、pose、outfit 等），"
            "额度允许时再按顺序追加 reference_ids 的 identity；"
            "不要用 reference_indices=[] 把本轮附图排除。"
            "模仿附图姿势时，必须实际上传该图并赋予 pose，同时保留 identity；"
            "不能只把姿势写成文字后省略附图，prompt 要按顺序写明图一姿势、图二身份等用途。"
            "只有用户没有指向附图时，才用 reference_indices=[] 只选已存素材。"
        )
    sticker_str = "、".join(str(i) for i in sticker_indices)
    if not photo_indices:
        header = (
            "本轮用户随消息附了 1 张图（索引 0 为 [表情包]）。"
            if count == 1
            else f"本轮用户随消息附了 {count} 张图（索引 {sticker_str} 均为 [表情包]）。"
        )
        return (
            header
            + "若对方明确要求 cos、模仿、按该表情包来画或直接编辑该表情包，"
            "正常调用改图工具（image.edit），用 reference_indices 选中对应序号，"
            "reference_roles 先写附图用途（pose、style、edit_source 等），"
            "额度允许时再按顺序追加 reference_ids 的 identity；"
            "模仿姿势时必须实际上传该图并赋予 pose，prompt 按顺序写明图一姿势、图二身份。"
            "若只是聊天、要自拍或要合照时顺手带的反应表情包，切勿将其当成待编辑底图，"
            "应传 reference_indices=[]，仅选已保存的角色与场景参考素材。"
        )
    photo_str = "、".join(str(i) for i in photo_indices)
    return (
        f"本轮用户随消息附了 {count} 张图（索引 {photo_str} 为普通图片/照片，索引 {sticker_str} 为 [表情包]）。"
        "若对方明确要求 cos、模仿或编辑上述 [表情包]，正常用 reference_indices 选中对应序号；"
        "若只是聊天或要合照时顺手带的反应表情包，切勿把 [表情包] 索引当成待编辑底图。"
        f"要基于普通图片/照片改图或模仿姿势时，调用改图工具（image.edit），用 reference_indices 仅选中对应照片序号（如 [{photo_indices[0]}]），"
        "reference_roles 先写附图用途（scene、style、pose、outfit 等），"
        "额度允许时再按顺序追加 reference_ids 的 identity，不要把顺手带的反应表情包一并选入；"
        "模仿附图姿势时必须实际上传对应图并赋予 pose，同时保留 identity。"
        "若对方未指向任何本轮附图、只要角色自拍或合照，传 reference_indices=[] 仅选已存角色与场景参考素材。"
    )


_OFFLINE_FACE_MISMATCH_NEG_RE = re.compile(
    r"(?:画一个陌生人|画个新角色|全新人物|不用像你|不要像你|不必像你|\b(?:stranger|different\s+person|new\s+character)\b)",
    re.IGNORECASE,
)
_OFFLINE_FACE_MISMATCH_FALLBACK_RE = re.compile(
    r"(?:脸|五官|长相|颜值|发色|瞳色|画风)\s*(?:有点|太|不太|完全)?(?:不像|崩了|怪|不对|走样|歪了|换了)"
    r"|(?:不像你|不像本人|换了张脸|换脸了|不是同一个(?:人|角色)|重画(?:一下)?(?:脸|人)|脸崩)"
    r"|\b(?:face\s+(?:looks?\s+off|mismatch|is\s+wrong|doesn'?t\s+match)|wrong\s+face|doesn'?t\s+look\s+like\s+you)\b",
    re.IGNORECASE,
)


def detect_face_mismatch_feedback(
    user_text: str = "",
    *,
    turn_intent_bundle=None,
    turn_semantics: Mapping | None = None,
) -> dict | None:
    """Resolve face/likeness mismatch feedback: TurnIntentBundle -> turn_semantics -> compact offline fallback."""
    from companion_v2.decision.turn_intent_bundle import coerce_turn_intent_bundle

    feedback = ""
    authoritative_evaluated = False
    bundle = coerce_turn_intent_bundle(turn_intent_bundle)
    if bundle is not None and bundle.is_authoritative and bundle.has_head("image_feedback"):
        authoritative_evaluated = True
        raw_head = getattr(bundle, "image_feedback", None)
        if isinstance(raw_head, str):
            feedback = raw_head.strip().lower()
    if not authoritative_evaluated and isinstance(turn_semantics, Mapping) and "image_feedback" in turn_semantics:
        raw_fb = turn_semantics.get("image_feedback")
        if isinstance(raw_fb, str) and raw_fb.strip():
            authoritative_evaluated = True
            feedback = raw_fb.strip().lower()
    if not authoritative_evaluated and isinstance(user_text, str):
        cleaned = user_text.strip()
        if (
            cleaned
            and not _OFFLINE_FACE_MISMATCH_NEG_RE.search(cleaned)
            and _OFFLINE_FACE_MISMATCH_FALLBACK_RE.search(cleaned)
        ):
            feedback = "face_mismatch"
    if feedback != "face_mismatch":
        return None
    return {
        "detected": True,
        "reason": "face_mismatch",
        "recommended_action": "image.edit",
        "omit_artifact_id": True,
        "hint": (
            "本轮用户反馈此前成图脸部/外观不够像角色："
            "重绘时优先调用 image.edit 并把 base_identity 身份锚点放在首位，"
            "省略已走样的旧 artifact_id，保持动作/场景要求的同时严格贴合基础人设图的五官、发色与瞳色，不要在文字中覆盖固定长相。"
        ),
    }


def face_mismatch_turn_hint(
    user_text: str = "",
    *,
    has_identity_ref: bool = True,
    turn_intent_bundle=None,
    turn_semantics: Mapping | None = None,
) -> str:
    """Return a concise ephemeral turn-note when structured intent flags a face mismatch."""
    signal = detect_face_mismatch_feedback(
        user_text,
        turn_intent_bundle=turn_intent_bundle,
        turn_semantics=turn_semantics,
    )
    if signal is None:
        return ""
    if not has_identity_ref:
        return (
            "本轮用户反馈此前成图脸部不够像角色：重绘时请严格按照已知角色固定外貌描述"
            "（发色、发型、瞳色、气质），保持单人正面或微侧清晰人脸。"
        )
    return signal["hint"]


_IMAGE_REFERENCE_UNSET = object()


def prefetch_core_image_reference_material(session, offered, values):
    """Load prompt reference/wardrobe material off the event loop for inject_core_image_prompt."""
    actions = tuple(item.spec.action for item in offered if item.spec.action in IMAGE_ACTIONS)
    if not actions or values is None:
        return None
    has_edit = "image.edit" in actions
    has_generate = "image.generate" in actions
    if not (has_edit or has_generate):
        return None
    owner = getattr(session.application.messages, "reference_materials", None)
    if owner is None:
        return None
    try:
        material = owner.prompt_material(session.context, local_date=_reference_date(session))
        if has_edit:
            if isinstance(material, dict) and (
                material.get("references") or material.get("wardrobe") or material.get("daily_outfit")
            ):
                return material
            return None
        return text_wardrobe_material(material)
    except Exception as error:
        code = getattr(error, "code", "unknown")
        if isinstance(error, TaskError) and code in _EXPECTED_REFERENCE_DISABLED_CODES:
            logger.debug("[CompanionV2] 核心生图参考资料按配置关闭 error_type=%s code=%s",
                         type(error).__name__, code)
        else:
            logger.warning("[CompanionV2] 核心生图参考资料暂不可用 error_type=%s code=%s",
                           type(error).__name__, code)
        return None


def _preferred_route_system_guidance(actions, values) -> str:
    """Return one static config-only guidance line when multiple image routes are enabled.

    When image tools are deferred behind ``companion_tool_search`` / ``astrbot_invoke_tool``,
    the model does not see parameter schemas upfront; surfacing this single static line
    inside ``image_output`` keeps ``preferred_route`` discoverable while preserving
    byte-identical ``system_hash`` across turns.
    """
    if not isinstance(values, Mapping):
        return ""
    route_map = values.get("tool_prompt_routes")
    per_action: list[tuple[str, list[str]]] = []
    for action in ("image.generate", "image.edit"):
        if action not in actions:
            continue
        entry = route_map.get(action) if isinstance(route_map, Mapping) else None
        raw = entry.get("available_routes") if isinstance(entry, Mapping) else None
        if raw is None and action == "image.generate":
            raw = values.get("available_routes")
        if not isinstance(raw, (list, tuple)):
            continue
        cleaned = [item for item in raw if isinstance(item, str) and item.strip()]
        if cleaned:
            per_action.append((action, cleaned))
    if not any(len(routes) > 1 for _, routes in per_action):
        return ""

    def _fmt(routes: list[str]) -> str:
        return "、".join(f"{item}（默认）" if idx == 0 else item for idx, item in enumerate(routes))

    unique_lists: list[list[str]] = []
    for _, routes in per_action:
        if routes not in unique_lists:
            unique_lists.append(routes)
    if len(unique_lists) == 1:
        route_summary = f"当前已启用路线：{_fmt(unique_lists[0])}"
    else:
        labels = {"image.generate": "文生图", "image.edit": "改图"}
        route_summary = "当前已启用路线：" + "；".join(
            f"{labels[action]}={_fmt(routes)}" for action, routes in per_action
        )
    has_nai = any("nai" in routes for _, routes in per_action)
    nai_tip = '选择 "nai" 时 prompt 直接写英文 Danbooru 标签或简洁英文描述。' if has_nai else ""
    return (
        '当用户明确点名指定特定画风或生图后端（如 NAI/NovelAI、ComfyUI、SD WebUI 或某在线端点）时，'
        '在 image.generate / image.edit 参数中传 preferred_route="<路线名>"'
        f"（{route_summary}）；日常未点名时留空走默认路线。{nai_tip}"
    )


def _build_compact_image_output_index(actions, values, offered, *, reference_limit=None) -> str:
    """Return a compact (~350-char) static index for ``system_prompt`` when deferred guide is enabled.

    Keeps ``system_hash`` 100% byte-identical across turns while offloading the
    5,068-char delivery/reference/wardrobe manual onto on-demand per-turn notes.
    """
    from .core_reply_tools import native_tool_name

    parts: list[str] = []
    compact_tools = "；".join(
        f"{native_tool_name(action)}（{_COMPACT_TOOL_PURPOSES.get(action, '')}）"
        for action in actions
    )
    parts.append(f"【图片能力索引】可用工具：{compact_tools}")
    if values.get("image_delivery_mode", "auto_send") == "auto_send":
        parts.append("工具成功后系统自动发图（delivered=true 勿重复发图或调 send_message_to_user）；仅在真正要画/改图时调用。")
    else:
        allowed_redraws = _effective_model_review_redraw_limit(values)
        raw_max = values.get("max_calls_per_turn") if isinstance(values, Mapping) else None
        if allowed_redraws > 0:
            parts.append(
                f"工具成功后核查成图，正常即用 send_message_to_user 投递缓存路径；"
                f"仅遇严重构图/崩坏废图时可调整参数重画，单轮最多重画 {allowed_redraws} 次；"
                "仅在真正要画/改图时调用。"
            )
        elif type(raw_max) is int and raw_max == 0:
            parts.append("当前配置单轮生图上限为 0 次，请勿调用生图工具。")
        else:
            parts.append("工具成功后核查成图并择优用 send_message_to_user 投递缓存路径（单轮生图上限 1 次）；仅在真正要画/改图时调用。")
    route_guidance = _preferred_route_system_guidance(actions, values)
    if route_guidance:
        parts.append(route_guidance)
    if reference_limit is not None:
        parts.append(f"参考图上限：{reference_limit} 张（有 [生图参考] 时按需传 reference_ids/reference_roles）。")
    if any(item.spec.action == "qzone.post.publish" for item in offered):
        parts.append("空间配图请把返回的 artifact_id 传给 companion_v2_qzone_post_publish.image_ids。")
    return "\n".join(parts)


def _turn_needs_detailed_image_guide(
    *,
    matched: bool,
    has_images: bool,
    face_signal,
    mirror_hint: str,
    scene_hint: str,
    bundle,
) -> bool:
    """Return True when the current turn likely needs the full image delivery/reference guide."""
    if matched or has_images or face_signal is not None or bool(mirror_hint) or bool(scene_hint):
        return True
    if bundle is not None:
        media_req = str(getattr(bundle, "media_request", "") or "").strip().lower()
        if not media_req and isinstance(bundle, Mapping):
            media_req = str(bundle.get("media_request") or "").strip().lower()
        if media_req and media_req != "none":
            return True
        tool_need = str(getattr(bundle, "tool_need", "") or "").strip().lower()
        if not tool_need and isinstance(bundle, Mapping):
            tool_need = str(bundle.get("tool_need") or "").strip().lower()
        if tool_need == "image":
            return True
    return False


def inject_core_image_prompt(session, request, offered, values, *,
                             precomputed_reference_material=_IMAGE_REFERENCE_UNSET,
                             deferred_guide: bool | None = None):
    """Keep configuration in system and per-turn hints in the turn suffix."""
    session.state.pop("_image_reference_material", None)
    session.state.pop("_image_face_mismatch", None)
    session.state.pop("_image_mirror_selfie", None)
    actions = tuple(item.spec.action for item in offered if item.spec.action in IMAGE_ACTIONS)
    if not actions or values is None:
        set_system_instruction(request, "image_output")
        _record_turn_note(session, "")
        return
    from .core_reply_tools import native_tool_name

    reference_limit = None
    if "image.edit" in actions:
        try:
            from .model_route_material import image_edit_reference_limit
            reference_limit = image_edit_reference_limit(
                getattr(session.application, "native_tool_port", None))
        except Exception:
            reference_limit = None

    descriptions = "\n".join(native_tool_name(action) + "：" + _PURPOSES[action] for action in actions)
    prepared = getattr(session, "prepared", None)
    original = prepared.get("native_input") if isinstance(prepared, Mapping) else None
    user_text = getattr(original, "text", "")
    has_images = bool(getattr(original, "images", ()))
    state = getattr(session, "state", None)
    bundle = prepared.get("laya_turn_bundle") if isinstance(prepared, Mapping) else None
    rule_hint = ""
    matched = False
    if values["trigger_mode"] == "rules":
        command = state.get("functional_command") if isinstance(state, Mapping) else None
        matched = is_effective_image_request(
            user_text,
            command=command,
            has_images=has_images,
            turn_intent_bundle=bundle,
        )
        if matched:
            rule_hint = (
                "本轮用户文本已命中图片请求规则。若这句话确实是在要新图、自拍或改图，"
                "直接调用对应图片工具，不要只回一段描述或反复确认。"
            )
    # Per-turn signals ride the uncached turn suffix so the cached system prefix
    # stays byte-identical across ordinary, image, mirror-selfie, and regen turns.
    attachment_hint = _attachment_guidance(session) if "image.edit" in actions else ""
    turn_semantics = prepared.get("turn_semantics") if isinstance(prepared, Mapping) else None
    face_signal = detect_face_mismatch_feedback(
        user_text,
        turn_intent_bundle=bundle,
        turn_semantics=turn_semantics,
    )
    face_hint = ""
    if face_signal is not None:
        if isinstance(session.state, dict):
            session.state["_image_face_mismatch"] = face_signal
        face_hint = face_mismatch_turn_hint(
            user_text,
            has_identity_ref=("image.edit" in actions),
            turn_intent_bundle=bundle,
            turn_semantics=turn_semantics,
        )
    mirror_hint = mirror_selfie_guidance(user_text)
    if mirror_hint and isinstance(session.state, dict):
        session.state["_image_mirror_selfie"] = True
    scene_hint = state.get("_image_scene_context", "") if isinstance(state, Mapping) else ""
    if isinstance(state, dict):
        state["_image_scene_turn_note_delivered"] = bool(scene_hint)
    delivery_instruction = (
        _DELIVERY_AUTO_SEND
        if values.get("image_delivery_mode", "auto_send") == "auto_send"
        else _delivery_instruction_for_model_review(values)
    )
    instruction = "\n".join(part for part in (
        prompt_instruction(values),
        "本轮图片工具：\n" + descriptions, delivery_instruction) if part)
    if any(item.spec.action == "qzone.post.publish" for item in offered):
        instruction += (
            "\n如果是为 QQ 空间说说配图，请把生图/改图工具返回的 artifact_id（imgart_*）"
            "填入 companion_v2_qzone_post_publish 的 image_ids 一并上传发布，不必先用 send_message_to_user 发送；"
            "只有发布回执 verified=true 且 images_verified=true 才能说图文已发到空间。"
        )
    route_guidance = _preferred_route_system_guidance(actions, values)
    if route_guidance:
        instruction += "\n" + route_guidance
    if reference_limit is not None:
        instruction += f"\n当前生图改图路线最多接收 {reference_limit} 张参考图。"
        if reference_limit == 1:
            instruction += (
                "只有一张额度时：用户指向本轮附图时，就用 reference_indices 选中该附图，"
                "reference_roles 写附图用途，把角色固定外貌写进 prompt；"
                "用户没有指向附图、只要求角色自拍或穿搭时才用 identity。")
        else:
            instruction += (
                "用户指向本轮附图时，同时保留附图与 identity；额度不足时不要为了同时满足多个用途盲目提交，"
                "将其余服装、姿态或场景要求写进 prompt。")
    has_edit = "image.edit" in actions
    has_generate = "image.generate" in actions
    if has_edit:
        # Hoist conditional identity and daily-outfit reference rules whenever
        # image.edit is mounted so sys_hash never flips when daily outfits or
        # reference rows appear, rotate, or fail to load on a single turn.
        instruction += (
            "\n本轮参考素材位于 companion_v2_context.image_reference_material（或 <companion_scene> 中的 [生图参考]）。"
            "角色自拍有可用身份锚点时，可通过改图工具的 reference_ids 与 reference_roles 保持人物一致；"
            "用户指向本轮附图时，先用 reference_indices 选中附图、reference_roles 先写附图用途，"
            "额度允许时再按顺序追加 reference_ids 的 identity；"
            "只有用户没有指向本轮附图、仅采用已存素材时才用 reference_indices=[]；"
            "使用参考图时省略 artifact_id，避免误走产物编辑。"
            "没有可用身份图时，依照已知角色外观使用生成工具；只有改图工具可用且没有任何参考图时，"
            "简短说明需要图片参考，不猜素材 ID。\n"
            + IMAGE_REFERENCE_INSTRUCTION + "\n"
            + _identity_reference_guidance_static(reference_limit) + "\n"
            + DAILY_OUTFIT_REFERENCE_INSTRUCTION
        )
    elif has_generate:
        instruction += (
            "\n当 companion_v2_context.image_reference_material 提供文字衣柜与每日穿搭参考时：\n"
            + TEXT_WARDROBE_INSTRUCTION
        )
    if has_edit or has_generate:
        if precomputed_reference_material is not _IMAGE_REFERENCE_UNSET:
            if precomputed_reference_material is not None:
                session.state["_image_reference_material"] = precomputed_reference_material
        else:
            material = prefetch_core_image_reference_material(session, offered, values)
            if material is not None:
                session.state["_image_reference_material"] = material
    use_deferred = (
        bool(deferred_guide)
        if deferred_guide is not None
        else bool(
            values.get("deferred_image_guide_enabled")
            or (isinstance(prepared, Mapping) and prepared.get("deferred_image_guide_enabled"))
            or (isinstance(state, Mapping) and state.get("_deferred_tool_registry") is not None)
        )
    )
    if use_deferred:
        compact_index = _build_compact_image_output_index(
            actions, values, offered, reference_limit=reference_limit,
        )
        need_detail = _turn_needs_detailed_image_guide(
            matched=matched,
            has_images=has_images,
            face_signal=face_signal,
            mirror_hint=mirror_hint,
            scene_hint=scene_hint,
            bundle=bundle,
        )
        detail_note = instruction if need_detail else ""
        _record_turn_note(
            session,
            "\n".join(part for part in (rule_hint, attachment_hint, face_hint, mirror_hint, scene_hint, detail_note) if part),
        )
        set_system_instruction(request, "image_output", compact_index)
    else:
        _record_turn_note(
            session,
            "\n".join(part for part in (rule_hint, attachment_hint, face_hint, mirror_hint, scene_hint) if part),
        )
        set_system_instruction(request, "image_output", instruction)
