"""Role image triggers and prompt preferences used by the native image path."""

import json
import re

from companion_v2.configuration.models import ConfigLayer, ConfigTarget
from companion_v2.configuration.owners import SparseConfigurationOwner
from companion_v2.configuration.registry import FieldDefinition, ValueKind
from companion_v2.decision.turn_intent_bundle import coerce_turn_intent_bundle
from companion_v2.execution.models import TaskError
from companion_v2.foundation.refs import ScopeKind

GROUP = OWNER = "conversation.image_output"
LAYERS = (ConfigLayer.INSTALLATION, ConfigLayer.ROLE)
CHOICES = {
    "trigger_mode": {"tool", "rules", "off"},
    "prompt_format": {"traditional", "natural", "nai"},
    "style": {"realistic", "anime", "custom"},
    "negative_mode": {"safe_default", "merge", "replace"},
    "fixed_prompt_mode": {"prepend", "guide"},
    "request_permission": {"core_only", "everyone"},
    "image_delivery_mode": {"auto_send", "model_review"},
}
SUBJECT_MODES = ("character", "scene_only", "edit_preserve")
DEFAULT_MAX_CALLS_PER_TURN = 3
_CHARACTER_REFERENCE_ROLES = frozenset({"identity", "outfit", "pose"})
_EDIT_ONLY_REFERENCE_ROLES = frozenset({"edit_source", "edit_mask"})
SELFIE_ONLY_RE = re.compile(r"自拍|selfie|self[\s._-]*portrait", re.IGNORECASE)
SELFIE_OR_ROLE_RE = re.compile(
    r"自拍|selfie|self[\s._-]*portrait|合照|同框",
    re.IGNORECASE,
)
NON_CHARACTER_PROMPT_RE = re.compile(
    r"\bno[\s_-]*humans?\b|\bno[\s_-]*people\b|\bno[\s_-]*person\b"
    r"|\b(?:scenery|landscape|still[\s_-]*life|object|background)[\s_-]*only\b"
    r"|无人物|没有人物|没有人|不含人物|不含角色|纯风景|纯景物|纯静物|纯物件|纯背景"
    r"|不要人物|不要角色|别画人|别画角色|不要画人|不要画角色",
    re.IGNORECASE,
)
# Backward-compatible private aliases (single-source definitions live above).
_SELFIE_OR_ROLE_RE = SELFIE_OR_ROLE_RE
_NON_CHARACTER_PROMPT_RE = NON_CHARACTER_PROMPT_RE


def is_selfie_prompt(text: str, *, include_group_shot: bool = True) -> bool:
    """Return whether *text* explicitly asks for a selfie / self-portrait."""
    if not isinstance(text, str) or not text.strip():
        return False
    pattern = SELFIE_OR_ROLE_RE if include_group_shot else SELFIE_ONLY_RE
    return bool(pattern.search(text))


def is_non_character_prompt(text: str) -> bool:
    """Return whether *text* explicitly requests a scenery/object-only image without characters."""
    return isinstance(text, str) and bool(text.strip()) and bool(NON_CHARACTER_PROMPT_RE.search(text))
_EXCLUDE_CHARACTER_NEGATIVE_RE = re.compile(
    r"\b(?:1girl|1boy|human|humans|people|person|persons|character|characters|girl|girls|boy|boys|portrait)\b"
    r"|人物|角色|人像",
    re.IGNORECASE,
)
DEFAULT_SCENE_PRESETS = (
    {"id": "home-night", "name": "睡前居家", "prompt": "cozy bedroom, warm bedside light, relaxed home clothing"},
    {"id": "campus-day", "name": "校园日常", "prompt": "natural campus daytime, candid everyday atmosphere"},
    {"id": "formal-event", "name": "正式场合", "prompt": "formal event setting, composed posture, refined clothing"},
)
SCENE_MARKER = re.compile(r"\[场景预设[:：]([^\]\r\n]{1,40})\]")

