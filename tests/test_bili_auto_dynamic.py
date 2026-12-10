"""自己发一条 B 站动态：宁可不说，也不发空话。

动态是这套能力里唯一会长期留在公开主页、而且撤不回来的东西。所以这里几乎全部
用例都在钉「不该发」：开关、日额、间隔、素材没变、她自己说 skip、写闸门拒绝。
"""

from datetime import datetime, timedelta, timezone
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
import unittest

from astrbot_host.native_extensions.bili.runtime import BiliRuntime, _parse_dynamic_draft

NOW = datetime(2026, 12, 9, 12, 0, tzinfo=timezone.utc)
DAY = "2026-12-09"


class FakeHost:
    def __init__(self, *, ok=True, allowed=True):
        self.ok, self.allowed = ok, allowed
        self.sent, self.noted = [], []
        self.last_write_refusal = "" if allowed else "今日评论额度已用完"
        self.draft = '{"decision":"post","text":"船开走了，我还在码头。"}'

    def _screen_write(self, kind):
        return self.allowed

    def _note_write_result(self, kind, code):
        self.noted.append((kind, code))

    async def _post_dynamic_text(self, text):
        self.sent.append(text)
        return self.ok

    async def _summary_llm_call(self, prompt, *, system_prompt="", max_tokens=0):
        self.prompt = prompt
        return self.draft


class DynamicTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self._dir = TemporaryDirectory(prefix="bili-dynamic-")
        self.addCleanup(self._dir.cleanup)
        self.host = FakeHost()

    def runtime(self, **config):
        base = {"enabled": True, "enabled_write_actions": True,
                "auto_dynamic_enabled": True}
        base.update(config)
        runtime = BiliRuntime(NS(), base, self._dir.name, None)
        runtime._host = self.host
        return runtime

    def watch(self, runtime, *, bvid="BV1xx411c7mD", watched_at=NOW, review="看完有点安静"):
        runtime.records().record(
            bvid=bvid, title="夜航船", author="UP", duration_seconds=60,
            local_day=watched_at.astimezone().date().isoformat(), source="proactive",
            note="摘要", watched_at=watched_at,
            evaluation={"score": 8.0, "review": review, "mood": "平静"})

    async def test_she_posts_one_short_line(self):
        runtime = self.runtime()
        self.watch(runtime)
        result = await runtime.publish_dynamic(now=NOW)
        self.assertEqual(result["status"], "posted")
        self.assertEqual(self.host.sent, ["船开走了，我还在码头。"])
        self.assertEqual(runtime.records().dynamics_on_day(DAY), 1)

    async def test_the_second_one_the_same_day_never_happens(self):
        runtime = self.runtime()
        self.watch(runtime)
        await runtime.publish_dynamic(now=NOW)
        # 半小时后仍在同一个本地日；额度 1 已经用完
        again = await runtime.publish_dynamic(now=NOW + timedelta(minutes=30))
        self.assertEqual(again["status"], "daily_limit")
        self.assertEqual(len(self.host.sent), 1)

    async def test_the_interval_keeps_them_apart(self):
        runtime = self.runtime(auto_dynamic_daily_limit=3)
        self.watch(runtime)
        await runtime.publish_dynamic(now=NOW)
        soon = await runtime.publish_dynamic(now=NOW + timedelta(hours=1))
        self.assertEqual(soon["status"], "interval")
        self.assertEqual(soon["hours"], 4)

    async def test_the_switch_off_means_silence(self):
        runtime = self.runtime(auto_dynamic_enabled=False)
        self.watch(runtime)
        result = await runtime.publish_dynamic(now=NOW)
        self.assertEqual(result["status"], "switch_off")
        self.assertEqual(self.host.sent, [])

    async def test_zero_means_never(self):
        runtime = self.runtime(auto_dynamic_daily_limit=0)
        self.watch(runtime)
        self.assertEqual((await runtime.publish_dynamic(now=NOW))["status"], "limit_zero")
        self.assertEqual(self.host.sent, [])

    async def test_the_same_material_is_not_written_up_twice(self):
        runtime = self.runtime(auto_dynamic_daily_limit=3, auto_dynamic_min_interval_hours=1)
        self.watch(runtime)
        await runtime.publish_dynamic(now=NOW)
        # 素材没变：过了间隔也还是不发
        same = await runtime.publish_dynamic(now=NOW + timedelta(hours=2))
        self.assertEqual(same["status"], "no_new_material")
        self.assertEqual(len(self.host.sent), 1)

    async def test_new_material_makes_it_worth_another_look(self):
        runtime = self.runtime(auto_dynamic_daily_limit=3, auto_dynamic_min_interval_hours=1)
        self.watch(runtime)
        await runtime.publish_dynamic(now=NOW)
        self.watch(runtime, bvid="BV1yy411c7mE", watched_at=NOW + timedelta(hours=2),
                   review="后面那段音乐很好")
        self.host.draft = '{"decision":"post","text":"那段配乐还在耳朵里。"}'
        result = await runtime.publish_dynamic(now=NOW + timedelta(hours=3))
        self.assertEqual(result["status"], "posted")

    async def test_she_may_decide_not_to_say_anything(self):
        runtime = self.runtime()
        self.watch(runtime)
        self.host.draft = '{"decision":"skip","reason":"没什么想说的"}'
        result = await runtime.publish_dynamic(now=NOW)
        self.assertEqual(result["status"], "skipped")
        self.assertEqual(result["reason"], "没什么想说的")
        self.assertEqual(self.host.sent, [])

    async def test_an_unreadable_answer_is_treated_as_silence(self):
        runtime = self.runtime()
        self.watch(runtime)
        self.host.draft = "我不想发。"
        self.assertEqual((await runtime.publish_dynamic(now=NOW))["status"], "no_draft")
        self.assertEqual(self.host.sent, [])

    async def test_a_refused_write_gate_stops_it(self):
        self.host.allowed = False
        self.host.last_write_refusal = "今日评论额度已用完"
        runtime = self.runtime()
        self.watch(runtime)
        result = await runtime.publish_dynamic(now=NOW)
        self.assertEqual(result["status"], "refused")
        self.assertIn("额度", result["reason"])
        self.assertEqual(self.host.sent, [])

    async def test_a_failed_send_is_not_recorded(self):
        self.host.ok = False
        runtime = self.runtime()
        self.watch(runtime)
        result = await runtime.publish_dynamic(now=NOW)
        self.assertEqual(result["status"], "failed")
        self.assertEqual(runtime.records().dynamics_on_day(DAY), 0)

    async def test_a_long_draft_is_bounded(self):
        runtime = self.runtime()
        self.watch(runtime)
        self.host.draft = '{"decision":"post","text":"船"}'.replace("船", "船" * 400)
        await runtime.publish_dynamic(now=NOW)
        self.assertEqual(len(self.host.sent[0]), 300)

    async def test_the_prompt_carries_what_she_watched(self):
        runtime = self.runtime()
        self.watch(runtime, review="看完有点安静")
        await runtime.publish_dynamic(now=NOW)
        self.assertIn("夜航船", self.host.prompt)
        self.assertIn("看完有点安静", self.host.prompt)


