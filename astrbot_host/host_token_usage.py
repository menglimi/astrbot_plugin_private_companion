"""Read AstrBot's persisted internal-agent usage, independently of V2 budgets."""

from collections import OrderedDict
import datetime as _dt
from datetime import datetime, timedelta, timezone
import os
from pathlib import Path
from threading import Lock

from companion_v2.model_gateway.maintenance_cache import _PreparedPayload

_HOST_USAGE_CACHE_LOCK = Lock()
_HOST_USAGE_CACHE: OrderedDict[tuple, tuple[datetime, datetime | None, _PreparedPayload]] = OrderedDict()
_HOST_USAGE_CACHE_MAX = 4


def _file_stat_token(path: Path) -> tuple[int, int, int, int] | None:
    try:
        st = os.stat(path)
    except OSError:
        return None
    return (st.st_ino, st.st_ctime_ns, st.st_mtime_ns, st.st_size)


def _resolve_sqlite_file(db_helper) -> Path | None:
    raw = getattr(db_helper, "db_path", None)
    if not isinstance(raw, (str, Path)):
        return None
    text = str(raw).strip()
    if not text or text == ":memory:" or text.startswith("file:"):
        return None
    path = Path(text)
    if not path.is_file():
        return None
    return path


def _db_file_fingerprint(path: Path) -> tuple | None:
    db_stat = _file_stat_token(path)
    if db_stat is None:
        return None
    wal_stat = _file_stat_token(Path(str(path) + "-wal"))
    return (db_stat, wal_stat)


def _unavailable(reason):
    return {"available": False, "installed": True, "display_name": "AstrBot 全部会话",
            "reason": reason, "counted_in_private_companion_budget": False}


def _bucket(row):
    values = dict(row)
    calls = int(values.get("calls") or 0)
    unknown = int(values.get("unconfirmed_calls") or 0)
    measured = calls == 0 or unknown < calls
    other = int(values.get("input_other") or 0)
    cached = int(values.get("input_cached") or 0)
    output = int(values.get("output_tokens") or 0)
    samples = int(values.get("latency_samples") or 0)
    return {
        "calls": calls, "tokens": other + cached + output if measured else None,
        "input_tokens": other + cached if measured else None,
        "output_tokens": output if measured else None,
        "reported_tokens": other + cached + output if measured else None,
        "estimated_tokens": 0, "unconfirmed_calls": unknown,
        "usage_reported_calls": calls - unknown, "failures": int(values.get("failures") or 0),
        "cached_input_tokens": cached if cached > 0 else None,
        "cache_creation_tokens": None, "cache_input_tokens": 0,
        "cache_reported_calls": 0, "cache_telemetry_calls": int(values.get("cache_samples") or 0),
        # ProviderStat does not retain whether a zero cache count was reported.
        "cache_hit_reported": False, "cost_microusd": None,
        "latency_samples": samples,
        "avg_latency_ms": round(float(values.get("elapsed_ms") or 0) / samples) if samples else None,
    }


def _coerce_utc_datetime(value):
    if value is None:
        return None
    if isinstance(value, str):
        try:
            value = _dt.datetime.fromisoformat(value)
        except ValueError:
            return None
    if isinstance(value, _dt.datetime):
        return value
    return None


def _build_usage_subquery(provider_stat, chat_request_stat, existing_tables):
    from sqlalchemy import case, func, literal, select, union_all

    branches = []
    if chat_request_stat is not None and (
        existing_tables is None or "chat_request_stats" in existing_tables
    ):
        duration_known = chat_request_stat.duration > 0
        branches.append(
            select(
                chat_request_stat.id.label("row_id"),
                literal(1).label("source_rank"),
                chat_request_stat.created_at.label("created_at"),
                chat_request_stat.provider_id.label("provider_id"),
                chat_request_stat.provider_model.label("provider_model"),
                chat_request_stat.status.label("status"),
                func.coalesce(chat_request_stat.token_input_other, 0).label("token_input_other"),
                func.coalesce(chat_request_stat.token_input_cached, 0).label("token_input_cached"),
                func.coalesce(chat_request_stat.token_output, 0).label("token_output"),
                case((duration_known, 1), else_=0).label("latency_known"),
                case((duration_known, chat_request_stat.duration * 1000.0), else_=0.0).label("elapsed_ms"),
            )
        )
    if provider_stat is not None and (
        existing_tables is None or "provider_stats" in existing_tables
    ):
        duration_known = (provider_stat.start_time > 0) & (
            provider_stat.end_time >= provider_stat.start_time
        )
        branches.append(
            select(
                provider_stat.id.label("row_id"),
                literal(0).label("source_rank"),
                provider_stat.created_at.label("created_at"),
                provider_stat.provider_id.label("provider_id"),
                provider_stat.provider_model.label("provider_model"),
                provider_stat.status.label("status"),
                func.coalesce(provider_stat.token_input_other, 0).label("token_input_other"),
                func.coalesce(provider_stat.token_input_cached, 0).label("token_input_cached"),
                func.coalesce(provider_stat.token_output, 0).label("token_output"),
                case((duration_known, 1), else_=0).label("latency_known"),
                case(
                    (duration_known, (provider_stat.end_time - provider_stat.start_time) * 1000.0),
                    else_=0.0,
                ).label("elapsed_ms"),
            ).where(provider_stat.agent_type == "internal")
        )
    if not branches:
        return None
    if len(branches) == 1:
        return branches[0].subquery("host_chat_usage")
    return union_all(*branches).subquery("host_chat_usage")


