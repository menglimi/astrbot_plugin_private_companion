"""Bounded failure decisions shared by stored and native tool results."""

import re


_UPSTREAM_URL_RE = re.compile(r"https?://\S+", re.IGNORECASE)
_UPSTREAM_SECRET_RE = re.compile(
    r"(?:Bearer\s+[A-Za-z0-9._~+/=-]{6,}|(?:sk|pk|pst|key|token)[_-][A-Za-z0-9._-]{8,}|"
    r"(?:api[_-]?key|access[_-]?token|auth(?:orization)?|token|secret|password|cookie)\s*[=:]\s*[^\s,;\"'&]+)",
    re.IGNORECASE,
)
_UPSTREAM_AUTH_BLOCK_RE = re.compile(
    r"(?:\b(?:401|403|unauthorized|forbidden)\b|p_skey|qzonetoken)",
    re.IGNORECASE,
)
_UPSTREAM_PREFIX_RE = re.compile(
    r"^(?:[🚫❌⚠️⏱📭🖼💥🔥❓]+\s*)?(?:(?:NAI\s*)?(?:上游返回|上游接口返回|接口返回)?\s*(?:HTTP\s*\d{3})?\s*[:：\-—]*\s*)",
    re.IGNORECASE,
)
_UPSTREAM_CONTROL_RE = re.compile(r"[\x00-\x1f\x7f]+")


def sanitize_upstream_detail(detail, *, max_chars: int = 80) -> str:
    """Extract a bounded, non-secret upstream refusal reason safe for model guidance."""
    if not isinstance(detail, str) or not detail.strip():
        return ""
    cleaned = _UPSTREAM_CONTROL_RE.sub(" ", detail)
    if _UPSTREAM_AUTH_BLOCK_RE.search(cleaned):
        return ""
    cleaned = _UPSTREAM_URL_RE.sub("", cleaned)
    cleaned = _UPSTREAM_SECRET_RE.sub("", cleaned)
    cleaned = " ".join(cleaned.split()).strip()
    cleaned = _UPSTREAM_PREFIX_RE.sub("", cleaned).strip(" :：-—;；")
    if not cleaned:
        return ""
    if len(cleaned) > max_chars:
        return cleaned[: max(1, max_chars - 1)].rstrip() + "…"
    return cleaned


_INPUT_CODES = frozenset({
    "qzone_topic_required", "qzone_topic_invalid", "qzone_scene_required",
    "qzone_scene_invalid", "qzone_topic_confidence_invalid", "qzone_request_invalid",
    "qzone_image_invalid",
    "missing_edit_source", "native_reference_missing", "invalid_image_arguments",
    "invalid_aspect_ratio", "invalid_preferred_route", "invalid_image_characters",
    "invalid_subject_mode", "invalid_image_intent",
    "invalid_prompt", "invalid_negative_prompt", "invalid_reference_ids",
    "invalid_reference_indices", "invalid_reference_roles", "invalid_mask_reference_indices",
    "native_reference_index_unavailable", "native_reference_id_unavailable",
    "native_reference_roles_mismatch", "native_reference_role_required",
    "native_reference_role_unavailable", "image_artifact_not_found",
    "reference_ids_invalid", "backend_request_invalid", "native_reference_limit",
    "edit_reference_limit", "mask_edit_requires_source_and_mask",
    "edit_mask_invalid", "mask_dimension_mismatch", "edit_mask_empty",
})

_IMAGE_UNCONFIGURED_CODES = frozenset({
    "native_backend_unconfigured", "unsupported_image_operation", "native_workflow_unconfigured",
})
_IMAGE_WORKFLOW_CODES = frozenset({
    "native_workflow_bindings_invalid", "native_workflow_reference_role_mismatch",
    "native_workflow_unbound_reference", "native_workflow_mapping_invalid",
    "workflow_nodes_missing", "native_mask_bindings_invalid",
    "native_workflow_mask_binding_invalid", "native_workflow_mask_unconnected",
})
_IMAGE_BACKEND_REJECTED_CODES = frozenset({
    "comfyui_rejected", "sd_webui_rejected", "native_endpoint_rejected", "native_endpoints_rejected",
})
IMAGE_CONTENT_POLICY_DETAIL = "content_policy_rejected"


def retry_disposition_for(error_code, state):
    """Recover classifications for older rows without a stored owner decision."""
    if state in ("unknown", "running", "queued"):
        return "external_effect_unknown"
    if state != "failed":
        return None
    if error_code == "qzone_topic_confirmation_required":
        return "human_confirmation_required"
    return "input_invalid" if error_code in _INPUT_CODES else "stop"


