"""Project the original private requester's identity into QQ contact searches."""

import json
import logging
import re
import unicodedata

from companion_v2.foundation.refs import ScopeKind, SubjectKind
from companion_v2.memory.person.models import clean_name


QQ_PACKAGE = "com.tencent.mobileqq"
REQUESTER_QQ_SEARCH_TEXT = "{{requester_qq}}"
_QQ_GOAL = re.compile(r"(?<![a-z0-9_])qq(?![a-z0-9_])|com\.tencent\.mobileqq", re.IGNORECASE)
_REQUESTER_GOAL = re.compile(r"当前私聊用户|交办人本人|给我(?:自己|发|转)|找我(?:的)?(?:qq|账号)")
logger = logging.getLogger(__name__)

_QQ_GUIDANCE = """
QQ 联系人查找：任务涉及找人时，先看「联系人 → 好友」和当前画面。关系称呼、QQ 昵称和联系人备注可以不同。
已经看到符合已知昵称或备注的好友时，优先核对该条目。搜索无结果时换成已知昵称、备注或核验过的 QQ 号，
避免重复搜同一个称呼。区分好友、陌生人、群聊和 AI 搜索。遇到同名或资料不一致，先用名片核对；仍有歧义就询问。
滑动未开放时，用可见的好友分类、筛选或搜索入口。
QQ 红包或转账先定位并核对收件人，发出或付款前停下，请用户在手机上确认。
"""


def qq_contact_guidance(messages, context, goal, observation, at, *, can_type):
    goal_text = unicodedata.normalize("NFKC", goal).casefold()
    qq_visible = any(node.package == QQ_PACKAGE for node in observation.elements)
    if not qq_visible and not _QQ_GOAL.search(goal_text):
        return "", ""

    scope, actor = context.scope, context.actor
    principal = actor.principal
    qq_number = principal.native_account_id
    if (scope.kind is not ScopeKind.PRIVATE or context.audience.recipients != (actor.subject,)
            or actor.subject.kind is not SubjectKind.HUMAN
            or actor.subject.subject_id != "onebot-user:" + qq_number
            or not (qq_number.isascii() and qq_number.isdecimal())
            or (principal.platform, principal.bot_id, principal.account_id, qq_number)
               != (scope.platform, scope.bot_id, scope.account_id, scope.native_scope_id)):
        return _QQ_GUIDANCE, ""

    try:
        card = messages.acquaintance.recall(context)
    except Exception as error:
        logger.debug("Phone contact card unavailable: %s", type(error).__name__)
        card = {}
    try:
        profile = messages.relationship_profile_context.capture(context, at) or {}
    except Exception as error:
        logger.debug("Phone relationship address unavailable: %s", type(error).__name__)
        profile = {}

    names = (card.get("display_name"), profile.get("fields", {}).get("default_nickname"),
             card.get("address_name"), *card.get("known_names", ()))
    aliases = tuple(dict.fromkeys(
        name for value in names if (name := clean_name(value)) and qq_number not in name
    ))[:8]
    guidance = _QQ_GUIDANCE
    if aliases:
        guidance += (
            "当前私聊交办人的已知称呼（仅作同一账号的联系人线索）："
            + json.dumps(aliases, ensure_ascii=False) + "。"
            "目标确实指向交办人时使用。目标若明确指向另一人，按对方的线索查找。\n"
        )
    goal_matches_requester = (_REQUESTER_GOAL.search(goal_text)
        or any(len(name) > 1 and unicodedata.normalize("NFKC", name).casefold() in goal_text
               for name in aliases))
    if can_type and (qq_visible or observation.ui_dump_degraded) and goal_matches_requester:
        guidance += (
            "查找的是交办人且昵称查不到时，先清空旧关键词并聚焦 QQ 搜索框，再用 "
            + json.dumps({"action": "type", "text": REQUESTER_QQ_SEARCH_TEXT})
            + " 输入已核验的交办人 QQ 号。搜索后核对好友资料，有号码时与搜索框里的号码比较。\n"
        )
        return guidance, qq_number
    return guidance, ""
