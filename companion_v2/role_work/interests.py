"""The selected role's own interests, shared across its conversations."""

from dataclasses import dataclass, replace
from datetime import datetime, timedelta
import json

from companion_v2.execution.models import TaskError, digest, encode, encode_prompt
from companion_v2.role_work.life.configuration import (
    MAX_INTERESTS, MAX_INTEREST_NAME, SEED_FIELD_ID, LifeConfigurationOwner,
    configuration_fields, parse_interest_seeds, target_for,
)
from companion_v2.role_work.state.ownership import role_owner

SEED_FIELD = next(field for field in configuration_fields() if field.field_id == SEED_FIELD_ID)
WEEK = timedelta(weeks=1)
CONTEXT_LIMIT = 6


def _key(kind, name, uploader_mid=None):
    if kind == "creator" and uploader_mid is not None:
        return kind, uploader_mid
    return (kind, name.casefold()) if kind == "topic" else (kind, name)


def _uploader_mid(value):
    if isinstance(value, str) and value.isascii() and value.isdecimal():
        try:
            value = int(value)
        except ValueError:
            return None
    return value if type(value) is int and value > 0 else None


@dataclass(frozen=True)
class Interest:
    kind: str
    name: str
    weight: float
    last_evidence: datetime
    evidence_count: int
    state: str
    uploader_mid: int | None = None
    ambiguous_creator: bool = False

    @property
    def key(self):
        return _key(self.kind, self.name, self.uploader_mid)

    def at(self, now):
        age = max(now - self.last_evidence, timedelta())
        return replace(self, weight=self.weight * 0.9 ** (age / WEEK),
                       state="fading" if age >= timedelta(days=30) else self.state)

    def with_history(self, prior):
        at = max(self.last_evidence, prior.last_evidence)
        count = self.evidence_count + prior.evidence_count
        active = count >= 3 or "active" in (self.state, prior.state)
        return replace(self, name=prior.name if self.kind == "topic" else self.name,
                       uploader_mid=self.uploader_mid or prior.uploader_mid,
                       ambiguous_creator=self.ambiguous_creator or prior.ambiguous_creator,
                       weight=max(self.at(at).weight, prior.at(at).weight), last_evidence=at,
                       evidence_count=count, state="active" if active else self.state)


def _record_interest(items, signal):
    key = signal.key
    if signal.kind == "creator":
        named = _key("creator", signal.name)
        mids = {item.uploader_mid for item in items.values()
                if item.uploader_mid is not None and item.name == signal.name}
        if signal.uploader_mid is None:
            if len(mids) > 1:
                signal = replace(signal, ambiguous_creator=True)
            elif len(mids) == 1:
                key = _key("creator", signal.name, mids.pop())
        elif named in items and not items[named].ambiguous_creator and not (mids - {signal.uploader_mid}):
            # Later renames cannot disambiguate evidence collected under a shared name.
            signal = signal.with_history(items.pop(named))
    if key in items:
        signal = signal.with_history(items[key])
    items[signal.key] = signal


def _reaction_evidence(verdict, uploader):
    """One positive signal per topic/creator from this Reaction, regardless of actions."""
    signals = {}

    def add(kind, name, weight):
        if not isinstance(name, str) or type(weight) not in (int, float) or not 0 < weight <= 1:
            return
        name = " ".join(name.split())
        if 0 < len(name) <= MAX_INTEREST_NAME:
            key = _key(kind, name)
            label, previous = signals.get(key, (name, 0))
            signals[key] = label, max(previous, weight)

    topics = verdict.get("topics")
    if isinstance(topics, list):
        for topic in topics[:6]:
            if isinstance(topic, dict):
                add("topic", topic.get("name"), topic.get("weight"))
    add("creator", uploader, verdict.get("creator_weight"))
    return signals


