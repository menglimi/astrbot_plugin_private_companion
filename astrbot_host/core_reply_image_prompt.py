"""Natural-language image requests in AstrBot's existing core tool loop."""

from collections.abc import Mapping
import json
import logging
from zoneinfo import ZoneInfo

from companion_v2.conversation.media.generated import IMAGE_ACTIONS
from companion_v2.conversation.media.output_settings import (effective_settings, image_request_denial,
                                                             is_rule_image_request, prompt_instruction)
from companion_v2.execution.models import TaskError
from companion_v2.references.prompts import (
    DAILY_OUTFIT_REFERENCE_INSTRUCTION,
    IMAGE_REFERENCE_INSTRUCTION,
    TEXT_WARDROBE_INSTRUCTION,
    text_wardrobe_material,
)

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
_PURPOSES = {
    "image.generate": "仅在没有底图和参考图、需要从零生成全新图片时使用（包括全新角色、普通场景与无身份锚点的自拍）；修改本轮附图、引用图或刚发出的图片时不要使用此工具",
    "image.edit": "修改已有图片或保持人物/参考一致时优先使用（依据本轮附图、引用图、当前会话最近生成的图、已保存产物或角色参考素材改图；改表情、换装、换背景或微调细节时，针对本轮附图或刚生成的图只需传 prompt 即可自动选图）",
    "image.mask_edit": "使用明确底图和蒙版做局部编辑",
}
_DELIVERY = (
    "生成工具返回的图片由 AstrBot 缓存供查看，生成成功与已经发给对方是两个步骤。"
    "图片符合请求时，把工具结果实际提供的缓存原路径交给 send_message_to_user，"
    "使用 messages=[{\"type\":\"image\",\"path\":\"工具返回的原路径\"}] 投递当前会话，session 留空；图片投递只包含图片。"
    "不要把 plain.text 或语音放进图片投递；需要说的话由本轮正常回复发送一次。图片投递成功后自然收住，避免重复发送同一张图。"
    "收到 ok=true 或 state=succeeded 的生图/改图回执即表示该张图已生成完成，禁止重复调用生图工具再画一遍；"
    "若返回 image_turn_limit_reached 表示本轮生图次数已达上限，请直接结束生图并基于已有结果回复。"
    "根据工具结果说明实际进展：没有成功结果时不声称已生成或送达；unknown 时（如接口超时）不会自动补推延迟结果，"
    "应直接告知用户本次调用结果未确认且不再等待，并询问是否需要重新发起，不要承诺“还在等那边确认”或私自换编号重做。"
    "图片错误码 host_image_limit 表示宿主本地图片处理预算超限（字节数、尺寸或张数），"
    "reference_image_limit 表示已保存参考素材超出原生图像输入上限；两者都不是服务商日额度错误。"
    "没有明确的服务商额度回执时，不要声称今天的生图额度已用完。"
    "短文字可以表达角色语气，但发起图片请求后的核心动作仍是完成图片生成与投递。"
)


_COMPACT_TOOL_PURPOSES = {
    "image.generate": "从零生成全新图片（无底图/参考图时用；修改已有图或附图不要使用此工具）。",
    "image.edit": "修改已有图片（附图/引用图/最近生成的图/产物）或按参考图一致生图；改本轮或刚生成的图只需传 prompt。",
    "image.mask_edit": "按底图与蒙版做局部编辑。",
}


