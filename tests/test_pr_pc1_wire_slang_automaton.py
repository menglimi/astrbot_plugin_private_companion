"""Tests for PR-PC1: reaction emotion prototype router wiring, slang contrast/n-gram activation, and GroupSlangAutomaton."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from companion_v2.decision.prototype_router import REACTION_EMOTION_ROUTES
from companion_v2.expression import reaction_lexicon
from companion_v2.expression.reactions import ReactionLibrary
from companion_v2.expression.reaction_configuration import DEFAULTS as REACTION_DEFAULTS, ReactionSettings
from companion_v2.expression.semantic_service import SemanticService
from companion_v2.foundation.refs import ScopeKind, ScopeRef, SubjectKind, SubjectRef
from companion_v2.memory.group.slang import GroupSlang, GroupSlangAutomaton
from companion_v2.model_gateway.semantic_search import CatalogSearch
from companion_v2.storage.semantic import DEFAULTS, SemanticStore


NOW = datetime(2026, 12, 12, 12, 0, tzinfo=timezone.utc)


def _group_context(group_id: str = "g1", member_id: str = "u1"):
    scope = ScopeRef("inst", "onebot", ScopeKind.GROUP, group_id, "bot1", "acc1", group_id, member_id)
    role = SubjectRef("inst", SubjectKind.BOT, "role1")
    principal = SimpleNamespace(native_account_id=member_id)
    actor = SimpleNamespace(principal=principal)
    return SimpleNamespace(
        key=f"ctx:{group_id}:{member_id}",
        scope=scope,
        role_binding=SimpleNamespace(role=role),
        actor=actor,
    )


class _EmotionPort:
    def __init__(self, model_id: str = "embed-v1"):
        self.model_id = model_id
        self.embed_calls = 0

    def binding(self, provider_id, kind):
        if kind != "embedding":
            raise ValueError("unsupported kind")
        return self.model_id

    def inventory(self):
        return {"embedding": [self.model_id]}

    async def embed(self, provider_id, texts):
        self.embed_calls += 1
        vectors = []
        for text in texts:
            if any(token in text for token in ("安慰", "抱抱", "拍拍", "鼓励", "陪伴", "别太难过")):
                vectors.append([0.0, 1.0, 0.0])
            elif any(token in text for token in ("开心", "喜悦", "高兴", "欢呼", "哈哈")):
                vectors.append([1.0, 0.0, 0.0])
            else:
                vectors.append([0.0, 0.0, 1.0])
        return vectors


class ReactionEmotionRouterWiringTests(unittest.IsolatedAsyncioTestCase):
    def _build_service(self, root: Path, port: _EmotionPort):
        app = SimpleNamespace(
            runtime=SimpleNamespace(data_root=root, read_all=lambda *a, **kw: ()),
            memory=SimpleNamespace(),
            messages=SimpleNamespace(
                group_memory=SimpleNamespace(access=SimpleNamespace(check=lambda *a, **kw: None)),
                reply_images=SimpleNamespace(enabled=True),
            ),
            tasks=SimpleNamespace(authorize_context=lambda *a, **kw: SimpleNamespace(failure=None, unwrap=lambda: True)),
            proactive=SimpleNamespace(sources=None),
            now=lambda: NOW,
            gateway=None,
        )
        return SemanticService(app, port)

    async def test_resolve_reaction_emotion_router_builds_caches_and_invalidates_on_model_switch(self):
        with TemporaryDirectory() as tmp:
            port = _EmotionPort("embed-v1")
            service = self._build_service(Path(tmp), port)
            try:
                ctx = _group_context()
                r1 = await service.resolve_reaction_emotion_router(ctx)
                self.assertIsNotNone(r1)
                self.assertTrue(r1.is_ready)
                self.assertEqual(set(r1.route_names), {route.name for route in REACTION_EMOTION_ROUTES})
                calls_after_first = port.embed_calls

                r2 = await service.resolve_reaction_emotion_router(ctx)
                self.assertIs(r1, r2)
                self.assertEqual(port.embed_calls, calls_after_first)

                port.model_id = "embed-v2"
                r3 = await service.resolve_reaction_emotion_router(ctx)
                self.assertIsNotNone(r3)
                self.assertIsNot(r3, r1)
                self.assertEqual(r3.model_id, "embed-v2")
                self.assertGreater(port.embed_calls, calls_after_first)
            finally:
                await service.close()

    async def test_reactions_select_wires_scoped_router_without_global_default_router(self):
        self.assertIsNone(reaction_lexicon.get_default_reaction_router())
        with TemporaryDirectory() as tmp:
            port = _EmotionPort("embed-v1")
            service = self._build_service(Path(tmp), port)
            try:
                ctx = _group_context()
                owner = service.ensure_reaction_catalog(ctx)
                service.store.put(owner, "reaction", "hug-1", {"text": "抱抱"}, expected=0)
                captured_clusters = []
                real_search = CatalogSearch(service.store, service.gateway, lambda item, context: True)

                async def spy_search(*args, **kwargs):
                    res = await real_search.search(*args, **kwargs)
                    captured_clusters.extend(item["clusters"] for item in res["items"])
                    return res

                service.search = SimpleNamespace(search=spy_search)
                service.reaction_settings = lambda context: (ReactionSettings.from_values(REACTION_DEFAULTS), 1)
                service.reaction_preferences = SimpleNamespace(scores=lambda context: {})
                service.schedule_reaction_backfill = lambda context, settings=None: None
                lib = ReactionLibrary(service)

                accepted, result = await lib._select(
                    ctx,
                    "安慰",
                    validate=lambda item, current: True,
                    check=lambda current: None,
                    gate_checked=True,
                    use_softmax=False,
                )
                self.assertTrue(result["items"])
                self.assertEqual(result["items"][0]["id"], "hug-1")
                self.assertIn("安慰陪伴", result["items"][0]["clusters"])
                self.assertTrue(any("安慰陪伴" in cl for cl in captured_clusters))
                self.assertIsNone(reaction_lexicon.get_default_reaction_router())
            finally:
                await service.close()


class GroupSlangAutomatonTests(unittest.TestCase):
    def test_automaton_matches_overlapping_cjk_and_respects_ascii_boundaries(self):
        automaton = GroupSlangAutomaton([
            ("排练室断弦传说", {"id": "1"}),
            ("断弦", {"id": "2"}),
            ("gg", {"id": "3"}),
            ("cat", {"id": "4"}),
        ])
        hits = automaton.scan("大家又提起排练室断弦传说，真是gg了，category不算但 cat 算")
        ids = [item["id"] for _term, item in hits]
        self.assertIn("1", ids)
        self.assertIn("2", ids)
        self.assertIn("3", ids)
        self.assertEqual(ids.count("4"), 1)

    def test_automaton_nfkc_and_casefold(self):
        automaton = GroupSlangAutomaton([("ＡＢＣ梗", {"id": "k1"})])
        hits = automaton.scan("今天在说abc梗呢")
        self.assertEqual([item["id"] for _, item in hits], ["k1"])


class GroupSlangWiringTests(unittest.IsolatedAsyncioTestCase):
    def test_defaults_enable_contrast_statistical_ngrams_and_auto_context_match(self):
        self.assertIs(DEFAULTS["slang_contrast_filter_enabled"], True)
        self.assertIs(DEFAULTS["slang_statistical_ngrams_enabled"], True)
        self.assertIs(DEFAULTS["slang_auto_context_match_enabled"], True)

    def test_match_context_returns_bounded_live_validated_hits_with_ttl_invalidation(self):
        with TemporaryDirectory() as tmp:
            store = SemanticStore(Path(tmp))
            ctx = _group_context()
            owner = "group-owner-1"
            access = SimpleNamespace(
                check=lambda *a, **kw: None,
                _input_for_owner=lambda *a, **kw: None,
            )
            app = SimpleNamespace(messages=SimpleNamespace(group_memory=SimpleNamespace(access=access)))
            service = SimpleNamespace(
                app=app,
                store=store,
                gateway=SimpleNamespace(port=SimpleNamespace()),
                owner=lambda c: owner,
                check=lambda *a, **kw: None,
                validate_item=lambda item, c: bool(item.get("enabled")),
            )
            slang = GroupSlang(service)
            from companion_v2.memory.group.access import owner_key

            for idx in range(7):
                term = f"群专属暗号{idx}"
                slang.save(
                    ctx,
                    term,
                    f"释义{idx}",
                    f"用法{idx}",
                    [{"kind": "native_input", "id": f"e{idx}"}],
                    "conversation",
                    confidence=0.9,
                )

            matches = slang.match_context(
                ctx,
                ["刚才提到了群专属暗号0、群专属暗号1、群专属暗号2、群专属暗号3、群专属暗号4、群专属暗号5、群专属暗号6"],
                limit=5,
            )
            self.assertEqual(len(matches), 5)
            # Save a new term and confirm automaton cache was invalidated immediately.
            slang.save(
                ctx,
                "新出炉暗号",
                "刚刚约定的暗号",
                "群里接梗用",
                [{"kind": "native_input", "id": "e99"}],
                "conversation",
                confidence=0.95,
            )
            fresh = slang.match_context(ctx, ["有人提到新出炉暗号啦"], limit=5)
            self.assertEqual([m["term"] for m in fresh], ["新出炉暗号"])

            # Disable an item in store -> match_context live-checks and excludes it.
            with store.db() as db:
                db.execute("UPDATE items SET enabled=0 WHERE owner=? AND kind='slang' AND id=?", (owner, fresh[0]["id"]))
            after_disable = slang.match_context(ctx, ["有人提到新出炉暗号啦"], limit=5)
            self.assertEqual(after_disable, [])
            self.assertTrue(owner_key(ctx))
            store.close()

    async def test_observe_runs_contrast_filter_and_statistical_ngrams(self):
        with TemporaryDirectory() as tmp:
            store = SemanticStore(Path(tmp))
            ctx = _group_context()
            owner = "group-owner-observe"

            # Unquoted recurring phrases + universal everyday phrase
            messages = [
                "今天吃饭的时候又说起琴房断弦梗啦",
                "大家今天吃饭谈到琴房断弦梗笑惨了",
                "谁还记得琴房断弦梗和冬马琴谱梗",
                "冬马琴谱梗昨晚又在群里刷屏了",
                "对了暗号三连击今天怎么没人提",
                "暗号三连击早就成老梗了哈哈",
                "周末准备去公园散步晒太阳",
                "明天天气不错适合去买杯咖啡",
                "下午把书桌收拾整齐了",
            ]
            rows = []
            for idx, text in enumerate(messages):
                rows.append({
                    "rowid": idx + 1,
                    "batch_id": f"b{idx}",
                    "position": idx,
                    "event_json": f'{{"received_at": {1000 + idx}}}',
                    "context_json": "",
                    "text": text,
                })

            class _FakeRuntime:
                async def read_all_async(self, sql, params):
                    return rows

            class _FakeAccess:
                def check(self, context, action):
                    return None

                def input(self, context, ref):
                    return SimpleNamespace(payload=ref["text"]), None, None

                def _input_for_owner(self, grp_owner, ref):
                    return None

            class _FakeGroupCtx:
                def input_ref(self, row):
                    return {"id": row["batch_id"], "text": row["text"]}

            analyze_calls = []

            class _FakePort:
                async def analyze(self, provider, prompt, images=()):
                    analyze_calls.append(prompt)
                    if "仅凭常见公开语言知识判断" in prompt:
                        if "今天吃饭" in prompt:
                            return {"known": True, "meaning": "指当天日常进餐吃东西"}
                        return {"known": False, "meaning": ""}
                    if "仅依据下列本群发言样例推断目标词条" in prompt:
                        if "今天吃饭" in prompt:
                            return {"meaning": "指当天日常进餐吃东西", "usage": "日常用语", "confidence": 0.9}
                        return {"meaning": "本群排练时琴弦崩断的经典名场面梗", "usage": "群友互相打趣", "confidence": 0.92}
                    import json as _json
                    material = _json.loads(prompt.rsplit("样例：", 1)[1])
                    eat_idx = [ex["index"] for ex in material["examples"] if "今天吃饭" in ex["text"]]
                    jargon_idx = [ex["index"] for ex in material["examples"] if "琴房断弦梗" in ex["text"]]
                    return [
                        {
                            "term": "今天吃饭",
                            "meaning": "当天日常进餐吃东西",
                            "usage": "日常说法",
                            "confidence": 0.85,
                            "evidence": eat_idx[:2],
                        },
                        {
                            "term": "琴房断弦梗",
                            "meaning": "本群排练时琴弦崩断的经典名场面梗",
                            "usage": "群友互相打趣",
                            "confidence": 0.92,
                            "evidence": jargon_idx[:3],
                        },
                    ]

            from companion_v2.execution.models import TaskContext

            orig_restore = TaskContext.restore
            TaskContext.restore = classmethod(lambda cls, data: ctx)
            orig_json_loads = __import__("json").loads

            import companion_v2.memory.group.slang as slang_mod
            import companion_v2.conversation.native_observations as native_obs_mod

            orig_native_rows = native_obs_mod.input_rows_for_context
            native_obs_mod.input_rows_for_context = lambda runtime, context, limit=80: ()
            for r in rows:
                r["context_json"] = "{}"

            try:
                app = SimpleNamespace(
                    messages=SimpleNamespace(
                        group_memory=SimpleNamespace(
                            access=_FakeAccess(),
                            runtime=_FakeRuntime(),
                            messages=SimpleNamespace(group_context=_FakeGroupCtx()),
                        )
                    )
                )
                service = SimpleNamespace(
                    app=app,
                    store=store,
                    gateway=SimpleNamespace(port=_FakePort()),
                    owner=lambda c: owner,
                    check=lambda *a, **kw: None,
                    validate_item=lambda item, c: True,
                )
                slang = GroupSlang(service)
                await slang.observe(ctx, "b0")
            finally:
                TaskContext.restore = orig_restore
                native_obs_mod.input_rows_for_context = orig_native_rows
                del orig_json_loads, slang_mod

            saved_items = store.list(owner, "slang")
            saved_terms = [item["payload"]["term"] for item in saved_items]
            self.assertIn("琴房断弦梗", saved_terms)
            self.assertNotIn("今天吃饭", saved_terms)
            self.assertTrue(any("仅凭常见公开语言知识判断" in p for p in analyze_calls))
            store.close()

    def test_third_party_notices_acknowledges_maibot_clean_room(self):
        notices = Path(__file__).resolve().parents[1] / "THIRD_PARTY_NOTICES.md"
        body = notices.read_text(encoding="utf-8")
        self.assertIn("Mai-with-u/MaiBot", body)
        self.assertIn("GPL-3.0", body)
        self.assertIn("clean-room", body.lower())


class CoreReplyContextSlangInjectionTests(unittest.TestCase):
    def test_group_slang_matches_injects_into_zone_c_without_touching_stable_prompt(self):
        from astrbot_host.core_reply_context import build_core_reply_prompt

        ctx = _group_context()
        slang_stub = SimpleNamespace(
            match_context=lambda context, texts, limit=5: [
                {"term": "排练室断弦", "meaning": "排练时琴弦崩断的名场面", "usage": "打趣用"},
            ]
            if any("排练室断弦" in (t[1] if isinstance(t, tuple) else t) for t in texts)
            else []
        )
        messages = SimpleNamespace(
            group_context=SimpleNamespace(authorize=lambda *a, **kw: None),
            acquaintance=SimpleNamespace(card_contribution=lambda *a, **kw: None),
            group_network=SimpleNamespace(contribution=lambda *a, **kw: None),
            group_memory=SimpleNamespace(
                context=SimpleNamespace(
                    capture=lambda *a, **kw: None,
                    contributions=lambda *a, **kw: (),
                )
            ),
            memory_context=None,
            life_context=None,
            expression_style_context=None,
            role_state_context=None,
            cross_window_context=None,
            knowledge=None,
        )
        app = SimpleNamespace(
            runtime=None,
            messages=messages,
            tools=SimpleNamespace(
                semantic=SimpleNamespace(slang=slang_stub),
                group_participation=None,
            ),
            system_prompts=None,
            reply_settings=None,
        )
        plain_input = SimpleNamespace(event_id="e1", text="大家晚上好", group_message_text="大家晚上好")
        slang_input = SimpleNamespace(event_id="e2", text="又提排练室断弦哈哈", group_message_text="又提排练室断弦哈哈")

        p1 = build_core_reply_prompt(app, ctx, plain_input, at=NOW)
        p2 = build_core_reply_prompt(app, ctx, slang_input, at=NOW)

        self.assertEqual(p1.stable_instruction, p2.stable_instruction)
        self.assertNotIn("group_slang_matches", p1.sections)
        self.assertIn("group_slang_matches", p2.sections)
        slang_blocks = [b for b in p2.context_blocks if b.get("title") == "本群黑话自动命中参考"]
        self.assertEqual(len(slang_blocks), 1)
        self.assertEqual(slang_blocks[0]["materials"][0]["content"]["term"], "排练室断弦")
        self.assertNotIn("<group_slang_notes", p2.instruction)


if __name__ == "__main__":
    unittest.main()