def blocks_repeat(*, action, state, disposition, effectful, same_arguments, same_turn):
    if state in ("queued", "running", "unknown"):
        # A changed post body is not evidence that an earlier write failed.
        return same_arguments and (same_turn or effectful) or action == "qzone.post.publish"
    if state != "failed" or not same_turn:
        return False
    if disposition == "human_confirmation_required":
        return True
    if action == "qzone.post.publish" and disposition == "stop":
        return True
    # Each external child has a one-attempt budget. A fresh model call ID
    # cannot replenish that budget, even for an otherwise safe failure.
    return same_arguments


def failure_guidance(error_code, state, *, action, upstream_detail=""):
    """Only static messages and sanitized refusal reasons reach the model."""
    if state == "succeeded":
        return {}
    if action.startswith("diagnostics.") and state == "failed":
        if error_code in ("scope_not_granted", "authorization_denied", "core_access_required"):
            return {
                "reason": "当前账号缺少目标范围的操作权限。",
                "next_step": "说明具体被拒的操作。查询配置需要该范围的读取权限，生成和确认建议还需写入权限。请有权限的账号在原角色私聊中操作。",
            }
        if error_code in ("diagnostic_report_expired", "diagnostic_evidence_changed",
                          "diagnostic_report_unavailable", "repair_configuration_evidence_required"):
            return {
                "reason": "这次配置建议缺少有效的检查依据。",
                "next_step": "重新检查要修改的配置字段，使用新报告的 report_id 和当前值生成建议。",
            }
    disposition = retry_disposition_for(error_code, state)
    clean_detail = sanitize_upstream_detail(upstream_detail) if state == "failed" else ""
    if action == "phone.task.start" and state == "failed":
        reason = {
            "phone_busy": "手机已有任务或订单在处理中。",
            "phone_checkout_pending": "当前订单正在等待单独确认，请查看原确认单。",
            "phone_checkout_in_progress": "原订单已进入付款核对，请先等核对结果。",
            "phone_checkout_review_required": "上一笔付款结果待核对，请先查看原订单记录。",
            "phone_revision_unavailable": "本私聊当前没有正在执行或待修改的手机任务。",
            "phone_continuation_unavailable": "本私聊没有可直接接续的中断任务，请重新说明目标。",
            "phone_checkout_unavailable": "本私聊没有可接续的结账任务。",
        }.get(error_code, "本次手机任务登记失败。")
        return {"reason": reason, "next_step": "这次没有登记新任务。按实际原因说明，避免承诺已接续或让用户等待新回执。"}
    if action.startswith("image."):
        if error_code in ("missing_edit_source", "native_reference_missing"):
            return {
                "reason": "当前没有可用于改图的源图片（本轮未附图或引用图片，当前会话也没有可编辑的最近生成图，且未指定角色参考素材），尚未发起远端生图。",
                "next_step": "请让用户发送或引用要修改的图片，或确认改为从零生成新图；不要在缺少底图时盲目重试改图，也不要编造额度或尺寸错误。",
            }
        if disposition == "external_effect_unknown":
            return {
                "reason": "本次图片请求超时或结果尚未确认，且同步生图接口不会自动补发或异步推送后续结果。",
                "next_step": "请如实告知用户本次生图超时未拿到结果（同步接口不会自动补发，无需继续干等），由用户确认后再按需重试；不要在本轮私自换参数盲目重复提交。",
            }
        if error_code == "image_turn_limit_reached":
            return {
                "reason": "本轮生图或改图调用次数已达到单轮上限，已阻止继续重复生成。",
                "next_step": "请直接基于本轮已经成功生成的图片发送或回复用户，不要继续重复调用生图或改图工具。",
            }
        if error_code == "nai_upstream_unavailable":
            return {
                "reason": "NAI 生图上游服务当前暂时不可用（如网关 502/503/504 故障），本次请求未生成图片。",
                "next_step": "请如实告知用户生图服务暂时波动未出图，不要声称已生成或仍在等待确认；如用户需要可稍后重试。",
            }
        if error_code == "nai_upstream_policy_blocked":
            detail_clause = f"（上游说明：{clean_detail}）" if clean_detail else ""
            return {
                "reason": (
                    f"NAI 上游生图渠道当前限制了点数（Anlas）、收费参考图或生成规格{detail_clause}，"
                    "本次请求已被上游退回，未生成图片。"
                ),
                "next_step": (
                    "本轮请停止调用生图或改图工具，不要换参数自动重试。"
                    "顺着角色平时说话的语气自然、坦诚地告诉对方：生图上游渠道眼下暂时限制了参考图或点数消耗，所以这张没能画出来；"
                    "不要把原因归咎于本地插件、模型或参考图配置，也不要假装图片已经发出。若对方愿意，可询问是否先改试不带参考图的普通生图或稍后再看。"
                ),
            }
        if error_code == "nai_request_rejected":
            detail_clause = f"（接口返回：{clean_detail}）" if clean_detail else ""
            return {
                "reason": (
                    f"NAI 生图接口拒绝了本次生成请求{detail_clause}，尚未生成图片。"
                ),
                "next_step": (
                    "本轮请停止重复调用生图或改图工具。"
                    "按角色口吻如实告诉对方这次生图请求被上游接口退回了（若有明确的参考图、分辨率或渠道限制说明，用日常话语顺口带出即可），"
                    "不必断言是本地模型或参考图设置出错，等对方决定是否换个画法或稍后再试。"
                ),
            }
        if error_code in _IMAGE_UNCONFIGURED_CODES:
            return {
                "reason": "当前生图或改图路线尚未配置可用的后端或对应工作流，未发起远端生图。",
                "next_step": "请如实告知用户当前未配置可用的生图/改图路线或工作流，请在陪伴小屋的生图设置中检查。",
            }
        if error_code in _IMAGE_WORKFLOW_CODES:
            return {
                "reason": "ComfyUI 工作流节点映射或节点依赖校验未通过，未提交远端生图。",
                "next_step": "请如实告知用户工作流映射或节点配置有误，请在陪伴小屋重新识别并保存工作流后再试。",
            }
        if error_code == "backend_rate_limited":
            return {
                "reason": "生图服务当前触发限流，本次请求未执行。",
                "next_step": "请稍后再试，或提示用户检查生图服务限流状态。",
            }
        if error_code == "comfyui_oom":
            return {
                "reason": "本地 ComfyUI 显存不足（CUDA OOM），本次任务已立即终止，未生成图片。",
                "next_step": "请告知用户本地显卡显存不足导致本次出图中断，建议降低分辨率、关闭高分辨率修复或在陪伴小屋点击释放显存后再试。",
            }
        if error_code == "comfyui_execution_interrupted":
            return {
                "reason": "本地 ComfyUI 任务在执行过程中被中断或取消，未生成图片。",
                "next_step": "请如实告知用户本次本地出图已被中断，未生成图片；如用户需要可再次发起。",
            }
        if error_code == "comfyui_execution_failed":
            return {
                "reason": "本地 ComfyUI 工作流节点执行报错，本次任务已立即终止，未生成图片。",
                "next_step": "请告知用户 ComfyUI 工作流执行失败，建议在陪伴小屋的生图模型页点击连通探测与回执诊断查看具体报错节点。",
            }
        if error_code in _IMAGE_BACKEND_REJECTED_CODES:
            if clean_detail == IMAGE_CONTENT_POLICY_DETAIL:
                return {
                    "reason": "本次请求触发了当前生图路线的内容审核拦截，已被上游退回，未生成图片。",
                    "next_step": (
                        "本轮请停止自动重试，按角色语气自然告知对方这次画面描述或参考图触发了当前生图路线的内容审核拦截，"
                        "可建议稍微调整画面描述，或明确指定换用其他已启用的画风/生图路线后再试；不要误报为生图后端故障。"
                    ),
                }
            detail_clause = f"（接口返回：{clean_detail}）" if clean_detail else ""
            return {
                "reason": f"生图后端拒绝了本次请求{detail_clause}，未生成图片。",
                "next_step": "本轮请停止自动重试，如实告知对方生图后端退回了本次请求；如需排查可在陪伴小屋查看生图端点与回执诊断。",
            }
        if disposition == "input_invalid":
            return {
                "reason": "图片调用参数（参考图序号、素材 ID、产物 ID 或数量限制）无效，未发起远端生图。",
                "next_step": "请核对参考图数量、序号、用途或改为只传 prompt 使用当前附图/最近生成图，修正后再调用。",
            }
        return {
            "reason": "本次图片工具调用失败，未生成图片。",
            "next_step": "请如实向用户说明当前无法完成生图或改图，不要声称已生成或已发送。",
        }
    if not action.startswith("qzone."):
        return {}
    if disposition == "external_effect_unknown":
        return {"reason": "QQ 空间操作结果未知。",
                "next_step": "请先到 QQ 空间核对实际结果；核对前不要自动重发。"}
    if disposition == "human_confirmation_required":
        return {"reason": "发布主题和场景需要人工确认，尚未发布。",
                "next_step": "请打开“陪伴小屋 → QQ 空间”发布区，查看具体正文、主题和场景后手动发布。"}
    if disposition == "input_invalid":
        return {"reason": "QQ 空间发布内容或参数需要修正，尚未发布。",
                "next_step": "请检查正文、主题、场景、置信度和图片，修正后再提交。"}
    if error_code == "qzone_auth_blocked":
        return {"reason": "QQ 空间凭据不可用，本次操作已停止。",
                "next_step": "请在“陪伴小屋 → QQ 空间”检查登录状态和凭据。"}
    return {"reason": "QQ 空间操作被当前策略或服务拒绝，本次操作已停止。",
            "next_step": "请在“陪伴小屋 → QQ 空间”检查开关、主题规则和额度后再操作。"}
