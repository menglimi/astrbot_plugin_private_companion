"""Watch records for the bundled bili capability.

The capability keeps its own database rather than writing into the V2 core
tables: what she watched is B站-specific data with its own retention and
deduplication rules, and the mirrored upstream code already owns a ``watch_log``
shape. Diary material and role activity are produced from these rows, so this
file stays a plain store with no model calls and no delivery.

Deduplication is per ``(bvid, local_day)``: watching the same video twice in one
day is one event, watching it again next week is a new one.
"""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
import json
from pathlib import Path
import sqlite3
from threading import RLock
from typing import Iterator


SCHEMA_VERSION = 6
MAX_TITLE = 200
MAX_AUTHOR = 80
MAX_NOTE = 2000
# 合集类视频的真实时长会远超单条视频：实测「Python 全套教程」一条 143894 秒
# （约 40 小时）。按 24 小时截断会把真实时长记成假数据，所以上限放到 7 天，
# 只用来挡住明显的脏值。
MAX_DURATION_SECONDS = 7 * 24 * 3600
MAX_REASON = 400
MAX_REVIEW = 600
MAX_COMMENT = 120
"""她自己写的那句评论。B 站允许的评论长得多，这里限制的是「像人随手说一句」的长度。"""
MAX_PIC = 512
"""封面 URL。B 站给的是 //i2.hdslb.com/... 或 http://...，够用且不该更长。"""
MAX_SUMMARY = 2000
"""内容概要。比 review 长——它是「这条视频讲了什么」，不是她的一句话感想。"""
MAX_RECOMMEND = 600
"""推荐给主人的理由。"""
MAX_ACTIONS = 8
"""她在这条上做过的动作（点赞/评论/投币…）。数量本来就少，8 个封顶。"""
SOURCES = ("proactive", "shared", "local", "shared_group", "local_group")
"""看视频的来源。

`shared` / `local` 是私聊来的，`shared_group` / `local_group` 是群聊来的。
分开记不是为了展示——按来源数当日额度时，私聊和群聊各算各的，
共用一个池会被群里的链接刷光。
"""


class BiliRecordError(ValueError):
    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


@dataclass(frozen=True)
class WatchRecord:
    record_id: str
    bvid: str
    title: str
    author: str
    duration_seconds: int
    local_day: str
    watched_at: datetime
    source: str
    note: str = ""
    score: float | None = None
    score_reason: str = ""
    review: str = ""
    mood: str = ""
    preference_signals: tuple[str, ...] = ()
    search_keywords: tuple[str, ...] = ()
    analysis_basis: str = ""
    tname: str = ""
    source_detail: str = ""
    up_mid: str = ""
    comment: str = ""
    """她看完这条之后自己写的那句评论；空串表示没有可说的话。"""
    # ── v5：拓展页要能「认出这条视频」并把她的判断讲完整 ────────────────
    # 少这几列时列表只能排标题，用户看不出是哪条；详情也说不出「讲了什么」
    # 与「为什么推荐」。旧插件的看过的视频页就是这么用的（封面 + 概要 +
    # 推荐理由 + 动作 + 失败分环节诊断）。
    pic: str = ""
    """封面 URL。B 站给 //i2.hdslb.com/... 这种协议相对地址。"""
    content_summary: str = ""
    """内容概要：这条视频讲了什么。"""
    recommend_reason: str = ""
    """推荐给主人的理由。空串表示没推荐过。"""
    actions: tuple[str, ...] = ()
    """她在这条上做过的动作，例如 ('👍点赞', '💬评论')。"""
    diagnostic: dict = field(default_factory=dict)
    """评价失败时的分环节诊断（media_errors / model_call / response_chars 等）。"""
    evaluation_status: str = ""
    """评价结果的状态：``failed`` 表示评价没跑成，``scored`` 表示有分。

    只看 ``score is None`` 分不开「评价失败」与「还没评价」——前者要告诉
    用户为什么失败、能不能重试，后者只是还没轮到。旧数据的
    ``evaluation_status`` 就是这个区分。
    """
    recommended_at: str = ""
    """推荐给主人的时间。空串表示没推荐过——「推荐过 是/否」靠它判断。"""

    def document(self) -> dict:
        return {"record_id": self.record_id, "bvid": self.bvid, "title": self.title,
                "author": self.author, "duration_seconds": self.duration_seconds,
                "local_day": self.local_day, "watched_at": self.watched_at.isoformat(),
                "source": self.source, "note": self.note, "score": self.score,
                "score_reason": self.score_reason, "review": self.review,
                "mood": self.mood,
                "preference_signals": list(self.preference_signals),
                "search_keywords": list(self.search_keywords),
                "analysis_basis": self.analysis_basis, "tname": self.tname,
                "source_detail": self.source_detail, "up_mid": self.up_mid,
                "comment": self.comment, "pic": self.pic,
                "content_summary": self.content_summary,
                "recommend_reason": self.recommend_reason,
                "actions": list(self.actions), "diagnostic": dict(self.diagnostic),
                "evaluation_status": self.evaluation_status,
                "recommended_at": self.recommended_at}