# The "rules" trigger adds a direct-call hint to clear image requests while
# keeping the enabled image tools stable in the request's tool catalog.
_IMAGE_RULE_VERBS = r"(?:画|绘制|生成|做|出|来|拍|发|给|整|搞|修|改|换|去掉|去除|添加|加上|调整|重画|再画)"
_IMAGE_RULE_NOUNS = r"(?:图|图片|照片|相片|自拍|头像|壁纸|插画|立绘|写真|画面|全身照|穿搭照|合照)"
_IMAGE_RULE_PATTERN = re.compile(
    rf"(?:{_IMAGE_RULE_VERBS}.{{0,8}}{_IMAGE_RULE_NOUNS}|{_IMAGE_RULE_NOUNS}.{{0,8}}{_IMAGE_RULE_VERBS})",
    re.IGNORECASE,
)
_IMAGE_RULE_ENGLISH = re.compile(
    r"\b(?:draw|paint|generate|render|make)\b.{0,24}\b(?:image|picture|photo|portrait|selfie|avatar|illustration)\b"
    r"|\b(?:image|picture|photo|portrait|selfie|avatar|illustration)\b.{0,24}\b(?:edit|change|remove|add|redraw|regenerate)\b",
    re.IGNORECASE,
)
_IMAGE_RULE_DIRECT = re.compile(
    r"(?:^|[，。！？!?；;\s])(?:我)?(?:给我|帮我|请|麻烦|可以|能不能|能|想|要)?\s*"
    r"(?:画|绘制)(?:一|个|张|只|幅|下)?"
    rf"|来(?:张|一张|幅)\s*{_IMAGE_RULE_NOUNS}"
    rf"|生成(?:一|个|张|只|幅)\s*{_IMAGE_RULE_NOUNS}"
    r"|(?:生图|画图|改图|修图|出图|做图|合照)"
    r"|(?:想看|看看|让我看|给我看|看下|看一下).{0,12}"
    r"(?:自拍|照片|图片|头像|穿搭)"
    r"|(?:自拍|照片|头像|穿搭)(?:呢|吗|看看|发来|给我)",
    re.IGNORECASE,
)
_IMAGE_RULE_FOLLOWUP = re.compile(
    r"(?:再来一张|再画|继续画|重画|重新生成|再试试|再试一下|重试|"
    r"换个(?:姿势|背景|风格|衣服)|换一套衣服|"
    r"刚才那张|上一张)",
    re.IGNORECASE,
)


def is_rule_image_request(value, *, has_images=False, turn_intent_bundle=None, explicit_only=False):
    """Return whether a rule-mode turn should get the direct-call hint.

    When a Laya ``TurnIntentBundle`` evaluated ``media_request``, trust it
    authoritatively so bare confirmations ("继续", "好啊", "可以", "帮我做一下")
    never false-positive as image requests. When the bundle is absent (Laya
    disabled / ``rules_only`` / failed), fall back to bounded offline rules;
    when ``explicit_only`` is True (for example group silent-override checks),
    require an explicit image/photo/drawing noun or attached image.
    """
    bundle = coerce_turn_intent_bundle(turn_intent_bundle)
    if bundle is not None and bundle.is_laya_bundle and bundle.has_head("media_request"):
        return bundle.media_request in {"image_gen", "image_edit"}

    text = " ".join(str(value or "").split())
    if not text:
        return False
    if (_IMAGE_RULE_PATTERN.search(text) or _IMAGE_RULE_DIRECT.search(text)
            or _IMAGE_RULE_ENGLISH.search(text)):
        return True
    if not explicit_only and _IMAGE_RULE_FOLLOWUP.search(text):
        return True
    return bool(has_images and re.search(r"(?:改|修|换|去掉|去除|添加|加上|调整)", text))