class ImageDecisionTests(unittest.IsolatedAsyncioTestCase):
    """配图：开关、额度、生成失败都不该让文字发不出去。"""

    def setUp(self):
        self._dir = TemporaryDirectory(prefix="bili-dynamic-image-")
        self.addCleanup(self._dir.cleanup)
        self.host = FakeHost()

    def runtime(self, *, generator=None, image=None, **config):
        base = {"enabled": True, "enabled_write_actions": True,
                "auto_dynamic_enabled": True,
                **config}
        runtime = BiliRuntime(NS(), base, self._dir.name, None)
        runtime._host = self.host
        self.generated = []
        self.uploaded = []

        async def fake_generate(prompt, *, task_context, operation_key, allow_character):
            self.generated.append((prompt, allow_character))
            return image

        runtime._dynamic_image = fake_generate

        async def fake_upload(content, mime_type="image/png"):
            self.uploaded.append((content, mime_type))
            return {"img_src": "https://i0.hdslb.com/x.png", "img_width": 1024,
                    "img_height": 1024, "img_size": len(content)}

        self.host._upload_dynamic_image = fake_upload

        async def fake_post_image(text, info, image_state=None):
            self.image_posted = (text, info)
            if isinstance(image_state, dict):
                image_state["sent"] = True
            return True

        self.host._post_dynamic_with_image = fake_post_image
        return runtime

    def watch(self, runtime):
        runtime.records().record(
            bvid="BV1xx411c7mD", title="夜航船", author="UP", duration_seconds=60,
            local_day=DAY, source="proactive", note="摘要", watched_at=NOW,
            evaluation={"score": 8.0, "review": "看完有点安静"})

    def pool(self, runtime, **kwargs):
        return {"decision": "post", "text": "船开走了。", "reason": "",
                "need_image": True, "image_prompt": "夜里的码头，雾很轻", **kwargs}

    async def test_without_a_context_it_only_writes_text(self):
        runtime = self.runtime(auto_dynamic_image_enabled=True)
        self.watch(runtime)
        runtime._dynamic_draft = lambda *a, **k: _return(self.pool(runtime))
        result = await runtime.publish_dynamic(now=NOW)
        self.assertEqual(result["status"], "posted")
        self.assertFalse(result["with_image"])
        self.assertEqual(self.generated, [])
        self.assertEqual(self.host.sent, ["船开走了。"])

    async def test_the_switch_off_never_even_asks(self):
        runtime = self.runtime()
        self.watch(runtime)
        seen = {}

        async def draft(materials, *, recent="", allow_image=False):
            seen["allow"] = allow_image
            return self.pool(runtime)

        runtime._dynamic_draft = draft
        await runtime.publish_dynamic(now=NOW, task_context=NS(key="c"))
        self.assertFalse(seen["allow"])
        self.assertEqual(self.generated, [])

    async def test_a_generated_image_is_uploaded_and_used(self):
        runtime = self.runtime(auto_dynamic_image_enabled=True)
        self.watch(runtime)
        image = NS(content=b"png-bytes", mime_type="image/png")
        runtime._dynamic_image = lambda prompt, **kw: _return(image)
        runtime._dynamic_draft = lambda *a, **k: _return(self.pool(runtime))
        result = await runtime.publish_dynamic(now=NOW, task_context=NS(key="c"))
        self.assertEqual(result["status"], "posted")
        self.assertTrue(result["with_image"])
        self.assertEqual(runtime.records().dynamics_with_image_on_day(DAY), 1)

    async def test_a_failed_generation_still_posts_the_text(self):
        runtime = self.runtime(auto_dynamic_image_enabled=True)
        self.watch(runtime)
        runtime._dynamic_image = lambda prompt, **kw: _return(None)
        runtime._dynamic_draft = lambda *a, **k: _return(self.pool(runtime))
        result = await runtime.publish_dynamic(now=NOW, task_context=NS(key="c"))
        self.assertEqual(result["status"], "posted")
        self.assertFalse(result["with_image"])
        # 图没出来这件事要说出来，不然她以为配了图
        self.assertEqual(result.get("image_skipped"), "image_unavailable")
        self.assertEqual(self.host.sent, ["船开走了。"])

    async def test_the_daily_image_limit_stops_the_second_one(self):
        runtime = self.runtime(auto_dynamic_image_enabled=True,
                               auto_dynamic_image_daily_limit=1,
                               auto_dynamic_daily_limit=5)
        self.watch(runtime)
        image = NS(content=b"x", mime_type="image/png")
        runtime._dynamic_image = lambda prompt, **kw: _return(image)
        runtime._dynamic_draft = lambda *a, **k: _return(self.pool(runtime))
        await runtime.publish_dynamic(now=NOW, task_context=NS(key="c"))
        again = await runtime.publish_dynamic(now=NOW + timedelta(hours=5),
                                              task_context=NS(key="c"))
        self.assertEqual(again["status"], "no_new_material")

    async def test_zero_image_limit_means_no_image(self):
        runtime = self.runtime(auto_dynamic_image_enabled=True,
                               auto_dynamic_image_daily_limit=0)
        self.assertEqual(runtime._dynamic_image_budget()[0], False)


