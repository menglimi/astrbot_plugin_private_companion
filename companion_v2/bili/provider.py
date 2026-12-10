"""Expose bounded bili reads through the native provider contract.

Every action here is read-only: no write action, no delivery, no media download.
The mirrored mixins do the network work; this module validates the request,
shapes the result and refuses misuse with an explicit error code.
"""

from __future__ import annotations

import hashlib
import inspect
from pathlib import Path
import re
from typing import Any


SCHEMA = "companion.native-provider.v1"
PLUGIN_ID = "astrbot_plugin_private_companion.bili"
PROVIDER_ID = "bili.native"
STATUS = "bili.status.read"
VIDEO_SEARCH = "bili.video.search"
VIDEO_DETAIL = "bili.video.detail"
VIDEO_WATCH = "bili.video.watch"
VIDEO_LIKE = "bili.video.like"
VIDEO_COMMENT = "bili.video.comment"
VIDEO_COIN = "bili.video.coin"
VIDEO_FAVORITE = "bili.video.favorite"
VIDEO_LOCAL = "bili.video.local"
USER_FOLLOW = "bili.user.follow"
USER_BLOCK = "bili.user.block"
WATCH_HISTORY = "bili.watch.history"
ACTIVITY_WATCH = "bili.activity.watch"
ACCOUNT_LINK = "bili.account.link"
ACCOUNT_RESOLVE = "bili.account.resolve"
LIVE_DANMAKU_SEND = "bili.live.danmaku.send"
COMMENT_REPLY = "bili.comment.reply"
BANGUMI_SEARCH = "bili.bangumi.search"
BANGUMI_DETAIL = "bili.bangumi.detail"
BANGUMI_TIMELINE = "bili.bangumi.timeline"
DYNAMIC_LIST = "bili.dynamic.list"
DYNAMIC_POST = "bili.dynamic.post"
BANGUMI_FOLLOWED = "bili.bangumi.followed"
BANGUMI_TRENDING = "bili.bangumi.trending"
BANGUMI_WATCH = "bili.bangumi.watch"
BANGUMI_FOLLOW = "bili.bangumi.follow"
PRIVATE_LIST = "bili.private.list"
PRIVATE_REPLY = "bili.private.reply"
MAX_KEYWORD = 80
MAX_VIDEO_REF = 200
MAX_HISTORY_DAYS = 90
MAX_HISTORY_LIMIT = 50
MAX_COMMENT = 500
DYNAMIC_MAX_CHARS = 300
"""动态正文上限，与 runtime.DYNAMIC_MAX_CHARS 保持一致。"""
MAX_DISPLAY_NAME = 80
WATCH_SOURCES = ("proactive", "shared", "local")
ACCOUNT_SOURCES = ("manual", "comment_at", "private_message")
# 这三个不写 B 站，但会写本地状态：看视频记录、角色活动、记忆、回执。
# 声明成 none 等于告诉宿主「失败什么都没发生」，它会重试一次已经部分生效的操作。
LOCAL_EFFECT_ACTIONS = frozenset({VIDEO_WATCH, ACTIVITY_WATCH, VIDEO_LOCAL,
                                  BANGUMI_WATCH})
WRITE_ACTIONS = frozenset({VIDEO_LIKE, VIDEO_COMMENT, VIDEO_COIN, VIDEO_FAVORITE,
                           USER_FOLLOW, USER_BLOCK, ACCOUNT_LINK, LIVE_DANMAKU_SEND,
                           COMMENT_REPLY, PRIVATE_REPLY, DYNAMIC_POST,
                           BANGUMI_FOLLOW})
MAX_DANMAKU = 120
# 宿主对 error_code 的约束（companion_v2/conversation/external_tools.py）。
# 不符合的异常消息不能直接当错误码传出去。
_ERROR_CODE = re.compile(r"[a-z][a-z0-9_]{0,95}")
# 写操作不是「无副作用」：契约要求把结果报成已提交/未提交，并带上操作号。
WRITE_EFFECTS = {"succeeded": "committed", "failed": "not_committed"}
# 没发出去但也没出错的几种，各给一个名字：调用方要知道「是她不想说」还是
# 「额度用完了」，而不是笼统一句「失败」。
_DYNAMIC_STATUS_CODES = {"skipped": "bili_dynamic_skipped",
                         "no_draft": "bili_dynamic_no_draft",
                         "no_new_material": "bili_dynamic_no_new_material",
                         "daily_limit": "bili_dynamic_daily_limit",
                         "limit_zero": "bili_dynamic_limit_zero",
                         "switch_off": "bili_dynamic_switch_off",
                         "disabled": "bili_dynamic_disabled",
                         "write_disabled": "bili_write_disabled",
                         "empty_text": "bili_dynamic_empty_text"}


class NativeBiliError(ValueError):
    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


def _clean(value: Any, limit: int) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()[:limit]


def _count(value: Any) -> int:
    try:
        return max(0, int(value or 0))
    except (TypeError, ValueError):
        return 0


def _task_context(request_context: Any):
    """The TaskContext a native request carries, or None when it is partial.

    A native invocation always ships the encoded context, but a hand-built or
    trimmed request may not. Returning None keeps a watch working without a
    role to belong to instead of failing the whole call.
    """
    if not isinstance(request_context, dict):
        return None
    if not {"actor", "role_binding", "audience"} <= set(request_context):
        return None
    try:
        from companion_v2.execution.models import TaskContext

        return TaskContext.restore(request_context)
    except (KeyError, TypeError, ValueError):
        return None