def _text(value: object, field: str, limit: int, *, optional: bool = False) -> str:
    text = str(value or "").strip()
    if not text:
        if optional:
            return ""
        raise BiliRecordError(f"invalid_bili_{field}")
    return text[:limit]


def _seconds(value: object) -> int:
    try:
        number = int(value or 0)
    except (TypeError, ValueError):
        return 0
    return max(0, min(number, MAX_DURATION_SECONDS))


def _score(value: object) -> float | None:
    """1–10 的评分；缺值或越界都记成 None，而不是编一个中间分。"""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = round(float(value), 1)
    return number if 1.0 <= number <= 10.0 else None


def _load_list(value: object) -> list:
    try:
        loaded = json.loads(str(value or ""))
    except (TypeError, ValueError):
        return []
    return loaded if isinstance(loaded, list) else []


def _load_dict(value: object) -> dict:
    """读回嵌套诊断。坏值一律当空字典——诊断是给人看的，缺了不该让整条记录不可读。"""
    try:
        loaded = json.loads(str(value or ""))
    except (TypeError, ValueError):
        return {}
    return loaded if isinstance(loaded, dict) else {}


def _dump_dict(value: object) -> str:
    """存嵌套诊断。限深度与体积：它是排障信息，不是正文。"""
    if not isinstance(value, dict) or not value:
        return ""
    try:
        text = json.dumps(value, ensure_ascii=False, sort_keys=True, default=str)
    except (TypeError, ValueError):
        return ""
    return text[:MAX_SUMMARY]


def _dump_actions(actions: object) -> str:
    """存她做过的动作。旧数据是「👍点赞」这种带 emoji 的短标签。"""
    if isinstance(actions, str):
        actions = [actions]
    if not isinstance(actions, (list, tuple)):
        return ""
    kept = [str(item).strip()[:24] for item in list(actions)[:MAX_ACTIONS] if str(item).strip()]
    return json.dumps(kept, ensure_ascii=False) if kept else ""


SIGNAL_FIELDS = ("type", "value", "polarity", "strength", "evidence")
"""口味信号只留这五个字段：够算加权，又不会把整段评价塞进库。"""


def _dump_signals(signals: object) -> str:
    """把偏好信号按结构存下来。

    以前这里是 ``str(item)[:40]``——dict 会被转成截断的字符串，等于把信号丢了。
    现在逐字段裁剪后保结构，口味统计算半衰期才有数据可用。
    """
    if not isinstance(signals, (list, tuple)):
        return ""
    kept = []
    for item in list(signals)[:12]:
        if not isinstance(item, dict):
            continue
        entry = {}
        for field in SIGNAL_FIELDS:
            if field in item and item[field] not in (None, ""):
                entry[field] = (item[field] if isinstance(item[field], (int, float))
                                else str(item[field])[:80])
        if entry.get("value"):
            kept.append(entry)
    return json.dumps(kept, ensure_ascii=False) if kept else ""