def core_image_tool_contract(action, description, parameters, *, reference_limit=None):
    """Annotate only the request-local schema; leave the provider catalog intact."""
    if action not in _COMPACT_TOOL_PURPOSES:
        return description, parameters
    description = _COMPACT_TOOL_PURPOSES[action]
    has_limit = action == "image.edit" and type(reference_limit) is int and reference_limit > 0
    if has_limit:
        description += f"最多接收 {reference_limit} 张参考图。"
    properties = parameters.get("properties", {})
    prompt = properties.get("prompt")
    if isinstance(prompt, dict):
        if action == "image.edit":
            prompt["description"] = (
                "画面或修改描述；多参考图按顺序写明图一、图二等用途；"
                "模仿附图姿势时实际选择该图并赋予 pose，不能只转述姿势后省略图片。"
            )
        else:
            prompt["description"] = "画面或局部修改描述（规则见系统提示）。"
    if action == "image.edit" and isinstance(properties.get("reference_indices"), dict):
        properties["reference_indices"]["description"] = (
            "0 起始本轮附图/引用图索引；省略自动选本轮图，无附图时自动回退当前会话最近生成的图；仅用 reference_ids 时传 []。"
        )
    if action == "image.edit" and isinstance(properties.get("reference_ids"), dict):
        if has_limit:
            properties["reference_ids"]["description"] = (
                f"角色参考素材 ID 列表（最多 {reference_limit} 张，优先用户指向的附图与 identity）。"
            )
        else:
            properties["reference_ids"]["description"] = "角色参考素材 ID 列表。"
    elif action == "image.mask_edit" and isinstance(properties.get("reference_ids"), dict):
        properties["reference_ids"]["description"] = "角色素材 ID（须声明 edit_source/edit_mask）。"
    if action == "image.edit" and isinstance(properties.get("reference_roles"), dict):
        properties["reference_roles"]["description"] = "按 reference_indices 后接 reference_ids 顺序声明用途。"
    if action == "image.edit" and isinstance(properties.get("artifact_id"), dict):
        properties["artifact_id"]["description"] = "已保存产物非空 ID；非产物编辑时省略，不要传空字符串。"
    if isinstance(properties.get("aspect_ratio"), dict):
        properties["aspect_ratio"]["description"] = "宽高比（留空默认；横 3:2/16:9，竖 2:3/9:16，方 1:1）。"
    if isinstance(properties.get("subject_mode"), dict):
        properties["subject_mode"]["description"] = (
            "主体模式：character=角色入镜，scene_only=无角色纯景物，edit_preserve=保留原图主体。"
        )
    if action == "image.mask_edit":
        if isinstance(properties.get("source_index"), dict):
            properties["source_index"]["description"] = "底图序号（先本轮图后 reference_ids）。"
        if isinstance(properties.get("mask_index"), dict):
            properties["mask_index"]["description"] = "蒙版序号（先本轮图后 reference_ids）。"
    return description, parameters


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
        filtered = []
        diagnostics = getattr(getattr(session.application, "tools", None), "catalog_for_with_diagnostics", None)
        if callable(diagnostics):
            try:
                _available, filtered = diagnostics(session.context)
                filtered = [item for item in filtered if item.get("action") in IMAGE_ACTIONS]
            except Exception:
                filtered = []
        denial = None
        try:
            values = effective_settings(session.application.runtime, session.context)
            denial = image_request_denial(session.application.runtime, session.context, values)
        except Exception:
            denial = None
        logger.info("[CompanionV2][image] stage=catalog offered=%s image_actions=0 filtered=%s denial=%s scope=%s",
                    len(offered), filtered[:4], denial[0] if denial else "",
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
            _, routes = model_route_material._image_routes(configuration["settings"], "generate")
            if routes and routes[0] == "nai" and nai.get("available"):
                mode = nai.get("prompt_format")
                if mode in {"nai", "natural"}:
                    values = {**values, "prompt_format": mode, "nai_backend": True}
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
        "当 companion_v2_context.image_reference_material 提供可用的 identity 身份参考时，"
        "其中标注 base_identity 的素材应作为主身份锚点。"
        "角色本人自拍、穿搭照或需要保持人物一致时，"
        "优先调用 image.edit，使用 companion_v2_context 中对应的 reference_ids，"
        "并按所选顺序填写 reference_roles，省略 artifact_id。"
        + attachment_route +
        "只有没有可用身份参考，或用户明确要求全新角色时才使用 image.generate。"
        "选用身份参考后，prompt 只写动作、镜头、场景、光线和用户明确要求的变化；"
        "不要重复发色、眼睛、脸型、发饰等已由参考图提供的固定外貌，也不要无故换脸。"
    )