DEFAULTS = {
    "chat_image_enabled": True,
    # 默认走规则引导：明确的图片请求会追加直接调用提示，工具目录保持稳定。
    "allow_user_requests": True, "trigger_mode": "rules",
    "group_enabled": True, "request_permission": "everyone",
    "max_calls_per_turn": DEFAULT_MAX_CALLS_PER_TURN,
    "fixed_prompt_mode": "prepend",
    "apply_fixed_prompt_only_for_character": True,
    "enrichment_enabled": False, "enrichment_provider_id": "",
    "enrichment_timeout_seconds": 45, "enrichment_max_tokens": 1200,
    "proactive_enabled": False, "proactive_probability": 0.35, "proactive_max_daily": 1,
    "prompt_format": "traditional", "style": "realistic", "style_prompt": "",
    "apply_style_prompt_to_nai": False,
    "translated_prompt_cache_json": "{}",
    "negative_mode": "safe_default", "negative_prompt": "",
    "image_delivery_mode": "auto_send", "inspect_generated_image": False,
    "pending_image_auto_fallback": True,
    "text2img_fixed_prompt": "clean composition, environmental storytelling",
    "selfie_fixed_prompt": "stable facial features, natural selfie framing",
    "edit_fixed_prompt": "preserve unedited pixels, no unrelated redesign",
    "text2img_negative_prompt": "lowres, text, watermark",
    "selfie_negative_prompt": "inconsistent facial features",
    "edit_negative_prompt": "unrequested redesign, identity change",
    "scene_presets_json": json.dumps(DEFAULT_SCENE_PRESETS, ensure_ascii=False, separators=(",", ":")),
}


NEGATIVE_PROMPT_KINDS = ("text2img", "selfie", "edit")


def negative_prompt_default(values, kind):
    """Resolve one negative prompt, treating a blank override as unset.

    Editors and migrations can store an explicit empty string.  In
    ``safe_default`` mode such a blank value must not replace the built-in
    safety prompt, so only a non-blank configured value keeps precedence.
    """
    value = values.get(kind + "_negative_prompt")
    return value if type(value) is str and value.strip() else DEFAULTS[kind + "_negative_prompt"]


def negative_prompt_defaults(values):
    return {kind + "_negative_prompt": negative_prompt_default(values, kind)
            for kind in NEGATIVE_PROMPT_KINDS}


def configuration_fields():
    def _bounds(key, value):
        if key == "enrichment_timeout_seconds":
            return {"minimum": 1, "maximum": 120}
        if key == "enrichment_max_tokens":
            return {"minimum": 256, "maximum": 4096}
        if type(value) is float:
            return {"minimum": 0, "maximum": 1}
        if type(value) is int:
            return {"minimum": -1, "maximum": 20} if key == "max_calls_per_turn" else {"minimum": -1, "maximum": 100}
        return {}

    return tuple(FieldDefinition(GROUP + "." + key, GROUP, GROUP,
        ValueKind.BOOLEAN if type(value) is bool else ValueKind.INTEGER if type(value) is int
        else ValueKind.PROBABILITY if type(value) is float else ValueKind.TEXT, value,
        layers=LAYERS, owner_id=OWNER, **_bounds(key, value))
        for key, value in DEFAULTS.items())


class ImageOutputConfigurationOwner(SparseConfigurationOwner):
    owner_id = OWNER

    def write(self, target, fields, **kwargs):
        current = self.read(target, fields)
        values = {key.rsplit(".", 1)[-1]: item.value for key, item in current.fields.items()}
        values.update({key.rsplit(".", 1)[-1]: value for key, value in kwargs["changes"].items()})
        if type(values.get("chat_image_enabled", True)) is not bool:
            raise TaskError("image_output_configuration_invalid", "chat_image_enabled must be boolean")
        for key, choices in CHOICES.items():
            if values.get(key) not in choices:
                raise TaskError("image_output_configuration_invalid", "invalid image preference")
        turn_limit = values.get("max_calls_per_turn", DEFAULT_MAX_CALLS_PER_TURN)
        if type(turn_limit) is not int or (turn_limit != -1 and not 1 <= turn_limit <= 20):
            raise TaskError("image_output_configuration_invalid",
                            "max_calls_per_turn must be -1 (unlimited) or between 1 and 20")
        for key, minimum, maximum in (("enrichment_timeout_seconds", 1, 120),
                                      ("enrichment_max_tokens", 256, 4096)):
            value = values.get(key, DEFAULTS[key])
            if type(value) is not int or not minimum <= value <= maximum:
                raise TaskError("image_output_configuration_invalid", "invalid enrichment budget")
        if type(values.get("pending_image_auto_fallback", True)) is not bool:
            raise TaskError("image_output_configuration_invalid", "invalid pending_image_auto_fallback preference")
        provider_id = values.get("enrichment_provider_id", "")
        if type(provider_id) is not str or type(values.get("enrichment_enabled")) is not bool:
            raise TaskError("image_output_configuration_invalid", "invalid enrichment provider preference")
        if values.get("enrichment_enabled") and not provider_id.strip():
            raise TaskError("image_output_configuration_invalid", "select an enrichment text provider before enabling it")
        if type(values.get("apply_style_prompt_to_nai", False)) is not bool:
            raise TaskError("image_output_configuration_invalid", "apply_style_prompt_to_nai must be boolean")
        parse_translated_prompt_cache(values.get("translated_prompt_cache_json", "{}"))
        if any(type(value) is str and len(value) > 4000 for value in values.values()):
            raise TaskError("image_output_configuration_invalid", "image prompt exceeds 4000 characters")
        parse_scene_presets(values.get("scene_presets_json", DEFAULTS["scene_presets_json"]))
        return super().write(target, fields, **kwargs)


