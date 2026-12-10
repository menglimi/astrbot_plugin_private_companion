"""B站账号与 V2 里那个人的绑定关系。

关系是**对人**的，不是对账号的：她在 QQ 这边和 B 站那边遇到的是同一个人，
所以映射挂在他/她的 ``subject_id`` 上，而不是另起一套身份。

这份数据留在能力自己的目录里（``accounts.json``），不进 V2 的配置库：它是
B站专属的映射，离开这个能力没有意义。写入走临时文件 + 原子替换，读的时候
容忍文件缺失——没绑过就是空表，不是错误。
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
import re
import uuid

SCHEMA_VERSION = 1
PLATFORM = "bilibili"
MAX_MID = 24
MAX_NAME = 80
SOURCES = ("manual", "comment_at", "private_message")
_SAFE = re.compile(r"[^0-9A-Za-z_\-]")


class AccountLinkError(ValueError):
    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


def _opaque(value: object, field: str, limit: int) -> str:
    text = str(value or "").strip()
    if not text or len(text) > limit:
        raise AccountLinkError(f"invalid_bili_{field}")
    return text


def normalize_mid(value: object) -> str:
    """B 站 UID 只保留数字与下划线；其它字符一律丢弃而不是猜。"""
    safe = _SAFE.sub("", str(value or "").strip())
    if not safe or len(safe) > MAX_MID:
        raise AccountLinkError("invalid_bili_mid")
    return safe


class ExternalAccounts:
    def __init__(self, data_root: Path) -> None:
        self.root = Path(data_root)
        self.path = self.root / "accounts.json"

    # ── 存储 ──────────────────────────────────────────────────────────────

    def _read(self) -> dict:
        try:
            value = json.loads(self.path.read_text(encoding="utf-8"))
        except (FileNotFoundError, OSError, ValueError):
            return {"version": SCHEMA_VERSION, "links": {}}
        if not isinstance(value, dict) or value.get("version") != SCHEMA_VERSION:
            raise AccountLinkError("bili_accounts_unsupported")
        links = value.get("links")
        if not isinstance(links, dict):
            raise AccountLinkError("bili_accounts_unsupported")
        return value

    def _write(self, value: dict) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
        temporary = self.path.with_name(".accounts-" + uuid.uuid4().hex + ".tmp")
        try:
            temporary.write_text(payload, encoding="utf-8", newline="\n")
            temporary.replace(self.path)
        finally:
            temporary.unlink(missing_ok=True)

    # ── 绑定 ──────────────────────────────────────────────────────────────

    def bind(self, subject_id: str, *, mid: str, display_name: str = "",
             source: str = "manual") -> dict:
        subject_id = _opaque(subject_id, "subject_id", 256)
        mid = normalize_mid(mid)
        if source not in SOURCES:
            raise AccountLinkError("invalid_bili_source")
        state = self._read()
        links = state["links"]
        record = links.get(subject_id) if isinstance(links.get(subject_id), dict) else {}
        platform = record.get(PLATFORM) if isinstance(record.get(PLATFORM), dict) else {}
        # 一个 B站号只能挂在一个身上：换人绑要先解绑，避免同一个人被记成两个。
        for other, entries in links.items():
            if other == subject_id or not isinstance(entries, dict):
                continue
            existing = entries.get(PLATFORM)
            if isinstance(existing, dict) and existing.get("mid") == mid:
                raise AccountLinkError("bili_account_already_bound")
        platform = {**platform, "mid": mid,
                    "display_name": str(display_name or "").strip()[:MAX_NAME],
                    "source": source,
                    "bound_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
        record[PLATFORM] = platform
        links[subject_id] = record
        self._write(state)
        return dict(platform)

    def unbind(self, subject_id: str) -> bool:
        subject_id = _opaque(subject_id, "subject_id", 256)
        state = self._read()
        record = state["links"].get(subject_id)
        if not isinstance(record, dict) or PLATFORM not in record:
            return False
        record.pop(PLATFORM)
        if record:
            state["links"][subject_id] = record
        else:
            state["links"].pop(subject_id, None)
        self._write(state)
        return True

    # ── 读取 ──────────────────────────────────────────────────────────────

    def resolve(self, subject_id: str) -> dict | None:
        """这个人在 B 站那边是谁；没绑过返回 None。"""
        record = self._read()["links"].get(str(subject_id or "").strip())
        if not isinstance(record, dict):
            return None
        platform = record.get(PLATFORM)
        return dict(platform) if isinstance(platform, dict) else None

    def by_mid(self, mid: str) -> str | None:
        """反查：这个 B站号对应 V2 里的哪个人。"""
        try:
            mid = normalize_mid(mid)
        except AccountLinkError:
            return None
        for subject_id, record in self._read()["links"].items():
            platform = record.get(PLATFORM) if isinstance(record, dict) else None
            if isinstance(platform, dict) and platform.get("mid") == mid:
                return subject_id
        return None

    def entries(self) -> tuple[dict, ...]:
        items = []
        for subject_id, record in sorted(self._read()["links"].items()):
            platform = record.get(PLATFORM) if isinstance(record, dict) else None
            if isinstance(platform, dict):
                items.append({"subject_id": subject_id, **platform})
        return tuple(items)