async def read_astrbot_token_usage(controller, *, now=None):
    """Use the host DB API; select only counters, never conversation content."""
    context = getattr(controller, "context", None)
    getter = getattr(context, "get_db", None)
    if not callable(getter):
        return _unavailable("当前宿主未提供全局用量数据库接口。")
    try:
        from sqlalchemy import case, func, select, text
        from .astrbot_compat import host_usage_models

        provider_stat, chat_request_stat = host_usage_models()
        if provider_stat is None and chat_request_stat is None:
            raise ImportError("no compatible host usage models available")

        explicit_now = now is not None
        now = now or datetime.now().astimezone()
        if now.tzinfo is None:
            now = now.astimezone()
        db_helper = getter()
        tz_offset_seconds = int(now.utcoffset().total_seconds())
        db_file = None if explicit_now else _resolve_sqlite_file(db_helper)
        file_fp_before = _db_file_fingerprint(db_file) if db_file is not None else None
        cache_key = (
            (str(db_file), now.date().isoformat(), tz_offset_seconds, file_fp_before)
            if (db_file is not None and file_fp_before is not None)
            else None
        )
        end = now.astimezone(timezone.utc).replace(tzinfo=None)
        if cache_key is not None:
            with _HOST_USAGE_CACHE_LOCK:
                cached = _HOST_USAGE_CACHE.get(cache_key)
                if cached is not None:
                    cached_at, next_stat_at, prepared = cached
                    if cached_at <= end and (next_stat_at is None or end < next_stat_at):
                        _HOST_USAGE_CACHE.move_to_end(cache_key)
                        cloned = prepared.clone()
                        cloned["updated_at"] = now.isoformat()
                        return cloned
        start = (now.replace(hour=0, minute=0, second=0, microsecond=0)
                 - timedelta(days=365)).astimezone(timezone.utc).replace(tzinfo=None)
        offset = f"{tz_offset_seconds} seconds"
        next_stat_at = None
        async with db_helper.get_db() as session:
            try:
                table_rows = (await session.execute(
                    text(
                        "SELECT name FROM sqlite_master WHERE type = 'table' "
                        "AND name IN ('provider_stats', 'chat_request_stats')"
                    )
                )).scalars().all()
                existing_tables = set(table_rows)
            except Exception:
                existing_tables = None
            usage = _build_usage_subquery(provider_stat, chat_request_stat, existing_tables)
            if usage is None:
                totals = _bucket({})
                providers = ()
                days = ()
                day_providers = ()
                hours = ()
                recent = ()
            else:
                day = func.strftime("%Y-%m-%d", usage.c.created_at, offset)
                hour = func.strftime("%Y-%m-%dT%H", usage.c.created_at, offset)
                token_count = (usage.c.token_input_other + usage.c.token_input_cached
                               + usage.c.token_output)
                counters = [func.count().label("calls"),
                    func.sum(usage.c.token_input_other).label("input_other"),
                    func.sum(usage.c.token_input_cached).label("input_cached"),
                    func.sum(usage.c.token_output).label("output_tokens"),
                    func.sum(case((token_count == 0, 1), else_=0)).label("unconfirmed_calls"),
                    func.sum(case((usage.c.status == "error", 1), else_=0)).label("failures"),
                    func.sum(case((usage.c.token_input_cached > 0, 1), else_=0)).label("cache_samples"),
                    func.sum(usage.c.latency_known).label("latency_samples"),
                    func.sum(usage.c.elapsed_ms).label("elapsed_ms")]
                conditions = (usage.c.created_at <= end,)
                totals = _bucket((await session.execute(select(*counters).where(*conditions))).mappings().one())
                providers = (await session.execute(select(usage.c.provider_id.label("key"), *counters)
                    .where(*conditions).group_by(usage.c.provider_id)
                    .order_by(func.sum(token_count).desc(), usage.c.provider_id).limit(32))).mappings().all()
                days = (await session.execute(select(day.label("key"), *counters)
                    .where(*conditions, usage.c.created_at >= start)
                    .group_by(day).order_by(day))).mappings().all()
                day_providers = (await session.execute(select(day.label("day"),
                    usage.c.provider_id.label("key"), *counters)
                    .where(*conditions, usage.c.created_at >= start)
                    .group_by(day, usage.c.provider_id)
                    .order_by(day, func.sum(token_count).desc()))).mappings().all()
                hours = (await session.execute(select(hour.label("key"), *counters)
                    .where(*conditions, usage.c.created_at >= start)
                    .group_by(hour).order_by(hour.desc()).limit(72))).mappings().all()
                recent = (await session.execute(select(
                    usage.c.row_id, usage.c.source_rank, usage.c.created_at,
                    usage.c.provider_id, usage.c.provider_model, usage.c.status,
                    usage.c.token_input_other, usage.c.token_input_cached, usage.c.token_output,
                    usage.c.latency_known, usage.c.elapsed_ms)
                    .where(*conditions)
                    .order_by(usage.c.created_at.desc(), usage.c.source_rank.desc(), usage.c.row_id.desc())
                    .limit(80))).mappings().all()
                if cache_key is not None:
                    raw_next = (await session.execute(select(func.min(usage.c.created_at))
                        .where(usage.c.created_at > end))).scalar_one()
                    next_stat_at = _coerce_utc_datetime(raw_next)
                    if next_stat_at is not None and next_stat_at.tzinfo is not None:
                        next_stat_at = next_stat_at.astimezone(timezone.utc).replace(tzinfo=None)

        by_day = {}
        for item in days:
            bucket = _bucket(item)
            by_day[item["key"]] = {"key": item["key"], "day": item["key"], **bucket,
                "providers": [], "tasks": [{"key": "conversation.reply", **bucket}]}
        for item in day_providers:
            target = by_day[item["day"]]["providers"]
            if len(target) < 32:
                target.append({"key": item["key"] or "未知 Provider", **_bucket(item)})
        recent_rows = []
        for item in recent:
            created = _coerce_utc_datetime(item["created_at"]) or end
            if created.tzinfo is None:
                created = created.replace(tzinfo=timezone.utc)
            in_other = int(item["token_input_other"] or 0)
            in_cached = int(item["token_input_cached"] or 0)
            out_tok = int(item["token_output"] or 0)
            bucket = _bucket({"calls": 1,
                "input_other": in_other, "input_cached": in_cached,
                "output_tokens": out_tok,
                "unconfirmed_calls": int(not (in_other + in_cached + out_tok)),
                "latency_samples": int(item["latency_known"] or 0),
                "elapsed_ms": float(item["elapsed_ms"] or 0.0)})
            recent_rows.append({**bucket, "at": created.astimezone(now.tzinfo).isoformat(timespec="seconds"),
                "kind": "conversation.reply", "provider": item["provider_id"] or "未知 Provider",
                "model": item["provider_model"] or "", "latency_ms": bucket["avg_latency_ms"],
                "state": {"error": "discarded", "aborted": "unknown"}.get(item["status"], "generated"),
                "failure": "provider_request_failed" if item["status"] == "error" else None,
                "cache_hit_rate": None,
                "usage_availability": "reported" if bucket["tokens"] is not None else "unavailable"})
        daily = list(by_day.values())
        result = {"available": True, "installed": True, "display_name": "AstrBot 全部会话",
            "source": "astrbot.provider_stats", "counted_in_private_companion_budget": False,
            "updated_at": now.isoformat(), "totals": totals, "daily": daily, "history": daily,
            "by_provider": [{"key": item["key"] or "未知 Provider", **_bucket(item)} for item in providers],
            "by_task": [{"key": "conversation.reply", **totals}], "recent": recent_rows,
            "hourly": [{"key": item["key"], "day": item["key"][:10], "hour": item["key"][11:13],
                        **_bucket(item)} for item in reversed(hours)],
            "note": "按核心回复轮次汇总，包含工具续轮；缓存命中率与费用未提供。"}
        if cache_key is not None and _db_file_fingerprint(db_file) == file_fp_before:
            prepared = _PreparedPayload(result)
            with _HOST_USAGE_CACHE_LOCK:
                if cache_key in _HOST_USAGE_CACHE:
                    _HOST_USAGE_CACHE.move_to_end(cache_key)
                _HOST_USAGE_CACHE[cache_key] = (end, next_stat_at, prepared)
                while len(_HOST_USAGE_CACHE) > _HOST_USAGE_CACHE_MAX:
                    _HOST_USAGE_CACHE.popitem(last=False)
        return result
    except (ImportError, AttributeError):
        return _unavailable("当前 AstrBot 版本未提供兼容的核心回复用量记录。")
    except Exception:
        return _unavailable("AstrBot 全局用量读取失败，请稍后重新读取。")