def effective_settings(runtime, context):
    target = ConfigTarget(context.scope.installation_id, ConfigLayer.ROLE,
                          context.role_binding.role, bot_id=context.scope.bot_id)
    snapshot = ImageOutputConfigurationOwner(runtime).read(target, configuration_fields())
    values = {key.rsplit(".", 1)[-1]: item.value for key, item in snapshot.fields.items()}
    values = {**DEFAULTS, **values}
    values.update(negative_prompt_defaults(values))
    return values


def _is_core_actor(runtime, actor):
    """Check the installation tier for an authenticated actor.

    The image-output group is readable by standard users, but the optional
    ``core_only`` request policy must use the same durable tier lookup as the
    other permission gates.  An unavailable runtime or unknown subject is not
    core, so the policy fails closed instead of treating a lookup error as
    consent.
    """
    subject = getattr(actor, "subject", None)
    kind = getattr(subject, "kind", None)
    subject_id = getattr(subject, "subject_id", None)
    kind_value = getattr(kind, "value", kind)
    if runtime is None or not kind_value or not subject_id:
        return False
    row = runtime.read_one(
        "SELECT tier FROM subject_access_tiers WHERE subject_kind = ? AND subject_id = ?",
        (kind_value, subject_id))
    return row is not None and row["tier"] == "core"


def _accepts_chat_image_requests(values):
    return (values.get("chat_image_enabled") is not False
            and bool(values.get("allow_user_requests"))
            and values.get("trigger_mode") != "off")


def image_request_denial(runtime, context, values):
    """Return a stable error code and reason when a user image request is denied.

    Proactive generation is intentionally checked by the caller before this
    helper: the policy below governs requests made in a conversation, not the
    role's own proactive image workflow.
    """
    if not _accepts_chat_image_requests(values):
        return ("image_requests_disabled",
                "image requests are disabled for this role")
    scope = getattr(context, "scope", None)
    if (getattr(scope, "kind", None) is ScopeKind.GROUP
            and values.get("group_enabled", True) is False):
        return ("group_image_requests_disabled",
                "image requests are disabled in group chats for this role")
    if values.get("request_permission", "everyone") == "core_only":
        if not _is_core_actor(runtime, getattr(context, "actor", None)):
            return ("image_requests_core_only",
                    "only the installation core administrator may request image generation")
    return None


def parse_scene_presets(value):
    if type(value) is not str or len(value) > 4000:
        raise TaskError("image_output_configuration_invalid", "scene presets must be bounded JSON text")
    try:
        presets = json.loads(value)
    except (TypeError, ValueError, json.JSONDecodeError) as error:
        raise TaskError("image_output_configuration_invalid", "scene presets must be a JSON list") from error
    if type(presets) is not list or len(presets) > 12:
        raise TaskError("image_output_configuration_invalid", "scene presets allow at most 12 entries")
    ids, names = set(), set()
    for item in presets:
        if type(item) is not dict or set(item) != {"id", "name", "prompt"}:
            raise TaskError("image_output_configuration_invalid", "each scene preset needs an id, name and prompt")
        identifier, name, prompt = item["id"], item["name"], item["prompt"]
        if (type(identifier) is not str or not re.fullmatch(r"[a-z0-9][a-z0-9_-]{1,31}", identifier)
                or type(name) is not str or not name.strip() or name != name.strip() or len(name) > 24
                or type(prompt) is not str or not prompt.strip() or prompt != prompt.strip() or len(prompt) > 800
                or identifier in ids or name in names):
            raise TaskError("image_output_configuration_invalid", "scene preset names and ids must be unique and bounded")
        ids.add(identifier)
        names.add(name)
    return tuple(presets)


