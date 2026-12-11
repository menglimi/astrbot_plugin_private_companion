"""Zero-LLM sub-millisecond Embedding Semantic Prototype Router.

Pure domain module (zero host / AstrBot imports, zero new dependencies — uses
existing ``numpy`` when available with a pure-Python fallback).

Design lineage:
- Inspired conceptually by normalized route prototypes (MIT ``semantic-router``)
  and few-shot prototypical centroids (Apache-2.0 ``SetFit``), implemented from
  scratch as a minimal L2-normalized centroid matrix matcher.

Key invariants:
- One matrix-vector dot product (``C @ q_norm``) runs in ``< 0.3 ms`` for typical
  10–30 routes × 384–1536 dims.
- Strict Fail-Open safety gate: any similarity below ``tau`` (default ``0.62``),
  or any missing/invalid/zero/mismatched vector, returns ``matched=False`` and
  ``route=None`` rather than guessing.
- Never stores or falls back to hand-written keyword lexicons.
"""

from __future__ import annotations

import asyncio
from collections import OrderedDict
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass
import hashlib
import json
import math
from time import perf_counter
from typing import Any

try:
    import numpy as _np
except Exception:  # pragma: no cover - stdlib fallback when numpy is absent
    _np = None


DEFAULT_PROTOTYPE_THRESHOLD: float = 0.62
_DEFAULT_CACHE_SIZE: int = 32


@dataclass(frozen=True)
class PrototypeRoute:
    """One semantic intent prototype defined by natural-language anchor utterances."""

    name: str
    anchors: tuple[str, ...]
    threshold: float | None = None
    description: str = ""
    abstain_route: bool = False

    def __post_init__(self) -> None:
        if not isinstance(self.name, str) or not self.name.strip():
            raise ValueError("prototype route name must be a non-empty string")
        if not self.anchors or any(not isinstance(a, str) or not a.strip() for a in self.anchors):
            raise ValueError(f"prototype route {self.name!r} requires non-empty anchor utterances")
        if self.threshold is not None:
            if isinstance(self.threshold, bool) or not isinstance(self.threshold, (int, float)):
                raise ValueError("prototype threshold must be a float")
            if not math.isfinite(self.threshold) or not -1.0 <= float(self.threshold) <= 1.0:
                raise ValueError("prototype threshold must be finite and within [-1.0, 1.0]")


@dataclass(frozen=True)
class PrototypeMatch:
    """Result of one sub-millisecond centroid routing decision."""

    route: str | None
    score: float
    margin: float
    matched: bool
    elapsed_ms: float
    scores: dict[str, float]


def _extract_embedding_vector(item: Any) -> list[float] | None:
    """Normalize provider embedding item (list/ndarray/dict/object) to finite floats."""
    raw = item
    if isinstance(raw, Mapping):
        raw = raw.get("embedding", raw.get("vector", raw.get("values")))
    elif hasattr(raw, "embedding"):
        raw = getattr(raw, "embedding")
    if _np is not None and isinstance(raw, _np.ndarray):
        if raw.ndim != 1 or raw.size == 0:
            return None
        if not bool(_np.all(_np.isfinite(raw))):
            return None
        return raw.astype(_np.float32, copy=False).tolist()
    if not isinstance(raw, Sequence) or isinstance(raw, (str, bytes, bytearray)):
        return None
    if not raw:
        return None
    out: list[float] = []
    for val in raw:
        if isinstance(val, bool) or not isinstance(val, (int, float)):
            return None
        fval = float(val)
        if not math.isfinite(fval):
            return None
        out.append(fval)
    return out


def _normalize_vector_py(vec: Sequence[float]) -> list[float] | None:
    norm_sq = sum(v * v for v in vec)
    if not math.isfinite(norm_sq) or norm_sq <= 1e-12:
        return None
    inv = 1.0 / math.sqrt(norm_sq)
    return [v * inv for v in vec]


