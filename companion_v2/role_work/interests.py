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


def _key(kind, name):
    return (kind, name.casefold()) if kind == "topic" else (kind, name)


@dataclass(frozen=True)
class Interest:
    kind: str
    name: str
    weight: float
    last_evidence: datetime
    evidence_count: int
    state: str

    def at(self, now):
        age = max(now - self.last_evidence, timedelta())
        return replace(self, weight=self.weight * 0.9 ** (age / WEEK),
                       state="fading" if age >= timedelta(days=30) else self.state)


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
            items[_key(item.kind, item.name)] = item
        return tuple(tuple(seed) for seed in saved["seeds"]), items

    def _seeds(self, context):
        target = self.settings.role_target(target_for(context))
        snapshot = self.settings.read(target, (SEED_FIELD,))
        return parse_interest_seeds(snapshot.fields[SEED_FIELD_ID].value)

    def _update(self, context, at, evidence):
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
                prior = items.get(seed)
                if prior is None:
                    items[seed] = Interest(seed[0], name, 0.6, at, 0, "active")
                else:
                    seeded_at = max(prior.last_evidence, at)
                    items[seed] = replace(prior, state="active", last_evidence=seeded_at,
                                          weight=max(0.6, prior.at(seeded_at).weight))
            for identity, (name, weight) in evidence.items():
                prior = items.get(identity)
                if prior is None:
                    items[identity] = Interest(identity[0], name, weight, at, 1, "trial")
                    continue
                count = prior.evidence_count + 1
                evidence_at = max(prior.last_evidence, at)
                items[identity] = replace(prior, weight=max(prior.at(evidence_at).weight, weight),
                                          last_evidence=evidence_at, evidence_count=count,
                                          state="active" if count >= 3 else prior.state)
            if len(items) > MAX_INTERESTS:
                strongest = sorted(items.values(), key=lambda item: (item.at(at).weight, item.last_evidence),
                                   reverse=True)[:MAX_INTERESTS]
                items = {_key(item.kind, item.name): item for item in strongest}
            payload = encode({"seeds": seeds, "items": list(items.values())})
            connection.execute("""INSERT INTO runtime_metadata (key, value) VALUES (?, ?)
                ON CONFLICT(key) DO UPDATE SET value = excluded.value""", (key, payload))
        return items

    def list(self, context, at):
        items = self._update(context, at, {})
        return sorted((item.at(at) for item in items.values()),
                      key=lambda item: (item.weight, item.last_evidence), reverse=True)

    def apply_reaction(self, context, verdict, *, uploader, at):
        self._update(context, at, _reaction_evidence(verdict, uploader))

    def capture(self, context, at):
        recent = [[item.kind, item.name] for item in self.list(context, at) if item.state != "fading"][:CONTEXT_LIMIT]
        return {"owner": digest(role_owner(context)), "items": recent} if recent else None

    def context_block(self, context, at):
        return interest_block(self.capture(context, at), context)