def prompt_instruction(values):
    if not _accepts_chat_image_requests(values):
        return "当前角色已关闭用户请求生图和改图；按本轮话题自然回应，图片请求可简短说明暂不能执行。"
    formats = {"traditional": "使用简洁的英文画面标签，以逗号分隔",
               "natural": "使用连贯的自然语言描述构图、人物与场景",
               "nai": "使用逗号分隔的英文 NAI 标签，可用 NAI 权重语法，避免中文描述和聊天句式"}
    if values.get("nai_backend"):
        formats["natural"] = "使用连贯的英文自然语言描述构图、人物与场景"
    trigger = (
        "用户用自然语言要新图片、画图、自拍、头像或改图时，使用本轮开放的图片工具完成，无需特定指令。"
        "“来张自拍看看”“想看你现在的穿搭”已经表达了看图需求；承接尚未完成的同一请求时，"
        "结合最近对话理解“看看”“当然”“继续”“再来一张”，不要求对方重复整句。"
        "需求清楚时可自然接话并执行；确实缺少影响画面的关键信息时再问一句。"
        "玩笑、讨论摄影或泛泛问近况仍按普通聊天理解，已完成的请求不因后续应声重复生图。"
        "上一轮图片工具明确失败且本轮用户要求重试时，重新调用工具；unknown 表示结果未确认，不能换调用编号重放同一操作。"
        "角色本人出镜时，按当前人设与已知对话展开外观、穿搭、动作和场景；"
        "没有身份参考图时，将人设中已经明确的种族、发型发色、瞳色和外貌识别点写入画面提示词，"
        "人设提供了专属角色词条和所属作品词时原样保留这些核心词，不用普通外貌描述替换；"
        "不要只写一个普通女孩或随机补成另一个角色；用户明确要求其他人物或纯风景时不套用角色外貌。"
        "调用生图或改图工具时必须通过 subject_mode 明确画面主体：角色本人入镜传 character；"
        "纯风景、纯物件、海报或不含角色传 scene_only；忠实保留原图主体与风格做局部编辑（不额外画入角色）传 edit_preserve。"
        "近期明确换装或换景优先，缺少的细节可自然创作，不把生成画面说成现实观测。"
        "自拍画面在 prompt 中写明 selfie，以便应用角色的自拍提示词。"
        "图片请求以实际图片工具结果接续，不用反复确认、只说稍等或改邀其他活动代替。"
    )
    presets = parse_scene_presets(values.get("scene_presets_json", DEFAULTS["scene_presets_json"]))
    scene = ("可用场景预设：" + "、".join(item["name"] + "（ID:" + item["id"] + "）" for item in presets)
             + "。场景与用户要求吻合时，可在图片工具 prompt 中标记 [场景预设:名称]；"
               "宿主会替换为对应画面提示词，不要把标记写入解释或回复。" if presets else "")
    backend = ("\n当前使用 NAI 生图，提示词格式来自 NAI 插件；模型、画风、尺寸和采样沿用 NAI，"
               "不要自行追加写实照片风格或另一套画师串。"
               if values.get("nai_backend") else "")
    return "图片调用偏好：" + trigger + "\n图片 prompt 应" + formats[values["prompt_format"]] + "。" + backend + scene