class NativeBiliProvider:
    def __init__(self, plugin: Any, *, version: str):
        self.plugin = plugin
        self.version = version
        self.artifact_hash = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
        self.generation = "bili-" + self.artifact_hash[:32]
        self.closed = False

    def manifest(self) -> dict[str, Any]:
        if self.closed:
            raise NativeBiliError("bili_provider_stopped")
        empty = {"type": "object", "properties": {}, "required": [], "additionalProperties": False}
        tools = [
            {"action": STATUS, "capability": STATUS, "source_owner": PROVIDER_ID,
             "description": "读取 B 站能力的配置状态，不发起任何网络请求。",
             "parameters": empty, "side_effect": "none", "timeout_seconds": 10},
            {"action": VIDEO_SEARCH, "capability": VIDEO_SEARCH, "source_owner": PROVIDER_ID,
             "description": "按关键词搜索 B 站视频，返回标题、作者、播放量与时长。只读，不下载。",
             "parameters": {"type": "object", "properties": {
                 "keyword": {"type": "string", "description": "搜索关键词，最多 80 字符。"},
                 "limit": {"type": "integer", "enum": [1, 2, 3, 4, 5, 6, 7, 8]}},
                 "required": ["keyword"], "additionalProperties": False},
             "side_effect": "none", "timeout_seconds": 20},
            {"action": VIDEO_DETAIL, "capability": VIDEO_DETAIL, "source_owner": PROVIDER_ID,
             "description": "按 BV 号、av 号、aid 或链接读取单条视频的标题、作者、分区与时长。只读，不下载。",
             "parameters": {"type": "object", "properties": {
                 "video": {"type": "string",
                           "description": "视频标识：BV 号、av 号、aid 或完整链接，最多 200 字符。"}},
                 "required": ["video"], "additionalProperties": False},
             "side_effect": "none", "timeout_seconds": 20},
            {"action": VIDEO_WATCH, "capability": VIDEO_WATCH, "source_owner": PROVIDER_ID,
             "description": "把一条 B 站视频当成她看过一次：取详情、字幕与观众反响，让模型写内容摘要，"
                            "并记入看视频记录。本身不发评论、不点赞；但若另外开启了「自动互动」"
                            "或「自动评论」且写操作总开关打开，看完会按分数顺带点赞/评论（那些写入"
                            "各自受限额与冷却约束）。开启画面分析且缓存未命中时会取一次视频媒体用于抽帧。",
             "parameters": {"type": "object", "properties": {
                 "video": {"type": "string",
                           "description": "视频标识：BV 号、av 号、aid 或完整链接，最多 200 字符。"},
                 "source": {"type": "string", "enum": list(WATCH_SOURCES),
                            "description": "这次看视频的来源，默认 shared。"}},
                 "required": ["video"], "additionalProperties": False},
             "side_effect": "local", "timeout_seconds": 120},
            {"action": WATCH_HISTORY, "capability": WATCH_HISTORY, "source_owner": PROVIDER_ID,
             "description": "读取她最近看过的视频记录，用于接续话题与避免重复。只读。",
             "parameters": {"type": "object", "properties": {
                 "limit": {"type": "integer", "enum": [1, 2, 3, 5, 8, 10, 20, 50]}},
                 "additionalProperties": False},
             "side_effect": "none", "timeout_seconds": 10},
            {"action": VIDEO_LIKE, "capability": VIDEO_LIKE, "source_owner": PROVIDER_ID,
             "description": "给一条 B 站视频点赞。会真的改动账号状态，受写开关、每日限额与风控熔断约束。",
             "parameters": {"type": "object", "properties": {
                 "video": {"type": "string",
                           "description": "视频标识：BV 号、av 号、aid 或完整链接，最多 200 字符。"}},
                 "required": ["video"], "additionalProperties": False},
             "side_effect": "external_network", "timeout_seconds": 20},
            {"action": VIDEO_COIN, "capability": VIDEO_COIN, "source_owner": PROVIDER_ID,
             "description": "给一条 B 站视频投币。会真的改动账号状态，受写开关、每日限额与风控熔断约束。",
             "parameters": {"type": "object", "properties": {
                 "video": {"type": "string", "description": "视频标识：BV 号、av 号、aid 或完整链接。"},
                 "count": {"type": "integer", "enum": [1, 2],
                           "description": "投几枚币，默认 1。不会顺带点赞。"}},
                 "required": ["video"], "additionalProperties": False},
             "side_effect": "external_network", "timeout_seconds": 20},
            {"action": VIDEO_FAVORITE, "capability": VIDEO_FAVORITE, "source_owner": PROVIDER_ID,
             "description": "把一条 B 站视频收藏到默认收藏夹。会真的改动账号状态。",
             "parameters": {"type": "object", "properties": {
                 "video": {"type": "string", "description": "视频标识：BV 号、av 号、aid 或完整链接。"}},
                 "required": ["video"], "additionalProperties": False},
             "side_effect": "external_network", "timeout_seconds": 20},
            {"action": USER_FOLLOW, "capability": USER_FOLLOW, "source_owner": PROVIDER_ID,
             "description": "关注一个 B 站 UP 主。会真的改动账号状态。",
             "parameters": {"type": "object", "properties": {
                 "mid": {"type": "string", "description": "UP 主的 B 站 UID，最多 24 个字符。"}},
                 "required": ["mid"], "additionalProperties": False},
             "side_effect": "external_network", "timeout_seconds": 20},
            {"action": USER_BLOCK, "capability": USER_BLOCK, "source_owner": PROVIDER_ID,
             "description": "拉黑一个 B 站用户。会真的改动账号关系，受写开关与限额约束。",
             "parameters": {"type": "object", "properties": {
                 "mid": {"type": "string", "description": "B 站 UID，最多 24 个字符。"}},
                 "required": ["mid"], "additionalProperties": False},
             "side_effect": "external_network", "timeout_seconds": 20},
            {"action": VIDEO_COMMENT, "capability": VIDEO_COMMENT, "source_owner": PROVIDER_ID,
             "description": "在一条 B 站视频下发评论。会真的改动账号状态，受写开关、每日限额与风控熔断约束。",
             "parameters": {"type": "object", "properties": {
                 "video": {"type": "string",
                           "description": "视频标识：BV 号、av 号、aid 或完整链接，最多 200 字符。"},
                 "text": {"type": "string", "description": "评论正文，最多 500 字符。"}},
                 "required": ["video", "text"], "additionalProperties": False},
             "side_effect": "external_network", "timeout_seconds": 30},
            {"action": ACTIVITY_WATCH, "capability": ACTIVITY_WATCH, "source_owner": PROVIDER_ID,
             "description": "她自己找视频看：按关键词搜，跳过最近看过的，一次看 count 条（1–3）。"
                            "适合由日程或「想刷会儿视频」的念头触发。本身不对外发言；开启自动互动/"
                            "自动评论且写操作总开关打开时，看完会按分数顺带点赞或评论。",
             "parameters": {"type": "object", "properties": {
                 "keyword": {"type": "string", "description": "想看的方向，最多 80 字符。"},
                 "limit": {"type": "integer", "enum": [1, 2, 3, 4, 5, 6, 7, 8],
                           "description": "候选池上限，默认 5；只缩候选范围，不增加观看条数。"},
                 "count": {"type": "integer", "enum": [1, 2, 3],
                           "description": "这一次看几条，默认 1。想看一会儿就填 2 或 3。"}},
                 "required": ["keyword"], "additionalProperties": False},
             "side_effect": "local", "timeout_seconds": 480},
            {"action": VIDEO_LOCAL, "capability": VIDEO_LOCAL, "source_owner": PROVIDER_ID,
             "description": "分析一个本地视频文件：看画面、写评价、落活动与记忆。"
                            "不下载、不发消息。需要系统有 ffmpeg 与一份能看图的模型。",
             "parameters": {"type": "object", "properties": {
                 "path": {"type": "string", "description": "视频文件的绝对路径。"},
                 "title": {"type": "string", "description": "标题，可选；默认用文件名。"}},
                 "required": ["path"], "additionalProperties": False},
             "side_effect": "local", "timeout_seconds": 300},
            {"action": ACCOUNT_LINK, "capability": ACCOUNT_LINK, "source_owner": PROVIDER_ID,
             "description": "把当前与你说话的人绑到他的 B 站 UID，之后她在 B 站那边就能认出是同一个人。"
                            "只写本地绑定表，不碰 B 站。",
             "parameters": {"type": "object", "properties": {
                 "mid": {"type": "string", "description": "B 站 UID，最多 24 个字符。"},
                 "display_name": {"type": "string", "description": "B 站昵称快照，可选。"},
                 "source": {"type": "string", "enum": list(ACCOUNT_SOURCES),
                            "description": "绑定来源，默认 manual。"}},
                 "required": ["mid"], "additionalProperties": False},
             "side_effect": "local", "timeout_seconds": 10},
            {"action": ACCOUNT_RESOLVE, "capability": ACCOUNT_RESOLVE, "source_owner": PROVIDER_ID,
             "description": "查当前与你说话的人在 B 站那边是谁。没绑过时返回未绑定。",
             "parameters": {"type": "object", "properties": {},
                            "required": [], "additionalProperties": False},
             "side_effect": "none", "timeout_seconds": 10},
            {"action": LIVE_DANMAKU_SEND, "capability": LIVE_DANMAKU_SEND, "source_owner": PROVIDER_ID,
             "description": "往配置好的直播间发一条弹幕。会真的发到公开直播间，受写开关、"
                            "每日限额与风控熔断约束。只在需要时显式调用，不做自动回复。",
             "parameters": {"type": "object", "properties": {
                 "text": {"type": "string", "description": "弹幕内容，最多 120 字符；超长会按标点分片发送。"}},
                 "required": ["text"], "additionalProperties": False},
             "side_effect": "external_network", "timeout_seconds": 30},
            {"action": BANGUMI_SEARCH, "capability": BANGUMI_SEARCH, "source_owner": PROVIDER_ID,
             "description": "按关键词搜番剧，拿 season_id 与评分。只读。",
             "parameters": {"type": "object", "properties": {
                 "keyword": {"type": "string", "description": "番剧名或关键词，最多 80 字符。"},
                 "limit": {"type": "integer", "enum": [1, 2, 3, 4, 5, 6, 7, 8],
                           "description": "返回几条，默认 8。"}},
                 "required": ["keyword"], "additionalProperties": False},
             "side_effect": "none", "timeout_seconds": 30},
            {"action": BANGUMI_DETAIL, "capability": BANGUMI_DETAIL, "source_owner": PROVIDER_ID,
             "description": "查一部番剧的详情与剧集列表。只读。给 season_id 或 ep_id 之一。",
             "parameters": {"type": "object", "properties": {
                 "season_id": {"type": "integer", "description": "番剧 season_id。"},
                 "ep_id": {"type": "integer", "description": "分集 ep_id，和 season_id 二选一。"}},
                 "required": [], "additionalProperties": False},
             "side_effect": "none", "timeout_seconds": 30},
            {"action": BANGUMI_TIMELINE, "capability": BANGUMI_TIMELINE, "source_owner": PROVIDER_ID,
             "description": "新番放送表：接下来几天有哪些番更新。只读。",
             "parameters": {"type": "object", "properties": {
                 "days": {"type": "integer", "enum": [1, 2, 3, 4, 5, 6, 7],
                          "description": "往后看几天，默认 7。"}},
                 "required": [], "additionalProperties": False},
             "side_effect": "none", "timeout_seconds": 30},
            {"action": BANGUMI_FOLLOWED, "capability": BANGUMI_FOLLOWED,
             "source_owner": PROVIDER_ID,
             "description": "在追的番里，哪几部有新一集了。只读。需要配好自己的 B 站 UID"
                            "与登录态。",
             "parameters": {"type": "object", "properties": {
                 "limit": {"type": "integer",
                           "enum": [1, 2, 3, 4, 5, 6, 7, 8, 10, 15, 20],
                           "description": "最多几条，默认 8。"}},
                 "required": [], "additionalProperties": False},
             "side_effect": "none", "timeout_seconds": 30},
            {"action": BANGUMI_TRENDING, "capability": BANGUMI_TRENDING,
             "source_owner": PROVIDER_ID,
             "description": "番剧排行榜（番剧与国创两个榜）。只读，用来判断哪部值得追。",
             "parameters": {"type": "object", "properties": {
                 "limit": {"type": "integer",
                           "enum": [5, 10, 15, 20, 30],
                           "description": "最多几条，默认 8。"}},
                 "required": [], "additionalProperties": False},
             "side_effect": "none", "timeout_seconds": 30},
            {"action": BANGUMI_WATCH, "capability": BANGUMI_WATCH,
             "source_owner": PROVIDER_ID,
             "description": "看番：不给 season_id 就自己挑一部（追更中的优先），"
                            "从还没看过的集开始，逐集分析并评分，落成她自己的生活经历。"
                            "评分偏低且她不想追就停下，不会硬看完。",
             "parameters": {"type": "object", "properties": {
                 "season_id": {"type": "integer",
                               "description": "指定番剧的 season_id；留空则自己挑。"},
                 "ep_id": {"type": "integer",
                           "description": "指定从哪一集开始；留空则从没看过的第一集。"},
                 "count": {"type": "integer", "enum": [1, 2, 3],
                           "description": "这次看几集，默认 1。"}},
                 "required": [], "additionalProperties": False},
             "side_effect": "local", "timeout_seconds": 600},
            {"action": BANGUMI_FOLLOW, "capability": BANGUMI_FOLLOW,
             "source_owner": PROVIDER_ID,
             "description": "追一部番。会真的改动账号的追番列表，受写开关与限额约束。",
             "parameters": {"type": "object", "properties": {
                 "season_id": {"type": "integer", "description": "要追的番剧 season_id。"}},
                 "required": ["season_id"], "additionalProperties": False},
             "side_effect": "external_network", "timeout_seconds": 30},
            {"action": DYNAMIC_LIST, "capability": DYNAMIC_LIST, "source_owner": PROVIDER_ID,
             "description": "看关注的人今天发了什么动态（视频投稿/开播/文字）。只读——"
                            "不会替她发动态。",
             "parameters": {"type": "object", "properties": {
                 "limit": {"type": "integer", "enum": [5, 10, 15, 20, 30, 50],
                           "description": "最多几条，默认 20。"}},
                 "required": [], "additionalProperties": False},
             "side_effect": "none", "timeout_seconds": 30},
            {"action": DYNAMIC_POST, "capability": DYNAMIC_POST, "source_owner": PROVIDER_ID,
             "description": "在 B 站发一条纯文字动态。会真的发到她自己的主页上、撤不回来，"
                            "所以默认关闭且受写开关与限额约束。主人给原文时按原文发（保留换行）；"
                            "没给就留空，让她自己决定写不写、写什么。",
             "parameters": {"type": "object", "properties": {
                 "text": {"type": "string",
                          "description": "主人明确给出的原文，最多 300 字、按原文发送。留空则由她自己决定内容。"}},
                 "required": [], "additionalProperties": False},
             "side_effect": "external_network", "timeout_seconds": 60},
            {"action": PRIVATE_LIST, "capability": PRIVATE_LIST, "source_owner": PROVIDER_ID,
             "description": "看私信里哪些会话有新消息。只读——不会回。",
             "parameters": {"type": "object", "properties": {},
                            "required": [], "additionalProperties": False},
             "side_effect": "none", "timeout_seconds": 30},
            {"action": PRIVATE_REPLY, "capability": PRIVATE_REPLY, "source_owner": PROVIDER_ID,
             "description": "回一轮私信：有人找她就看，值得回就回一句。一轮最多回一条，"
                            "回过的不会重复回。会真的把消息发到 B 站。",
             "parameters": {"type": "object", "properties": {},
                            "required": [], "additionalProperties": False},
             "side_effect": "external_network", "timeout_seconds": 180},
            {"action": COMMENT_REPLY, "capability": COMMENT_REPLY, "source_owner": PROVIDER_ID,
             "description": "回一轮别人的评论和 @：拉通知、跳过没内容的、值得回就回一句。"
                            "一轮最多回一条，回过的不会重复回。",
             "parameters": {"type": "object", "properties": {},
                            "required": [], "additionalProperties": False},
             "side_effect": "external_network", "timeout_seconds": 180},
        ]
        return {"schema": SCHEMA, "plugin_id": PLUGIN_ID, "provider_id": PROVIDER_ID,
                "generation": self.generation,
                "package": {"extension_id": "bili", "package_id": PLUGIN_ID,
                            "publisher_id": "menglimi", "package_version": self.version,
                            "artifact_hash": self.artifact_hash,
                            "capabilities": [tool["action"] for tool in tools],
                            "dataset_owners": [PROVIDER_ID]},
                "tools": tools}

    def _validate(self, request: dict[str, Any]) -> dict[str, Any]:
        if self.closed or not isinstance(request, dict) or request.get("schema") != SCHEMA:
            raise NativeBiliError("invalid_bili_request")
        required = {"invocation_id", "origin_key", "arguments_hash", "action", "context",
                    "binding", "arguments", "deadline_at"}
        if not required.issubset(request) or request["action"] not in {
                STATUS, VIDEO_SEARCH, VIDEO_DETAIL, VIDEO_WATCH, WATCH_HISTORY,
                ACTIVITY_WATCH, VIDEO_LIKE, VIDEO_COMMENT, VIDEO_COIN, VIDEO_FAVORITE,
                USER_FOLLOW, USER_BLOCK, VIDEO_LOCAL, ACCOUNT_LINK, ACCOUNT_RESOLVE,
                LIVE_DANMAKU_SEND, COMMENT_REPLY, BANGUMI_SEARCH, BANGUMI_DETAIL,
                BANGUMI_TIMELINE, BANGUMI_FOLLOWED, DYNAMIC_LIST, DYNAMIC_POST,
                BANGUMI_TRENDING, BANGUMI_WATCH, BANGUMI_FOLLOW,
                PRIVATE_LIST, PRIVATE_REPLY}:
            raise NativeBiliError("invalid_bili_request")
        if request["binding"] != {"capability": request["action"], "provider": PROVIDER_ID,
                                  "version": self.version, "generation": self.generation}:
            raise NativeBiliError("bili_binding_mismatch")
        context = request["context"]
        actor = context.get("actor") if isinstance(context, dict) else None
        if (not isinstance(actor, dict) or not isinstance(actor.get("principal"), dict)
                or not actor["principal"].get("native_account_id")
                or not isinstance(actor.get("subject"), dict)
                or not actor["subject"].get("subject_id")):
            raise NativeBiliError("invalid_bili_context")
        args = request["arguments"]
        if not isinstance(args, dict):
            raise NativeBiliError("invalid_bili_arguments")
        if request["action"] == STATUS:
            if args:
                raise NativeBiliError("invalid_bili_arguments")
            return args
        if request["action"] == VIDEO_DETAIL:
            if (set(args) != {"video"} or type(args["video"]) is not str
                    or not 1 <= len(args["video"]) <= MAX_VIDEO_REF):
                raise NativeBiliError("invalid_bili_arguments")
            return args
        if request["action"] == VIDEO_WATCH:
            if (set(args) - {"video", "source"} or "video" not in args
                    or type(args["video"]) is not str
                    or not 1 <= len(args["video"]) <= MAX_VIDEO_REF
                    or ("source" in args and args["source"] not in WATCH_SOURCES)):
                raise NativeBiliError("invalid_bili_arguments")
            return args
        if request["action"] == WATCH_HISTORY:
            if (set(args) - {"limit"} or ("limit" in args and (
                    type(args["limit"]) is not int
                    or not 1 <= args["limit"] <= MAX_HISTORY_LIMIT))):
                raise NativeBiliError("invalid_bili_arguments")
            return args
        if request["action"] == ACTIVITY_WATCH:
            if (set(args) - {"keyword", "limit", "count"} or "keyword" not in args
                    or type(args["keyword"]) is not str
                    or not 1 <= len(args["keyword"]) <= MAX_KEYWORD
                    or ("limit" in args and (type(args["limit"]) is not int
                                             or not 1 <= args["limit"] <= 8))
                    or ("count" in args and (type(args["count"]) is not int
                                             or not 1 <= args["count"] <= 3))):
                raise NativeBiliError("invalid_bili_arguments")
            return args
        if request["action"] == LIVE_DANMAKU_SEND:
            if (set(args) != {"text"} or type(args["text"]) is not str
                    or not 1 <= len(args["text"].strip()) <= MAX_DANMAKU):
                raise NativeBiliError("invalid_bili_arguments")
            return args
        if request["action"] == ACCOUNT_RESOLVE:
            if args:
                raise NativeBiliError("invalid_bili_arguments")
            return args
        if request["action"] == ACCOUNT_LINK:
            if (set(args) - {"mid", "display_name", "source"} or "mid" not in args
                    or type(args["mid"]) is not str or not 1 <= len(args["mid"]) <= 24
                    or ("display_name" in args and (
                        type(args["display_name"]) is not str
                        or len(args["display_name"]) > MAX_DISPLAY_NAME))
                    or ("source" in args and args["source"] not in ACCOUNT_SOURCES)):
                raise NativeBiliError("invalid_bili_arguments")
            return args
        if request["action"] == VIDEO_LIKE:
            if (set(args) != {"video"} or type(args["video"]) is not str
                    or not 1 <= len(args["video"]) <= MAX_VIDEO_REF):
                raise NativeBiliError("invalid_bili_arguments")
            return args
        if request["action"] == VIDEO_COIN:
            if (set(args) - {"video", "count"} or "video" not in args
                    or type(args["video"]) is not str
                    or not 1 <= len(args["video"]) <= MAX_VIDEO_REF
                    or ("count" in args and args["count"] not in (1, 2))):
                raise NativeBiliError("invalid_bili_arguments")
            return args
        if request["action"] == VIDEO_LOCAL:
            if (set(args) - {"path", "title"} or "path" not in args
                    or type(args["path"]) is not str
                    or not 1 <= len(args["path"]) <= 4096
                    or ("title" in args and (type(args["title"]) is not str
                                              or len(args["title"]) > 200))):
                raise NativeBiliError("invalid_bili_arguments")
            return args
        if request["action"] == VIDEO_FAVORITE:
            if (set(args) != {"video"} or type(args["video"]) is not str
                    or not 1 <= len(args["video"]) <= MAX_VIDEO_REF):
                raise NativeBiliError("invalid_bili_arguments")
            return args
        if request["action"] == USER_FOLLOW:
            if (set(args) != {"mid"} or type(args["mid"]) is not str
                    or not 1 <= len(args["mid"]) <= 24):
                raise NativeBiliError("invalid_bili_arguments")
            return args
        if request["action"] == USER_BLOCK:
            if (set(args) != {"mid"} or type(args["mid"]) is not str
                    or not 1 <= len(args["mid"]) <= 24):
                raise NativeBiliError("invalid_bili_arguments")
            return args
        if request["action"] == VIDEO_COMMENT:
            if (set(args) != {"video", "text"} or type(args["video"]) is not str
                    or not 1 <= len(args["video"]) <= MAX_VIDEO_REF
                    or type(args["text"]) is not str
                    or not 1 <= len(args["text"].strip()) <= MAX_COMMENT):
                raise NativeBiliError("invalid_bili_arguments")
            return args
        if request["action"] in (PRIVATE_LIST, PRIVATE_REPLY):
            if args:
                raise NativeBiliError("invalid_bili_arguments")
            return args
        if request["action"] == BANGUMI_SEARCH:
            if (set(args) - {"keyword", "limit"} or "keyword" not in args
                    or type(args["keyword"]) is not str
                    or not 1 <= len(args["keyword"].strip()) <= MAX_KEYWORD
                    or ("limit" in args and (
                        type(args["limit"]) is not int or not 1 <= args["limit"] <= 8))):
                raise NativeBiliError("invalid_bili_arguments")
            return args
        if request["action"] == BANGUMI_DETAIL:
            if set(args) - {"season_id", "ep_id"}:
                raise NativeBiliError("invalid_bili_arguments")
            for key in ("season_id", "ep_id"):
                if key in args and (type(args[key]) is not int or args[key] < 0):
                    raise NativeBiliError("invalid_bili_arguments")
            # 两个都不给就没有目标可查；给哪个都行
            if not args.get("season_id") and not args.get("ep_id"):
                raise NativeBiliError("bili_bangumi_target_missing")
            return args
        if request["action"] == BANGUMI_TIMELINE:
            if (set(args) - {"days"} or ("days" in args and (
                    type(args["days"]) is not int or not 1 <= args["days"] <= 7))):
                raise NativeBiliError("invalid_bili_arguments")
            return args
        if request["action"] == BANGUMI_FOLLOWED:
            if (set(args) - {"limit"} or ("limit" in args and (
                    type(args["limit"]) is not int or not 1 <= args["limit"] <= 20))):
                raise NativeBiliError("invalid_bili_arguments")
            return args
        if request["action"] == BANGUMI_FOLLOW:
            if (set(args) - {"season_id"} or "season_id" not in args
                    or type(args["season_id"]) is not int or args["season_id"] <= 0):
                raise NativeBiliError("invalid_bili_arguments")
            return args
        if request["action"] == BANGUMI_TRENDING:
            if (set(args) - {"limit"} or ("limit" in args and (
                    type(args["limit"]) is not int or not 5 <= args["limit"] <= 30))):
                raise NativeBiliError("invalid_bili_arguments")
            return args
        if request["action"] == BANGUMI_WATCH:
            if (set(args) - {"season_id", "ep_id", "count"}
                    or ("season_id" in args and (type(args["season_id"]) is not int
                                                 or args["season_id"] < 0))
                    or ("ep_id" in args and (type(args["ep_id"]) is not int
                                             or args["ep_id"] < 0))
                    or ("count" in args and (type(args["count"]) is not int
                                             or not 1 <= args["count"] <= 3))):
                raise NativeBiliError("invalid_bili_arguments")
            return args
        if request["action"] == DYNAMIC_LIST:
            if (set(args) - {"limit"} or ("limit" in args and (
                    type(args["limit"]) is not int or not 1 <= args["limit"] <= 50))):
                raise NativeBiliError("invalid_bili_arguments")
            return args
        if request["action"] == DYNAMIC_POST:
            if (set(args) - {"text"} or ("text" in args and (
                    type(args["text"]) is not str or len(args["text"]) > DYNAMIC_MAX_CHARS))):
                raise NativeBiliError("invalid_bili_arguments")
            return args
        if (set(args) - {"keyword", "limit"} or "keyword" not in args
                or type(args["keyword"]) is not str
                or not 1 <= len(args["keyword"]) <= MAX_KEYWORD
                or ("limit" in args and (type(args["limit"]) is not int or not 1 <= args["limit"] <= 8))):
            raise NativeBiliError("invalid_bili_arguments")
        return args

    @staticmethod
    def _check(before_dispatch) -> None:
        if not callable(before_dispatch):
            raise NativeBiliError("host_guard_required")
        result = before_dispatch()
        if inspect.isawaitable(result):
            if inspect.iscoroutine(result):
                result.close()
            raise NativeBiliError("host_guard_must_be_synchronous")
        if result is False:
            raise NativeBiliError("host_authority_revoked")

    def _status(self) -> dict[str, Any]:
        # 工具与凭据的就绪情况由 runtime 汇总：缺 yt-dlp/ffmpeg 时调用方应当知道，
        # 否则画面分析失败会被误当成「视频没内容」。
        return self.plugin.environment()

    def _require_enabled(self) -> None:
        if not bool((getattr(self.plugin, "config", {}) or {}).get("enabled", False)):
            raise NativeBiliError("bili_disabled")

    async def _video_search(self, keyword: str, limit: int) -> dict[str, Any]:
        self._require_enabled()
        items = await self.plugin.ensure_host().search_bilibili_videos(keyword, ps=limit)
        return {"keyword": keyword, "count": len(items), "items": [
            {"bvid": _clean(item.get("bvid"), 24),
             "title": _clean(item.get("title"), 200),
             "author": _clean(item.get("author"), 80),
             "play": _count(item.get("play")),
             "duration": _clean(item.get("duration"), 16)}
            for item in items[:limit]]}

    async def _video_detail(self, raw: str) -> dict[str, Any]:
        self._require_enabled()
        host = self.plugin.ensure_host()
        aid, error = await self.plugin.resolve_video_ref(raw)
        if not aid:
            raise NativeBiliError("bili_video_unresolved")
        info = await host._get_video_info(aid)
        if not info:
            raise NativeBiliError("bili_video_unavailable")
        return {"aid": int(aid),
                "bvid": _clean(info.get("bvid"), 24),
                "title": _clean(info.get("title"), 200),
                "owner_name": _clean(info.get("owner_name"), 80),
                "owner_mid": _count(info.get("owner_mid")),
                "tname": _clean(info.get("tname"), 32),
                "duration": _count(info.get("duration")),
                "cid": _count(info.get("cid")),
                "desc": _clean(info.get("desc"), 300)}

    async def _video_local(self, path: str, title: str,
                           request_context: Any = None) -> dict[str, Any]:
        """分析一个本地视频文件。"""
        self._require_enabled()
        try:
            watched = await self.plugin.analyze_local_video(
                path, title=title, task_context=_task_context(request_context))
        except LookupError as error:
            raise NativeBiliError(str(error)) from error
        record = watched["record"]
        return {"record": record.document(), "analysis": watched["analysis"],
                "basis": watched["basis"], "evaluation": watched["evaluation"],
                "role_activity": watched["role_activity"],
                "remembered": watched["remembered"]}

    async def _video_watch(self, raw: str, source: str,
                           request_context: Any = None, bucket: str = "") -> dict[str, Any]:
        """Read one video as her, then shape the receipt for the model."""
        self._require_enabled()
        try:
            watched = await self.plugin.watch_video(
                raw, source=source, task_context=_task_context(request_context),
                bucket=bucket)
        except LookupError as error:
            raise NativeBiliError(str(error)) from error
        record = watched["record"]
        joint = watched["joint"]
        return {"record": record.document(), "analysis": watched["analysis"],
                "has_signal": bool(joint.get("has_signal")),
                "subtitle_chars": len(joint.get("subtitle") or ""),
                "context_chars": len(joint.get("extra") or ""),
                "basis": watched.get("basis", "subtitles"),
                "role_activity": watched["role_activity"],
                "remembered": watched["remembered"],
                "published": watched["published"]}

    async def _activity_watch(self, keyword: str, limit: int,
                              request_context: Any = None, count: int = 1) -> dict[str, Any]:
        """她自己挑几条看：搜一圈，跳过最近看过的，按口味顺序逐条看完。

        「该不该刷」不在这里判断——那是日程与状态的事。这个 action 只负责
        「要刷的时候，刷哪几条」以及把刷的结果落进记录、活动与记忆。选视频逻辑收在
        runtime 里，日程调度走的是同一条，避免两套。

        中途某一条失败就停在那里：已经把前面的看完并记账了，后面再试也来得及，
        硬撑下去只会把失败摊到每一条上。
        """
        self._require_enabled()
        try:
            picked = await self.plugin.pick_next_videos(
                count=count, keyword=keyword, pool_limit=limit)
        except LookupError as error:
            raise NativeBiliError(str(error)) from error
        watched: list[dict[str, Any]] = []
        for video in picked:
            bvid = str(video.get("bvid") or "")
            if not bvid:
                continue
            try:
                result = await self._video_watch(
                    bvid, "proactive", request_context,
                    bucket=str(video.get("_bucket") or ""))
            except NativeBiliError as error:
                if watched:
                    break
                raise error
            watched.append({**result, "bucket": _clean(video.get("_bucket"), 40),
                            "title": _clean(video.get("title"), 200)})
        if not watched:
            raise NativeBiliError("bili_nothing_to_watch")
        head = watched[0]
        head["keyword"] = keyword
        head["count"] = len(watched)
        head["watched"] = watched[1:]
        return head

    # ── 番剧与关注动态（只读）────────────────────────────────────────────

    @staticmethod
    async def _as_native(call, *args, **kwargs):
        """把 runtime 抛的 LookupError / ValueError 翻成契约内的错误码。

        不翻的话调用方拿到的是一个裸 ValueError，错误码正则对不上，
        会被当成「插件崩了」而不是「这次没查到」。
        """
        try:
            return await call(*args, **kwargs)
        except (LookupError, ValueError) as error:
            raise NativeBiliError(str(error)) from error

    async def _bangumi_search(self, keyword: str, limit: int) -> dict[str, Any]:
        self._require_enabled()
        items = await self._as_native(self.plugin.search_bangumi, keyword, limit=limit)
        return {"items": items, "count": len(items)}

    async def _bangumi_detail(self, season_id: int, ep_id: int) -> dict[str, Any]:
        self._require_enabled()
        return await self._as_native(self.plugin.bangumi_detail,
                                     season_id=season_id, ep_id=ep_id)

    async def _bangumi_timeline(self, days: int) -> dict[str, Any]:
        self._require_enabled()
        rows = await self._as_native(self.plugin.bangumi_timeline, max_days=days)
        return {"days": rows, "count": len(rows)}

    async def _bangumi_trending(self, limit: int) -> dict[str, Any]:
        self._require_enabled()
        items = await self._as_native(self.plugin.bangumi_trending, limit=limit)
        return {"items": items, "count": len(items)}

    async def _bangumi_watch(self, season_id: int, ep_id: int, count: int,
                             request_context: Any = None) -> dict[str, Any]:
        """看番。评分低且她不想追就停下——结果里会说明停在哪一集。"""
        self._require_enabled()
        return await self._as_native(
            self.plugin.watch_bangumi, season_id=season_id, ep_id=ep_id,
            task_context=_task_context(request_context), count=count)

    async def _bangumi_followed(self, limit: int) -> dict[str, Any]:
        self._require_enabled()
        items = await self._as_native(self.plugin.followed_bangumi, limit=limit)
        return {"items": items, "count": len(items)}

    async def _dynamic_post(self, request: dict[str, Any],
                            operation_id: str) -> dict[str, Any]:
        """发一条动态。给了原文就原样发，没给就交给她自己决定。

        主人明确要求时（给了原文）不占每日条数——他说了就发；写闸门与风控冷却
        照旧，那一道防的是账号被风控，不是防他多嘴。

        「她决定不发」不是一个失败：那是她自己的判断，如实报回去即可。
        """
        given = str((request.get("arguments") or {}).get("text", "") or "")
        plugin = self.plugin
        context = _task_context(request.get("context"))
        # 给了原文就按原文发：这里不 strip，换行与缩进由她（和主人）决定。
        result = (await plugin.post_dynamic_text(given, human=True, task_context=context)
                  if given.strip() else await plugin.publish_dynamic(task_context=context))
        status = str(result.get("status") or "")
        if status == "posted":
            return self._write_receipt(request, operation_id, True,
                                       {"status": "posted",
                                        "text": _clean(result.get("text"), 300)})
        if status in ("refused", "failed"):
            return self._write_receipt(request, operation_id, False,
                                       {"refusal": _clean(result.get("reason"), 160)})
        # 没发出去，但不是发失败：她自己决定不说、素材没变、今天已经发过一条。
        # 这些用带名字的错误码报回去，好过让调用方拿到一个没有原因的 failed——
        # 收据这边也不能报 succeeded，那会把「什么都没写」记成 committed。
        raise NativeBiliError(_DYNAMIC_STATUS_CODES.get(status, "bili_dynamic_not_posted"))

    async def _dynamic_list(self, limit: int) -> dict[str, Any]:
        self._require_enabled()
        return await self._as_native(self.plugin.following_dynamics, limit=limit)

    async def _watch_history(self, limit: int) -> dict[str, Any]:
        self._require_enabled()
        records = self.plugin.records().recent(days=MAX_HISTORY_DAYS, limit=limit)
        return {"count": len(records), "items": [
            {"bvid": _clean(record.bvid, 24),
             "title": _clean(record.title, 200),
             "author": _clean(record.author, 80),
             "duration_seconds": record.duration_seconds,
             "local_day": record.local_day,
             "watched_at": record.watched_at.isoformat(timespec="seconds"),
             "source": record.source}
            for record in records]}

    @staticmethod
    def _subject_id(request: dict[str, Any]) -> str:
        return str(request["context"]["actor"]["subject"]["subject_id"])

    def _account_resolve(self, request: dict[str, Any]) -> dict[str, Any]:
        subject_id = self._subject_id(request)
        link = self.plugin.accounts().resolve(subject_id)
        if link is None:
            return {"linked": False, "subject_id": subject_id}
        return {"linked": True, "subject_id": subject_id,
                "mid": _clean(link.get("mid"), 24),
                "display_name": _clean(link.get("display_name"), 80),
                "source": _clean(link.get("source"), 32),
                "bound_at": _clean(link.get("bound_at"), 40)}

    async def _write_action(self, request: dict[str, Any], args: dict[str, Any]) -> dict[str, Any]:
        """Run one write and report it as committed or not.

        A refusal (gate off, quota spent, risk cooldown) is not a crash: it comes
        back as ``failed``/``not_committed`` so the host records an honest receipt
        instead of retrying a write that deliberately did not happen.
        """
        action = request["action"]
        operation_id = f"{PROVIDER_ID}:{request['invocation_id']}"
        if action == ACCOUNT_LINK:
            # 绑定只写本地表，不需要 B 站凭据，也不需要写开关——它不是对 B 站的动作。
            try:
                detail = self.plugin.accounts().bind(
                    self._subject_id(request), mid=args["mid"],
                    display_name=args.get("display_name", ""),
                    source=args.get("source", "manual"))
            except ValueError as error:
                code = getattr(error, "code", "bili_account_invalid")
                return self._write_receipt(request, operation_id, False,
                                           {"refusal": code})
            return self._write_receipt(request, operation_id, True, detail)

        config = getattr(self.plugin, "config", {}) or {}
        if not bool(config.get("enabled_write_actions", False)):
            raise NativeBiliError("bili_write_disabled")
        self._require_enabled()
        host = self.plugin.ensure_host()
        if action == BANGUMI_FOLLOW:
            season_id = int((request.get("arguments") or {}).get("season_id") or 0)
            if not season_id:
                raise NativeBiliError("invalid_bili_arguments")
            return await self._guarded_write(
                request, operation_id, host, "like",
                lambda: self.plugin.follow_bangumi(season_id),
                {"season_id": season_id, "action": "bangumi_follow"})
        if action == DYNAMIC_POST:
            return await self._dynamic_post(request, operation_id)
        if action == COMMENT_REPLY:
            return await self._comment_reply(request, operation_id, host)
        if action == PRIVATE_REPLY:
            return await self._private_reply(request, operation_id, host)
        if action == LIVE_DANMAKU_SEND:
            return await self._live_danmaku_send(request, operation_id, host,
                                                 args["text"].strip())
        if action == USER_FOLLOW:
            sink: dict[str, Any] = {}
            return await self._guarded_write(request, operation_id, host, "like",
                                             lambda: host._follow_user(args["mid"], error_sink=sink),
                                             {"mid": _count(args["mid"]), "action": "follow"},
                                             sink=sink)
        if action == USER_BLOCK:
            sink = {}
            return await self._guarded_write(request, operation_id, host, "like",
                                             lambda: host._block_user(args["mid"], error_sink=sink),
                                             {"mid": _count(args["mid"]), "action": "block"},
                                             sink=sink)
        aid, _ = await self.plugin.resolve_video_ref(args["video"])
        if not aid:
            raise NativeBiliError("bili_video_unresolved")
        if action == VIDEO_LIKE:
            ok = await host._like_video(aid)
            detail: dict[str, Any] = {"aid": int(aid), "action": "like"}
        elif action == VIDEO_COIN:
            count = int(args.get("count", 1))
            sink = {}
            return await self._guarded_write(request, operation_id, host, "like",
                                             lambda: host._coin_video(aid, count, error_sink=sink),
                                             {"aid": int(aid), "action": "coin", "count": count},
                                             sink=sink)
        elif action == VIDEO_FAVORITE:
            sink = {}
            return await self._guarded_write(request, operation_id, host, "like",
                                             lambda: host._fav_video(aid, error_sink=sink),
                                             {"aid": int(aid), "action": "favorite"},
                                             sink=sink)
        else:
            sent = await host._send_comment(aid, args["text"].strip())
            ok = bool(sent)
            # `_send_comment` 返回 ``rpid or True``：拿到 id 就是 int，拿不到是 True。
            # 以前这里判 ``isinstance(sent, str)``，永远不会成立，收据里的 rpid 恒 None。
            rpid = (sent if isinstance(sent, (int, str))
                    and not isinstance(sent, bool) else None)
            detail = {"aid": int(aid), "action": "comment", "rpid": rpid}
            if ok:
                # 记进台账：自动那条靠它知道「这条视频已经说过了」。台账按 BV 记，
                # 所以先把 aid/av/链接换成这条视频真正的 BV；换不到就按原样记，
                # 宁可少一次规范化，也不能因为台账写失败把已发出的评论报成失败。
                try:
                    key = await self.plugin.canonical_video_key(args["video"])
                except Exception:  # noqa: BLE001
                    key = args["video"]
                self.plugin.note_comment(key or args["video"], args["text"].strip(), rpid)
        refusal = getattr(host, "last_write_refusal", "")
        if not ok and refusal:
            detail["refusal"] = _clean(refusal, 200)
        return self._write_receipt(request, operation_id, ok, detail)

    async def _guarded_write(self, request: dict[str, Any], operation_id: str,
                             host: Any, kind: str, call, detail: dict[str, Any],
                             *, sink: dict[str, Any] | None = None) -> dict[str, Any]:
        """过写闸门再执行，统一折成收据。

        投币/收藏/关注这三条镜像方法**自带闸门**之外没有任何节流，而
        `_like_video` / `_send_comment` 内部已经有 `_screen_write_call`。所以这条
        只给「内部没有闸门」的方法用，避免同一次写被记两笔额度。

        ``sink`` 由调用方新建：客户端把 B 站返回码写进来，失败时按真实码记账，
        风控码（-352/-412/…）才不会被折成 -1、熔断才拦得住下一轮。
        """
        if not host._screen_write(kind):
            return self._write_receipt(request, operation_id, False,
                                       {"refusal": _clean(host.last_write_refusal, 200)})
        ok = bool(await call())
        code = 0 if ok else (sink or {}).get("code")
        host._note_write_result(kind, code if isinstance(code, int) else -1)
        payload = dict(detail)
        if not ok:
            refusal = str((sink or {}).get("hint") or getattr(host, "last_write_refusal", ""))
            payload["refusal"] = _clean(refusal or "bili 写入被拒绝", 200)
        return self._write_receipt(request, operation_id, ok, payload)

    async def _private_list(self) -> dict[str, Any]:
        self._require_enabled()
        return await self._as_native(self.plugin.private_unread)

    async def _private_reply(self, request: dict[str, Any], operation_id: str,
                             host: Any) -> dict[str, Any]:
        if not host._screen_write("reply"):
            return self._write_receipt(
                request, operation_id, False,
                {"refusal": _clean(host.last_write_refusal, 200)})
        # 会话/消息接口会抛 LookupError（-509 这类）。不翻成契约错误码的话，
        # 宿主会记成 unknown，也就是「可能已经发出去了」——但那一步根本没走到。
        try:
            outcome = await self.plugin.reply_to_private_messages()
        except (LookupError, ValueError) as error:
            raise NativeBiliError(str(error)) from error
        status = str((outcome or {}).get("status") or "")
        payload = {"status": status}
        for key in ("talker_id", "username", "limit", "checked"):
            if key in (outcome or {}):
                payload[key] = outcome[key]
        if status == "replied":
            host._note_write_result("reply", 0)
            payload["reply"] = _clean((outcome or {}).get("reply"), MAX_COMMENT)
            return self._write_receipt(request, operation_id, True, payload)
        if status == "send_failed":
            host._note_write_result("reply", -1)
            payload["refusal"] = _clean(
                getattr(host, "last_write_refusal", "") or "bili 私信发送失败", 200)
            return self._write_receipt(request, operation_id, False, payload)
        payload["refusal"] = _clean(status or "bili_nothing_to_reply", 200)
        return self._write_receipt(request, operation_id, False, payload)

    async def _comment_reply(self, request: dict[str, Any], operation_id: str,
                             host: Any) -> dict[str, Any]:
        """跑一轮评论回复，并把结果折成收据。

        「没回」不是失败——没新通知、被判不值得回、额度用完都只是这一轮没有输出。
        但收据要分得清：只有真的发出去了才算 ``committed``，发失败记一笔风控，
        其余的报 ``not_committed`` 并带上原因。
        """
        if not host._screen_write("comment"):
            return self._write_receipt(
                request, operation_id, False,
                {"refusal": _clean(host.last_write_refusal, 200)})
        outcome = await self.plugin.reply_to_comments()
        status = str((outcome or {}).get("status") or "")
        payload = {"status": status}
        for key in ("rpid", "username", "limit", "checked"):
            if key in (outcome or {}):
                payload[key] = outcome[key]
        if status == "replied":
            host._note_write_result("comment", 0)
            payload["reply"] = _clean((outcome or {}).get("reply"), MAX_COMMENT)
            return self._write_receipt(request, operation_id, True, payload)
        if status == "send_failed":
            host._note_write_result("comment", -1)
            payload["refusal"] = _clean(
                getattr(host, "last_write_refusal", "") or "bili 回复发送失败", 200)
            return self._write_receipt(request, operation_id, False, payload)
        payload["refusal"] = _clean(status or "bili_nothing_to_reply", 200)
        return self._write_receipt(request, operation_id, False, payload)

    async def _live_danmaku_send(self, request: dict[str, Any], operation_id: str,
                                 host: Any, text: str) -> dict[str, Any]:
        """往直播间发一条弹幕。

        这是本能力唯一会出现在**公开直播间**的输出，所以门槛比点赞评论更高：
        没有房间号、没有完整凭据都直接拒绝，而不是发出去再失败。限额借「评论」
        那一档——发弹幕与发评论同属对外发言，共用一个日额度更保守。
        """
        room_id = host._live_room_id()
        if not room_id:
            raise NativeBiliError("bili_live_room_missing")
        csrf = str(host.config.get("BILI_JCT", "") or "").strip()
        if not csrf or not host._has_cookie():
            raise NativeBiliError("bili_live_credentials_missing")
        if not host._screen_write("comment"):
            return self._write_receipt(request, operation_id, False,
                                       {"refusal": _clean(host.last_write_refusal, 200)})
        sent = await host._send_live_danmaku_text(text)
        host._note_write_result("comment", 0 if sent else -1)
        detail = {"room_id": _count(room_id), "text": _clean(text, MAX_DANMAKU),
                  "chunks_sent": int(sent or 0)}
        if not sent:
            detail["refusal"] = _clean(
                getattr(host, "_live_send_last_error", "") or "发送失败", 200)
        return self._write_receipt(request, operation_id, bool(sent), detail)

    @staticmethod
    def _write_receipt(request: dict[str, Any], operation_id: str, ok: bool,
                       detail: dict[str, Any]) -> dict[str, Any]:
        state = "succeeded" if ok else "failed"
        return {"schema": SCHEMA, "invocation_id": request["invocation_id"],
                "origin_key": request["origin_key"], "arguments_hash": request["arguments_hash"],
                "binding": request["binding"], "state": state,
                "effect": WRITE_EFFECTS[state], "operation_id": operation_id,
                "receipt_ref": operation_id,
                "result": detail if ok else None, "artifacts": []}

    async def execute(self, request: dict[str, Any], *, before_dispatch) -> dict[str, Any]:
        """统一入口：把 runtime 抛的裸异常翻成契约内的错误码。

        runtime 用 ``LookupError`` / ``ValueError`` 表达「没查到」「没配置」，
        而宿主只认 ``[a-z][a-z0-9_]{0,95}`` 形态的错误码。漏掉翻译的话，
        宿主会把纯读失败记成 ``unknown``，也就是「可能已经发出去了」——
        但那一步根本没走到。
        """
        try:
            return await self._execute(request, before_dispatch=before_dispatch)
        except NativeBiliError:
            raise
        except (LookupError, ValueError) as error:
            code = str(error).strip()
            if not _ERROR_CODE.match(code):
                code = "bili_operation_failed"
            raise NativeBiliError(code) from error

    async def _execute(self, request: dict[str, Any], *, before_dispatch) -> dict[str, Any]:
        args = self._validate(request)
        self._check(before_dispatch)
        if request["action"] in WRITE_ACTIONS:
            return await self._write_action(request, args)
        if request["action"] == VIDEO_LOCAL:
            result = await self._video_local(args["path"], args.get("title", ""),
                                             request.get("context"))
        elif request["action"] == ACCOUNT_RESOLVE:
            result = self._account_resolve(request)
        elif request["action"] == PRIVATE_LIST:
            result = await self._private_list()
        elif request["action"] == BANGUMI_SEARCH:
            result = await self._bangumi_search(args["keyword"], args.get("limit", 0))
        elif request["action"] == BANGUMI_DETAIL:
            result = await self._bangumi_detail(args.get("season_id", 0),
                                                args.get("ep_id", 0))
        elif request["action"] == BANGUMI_TIMELINE:
            result = await self._bangumi_timeline(args.get("days", 0))
        elif request["action"] == BANGUMI_FOLLOWED:
            result = await self._bangumi_followed(args.get("limit", 0))
        elif request["action"] == BANGUMI_TRENDING:
            result = await self._bangumi_trending(args.get("limit", 0))
        elif request["action"] == BANGUMI_WATCH:
            result = await self._bangumi_watch(args.get("season_id", 0),
                                               args.get("ep_id", 0),
                                               args.get("count", 1),
                                               request.get("context"))
        elif request["action"] == DYNAMIC_LIST:
            result = await self._dynamic_list(args.get("limit", 0))
        elif request["action"] == ACTIVITY_WATCH:
            result = await self._activity_watch(args["keyword"], args.get("limit", 5),
                                                request.get("context"),
                                                args.get("count", 1))
        elif request["action"] == STATUS:
            result = self._status()
        elif request["action"] == VIDEO_SEARCH:
            result = await self._video_search(args["keyword"], args.get("limit", 5))
        elif request["action"] == VIDEO_DETAIL:
            result = await self._video_detail(args["video"])
        elif request["action"] == VIDEO_WATCH:
            result = await self._video_watch(args["video"], args.get("source", "shared"),
                                             request.get("context"))
        else:
            result = await self._watch_history(args.get("limit", 10))
        self._check(before_dispatch)
        if request["action"] in LOCAL_EFFECT_ACTIONS:
            return self._write_receipt(
                request, f"{PROVIDER_ID}:{request['invocation_id']}", True, result)
        return {"schema": SCHEMA, "invocation_id": request["invocation_id"],
                "origin_key": request["origin_key"], "arguments_hash": request["arguments_hash"],
                "binding": request["binding"], "state": "succeeded", "effect": "none",
                "operation_id": None, "receipt_ref": f"{PROVIDER_ID}.current",
                "result": result, "artifacts": []}

    async def close(self) -> None:
        self.closed = True