class _return:
    """把固定值包成可 await 的调用，省得每处都写一个 async def。"""

    def __init__(self, value, **recorded):
        self.value = value

    def __call__(self, *args, **kwargs):
        return self

    def __await__(self):
        async def inner():
            return self.value
        return inner().__await__()


class DraftParserTests(unittest.TestCase):
    def test_a_fenced_answer_is_still_read(self):
        self.assertEqual(_parse_dynamic_draft('```json\n{"decision":"post","text":"嗯。"}\n```'),
                         {"decision": "post", "text": "嗯。", "reason": "",
                          "need_image": False, "image_prompt": ""})

    def test_prose_around_it_is_tolerated(self):
        self.assertIsNotNone(_parse_dynamic_draft('好的：{"decision":"skip","reason":"没话说"}'))

    def test_an_image_prompt_without_the_flag_is_dropped(self):
        parsed = _parse_dynamic_draft(
            '{"decision":"post","text":"嗯。","need_image":false,"image_prompt":"一片海"}')
        self.assertFalse(parsed["need_image"])
        self.assertEqual(parsed["image_prompt"], "")

    def test_a_truthy_string_does_not_count_as_wanting_an_image(self):
        parsed = _parse_dynamic_draft(
            '{"decision":"post","text":"嗯。","need_image":"true","image_prompt":"一片海"}')
        self.assertFalse(parsed["need_image"])

    def test_an_image_needs_a_prompt(self):
        parsed = _parse_dynamic_draft(
            '{"decision":"post","text":"嗯。","need_image":true,"image_prompt":""}')
        self.assertFalse(parsed["need_image"])

    def test_a_proper_image_request_survives(self):
        parsed = _parse_dynamic_draft(
            '{"decision":"post","text":"嗯。","need_image":true,"image_prompt":"夜里的码头"}')
        self.assertTrue(parsed["need_image"])
        self.assertEqual(parsed["image_prompt"], "夜里的码头")

    def test_garbage_is_no_answer(self):
        for raw in ("", "随便写写", '{"decision":"maybe"}', "[1,2,3]", None):
            self.assertIsNone(_parse_dynamic_draft(raw), raw)