def resolve_image_subject_intent(arguments, action, values=None, *, reference_roles=()):
    """Resolve subject mode and prompt/backend guardrails for one image call.

    Explicit ``subject_mode`` always wins. When omitted, clear non-human /
    character-exclusion signals or pure ``edit_source`` edits without character
    references automatically fall back to ``scene_only`` / ``edit_preserve`` so
    character-appearance fixed prompts are never forced into landscapes or
    source-preserving edits.
    """
    settings = DEFAULTS if values is None else values
    original = SCENE_MARKER.sub("", str(arguments.get("prompt") or "")).strip()
    negative = str(arguments.get("negative_prompt") or "").strip()
    explicit = arguments.get("subject_mode")
    normalized_explicit = explicit.strip().lower() if isinstance(explicit, str) else ""
    if normalized_explicit in SUBJECT_MODES:
        subject_mode = normalized_explicit
    else:
        explicit_selfie = bool(_SELFIE_OR_ROLE_RE.search(original))
        excluded_character = (not explicit_selfie) and (
            bool(_NON_CHARACTER_PROMPT_RE.search(original))
            or bool(_EXCLUDE_CHARACTER_NEGATIVE_RE.search(negative))
        )
        raw_roles = reference_roles if reference_roles else arguments.get("reference_roles") or ()
        roles = tuple(role for role in raw_roles if isinstance(role, str) and role)
        has_character_ref = bool(set(roles) & _CHARACTER_REFERENCE_ROLES)
        pure_edit_ref = bool(roles) and set(roles).issubset(_EDIT_ONLY_REFERENCE_ROLES)
        if action != "image.generate":
            if has_character_ref:
                subject_mode = "character"
            elif (excluded_character
                  or (pure_edit_ref and not explicit_selfie)
                  or (bool(str(arguments.get("artifact_id") or "").strip()) and not explicit_selfie)):
                subject_mode = "edit_preserve"
            else:
                subject_mode = "character"
        else:
            subject_mode = "scene_only" if excluded_character else "character"

    only_for_character = bool(settings.get("apply_fixed_prompt_only_for_character", True))
    inject_fixed_prompt = (subject_mode == "character") or (not only_for_character)
    preserve_source_style = (subject_mode == "edit_preserve")
    allow_fallback_references = (subject_mode == "character" and arguments.get("use_identity_reference") is not False)
    return {
        "subject_mode": subject_mode,
        "inject_fixed_prompt": inject_fixed_prompt,
        "preserve_source_style": preserve_source_style,
        "allow_fallback_references": allow_fallback_references,
    }


def parse_translated_prompt_cache(value):
    """Validate optional CN->EN prompt translation cache stored alongside image output settings."""
    if value in (None, ""):
        return {}
    if type(value) is not str or len(value) > 4000:
        raise TaskError("image_output_configuration_invalid", "translated prompt cache must be bounded JSON text")
    try:
        parsed = json.loads(value)
    except (TypeError, ValueError, json.JSONDecodeError) as error:
        raise TaskError("image_output_configuration_invalid", "translated prompt cache must be a JSON object") from error
    if type(parsed) is not dict or len(parsed) > 16:
        raise TaskError("image_output_configuration_invalid", "translated prompt cache allows at most 16 entries")
    clean = {}
    for k, v in parsed.items():
        if type(k) is not str or not k or len(k) > 80 or type(v) is not str or len(v) > 1200:
            raise TaskError("image_output_configuration_invalid", "translated prompt cache entries must be bounded strings")
        clean[k] = v.strip()
    return clean


def prompt_translation_cache_key(field_name: str, raw_text: str) -> str:
    import hashlib
    digest = hashlib.sha256(f"{field_name}:{raw_text.strip()}".encode("utf-8")).hexdigest()[:16]
    return f"{field_name}:{digest}"


def resolve_cached_prompt_text(values, field_name: str) -> str:
    """Return cached English translation when the cache key matches current raw text."""
    raw = str(values.get(field_name) or "").strip()
    if not raw:
        return ""
    raw_cache = values.get("translated_prompt_cache_json")
    if not isinstance(raw_cache, str) or not raw_cache.strip() or raw_cache.strip() == "{}":
        return raw
    try:
        cache = parse_translated_prompt_cache(raw_cache)
    except TaskError:
        return raw
    key = prompt_translation_cache_key(field_name, raw)
    translated = cache.get(key)
    return translated if translated else raw