def _routes_digest(routes: Sequence[PrototypeRoute]) -> str:
    payload = [
        {
            "name": r.name,
            "anchors": list(r.anchors),
            "threshold": r.threshold,
            "abstain_route": r.abstain_route,
        }
        for r in routes
    ]
    encoded = json.dumps(payload, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()[:24]


class SemanticPrototypeRouter:
    """Normalized centroid router with strict Fail-Open safety threshold ``tau``."""

    def __init__(
        self,
        *,
        routes: Sequence[PrototypeRoute],
        centroids: Mapping[str, Sequence[float]],
        threshold: float = DEFAULT_PROTOTYPE_THRESHOLD,
        model_id: str = "",
        min_margin: float = 0.0,
    ) -> None:
        if isinstance(threshold, bool) or not isinstance(threshold, (int, float)) or not math.isfinite(threshold):
            raise ValueError("threshold must be a finite float")
        self.threshold = float(threshold)
        self.min_margin = max(0.0, float(min_margin))
        self.model_id = str(model_id or "")
        self.routes: tuple[PrototypeRoute, ...] = tuple(routes)
        self._route_names: list[str] = []
        self._route_thresholds: list[float] = []
        self._abstain_flags: list[bool] = []
        normalized_rows: list[list[float]] = []
        dims: int | None = None

        for spec in self.routes:
            raw_vec = centroids.get(spec.name)
            if raw_vec is None:
                continue
            extracted = _extract_embedding_vector(raw_vec)
            if extracted is None:
                continue
            normed = _normalize_vector_py(extracted)
            if normed is None:
                continue
            if dims is None:
                dims = len(normed)
            elif len(normed) != dims:
                raise ValueError(f"centroid dimension mismatch for route {spec.name!r}")
            self._route_names.append(spec.name)
            self._route_thresholds.append(
                self.threshold if spec.threshold is None else float(spec.threshold)
            )
            self._abstain_flags.append(bool(spec.abstain_route))
            normalized_rows.append(normed)

        self.dims: int = dims or 0
        self._centroids_py: tuple[tuple[float, ...], ...] = tuple(tuple(row) for row in normalized_rows)
        if _np is not None and normalized_rows:
            self._matrix = _np.asarray(normalized_rows, dtype=_np.float32)
        else:
            self._matrix = None

    @property
    def is_ready(self) -> bool:
        return self.dims > 0 and bool(self._route_names)

    @property
    def route_names(self) -> tuple[str, ...]:
        return tuple(self._route_names)

    @classmethod
    def from_anchor_vectors(
        cls,
        routes: Sequence[PrototypeRoute],
        anchor_vectors: Mapping[str, Sequence[Sequence[float]]],
        *,
        threshold: float = DEFAULT_PROTOTYPE_THRESHOLD,
        model_id: str = "",
        min_margin: float = 0.0,
    ) -> "SemanticPrototypeRouter":
        """Build normalized centroids by averaging unit-normalized anchor embeddings."""
        centroids: dict[str, list[float]] = {}
        for spec in routes:
            vectors = anchor_vectors.get(spec.name)
            if not vectors:
                continue
            unit_vecs: list[list[float]] = []
            for raw in vectors:
                extracted = _extract_embedding_vector(raw)
                if extracted is None:
                    continue
                unit = _normalize_vector_py(extracted)
                if unit is not None:
                    unit_vecs.append(unit)
            if not unit_vecs:
                continue
            dim = len(unit_vecs[0])
            if any(len(v) != dim for v in unit_vecs):
                raise ValueError(f"inconsistent anchor vector dims for route {spec.name!r}")
            if _np is not None:
                arr = _np.asarray(unit_vecs, dtype=_np.float32)
                mean_vec = arr.mean(axis=0)
                norm = float(_np.linalg.norm(mean_vec))
                if math.isfinite(norm) and norm > 1e-12:
                    centroids[spec.name] = (mean_vec / norm).tolist()
            else:
                acc = [0.0] * dim
                for v in unit_vecs:
                    for idx, val in enumerate(v):
                        acc[idx] += val
                normed = _normalize_vector_py([val / len(unit_vecs) for val in acc])
                if normed is not None:
                    centroids[spec.name] = normed
        return cls(
            routes=routes,
            centroids=centroids,
            threshold=threshold,
            model_id=model_id,
            min_margin=min_margin,
        )

    @classmethod
    async def build_from_embedder(
        cls,
        routes: Sequence[PrototypeRoute],
        embed_fn: Callable[[list[str]], Awaitable[Sequence[Any]]],
        *,
        threshold: float = DEFAULT_PROTOTYPE_THRESHOLD,
        model_id: str = "",
        min_margin: float = 0.0,
    ) -> "SemanticPrototypeRouter":
        """Embed all route anchors in a single batched call and compute centroids."""
        texts: list[str] = []
        slices: list[tuple[str, int, int]] = []
        for spec in routes:
            start = len(texts)
            texts.extend(spec.anchors)
            slices.append((spec.name, start, len(texts)))
        if not texts:
            return cls(routes=routes, centroids={}, threshold=threshold, model_id=model_id, min_margin=min_margin)
        raw_vectors = await embed_fn(texts)
        if not isinstance(raw_vectors, Sequence) or len(raw_vectors) != len(texts):
            return cls(routes=routes, centroids={}, threshold=threshold, model_id=model_id, min_margin=min_margin)
        grouped: dict[str, list[Any]] = {}
        for name, start, end in slices:
            grouped[name] = list(raw_vectors[start:end])
        return cls.from_anchor_vectors(
            routes,
            grouped,
            threshold=threshold,
            model_id=model_id,
            min_margin=min_margin,
        )

    def route_vector(
        self,
        query_vector: Any,
        *,
        threshold: float | None = None,
    ) -> PrototypeMatch:
        """Route one query embedding in ``< 0.3 ms`` with strict Fail-Open below ``tau``."""
        started = perf_counter()
        if not self.is_ready or query_vector is None:
            return PrototypeMatch(None, 0.0, 0.0, False, round((perf_counter() - started) * 1000.0, 4), {})

        if self._matrix is not None and _np is not None:
            try:
                q = _np.asarray(query_vector, dtype=_np.float32)
                if q.ndim != 1 or q.shape[0] != self.dims:
                    return PrototypeMatch(None, 0.0, 0.0, False, round((perf_counter() - started) * 1000.0, 4), {})
                norm = float(_np.linalg.norm(q))
                if not math.isfinite(norm) or norm <= 1e-12:
                    return PrototypeMatch(None, 0.0, 0.0, False, round((perf_counter() - started) * 1000.0, 4), {})
                sims_arr = self._matrix @ (q / norm)
                if not bool(_np.all(_np.isfinite(sims_arr))):
                    return PrototypeMatch(None, 0.0, 0.0, False, round((perf_counter() - started) * 1000.0, 4), {})
                sims = sims_arr.tolist()
            except Exception:
                return PrototypeMatch(None, 0.0, 0.0, False, round((perf_counter() - started) * 1000.0, 4), {})
        else:
            extracted = _extract_embedding_vector(query_vector)
            if extracted is None or len(extracted) != self.dims:
                return PrototypeMatch(None, 0.0, 0.0, False, round((perf_counter() - started) * 1000.0, 4), {})
            q_norm = _normalize_vector_py(extracted)
            if q_norm is None:
                return PrototypeMatch(None, 0.0, 0.0, False, round((perf_counter() - started) * 1000.0, 4), {})
            sims = [
                sum(a * b for a, b in zip(centroid, q_norm))
                for centroid in self._centroids_py
            ]

        best_idx = 0
        best_score = sims[0]
        second_score = -1.0
        for idx in range(1, len(sims)):
            val = sims[idx]
            if val > best_score:
                second_score = best_score
                best_score = val
                best_idx = idx
            elif val > second_score:
                second_score = val

        margin = best_score - second_score if len(sims) > 1 else best_score
        eff_threshold = self._route_thresholds[best_idx] if threshold is None else float(threshold)
        scores_map = {name: round(float(score), 4) for name, score in zip(self._route_names, sims)}
        elapsed_ms = round((perf_counter() - started) * 1000.0, 4)

        if self._abstain_flags[best_idx]:
            return PrototypeMatch(
                route=None,
                score=round(float(best_score), 4),
                margin=round(float(margin), 4),
                matched=False,
                elapsed_ms=elapsed_ms,
                scores=scores_map,
            )

        if best_score < eff_threshold or margin < self.min_margin:
            return PrototypeMatch(
                route=None,
                score=round(float(best_score), 4),
                margin=round(float(margin), 4),
                matched=False,
                elapsed_ms=elapsed_ms,
                scores=scores_map,
            )

        return PrototypeMatch(
            route=self._route_names[best_idx],
            score=round(float(best_score), 4),
            margin=round(float(margin), 4),
            matched=True,
            elapsed_ms=elapsed_ms,
            scores=scores_map,
        )

    def top_k_vectors(
        self,
        query_vector: Any,
        *,
        k: int = 2,
        threshold: float | None = None,
    ) -> list[tuple[str, float]]:
        """Return up to ``k`` non-abstain routes clearing ``threshold``, sorted descending."""
        match = self.route_vector(query_vector, threshold=threshold)
        eff_threshold = self.threshold if threshold is None else float(threshold)
        abstain = {name for name, flag in zip(self._route_names, self._abstain_flags) if flag}
        ranked = [
            (name, score)
            for name, score in match.scores.items()
            if name not in abstain and score >= eff_threshold
        ]
        ranked.sort(key=lambda pair: (-pair[1], pair[0]))
        return ranked[: max(0, int(k))]


class PrototypeRouterCache:
    """Bounded LRU cache for built ``SemanticPrototypeRouter`` instances per embedding model."""

    def __init__(self, *, max_entries: int = _DEFAULT_CACHE_SIZE) -> None:
        self._max_entries = max(4, int(max_entries))
        self._entries: OrderedDict[tuple[str, str, float, float], SemanticPrototypeRouter] = OrderedDict()
        self._builds: dict[tuple[str, str, float, float], asyncio.Task[SemanticPrototypeRouter]] = {}

    async def get_or_build(
        self,
        *,
        model_id: str,
        routes: Sequence[PrototypeRoute],
        embed_fn: Callable[[list[str]], Awaitable[Sequence[Any]]],
        threshold: float = DEFAULT_PROTOTYPE_THRESHOLD,
        min_margin: float = 0.0,
    ) -> SemanticPrototypeRouter:
        key = (str(model_id or ""), _routes_digest(routes), threshold, min_margin)
        cached = self._entries.get(key)
        if cached is not None:
            self._entries.move_to_end(key)
            return cached
        task = self._builds.get(key)
        if task is None:
            async def build() -> SemanticPrototypeRouter:
                router = await SemanticPrototypeRouter.build_from_embedder(
                    routes,
                    embed_fn,
                    threshold=threshold,
                    model_id=model_id,
                    min_margin=min_margin,
                )
                if router.is_ready:
                    self._entries[key] = router
                    while len(self._entries) > self._max_entries:
                        self._entries.popitem(last=False)
                return router

            def finish(completed: asyncio.Task[SemanticPrototypeRouter]) -> None:
                if self._builds.get(key) is completed:
                    self._builds.pop(key)
                if not completed.cancelled():
                    completed.exception()

            task = asyncio.create_task(build(), name="companion-prototype-router-build")
            self._builds[key] = task
            task.add_done_callback(finish)
        # A completed reply can cancel its picker while other replies still need the shared build.
        return await asyncio.shield(task)

    def clear(self) -> None:
        self._entries.clear()

    async def cancel_pending(self) -> None:
        tasks = tuple(self._builds.values())
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)