def _identity_reference_guidance(material, reference_limit=None):
    """Tell the model when an identity anchor is available without copying IDs."""
    if not isinstance(material, Mapping):
        return ""
    references = material.get("references")
    if not isinstance(references, (list, tuple)):
        return ""
    has_identity = False
    for item in references:
        if not isinstance(item, Mapping):
            continue
        roles = item.get("roles", ())
        roles = {getattr(role, "value", role) for role in roles} if isinstance(roles, (list, tuple, set)) else set()
        if "identity" not in roles:
            continue
        has_identity = True
    if not has_identity:
        return ""
    return _identity_reference_guidance_static(reference_limit)


def _attachment_guidance(session):
    """Name this turn's direct attachments so the model cannot silently drop them."""
    from companion_v2.adapters.astrbot.native import NativeImageLocator
    locators = getattr(session, "image_locators", ()) or ()
    count = sum(1 for item in locators if isinstance(item, NativeImageLocator) or hasattr(item, "images"))
    if count == 0:
        return ""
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


def inject_core_image_prompt(session, request, offered, values):
    """Keep configuration in system and per-turn hints in the turn suffix."""
    session.state.pop("_image_reference_material", None)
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
    rule_hint = ""
    if values["trigger_mode"] == "rules":
        state = getattr(session, "state", None)
        command = state.get("functional_command") if isinstance(state, Mapping) else None
        command_intent = getattr(command, "intent", None)
        prepared = getattr(session, "prepared", None)
        original = prepared.get("native_input") if isinstance(prepared, Mapping) else None
        text = getattr(original, "text", "")
        matched = command_intent in {"image_generate", "image_edit"} or is_rule_image_request(
            text, has_images=bool(getattr(original, "images", ())))
        if matched:
            rule_hint = (
                "本轮用户文本已命中图片请求规则。若这句话确实是在要新图、自拍或改图，"
                "直接调用对应图片工具，不要只回一段描述或反复确认。"
            )
    # The rule match is a per-turn signal. Keeping it in system would flip the
    # whole cached prefix on every image request, so it rides the turn suffix
    # applied after the host clears turn context.
    attachment_hint = _attachment_guidance(session) if "image.edit" in actions else ""
    _record_turn_note(session, "\n".join(part for part in (rule_hint, attachment_hint) if part))
    instruction = "\n".join(part for part in (
        prompt_instruction(values),
        "本轮图片工具：\n" + descriptions, _DELIVERY) if part)
    if any(item.spec.action == "qzone.post.publish" for item in offered):
        instruction += (
            "\n如果是为 QQ 空间说说配图，请把生图/改图工具返回的 artifact_id（imgart_*）"
            "填入 companion_v2_qzone_post_publish 的 image_ids 一并上传发布，不必先用 send_message_to_user 发送；"
            "只有发布回执 verified=true 且 images_verified=true 才能说图文已发到空间。"
        )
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
            "\n本轮参考素材位于 companion_v2_context.image_reference_material。"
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
        owner = getattr(session.application.messages, "reference_materials", None)
        if owner is not None:
            try:
                material = owner.prompt_material(session.context, local_date=_reference_date(session))
                if has_edit:
                    if isinstance(material, dict) and (
                        material.get("references") or material.get("wardrobe") or material.get("daily_outfit")
                    ):
                        session.state["_image_reference_material"] = material
                else:
                    text_only = text_wardrobe_material(material)
                    if text_only is not None:
                        session.state["_image_reference_material"] = text_only
            except Exception as error:
                code = getattr(error, "code", "unknown")
                if isinstance(error, TaskError) and code in _EXPECTED_REFERENCE_DISABLED_CODES:
                    logger.debug("[CompanionV2] 核心生图参考资料按配置关闭 error_type=%s code=%s",
                                 type(error).__name__, code)
                else:
                    logger.warning("[CompanionV2] 核心生图参考资料暂不可用 error_type=%s code=%s",
                                   type(error).__name__, code)
    set_system_instruction(request, "image_output", instruction)