def preview_effective_prompts(values, *, nai_backend: bool = False, scenario: str = "text2img"):
    """Compute a 3-tier transparent preview of effective prompts for UI inspection."""
    merged = {**DEFAULTS, **(values or {})}
    sample_args = {
        "text2img": {"prompt": "sitting by a sunlit cafe window with iced latte", "subject_mode": "character"},
        "selfie": {"prompt": "selfie, smiling gently near warm desk lamp", "subject_mode": "character"},
        "edit": {"prompt": "change jacket color to cream beige", "subject_mode": "edit_preserve"},
        "scene_only": {"prompt": "raindrops on a quiet bookstore window at dusk", "subject_mode": "scene_only"},
    }
    action = "image.edit" if scenario == "edit" else "image.generate"
    args = dict(sample_args.get(scenario, sample_args["text2img"]))
    effective = dict(merged)
    applied = []
    skipped = []
    if nai_backend and not merged.get("apply_style_prompt_to_nai"):
        effective["style"] = "custom"
        effective["style_prompt"] = ""
        if str(merged.get("style_prompt") or "").strip():
            skipped.append("全局自定义风格词（NAI 默认沿用插件画师串；开启「NAI 路线也叠加自定义风格词」可启用）")
    elif str(merged.get("style_prompt") or "").strip():
        applied.append("全局自定义风格词")
    intent = resolve_image_subject_intent(args, action, effective)
    if intent["preserve_source_style"]:
        skipped.append("全局画风（改图保真模式保持原图画风）")
    if intent["inject_fixed_prompt"]:
        if str(merged.get("fixed_prompt_mode") or "prepend") == "guide":
            skipped.append("固定提示词前置拼接（当前为工具引导模式，由模型按镜头选用）")
        else:
            applied.append("角色/镜头固定提示词")
    else:
        skipped.append("角色/镜头固定提示词（纯风景或改图保真已自动跳过）")
    applied.append("本轮画面描述与场景预设")
    built = apply_prompts(args, action, effective, fixed_prompt_guided=(merged.get("fixed_prompt_mode") == "guide"))
    return {
        "scenario": scenario,
        "action": action,
        "subject_mode": intent["subject_mode"],
        "final_positive": built["prompt"],
        "final_negative": built["negative_prompt"],
        "applied": applied,
        "skipped": skipped,
    }


def apply_prompts(arguments, action, values, *, reference_roles=(), fixed_prompt_guided=False):
    result = dict(arguments)
    original = result.get("prompt", "")
    presets = parse_scene_presets(values.get("scene_presets_json", DEFAULTS["scene_presets_json"]))
    selected_names = []
    for match in SCENE_MARKER.finditer(original):
        name = match.group(1).strip()
        if name not in selected_names:
            selected_names.append(name)
    original = SCENE_MARKER.sub("", original).strip()
    scene_prompts = [item["prompt"] for name in selected_names for item in presets if item["name"] == name]
    kind = "edit" if action != "image.generate" else (
        "selfie" if is_selfie_prompt(original, include_group_shot=False) else "text2img")
    intent = resolve_image_subject_intent(arguments, action, values, reference_roles=reference_roles)
    fixed_mode = str(values.get("fixed_prompt_mode") or "prepend").strip()
    partitioned = action == "image.generate" and bool(arguments.get("characters"))
    fixed_block = (
        resolve_cached_prompt_text(values, kind + "_fixed_prompt")
        if intent["inject_fixed_prompt"] and not partitioned and not (fixed_prompt_guided and fixed_mode == "guide")
        else ""
    )
    if intent["preserve_source_style"]:
        style, style_prompt = "", ""
    else:
        style = {"realistic": "photorealistic", "anime": "anime illustration", "custom": ""}[values["style"]]
        style_prompt = resolve_cached_prompt_text(values, "style_prompt")
    blocks = [fixed_block, style, style_prompt, *scene_prompts, original]
    delimiter = "\n" if values["prompt_format"] == "natural" else ", "
    result["prompt"] = delimiter.join(block.strip() for block in blocks if block.strip())
    defaults = negative_prompt_default(values, kind)
    role_negative = resolve_cached_prompt_text(values, "negative_prompt")
    if values["negative_mode"] == "safe_default":
        negative_parts = (defaults,)
    elif values["negative_mode"] == "merge":
        negative_parts = (defaults, role_negative)
    else:
        negative_parts = (role_negative,)
    # User exclusions remain attached even when replacing the system negative text.
    result["negative_prompt"] = _merge_negative_prompts(
        *negative_parts,
        result.get("negative_prompt", ""),
        delimiter=delimiter,
    )
    return result