# ---- Built-in Natural-Sentence Prototype Route Banks -----------------------
# Each route uses full descriptive sentences (never keyword lists) so embedding
# models capture negation, subject targeting, and conversational nuance.

OFFLINE_WAKE_URGENCY_ROUTES: tuple[PrototypeRoute, ...] = (
    PrototypeRoute(
        name="urgent",
        anchors=(
            "我现在遇到很紧急的事情，需要你马上醒来帮我处理一下。",
            "我这边突发状况非常不舒服，拜托快点回我一条消息。",
            "别睡了快醒醒，有件特别重要的急事必须立刻告诉你。",
            "我现在很害怕也很慌张，能不能马上出来陪我说两句话。",
        ),
        description="Urgent real-world request or explicit wakeup plea",
    ),
    PrototypeRoute(
        name="quiet_respect",
        anchors=(
            "你先继续好好睡觉吧，不用管我，今晚别回复这条消息。",
            "我只是随手留个言，你不用醒来也不用理我，安心休息。",
            "别起来回话了，安静继续睡吧，明天白天有空再聊。",
            "不用回复我啦，现在先保持安静好好休息最重要。",
        ),
        description="User explicitly asks the companion to stay asleep/quiet",
    ),
    PrototypeRoute(
        name="normal",
        abstain_route=True,
        anchors=(
            "今天路过奶茶店急着买一杯热奶茶，结果排了半天队。",
            "刚才我妈叫我别说话认真吃饭，其实根本不是在说你。",
            "白天分享一点日常琐事，并没有什么着急需要叫醒你的事。",
            "刚看完一部很有意思的电影，随便发条消息记录一下心情。",
        ),
        description="Ordinary chat, colloquial idioms, or third-party quotes",
    ),
)