def interest_block(snapshot, context):
    if snapshot is None:
        return ""
    if not isinstance(snapshot, dict) or snapshot.get("owner") != digest(role_owner(context)):
        raise TaskError("role_interests_invalid", "the Interest snapshot belongs to another role")
    entries = snapshot.get("items")
    if not isinstance(entries, list) or len(entries) > CONTEXT_LIMIT:
        raise TaskError("role_interests_invalid", "invalid Interest snapshot")
    labels = []
    for entry in entries:
        if (not isinstance(entry, list) or len(entry) != 2 or entry[0] not in ("topic", "creator")
                or not isinstance(entry[1], str) or not 0 < len(entry[1]) <= MAX_INTEREST_NAME):
            raise TaskError("role_interests_invalid", "invalid Interest in snapshot")
        labels.append({"话题" if entry[0] == "topic" else "创作者": entry[1]})
    return "【我最近的兴趣】\n" + encode_prompt(labels) if labels else ""


class RoleInterests:
    def __init__(self, runtime):
        self.runtime = runtime
        self.settings = LifeConfigurationOwner(runtime)

    def _read(self, key):
        row = self.runtime.read_one("SELECT value FROM runtime_metadata WHERE key = ?", (key,))
        if row is None:
            return (), {}
        saved = json.loads(row["value"])
        items = {}
        for fields in saved["items"]:
            fields["last_evidence"] = datetime.fromisoformat(fields["last_evidence"])
            item = Interest(**fields)
            items[item.key] = item
        return tuple(tuple(seed) for seed in saved["seeds"]), items

    def _seeds(self, context):
        target = self.settings.role_target(target_for(context))
        snapshot = self.settings.read(target, (SEED_FIELD,))
        return parse_interest_seeds(snapshot.fields[SEED_FIELD_ID].value)

    def _update(self, context, at, evidence, uploader_mid=None):
        key = "role.interests.v1:" + digest(role_owner(context))
        if not evidence:
            previous, items = self._read(key)
            if previous == self._seeds(context):
                return items

        with self.runtime.transaction() as connection:
            previous, items = self._read(key)
            seeds = self._seeds(context)
            # Remember the configured set even after eviction, so a read cannot revive a seed.
            configured = {_key(kind, name): name for kind, name in seeds}
            old = {_key(kind, name) for kind, name in previous}
            for removed in old - configured.keys():
                item = items.get(removed)
                if item and item.evidence_count == 0:
                    del items[removed]
            for seed, name in configured.items():
                if seed in old:
                    continue
                _record_interest(items, Interest(seed[0], name, 0.6, at, 0, "active"))
            for (kind, _), (name, weight) in evidence.items():
                mid = uploader_mid if kind == "creator" else None
                _record_interest(items, Interest(kind, name, weight, at, 1, "trial", mid))
            if len(items) > MAX_INTERESTS:
                strongest = sorted(items.values(), key=lambda item: (item.at(at).weight, item.last_evidence),
                                   reverse=True)[:MAX_INTERESTS]
                items = {item.key: item for item in strongest}
            payload = encode({"seeds": seeds, "items": list(items.values())})
            connection.execute("""INSERT INTO runtime_metadata (key, value) VALUES (?, ?)
                ON CONFLICT(key) DO UPDATE SET value = excluded.value""", (key, payload))
        return items

    def list(self, context, at):
        items = self._update(context, at, {})
        return sorted((item.at(at) for item in items.values()),
                      key=lambda item: (item.weight, item.last_evidence), reverse=True)

    def apply_reaction(self, context, verdict, *, uploader, at, uploader_mid=None):
        self._update(context, at, _reaction_evidence(verdict, uploader), _uploader_mid(uploader_mid))

    def capture(self, context, at):
        recent = [[item.kind, item.name] for item in self.list(context, at) if item.state != "fading"][:CONTEXT_LIMIT]
        return {"owner": digest(role_owner(context)), "items": recent} if recent else None

    def context_block(self, context, at):
        return interest_block(self.capture(context, at), context)