def _merge_csv_tags(*parts: str) -> str:
    """Join comma-separated prompt tags preserving first-seen order without duplicates."""
    seen: set[str] = set()
    ordered: list[str] = []
    for raw in parts:
        if not isinstance(raw, str) or not raw.strip():
            continue
        for chunk in re.split(r"[,，\n]+", raw):
            token = " ".join(chunk.split()).strip()
            if not token:
                continue
            key = token.casefold()
            if key not in seen:
                seen.add(key)
                ordered.append(token)
    return ", ".join(ordered)


def _merge_negative_prompts(*parts: str, delimiter: str = ", ") -> str:
    """Merge negative prompt blocks with order-preserving case/whitespace deduplication."""
    if delimiter == ", ":
        return _merge_csv_tags(*parts)
    seen: set[str] = set()
    merged_blocks: list[str] = []
    for raw in parts:
        if not isinstance(raw, str) or not raw.strip():
            continue
        for line in raw.splitlines():
            stripped_line = line.strip()
            if not stripped_line:
                continue
            if "," in stripped_line or "，" in stripped_line:
                line_sep = "，" if ("，" in stripped_line and "," not in stripped_line) else ", "
                kept_tokens: list[str] = []
                for chunk in re.split(r"[,，]+", stripped_line):
                    token = " ".join(chunk.split()).strip()
                    if not token:
                        continue
                    key = token.casefold()
                    if key not in seen:
                        seen.add(key)
                        kept_tokens.append(token)
                if kept_tokens:
                    merged_blocks.append(line_sep.join(kept_tokens))
            else:
                normalized = " ".join(stripped_line.split()).strip()
                key = normalized.casefold()
                if key not in seen:
                    seen.add(key)
                    merged_blocks.append(normalized)
    return delimiter.join(merged_blocks)


def resolve_nai_negative_prompt(arguments, action, values) -> tuple[str, str]:
    """Resolve ``(negative_text, negative_mode)`` for the NAI plugin bridge.

    Aligns the 3 companion ``negative_mode`` choices with ``the NAI backend contract``:
    - ``safe_default``: keep NAI's own UC/negative preset and merge only the
      model's per-call exclusions (``mode="merge"``).
    - ``merge``: merge the role's custom ``negative_prompt`` and per-call
      exclusions on top of NAI's UC/negative preset (``mode="merge"``).
    - ``replace``: replace NAI's default negative with the role's custom
      ``negative_prompt`` plus per-call exclusions (``mode="replace"``).
    """
    settings = DEFAULTS if values is None else values
    mode = str(settings.get("negative_mode") or "safe_default").strip()
    user_neg = str((arguments or {}).get("negative_prompt") or "").strip()
    role_neg = str(settings.get("negative_prompt") or "").strip()
    if mode == "safe_default":
        return _merge_csv_tags(user_neg), "merge"
    if mode == "merge":
        return _merge_csv_tags(role_neg, user_neg), "merge"
    if mode == "replace":
        return _merge_csv_tags(role_neg, user_neg), "replace"
    return _merge_csv_tags(user_neg), "merge"


def apply_nai_prompts(
    arguments,
    action,
    values,
    *,
    reference_roles=(),
    fixed_prompt_guided=False,
    prompt_format: str = "nai",
) -> dict[str, str]:
    """Build NAI-safe positive/negative prompts respecting ``apply_style_prompt_to_nai``.

    Even when the default primary route is an online API with
    ``prompt_format="natural"`` and a custom natural-language ``style_prompt``,
    dispatching to NAI (whether via default priority, fallback, or per-call
    ``preferred_route="nai"``) must never inject preset online styles or an
    opt-out ``style_prompt`` into the NAI prompt.
    """
    settings = DEFAULTS if values is None else values
    nai_style_prompt = (
        settings.get("style_prompt", "")
        if settings.get("apply_style_prompt_to_nai")
        else ""
    )
    effective_format = prompt_format if prompt_format in CHOICES["prompt_format"] else "nai"
    nai_values = {
        **settings,
        "prompt_format": effective_format,
        "style": "custom",
        "style_prompt": nai_style_prompt,
    }
    built = apply_prompts(
        arguments,
        action,
        nai_values,
        reference_roles=reference_roles,
        fixed_prompt_guided=fixed_prompt_guided,
    )
    negative, negative_mode = resolve_nai_negative_prompt(arguments, action, settings)
    return {
        "positive": built["prompt"],
        "negative": negative,
        "negative_mode": negative_mode,
    }