OFFLINE_PRIVATE_CLOSING_ROUTES: tuple[PrototypeRoute, ...] = (
    PrototypeRoute(
        name="closing",
        anchors=(
            "好啦今天聊到这里吧，你也早点休息，晚安好梦。",
            "嗯嗯明白啦，我先去睡觉了，明天有空再接着聊，拜拜。",
            "谢谢你陪我聊这么久，你也早点睡吧，先不打扰你了。",
            "好的收到啦，我这就关灯上床休息，晚安啦。",
        ),
        description="Pure closing / farewell without follow-up questions",
    ),
    PrototypeRoute(
        name="playful_goodnight",
        anchors=(
            "快去睡觉吧小懒虫哈哈，再熬夜明天又要起不来啦。",
            "嘴上说着晚安其实还不想睡对不对，快盖好被子吧。",
            "好啦好啦催你去睡了，梦里见咯哈哈。",
            "再不睡我就要监督你啦，快去躺平吧。",
        ),
        description="Playful teasing goodnight that welcomes one light reply",
    ),
    PrototypeRoute(
        name="continue",
        abstain_route=True,
        anchors=(
            "晚安之前对了顺便问一下，明天早上咱们几点出发比较合适？",
            "刚才那件事我还有个新想法想继续跟你仔细讨论一下。",
            "先别睡，我刚想到一个很好玩的话题一定要跟你说说。",
            "顺便帮我查一下明天的天气和行程安排好不好？",
        ),
        description="Substantive follow-up question or ongoing topic",
    ),
)

