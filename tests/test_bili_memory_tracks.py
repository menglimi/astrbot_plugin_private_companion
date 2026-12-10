"""两轨记忆：一轨记内容，一轨记她自己的态度。

这两条轨容易被人当成重复写入删掉一条，所以这里把「两边分别放什么」钉住：
PC 记忆面拿内容摘要，外部记忆仓拿她的评分与感想，两边说法不同是设计。
"""

from datetime import datetime, timezone
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
import unittest

from astrbot_host.native_extensions.bili.runtime import BiliRuntime
from astrbot_host.native_extensions.bili.source.core.mc_bridge import build_watch_memory_text

NOW = datetime(2026, 12, 9, 12, 0, tzinfo=timezone.utc)
DAY = "2026-12-09"
ANALYSIS = "这一集讲一条在夜里开走的船，镜头很慢，结尾留了很长一段水声。"


def make_record(**changes):
    base = dict(bvid="BV1xx411c7mD", title="夜航船", author="老船", duration_seconds=754,
                local_day=DAY, watched_at=NOW, source="proactive", note=ANALYSIS,
                score=8.0, score_reason="镜头语言很稳", review="看完有点安静。",
                mood="平静", comment="这句我记了好久。")
    base.update(changes)
    return NS(**base)


class MemoryEntryTests(unittest.TestCase):
    def setUp(self):
        self._dir = TemporaryDirectory(prefix="bili-memory-")
        self.addCleanup(self._dir.cleanup)
        self.runtime = BiliRuntime(NS(), {"enabled": True}, self._dir.name, None)

    def test_the_entry_carries_her_own_words_not_the_summary(self):
        entry = self.runtime._memory_entry(make_record(), up_name="老船", tname="纪录片")
        self.assertEqual(entry["score"], 8.0)
        self.assertEqual(entry["review"], "看完有点安静。")
        self.assertEqual(entry["mood"], "平静")
        # 摘要不进这一轨——它是 PC 记忆面那一轨的内容
        self.assertNotIn("note", entry)
        self.assertNotIn(ANALYSIS, str(entry))

    def test_the_entry_matches_what_the_bridge_renders(self):
        entry = self.runtime._memory_entry(make_record(), up_name="老船", tname="纪录片")
        text = build_watch_memory_text(entry)
        self.assertIn("夜航船", text)
        self.assertIn("8.0/10", text)
        self.assertIn("看完有点安静", text)
        # 渲染出来的是她自己的话，不是内容摘要
        self.assertNotIn("结尾留了很长一段水声", text)

    def test_a_watch_without_evaluation_still_renders(self):
        entry = self.runtime._memory_entry(
            make_record(score=None, review="", mood="", comment=""), up_name="老船", tname="")
        text = build_watch_memory_text(entry)
        self.assertIn("夜航船", text)
        self.assertNotIn("/10", text)


class MemoryWriteTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self._dir = TemporaryDirectory(prefix="bili-memory-")
        self.addCleanup(self._dir.cleanup)

    def runtime(self):
        runtime = BiliRuntime(NS(), {"enabled": True}, self._dir.name, None)
        self.calls = []

        async def fake_record(entry, *, generated_text=""):
            self.calls.append((entry, generated_text))
            return True

        runtime.record_watch_memory = fake_record
        return runtime

    async def test_watching_feeds_her_own_words_and_no_generated_text(self):
        runtime = self.runtime()
        record = make_record()
        entry = runtime._memory_entry(record, up_name=record.author, tname="纪录片")
        await runtime.record_watch_memory(entry)
        self.assertEqual(len(self.calls), 1)
        passed, generated = self.calls[0]
        self.assertEqual(passed["score"], 8.0)
        self.assertEqual(passed["review"], "看完有点安静。")
        # 一旦传 generated_text，桥会优先用它，她自己的话就永远进不去
        self.assertEqual(generated, "")


class SpeechBecomesExperienceTests(unittest.IsolatedAsyncioTestCase):
    """她说过的话也要成为她做过的事，否则回忆里没有「我昨天在哪条下面说过话」。"""

    def setUp(self):
        self._dir = TemporaryDirectory(prefix="bili-speech-")
        self.addCleanup(self._dir.cleanup)

    def runtime(self, *, allowed=True, ok=True):
        runtime = BiliRuntime(NS(), {"enabled": True, "enabled_write_actions": True,
                                     "auto_comment_enabled": True,
                                     "auto_comment_min_score": 0}, self._dir.name, None)
        recorded = []
        runtime.record_role_activity = lambda ctx, **kw: recorded.append((ctx, kw))
        self.recorded = recorded

        class Host:
            last_write_refusal = ""

            def _screen_write(self, kind):
                return allowed

            def _note_write_result(self, kind, code):
                return None

            async def _send_comment(self, aid, body):
                # 真实实现内部自带闸门：闸门关着就发不出去
                return 9001 if (ok and allowed) else False

            async def _upload_dynamic_image(self, content, mime_type="image/png"):
                return None

            async def _post_dynamic_text(self, body):
                return ok

        runtime._host = Host()
        return runtime

    async def test_a_comment_written_by_her_becomes_an_activity(self):
        runtime = self.runtime()
        await runtime._comment_after_watch(
            make_record(), {"oid": 170001}, score=8.0, task_context=NS(key="c"))
        self.assertEqual(len(self.recorded), 1)
        context, fields = self.recorded[0]
        self.assertEqual(context.key, "c")
        today = datetime.now(timezone.utc).astimezone().date().isoformat()
        self.assertEqual(fields["activity_id"], f"bili-comment:{today}:BV1xx411c7mD")
        self.assertIn("夜航船", fields["title"])
        self.assertEqual(fields["summary"], "这句我记了好久。")

    async def test_without_a_context_nothing_is_invented(self):
        runtime = self.runtime()
        await runtime._comment_after_watch(make_record(), {"oid": 170001}, score=8.0)
        self.assertEqual(self.recorded, [])

    async def test_a_refused_comment_is_not_recorded_as_done(self):
        runtime = self.runtime(allowed=False)
        runtime._host.last_write_refusal = "额度用完了"
        await runtime._comment_after_watch(
            make_record(), {"oid": 170001}, score=8.0, task_context=NS(key="c"))
        self.assertEqual(self.recorded, [])

    async def test_a_dynamic_becomes_an_activity(self):
        runtime = self.runtime()
        result = await runtime.post_dynamic_text(
            "船开走了。", now=NOW, task_context=NS(key="c"))
        self.assertEqual(result["status"], "posted")
        self.assertEqual(len(self.recorded), 1)
        _, fields = self.recorded[0]
        self.assertEqual(fields["activity_id"], f"bili-dynamic:{DAY}")
        self.assertEqual(fields["summary"], "船开走了。")

    async def test_a_failed_dynamic_is_not_recorded(self):
        runtime = self.runtime(ok=False)
        result = await runtime.post_dynamic_text(
            "船开走了。", now=NOW, task_context=NS(key="c"))
        self.assertEqual(result["status"], "failed")
        self.assertEqual(self.recorded, [])