class BiliRecordRepository:
    def __init__(self, data_root: Path) -> None:
        self.root = Path(data_root)
        self.path = self.root / "bili_records.sqlite3"
        self._lock = RLock()
        # 建表一次就够。放在 `_transaction` 里会让每次读写都重跑一遍 DDL，
        # 而 `bili_events` 每轮规划都要读一次记录表。
        connection = self._connect()
        try:
            self._migrate(connection)
            connection.commit()
        finally:
            connection.close()

    def _connect(self) -> sqlite3.Connection:
        self.root.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(self.path, timeout=15)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA journal_mode=WAL")
        connection.execute("PRAGMA foreign_keys=ON")
        return connection

    @contextmanager
    def _transaction(self) -> Iterator[sqlite3.Connection]:
        with self._lock:
            connection = self._connect()
            try:
                connection.execute("BEGIN IMMEDIATE")
                yield connection
                connection.commit()
            except Exception:
                connection.rollback()
                raise
            finally:
                connection.close()

    @staticmethod
    def _migrate(connection: sqlite3.Connection) -> None:
        connection.executescript("""
            CREATE TABLE IF NOT EXISTS bili_schema (
                version INTEGER NOT NULL);
            CREATE TABLE IF NOT EXISTS bili_watch_records (
                record_id TEXT PRIMARY KEY,
                bvid TEXT NOT NULL,
                title TEXT NOT NULL,
                author TEXT NOT NULL,
                duration_seconds INTEGER NOT NULL CHECK(duration_seconds >= 0),
                local_day TEXT NOT NULL,
                watched_at TEXT NOT NULL,
                source TEXT NOT NULL CHECK(source IN ('proactive','shared','local','shared_group','local_group')),
                note TEXT NOT NULL DEFAULT '',
                UNIQUE(bvid, local_day));
            CREATE INDEX IF NOT EXISTS bili_watch_recent
                ON bili_watch_records(local_day, watched_at);
            CREATE TABLE IF NOT EXISTS bili_reply_log (
                reply_key TEXT PRIMARY KEY,
                rpid TEXT NOT NULL DEFAULT '',
                kind TEXT NOT NULL DEFAULT '',
                mid TEXT NOT NULL DEFAULT '',
                username TEXT NOT NULL DEFAULT '',
                content TEXT NOT NULL DEFAULT '',
                replied_at TEXT NOT NULL,
                outcome TEXT NOT NULL DEFAULT '');
            CREATE INDEX IF NOT EXISTS bili_reply_recent
                ON bili_reply_log(replied_at);
            -- 私信按会话推进游标：只有 max_seqno 之后的消息才算新的。
            -- 不存游标的话每轮都得重扫全部历史，而且分不清「没新消息」与「全是旧消息」。
            -- 她说过的话：一条视频只记一次，防止「同一条视频隔天又去说一遍」。
            -- 与 bili_reply_log 分开：那张记的是回别人的评论，这张是她的主动发言。
            CREATE TABLE IF NOT EXISTS bili_comment_log (
                comment_key TEXT PRIMARY KEY,
                video_key TEXT NOT NULL,
                text TEXT NOT NULL DEFAULT '',
                rpid TEXT NOT NULL DEFAULT '',
                posted_at TEXT NOT NULL,
                local_day TEXT NOT NULL);
            CREATE INDEX IF NOT EXISTS bili_comment_recent
                ON bili_comment_log(local_day, posted_at);
            -- 她自己发过的动态：一天发几条、上一条是什么时候、当时的素材指纹。
            -- 指纹用来判断「有没有新东西可说」——同一批素材不该发第二条。
            CREATE TABLE IF NOT EXISTS bili_dynamic_log (
                dynamic_id TEXT PRIMARY KEY,
                text TEXT NOT NULL DEFAULT '',
                posted_at TEXT NOT NULL,
                local_day TEXT NOT NULL,
                fingerprint TEXT NOT NULL DEFAULT '',
                image_count INTEGER NOT NULL DEFAULT 0);
            CREATE INDEX IF NOT EXISTS bili_dynamic_recent
                ON bili_dynamic_log(local_day, posted_at);
            CREATE TABLE IF NOT EXISTS bili_private_cursor (
                talker_id INTEGER PRIMARY KEY,
                max_seqno INTEGER NOT NULL DEFAULT 0,
                updated_at TEXT NOT NULL);
        """)
        # v1 → v2：她看完视频要有自己的态度。评分与感想决定「值不值得说」，
        # 偏好信号与搜索关键词决定「下次刷什么」，没有这几列她只会照本宣科。
        existing = {row["name"] for row in connection.execute(
            "PRAGMA table_info(bili_watch_records)")}
        for column, declaration in (
                ("score", "REAL"),
                ("score_reason", "TEXT NOT NULL DEFAULT ''"),
                ("review", "TEXT NOT NULL DEFAULT ''"),
                ("mood", "TEXT NOT NULL DEFAULT ''"),
                ("preference_signals", "TEXT NOT NULL DEFAULT ''"),
                ("search_keywords", "TEXT NOT NULL DEFAULT ''"),
                ("analysis_basis", "TEXT NOT NULL DEFAULT ''"),
                # v3：口味聚合要按分区算，选片要按来源去重，关注判断要认 UP。
                # 少这三列，口味统计与「最近搜过什么」的判重会静默失效——不报错，
                # 只是结果一直退化。
                # v4：评价阶段已经写好一句评论，此前没有列可存，每看一条就丢一句。
                ("comment", "TEXT NOT NULL DEFAULT ''"),
                ("tname", "TEXT NOT NULL DEFAULT ''"),
                ("source_detail", "TEXT NOT NULL DEFAULT ''"),
                ("up_mid", "TEXT NOT NULL DEFAULT ''"),
                # v5：拓展页要能认出这条视频并把她的判断讲完整。
                # 缺这几列时列表只能排标题，详情说不出「讲了什么」「为什么推荐」，
                # 失败条目也讲不清是哪一环断的。
                ("pic", "TEXT NOT NULL DEFAULT ''"),
                ("content_summary", "TEXT NOT NULL DEFAULT ''"),
                ("recommend_reason", "TEXT NOT NULL DEFAULT ''"),
                ("actions", "TEXT NOT NULL DEFAULT ''"),
                ("diagnostic", "TEXT NOT NULL DEFAULT ''"),
                # v5 续：评价状态与推荐时间。前者分开「评价失败」与「还没评价」，
                # 后者决定「推荐过 是/否」——原插件详情页这两行都在。
                ("evaluation_status", "TEXT NOT NULL DEFAULT ''"),
                ("recommended_at", "TEXT NOT NULL DEFAULT ''")):
            if column not in existing:
                connection.execute(
                    f"ALTER TABLE bili_watch_records ADD COLUMN {column} {declaration}")
        # v5：动态配图要能事后打开。此前只记 image_count，图片发完即弃，
        # 「她配的那张图长什么样」事后没有任何入口。
        dynamic_columns = {row["name"] for row in connection.execute(
            "PRAGMA table_info(bili_dynamic_log)")}
        for column, declaration in (
                ("image_path", "TEXT NOT NULL DEFAULT ''"),
                ("image_prompt", "TEXT NOT NULL DEFAULT ''")):
            if column not in dynamic_columns:
                connection.execute(
                    f"ALTER TABLE bili_dynamic_log ADD COLUMN {column} {declaration}")
        # v6：群聊旁听要把记录和私聊分开数（额度各算各的），source 多了
        # `shared_group` / `local_group` 两个值。SQLite 改不了 CHECK 约束，
        # 只能重建表。DDL 从 sqlite_master 取原样、只替换 CHECK——手写全部列
        # 会在下次加列时忘掉同步。
        watch_ddl = connection.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='bili_watch_records'"
        ).fetchone()
        if watch_ddl is not None and "shared_group" not in (watch_ddl["sql"] or ""):
            rebuilt = (watch_ddl["sql"] or "").replace(
                "CHECK(source IN ('proactive','shared','local'))",
                "CHECK(source IN ('proactive','shared','local',"
                "'shared_group','local_group'))")
            if rebuilt != (watch_ddl["sql"] or ""):
                columns = [item["name"] for item in connection.execute(
                    "PRAGMA table_info(bili_watch_records)")]
                quoted = ", ".join(columns)
                connection.execute("DROP INDEX IF EXISTS bili_watch_recent")
                connection.execute(
                    "ALTER TABLE bili_watch_records RENAME TO bili_watch_records_v5")
                connection.execute(rebuilt)
                connection.execute(
                    f"INSERT INTO bili_watch_records ({quoted}) "
                    f"SELECT {quoted} FROM bili_watch_records_v5")
                connection.execute("DROP TABLE bili_watch_records_v5")
                connection.execute(
                    "CREATE INDEX IF NOT EXISTS bili_watch_recent "
                    "ON bili_watch_records(local_day, watched_at)")
        row = connection.execute("SELECT version FROM bili_schema").fetchone()
        if row is None:
            connection.execute("INSERT INTO bili_schema(version) VALUES (?)", (SCHEMA_VERSION,))
        elif row["version"] != SCHEMA_VERSION:
            if row["version"] > SCHEMA_VERSION:
                raise BiliRecordError("bili_schema_unsupported")
            connection.execute("UPDATE bili_schema SET version = ?", (SCHEMA_VERSION,))

    # ── 写入 ──────────────────────────────────────────────────────────────

    def record(self, *, bvid: str, title: str, author: str, duration_seconds: int,
               local_day: str, source: str, note: str = "",
               watched_at: datetime | None = None, evaluation: dict | None = None,
               analysis_basis: str = "", tname: str = "", source_detail: str = "",
               up_mid: Any = "", pic: str = "", content_summary: str = "",
               recommend_reason: str = "", actions: Any = (),
               diagnostic: dict | None = None, evaluation_status: str = "",
               recommended_at: str = "") -> WatchRecord:
        """Insert one watch, or return the existing row for the same day."""
        bvid = _text(bvid, "bvid", 24)
        if source not in SOURCES:
            raise BiliRecordError("invalid_bili_source")
        try:
            day = date.fromisoformat(str(local_day)).isoformat()
        except (TypeError, ValueError) as error:
            raise BiliRecordError("invalid_bili_local_day") from error
        stamp = (watched_at or datetime.now(timezone.utc)).astimezone(timezone.utc)
        record_id = f"bili-watch:{day}:{bvid}"
        evaluation = evaluation if isinstance(evaluation, dict) else {}
        signals = evaluation.get("preference_signals") or []
        keywords = evaluation.get("search_keywords") or []
        values = (record_id, bvid, _text(title, "title", MAX_TITLE),
                  _text(author, "author", MAX_AUTHOR, optional=True),
                  _seconds(duration_seconds), day,
                  stamp.isoformat(timespec="seconds"), source,
                  _text(note, "note", MAX_NOTE, optional=True),
                  _score(evaluation.get("score")),
                  _text(evaluation.get("score_reason"), "score_reason", MAX_REASON, optional=True),
                  _text(evaluation.get("review"), "review", MAX_REVIEW, optional=True),
                  _text(evaluation.get("mood"), "mood", 16, optional=True),
                  _dump_signals(signals),
                  json.dumps([str(item)[:40] for item in keywords][:12], ensure_ascii=False)
                  if keywords else "",
                  _text(analysis_basis, "analysis_basis", 24, optional=True),
                  _text(tname, "tname", 32, optional=True),
                  _text(source_detail, "source_detail", 80, optional=True),
                  _text(up_mid, "up_mid", 24, optional=True),
                  _text(evaluation.get("comment"), "comment", MAX_COMMENT, optional=True),
                  _text(pic, "pic", MAX_PIC, optional=True),
                  _text(content_summary, "content_summary", MAX_SUMMARY, optional=True),
                  _text(recommend_reason, "recommend_reason", MAX_RECOMMEND, optional=True),
                  _dump_actions(actions), _dump_dict(diagnostic),
                  _text(evaluation_status, "evaluation_status", 24, optional=True),
                  _text(recommended_at, "recommended_at", 40, optional=True))
        with self._transaction() as connection:
            connection.execute(
                """INSERT INTO bili_watch_records
                   (record_id, bvid, title, author, duration_seconds, local_day,
                    watched_at, source, note, score, score_reason, review, mood,
                    preference_signals, search_keywords, analysis_basis,
                    tname, source_detail, up_mid, comment,
                    pic, content_summary, recommend_reason, actions, diagnostic,
                    evaluation_status, recommended_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                   ON CONFLICT(bvid, local_day) DO UPDATE SET
                     score = COALESCE(excluded.score, bili_watch_records.score),
                     score_reason = CASE WHEN excluded.score_reason != ''
                                         THEN excluded.score_reason
                                         ELSE bili_watch_records.score_reason END,
                     review = CASE WHEN excluded.review != '' THEN excluded.review
                                   ELSE bili_watch_records.review END,
                     -- 摘要必须可覆盖：字幕串了解析源时运行时会重跑一次，
                     -- 不写回就等于把新分析丢掉，后面活动与记忆还继续用错的摘要。
                     note = CASE WHEN excluded.note != '' THEN excluded.note
                                 ELSE bili_watch_records.note END,
                     mood = CASE WHEN excluded.mood != '' THEN excluded.mood
                                 ELSE bili_watch_records.mood END,
                     preference_signals = CASE WHEN excluded.preference_signals != ''
                                               THEN excluded.preference_signals
                                               ELSE bili_watch_records.preference_signals END,
                     search_keywords = CASE WHEN excluded.search_keywords != ''
                                            THEN excluded.search_keywords
                                            ELSE bili_watch_records.search_keywords END,
                     analysis_basis = CASE WHEN excluded.analysis_basis != ''
                                           THEN excluded.analysis_basis
                                           ELSE bili_watch_records.analysis_basis END,
                     tname = CASE WHEN excluded.tname != '' THEN excluded.tname
                                  ELSE bili_watch_records.tname END,
                     source_detail = CASE WHEN excluded.source_detail != ''
                                          THEN excluded.source_detail
                                          ELSE bili_watch_records.source_detail END,
                     up_mid = CASE WHEN excluded.up_mid != '' THEN excluded.up_mid
                                   ELSE bili_watch_records.up_mid END,
                     comment = CASE WHEN excluded.comment != '' THEN excluded.comment
                                    ELSE bili_watch_records.comment END,
                     pic = CASE WHEN excluded.pic != '' THEN excluded.pic
                                ELSE bili_watch_records.pic END,
                     content_summary = CASE WHEN excluded.content_summary != ''
                                            THEN excluded.content_summary
                                            ELSE bili_watch_records.content_summary END,
                     recommend_reason = CASE WHEN excluded.recommend_reason != ''
                                             THEN excluded.recommend_reason
                                             ELSE bili_watch_records.recommend_reason END,
                     actions = CASE WHEN excluded.actions != '' THEN excluded.actions
                                    ELSE bili_watch_records.actions END,
                     diagnostic = CASE WHEN excluded.diagnostic != '' THEN excluded.diagnostic
                                       ELSE bili_watch_records.diagnostic END,
                     evaluation_status = CASE WHEN excluded.evaluation_status != ''
                                              THEN excluded.evaluation_status
                                              ELSE bili_watch_records.evaluation_status END,
                     recommended_at = CASE WHEN excluded.recommended_at != ''
                                           THEN excluded.recommended_at
                                           ELSE bili_watch_records.recommended_at END""", values)
            row = connection.execute(
                "SELECT * FROM bili_watch_records WHERE bvid = ? AND local_day = ?",
                (bvid, day)).fetchone()
        return self._record(row)

    @staticmethod
    def _record(row: sqlite3.Row) -> WatchRecord:
        return WatchRecord(
            record_id=row["record_id"], bvid=row["bvid"], title=row["title"],
            author=row["author"], duration_seconds=row["duration_seconds"],
            local_day=row["local_day"],
            watched_at=datetime.fromisoformat(row["watched_at"]),
            source=row["source"], note=row["note"],
            score=row["score"], score_reason=row["score_reason"] or "",
            review=row["review"] or "", mood=row["mood"] or "",
            preference_signals=tuple(_load_list(row["preference_signals"])),
            search_keywords=tuple(_load_list(row["search_keywords"])),
            analysis_basis=row["analysis_basis"] or "",
            tname=row["tname"] or "", source_detail=row["source_detail"] or "",
            up_mid=row["up_mid"] or "", comment=row["comment"] or "",
            pic=row["pic"] or "", content_summary=row["content_summary"] or "",
            recommend_reason=row["recommend_reason"] or "",
            actions=tuple(_load_list(row["actions"])),
            diagnostic=_load_dict(row["diagnostic"]),
            evaluation_status=row["evaluation_status"] or "",
            recommended_at=row["recommended_at"] or "")

    # ── 她发过的动态 ──────────────────────────────────────────────────────

    def record_dynamic(self, *, text: str, fingerprint: str = "",
                       posted_at: datetime | None = None,
                       image_count: int = 0, image_path: str = "",
                       image_prompt: str = "") -> None:
        stamp = (posted_at or datetime.now(timezone.utc)).astimezone(timezone.utc)
        with self._transaction() as connection:
            connection.execute(
                """INSERT OR REPLACE INTO bili_dynamic_log
                   (dynamic_id, text, posted_at, local_day, fingerprint, image_count,
                    image_path, image_prompt)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                ("bili-dynamic:" + stamp.isoformat(timespec="seconds"),
                 _text(text, "text", 2000, optional=True),
                 stamp.isoformat(timespec="seconds"),
                 stamp.astimezone().date().isoformat(),
                 str(fingerprint or "")[:64],
                 max(0, int(image_count or 0)),
                 _text(image_path, "image_path", 512, optional=True),
                 _text(image_prompt, "image_prompt", 500, optional=True)))

    def last_dynamic(self) -> dict | None:
        with self._transaction() as connection:
            row = connection.execute(
                "SELECT * FROM bili_dynamic_log ORDER BY posted_at DESC LIMIT 1").fetchone()
        if row is None:
            return None
        return {"text": row["text"] or "", "posted_at": row["posted_at"],
                "local_day": row["local_day"], "fingerprint": row["fingerprint"] or "",
                "image_count": int(row["image_count"] or 0),
                "image_path": row["image_path"] or "",
                "image_prompt": row["image_prompt"] or ""}

    def dynamics_with_image_on_day(self, local_day: str) -> int:
        """今天已经带了几张图。配图额度靠它算——生图那边不统计这类任务。"""
        with self._transaction() as connection:
            row = connection.execute(
                "SELECT COALESCE(SUM(image_count), 0) AS total FROM bili_dynamic_log "
                "WHERE local_day = ?", (str(local_day or "").strip(),)).fetchone()
        return int((row["total"] if row is not None else 0) or 0)

    def dynamics_on_day(self, local_day: str) -> int:
        with self._transaction() as connection:
            row = connection.execute(
                "SELECT COUNT(*) AS total FROM bili_dynamic_log WHERE local_day = ?",
                (str(local_day or "").strip(),)).fetchone()
        return int((row["total"] if row is not None else 0) or 0)

    # ── 她说过的话 ────────────────────────────────────────────────────────

    def comment_posted(self, *, video_key: str, text: str, rpid: Any = "",
                       posted_at: datetime | None = None) -> int:
        """记一条已经发出去的评论，返回这是这条视频下的第几条。

        同一视频允许存在多行（序号从 1 起），因为「一条视频最多说几次」是配置项，
        不该由表结构写死。序号放进 comment_key，同一条的同一次不会重复记。
        """
        key = _text(video_key, "video_key", 40)
        body = _text(text, "comment", MAX_COMMENT, optional=True)
        stamp = (posted_at or datetime.now(timezone.utc)).astimezone(timezone.utc)
        with self._transaction() as connection:
            row = connection.execute(
                "SELECT COUNT(*) AS total FROM bili_comment_log WHERE video_key = ?",
                (key,)).fetchone()
            ordinal = int((row["total"] if row is not None else 0) or 0) + 1
            connection.execute(
                """INSERT OR REPLACE INTO bili_comment_log
                   (comment_key, video_key, text, rpid, posted_at, local_day)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (f"bili-comment:{key}:{ordinal}", key, body, str(rpid or "")[:32],
                 stamp.isoformat(timespec="seconds"),
                 stamp.astimezone().date().isoformat()))
        return ordinal

    def comments_on_video(self, video_key: str) -> int:
        """这条视频下已经说过几次。查不到就是 0——宁可多说一次，不少说。"""
        key = str(video_key or "").strip()
        if not key:
            return 0
        with self._transaction() as connection:
            row = connection.execute(
                "SELECT COUNT(*) AS total FROM bili_comment_log WHERE video_key = ?",
                (key,)).fetchone()
        return int((row["total"] if row is not None else 0) or 0)

    def commented_on(self, video_key: str) -> bool:
        """这条视频下说过没有。"""
        return self.comments_on_video(video_key) > 0

    def comments_on_day(self, local_day: str) -> int:
        with self._transaction() as connection:
            row = connection.execute(
                "SELECT COUNT(*) AS total FROM bili_comment_log WHERE local_day = ?",
                (str(local_day or "").strip(),)).fetchone()
        return int((row["total"] if row is not None else 0) or 0)

    # ── 读取 ──────────────────────────────────────────────────────────────

    def latest(self, bvid: str) -> WatchRecord | None:
        """同一条视频最近一次的分析结果，用于「曾经看过就不再重跑模型」。"""
        try:
            bvid = _text(bvid, "bvid", 24)
        except BiliRecordError:
            return None
        with self._transaction() as connection:
            row = connection.execute(
                "SELECT * FROM bili_watch_records WHERE bvid = ? "
                "ORDER BY watched_at DESC LIMIT 1", (bvid,)).fetchone()
        return None if row is None else self._record(row)

    def recent(self, *, days: int = 7, limit: int = 20) -> tuple[WatchRecord, ...]:
        """最近若干天的记录，新的在前。

        ``days`` 以前只算不用——窗口其实是「最近 N 行」，于是喂给评分提示词的
        所谓「最近的真实观感」可能是几个月前的。现在真的按时间切。
        """
        days = max(1, min(int(days or 7), 365))
        limit = max(1, min(int(limit or 20), 100))
        cutoff = (datetime.now(timezone.utc)
                  - timedelta(days=days)).isoformat(timespec="seconds")
        with self._transaction() as connection:
            rows = connection.execute(
                """SELECT * FROM bili_watch_records WHERE watched_at >= ?
                   ORDER BY watched_at DESC LIMIT ?""", (cutoff, limit)).fetchall()
        return tuple(self._record(row) for row in rows)[:limit]

    # ── 列表读取（给拓展页用）─────────────────────────────────────────────
    # 上面那些方法回答的是「今天几条」「这条视频说过几次」，都是计数。
    # 拓展页要的是「最近说过什么」，所以补三个带 limit 的列表读口。
    # 只读、不排序改语义：全部按时间倒序，新的在前。

    def comments_recent(self, *, limit: int = 50) -> tuple[dict, ...]:
        """最近发出去的评论，新的在前。"""
        limit = max(1, min(int(limit or 50), 200))
        with self._transaction() as connection:
            rows = connection.execute(
                """SELECT comment_key, video_key, text, rpid, posted_at, local_day
                   FROM bili_comment_log ORDER BY posted_at DESC LIMIT ?""",
                (limit,)).fetchall()
        return tuple(dict(row) for row in rows)

    def replies_recent(self, *, limit: int = 50) -> tuple[dict, ...]:
        """最近处理过的通知，新的在前。``kind`` 区分回评论 / @ / 私信。"""
        limit = max(1, min(int(limit or 50), 200))
        with self._transaction() as connection:
            rows = connection.execute(
                """SELECT reply_key, rpid, kind, mid, username, content, replied_at, outcome
                   FROM bili_reply_log ORDER BY replied_at DESC LIMIT ?""",
                (limit,)).fetchall()
        return tuple(dict(row) for row in rows)

    def dynamics_recent(self, *, limit: int = 50) -> tuple[dict, ...]:
        """最近发出去的动态，新的在前。"""
        limit = max(1, min(int(limit or 50), 200))
        with self._transaction() as connection:
            rows = connection.execute(
                """SELECT dynamic_id, text, posted_at, local_day, fingerprint, image_count,
                          image_path, image_prompt
                   FROM bili_dynamic_log ORDER BY posted_at DESC LIMIT ?""",
                (limit,)).fetchall()
        return tuple(dict(row) for row in rows)

    def watched_on(self, local_day: str) -> tuple[WatchRecord, ...]:
        try:
            day = date.fromisoformat(str(local_day)).isoformat()
        except (TypeError, ValueError) as error:
            raise BiliRecordError("invalid_bili_local_day") from error
        with self._transaction() as connection:
            rows = connection.execute(
                """SELECT * FROM bili_watch_records WHERE local_day = ?
                   ORDER BY watched_at DESC""", (day,)).fetchall()
        return tuple(self._record(row) for row in rows)

    def seen_recently(self, bvid: str, *, within: int = 14, today: date | None = None) -> bool:
        """Whether this video was already watched inside the recent window."""
        within = max(1, min(int(within or 14), 365))
        with self._transaction() as connection:
            row = connection.execute(
                """SELECT local_day FROM bili_watch_records WHERE bvid = ?
                   ORDER BY watched_at DESC LIMIT 1""", (str(bvid or "").strip(),)).fetchone()
        if row is None:
            return False
        try:
            seen = date.fromisoformat(row["local_day"])
        except (TypeError, ValueError):
            return False
        return ((today or date.today()) - seen).days <= within

    # ── 回复台账 ──────────────────────────────────────────────────────────

    def mark_replied(self, *, key: str, rpid: str = "", kind: str = "", mid: str = "",
                     username: str = "", content: str = "", outcome: str = "",
                     at: datetime | None = None) -> None:
        """记一条已经处理过的通知。``key`` 来自 ``replies.reply_key``。

        首次轮询要把现有通知全部打上标记，靠的也是这个方法——不然一开开关
        就会对着历史消息连回一串。
        """
        stamp = (at or datetime.now(timezone.utc)).astimezone(timezone.utc)
        with self._transaction() as connection:
            connection.execute(
                """INSERT INTO bili_reply_log
                   (reply_key, rpid, kind, mid, username, content, replied_at, outcome)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                   ON CONFLICT(reply_key) DO UPDATE SET
                     replied_at = excluded.replied_at,
                     outcome = CASE WHEN excluded.outcome != '' THEN excluded.outcome
                                    ELSE bili_reply_log.outcome END""",
                (str(key or "").strip(), str(rpid or ""), str(kind or ""),
                 str(mid or ""), _text(username, "username", MAX_AUTHOR, optional=True),
                 _text(content, "content", 400, optional=True),
                 stamp.isoformat(timespec="seconds"), str(outcome or "")))

    def replied_keys(self, *, limit: int = 500) -> set[str]:
        """最近处理过的通知键。只取尾部——更早的不可能还出现在通知列表里。"""
        with self._transaction() as connection:
            rows = connection.execute(
                """SELECT reply_key FROM bili_reply_log
                   ORDER BY replied_at DESC LIMIT ?""", (max(1, int(limit or 500)),)).fetchall()
        return {str(row["reply_key"]) for row in rows}

    def replied_on(self, local_day: str) -> tuple[dict, ...]:
        """当天回过哪些。用来算日限额，也用来判「这句话是不是复读」。"""
        try:
            day = date.fromisoformat(str(local_day)).isoformat()
        except (TypeError, ValueError) as error:
            raise BiliRecordError("invalid_bili_local_day") from error
        with self._transaction() as connection:
            rows = connection.execute(
                """SELECT * FROM bili_reply_log WHERE substr(replied_at, 1, 10) = ?
                   ORDER BY replied_at DESC""", (day,)).fetchall()
        return tuple(dict(row) for row in rows)

    # ── 私信游标 ──────────────────────────────────────────────────────────

    def private_cursors(self) -> dict[int, int]:
        with self._transaction() as connection:
            rows = connection.execute(
                "SELECT talker_id, max_seqno FROM bili_private_cursor").fetchall()
        return {int(row["talker_id"]): int(row["max_seqno"]) for row in rows}

    def set_private_cursor(self, talker_id: int, max_seqno: int,
                           *, at: datetime | None = None) -> None:
        """推进某个会话的游标。只增不减——退回去等于把读过的当成新的。"""
        talker = int(talker_id or 0)
        if not talker:
            return
        stamp = (at or datetime.now(timezone.utc)).astimezone(timezone.utc)
        with self._transaction() as connection:
            connection.execute(
                """INSERT INTO bili_private_cursor (talker_id, max_seqno, updated_at)
                   VALUES (?, ?, ?)
                   ON CONFLICT(talker_id) DO UPDATE SET
                     max_seqno = MAX(bili_private_cursor.max_seqno, excluded.max_seqno),
                     updated_at = excluded.updated_at""",
                (talker, max(0, int(max_seqno or 0)),
                 stamp.isoformat(timespec="seconds")))

    def close(self) -> None:
        """Nothing is held open between calls; kept for lifecycle symmetry."""