OFFLINE_AFFECT_CUE_ROUTES: tuple[PrototypeRoute, ...] = (
    PrototypeRoute(
        name="apology",
        anchors=(
            "真的很对不起，刚才是我语气太冲说重了，希望你能原谅我。",
            "抱歉刚刚是我太着急误会你了，真心向你赔个不是。",
            "是我做得不对惹你难过了，真诚地跟你说声对不起。",
            "刚才态度不好是我的错，别生我的气了好不好。",
        ),
        description="Sincere companion-directed apology",
    ),
    PrototypeRoute(
        name="comfort",
        anchors=(
            "抱抱你摸摸头，别难过也别委屈了，我会一直陪在你身边的。",
            "辛苦你啦受委屈了，没事的慢慢来，我就在这里听你倾诉。",
            "不要伤心啦，给你顺顺毛哄哄你，一切都会慢慢好起来的。",
            "别自己一个人扛着了，过来抱一下，我会一直陪着你。",
        ),
        description="Warm comforting / coaxing directed at the companion",
    ),
    PrototypeRoute(
        name="warm_affection",
        anchors=(
            "有你在真好，每次跟你聊天都觉得特别安心又温暖。",
            "今天好想你呀，一直惦记着你，最喜欢跟你分享生活里的点滴。",
            "谢谢你总是这么贴心懂我，幸好有你一直陪在我身边。",
            "跟你待在一起总觉得很踏实开心，真的很喜欢你。",
        ),
        description="Warm affection or gratitude toward the companion",
    ),
    PrototypeRoute(
        name="playful_banter",
        anchors=(
            "哈哈哈你也太逗了吧，笑死我了今天这波操作绝了。",
            "嘿嘿开个玩笑逗逗你嘛，别这么较真呀一起来玩梗。",
            "哇塞这也太好笑了吧，跟你互相调侃真的超级开心。",
            "哈哈别装严肃啦，看你这样我就忍不住想打趣两句。",
        ),
        description="Lighthearted playful banter and teasing",
    ),
    PrototypeRoute(
        name="avoidant_cool",
        anchors=(
            "算了吧没什么好聊的，我现在不想跟你继续说话了。",
            "随你怎么想吧，懒得再多解释了，以后别再提这件事。",
            "嗯，行吧，我不想继续这个话题了，先这样分开待会儿。",
            "没什么好说的，我现在只想一个人静静不想搭理你。",
        ),
        description="Explicit emotional withdrawal or cold dismissal",
    ),
    PrototypeRoute(
        name="hurt_directed",
        anchors=(
            "你真的太烦人了，我现在很讨厌你，别再跟我说话了。",
            "被你气死了，你怎么总是这么没用，离我远点别烦我。",
            "我受够你了，闭嘴别再打扰我，我现在不想理你。",
            "你说话真的让我很不舒服，别再管我的事了。",
        ),
        description="Direct hostility or hurtful phrasing aimed at the companion",
    ),
    PrototypeRoute(
        name="neutral",
        abstain_route=True,
        anchors=(
            "不好意思打扰问一下，这道数学题或者代码逻辑应该怎么解决？",
            "今天去试了那家新开的餐厅，结果发现菜品一点都不好吃。",
            "今天上班老板提的需求实在太让人头疼了，同事也都觉得很累。",
            "中午吃什么都可以随便吧，你帮我随便挑一个附近的就行。",
        ),
        description="Neutral inquiries, negated food comments, casual choices, or third-party venting",
    ),
)

REACTION_EMOTION_ROUTES: tuple[PrototypeRoute, ...] = (
    PrototypeRoute(
        name="开心喜悦",
        anchors=(
            "今天发生了一件超级让人开心高兴、值得欢呼庆祝的好事情。",
            "心情特别愉快兴奋，忍不住露出灿烂的笑容鼓掌叫好。",
            "感觉太棒太幸福了，满心都是轻松雀跃的喜悦感。",
        ),
    ),
    PrototypeRoute(
        name="安慰陪伴",
        anchors=(
            "温柔地抱抱对方摸摸头，轻声安慰陪伴并鼓励对方振作起来。",
            "心疼对方的辛苦和委屈，想要安抚情绪告诉对方没关系有我在。",
            "给对方加油打气、温柔哄一哄，陪伴渡过难熬的低谷。",
        ),
    ),
    PrototypeRoute(
        name="无语无奈",
        anchors=(
            "遇到离谱状况彻底无语扶额，只好无奈地叹口气摊手沉默。",
            "真的服了完全说不出话来，心里满是哭笑不得的无奈感。",
            "对着眼前的尴尬局面无言以对，只能默默翻个白眼。",
        ),
    ),
    PrototypeRoute(
        name="害羞脸红",
        anchors=(
            "被突然夸奖或亲近后觉得很害羞腼腆，脸上忍不住泛红扭捏。",
            "有点不好意思地低下头躲闪视线，露出羞涩可爱的小表情。",
            "心里小鹿乱撞红着脸不好意思直视对方。",
        ),
    ),
    PrototypeRoute(
        name="难过委屈",
        anchors=(
            "心里感到非常难过伤心、情绪低落委屈，眼眶发酸想要哭出来。",
            "遇到受挫和不顺心的事觉得一点也不开心，整个人失落沮丧。",
            "委屈巴巴地垂下头，心情沉重难受想找人倾诉。",
        ),
    ),
    PrototypeRoute(
        name="惊讶意外",
        anchors=(
            "听到完全意料之外的消息感到十分惊讶震惊，瞪大眼睛不敢相信。",
            "突然发生出乎意料的反转让人大吃一惊，愣在原地反应不过来。",
            "哇居然还有这种操作，真是让人意外又震撼。",
        ),
    ),
    PrototypeRoute(
        name="生气恼火",
        anchors=(
            "对无理冒犯的行为感到非常生气恼火、气愤发火难以忍受。",
            "情绪彻底被点燃变得愤怒不满，气鼓鼓地想要反驳。",
            "心里憋着一团火气觉得特别气人，板起脸表示强烈抗议。",
        ),
    ),
    PrototypeRoute(
        name="吐槽接梗",
        anchors=(
            "带着幽默调侃的语气吐槽接梗，半开玩笑地表达轻松嫌弃。",
            "顺着搞笑的段子玩梗互动，用俏皮吐槽把气氛逗乐。",
            "用机智风趣的吐槽回应离谱细节，轻松愉快地互相打趣。",
        ),
    ),
    PrototypeRoute(
        name="赞同回应",
        anchors=(
            "完全赞同认可对方的提议，干脆地点头答应表示收到可以。",
            "非常同意这个靠谱的想法，竖起大拇指给出肯定支持。",
            "爽快地回应没问题就这么办，表示全力配合赞成。",
        ),
    ),
    PrototypeRoute(
        name="拒绝摇头",
        anchors=(
            "明确摇头拒绝这个提议，坚决表示不要不行、才不要这样做。",
            "果断摆手婉拒并划清界限，态度清晰地表示不接受。",
            "毫不犹豫地回绝不合理的请求，转身离开不想参与。",
        ),
    ),
)


__all__ = [
    "DEFAULT_PROTOTYPE_THRESHOLD",
    "OFFLINE_AFFECT_CUE_ROUTES",
    "OFFLINE_PRIVATE_CLOSING_ROUTES",
    "OFFLINE_WAKE_URGENCY_ROUTES",
    "PrototypeMatch",
    "PrototypeRoute",
    "PrototypeRouterCache",
    "REACTION_EMOTION_ROUTES",
    "SemanticPrototypeRouter",
]
