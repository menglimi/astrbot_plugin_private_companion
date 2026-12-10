"""B 站短链展开：只认自家主机，逐跳校验，失败当没看见。

这些用例守的是同一件事：**跟随重定向的权力不能交给对方**。所以每条拒绝用
例都对应一种真实攻击面（内网地址、伪造域名、带凭据的 URL、非常规端口）。
"""

import importlib
import unittest
from unittest.mock import AsyncMock, patch

from companion_v2.bili.shortlink import (
    MAX_HOPS,
    allowed_url,
    expand_short_link,
    video_id,
)
from tests.test_main_no_reply import ENTRY, PACKAGE_NAME

BV = "BV1xx411c7mD"


class HostRulesTests(unittest.TestCase):
    def test_short_services_are_allowed(self):
        for url in ("https://b23.tv/AbCdEf", "http://b23.tv/AbCdEf",
                    "https://bili2233.cn/AbCdEf"):
            self.assertTrue(allowed_url(url), url)

    def test_bilibili_subdomains_are_allowed(self):
        for url in ("https://www.bilibili.com/video/" + BV,
                    "https://m.bilibili.com/video/" + BV,
                    "https://bilibili.com/video/" + BV):
            self.assertTrue(allowed_url(url), url)

    def test_a_lookalike_host_is_refused(self):
        # b23.tv.evil.com 会被 endswith(".bilibili.com") 之外的任何宽松匹配放过
        for url in ("https://b23.tv.evil.com/x", "https://evilbilibili.com/x",
                    "https://bilibili.com.evil.com/video/" + BV):
            self.assertFalse(allowed_url(url), url)

    def test_an_internal_address_is_refused(self):
        for url in ("http://127.0.0.1:8080/b23.tv/x", "http://localhost/b23.tv/x",
                    "http://[::1]/b23.tv/x"):
            self.assertFalse(allowed_url(url), url)

    def test_credentials_and_odd_ports_are_refused(self):
        for url in ("https://user:pass@b23.tv/x", "https://b23.tv:123/x",
                    "https://b23.tv:22/x"):
            self.assertFalse(allowed_url(url), url)

    def test_other_schemes_are_refused(self):
        for url in ("ftp://b23.tv/x", "file:///etc/passwd", "javascript:alert(1)", ""):
            self.assertFalse(allowed_url(url), url)


class VideoIdTests(unittest.TestCase):
    def test_bv_and_av_are_extracted(self):
        self.assertEqual(video_id("https://www.bilibili.com/video/" + BV), BV)
        self.assertEqual(video_id("https://www.bilibili.com/video/av170001"), "av170001")
        self.assertEqual(video_id("https://www.bilibili.com/video/" + BV + "?p=2"), BV)

    def test_non_video_paths_have_no_id(self):
        for url in ("https://www.bilibili.com/bangumi/play/ep1", "https://b23.tv/x", ""):
            self.assertEqual(video_id(url), "")


class ExpandTests(unittest.IsolatedAsyncioTestCase):
    async def test_a_direct_video_url_needs_no_request(self):
        calls = []

        async def fetch(url):
            calls.append(url)
            return 200, ""

        self.assertEqual(
            await expand_short_link("https://www.bilibili.com/video/" + BV, fetch=fetch), BV)
        self.assertEqual(calls, [])

    async def test_one_hop_to_a_video_url(self):
        async def fetch(url):
            self.assertEqual(url, "https://b23.tv/AbCdEf")
            return 302, "https://www.bilibili.com/video/" + BV

        self.assertEqual(await expand_short_link("https://b23.tv/AbCdEf", fetch=fetch), BV)

    async def test_a_relative_location_is_resolved(self):
        async def fetch(url):
            return 302, "/video/" + BV

        self.assertEqual(await expand_short_link("https://b23.tv/AbCdEf", fetch=fetch), BV)

    async def test_a_redirect_to_an_unknown_host_is_refused(self):
        async def fetch(url):
            return 302, "https://b23.tv.evil.com/x"

        self.assertEqual(await expand_short_link("https://b23.tv/AbCdEf", fetch=fetch), "")

    async def test_a_redirect_into_the_lan_is_refused(self):
        async def fetch(url):
            return 302, "http://127.0.0.1:8080/video/" + BV

        self.assertEqual(await expand_short_link("https://b23.tv/AbCdEf", fetch=fetch), "")

    async def test_a_missing_location_is_not_followed(self):
        async def fetch(url):
            return 200, ""

        self.assertEqual(await expand_short_link("https://b23.tv/AbCdEf", fetch=fetch), "")

    async def test_too_many_hops_gives_up(self):
        calls = []

        async def fetch(url):
            calls.append(url)
            return 302, "https://b23.tv/hop" + str(len(calls))

        self.assertEqual(await expand_short_link("https://b23.tv/start", fetch=fetch), "")
        self.assertLessEqual(len(calls), MAX_HOPS)

    async def test_a_network_error_is_not_an_exception(self):
        async def fetch(url):
            raise OSError("boom")

        self.assertEqual(await expand_short_link("https://b23.tv/AbCdEf", fetch=fetch), "")

    async def test_a_disallowed_start_url_never_requests(self):
        calls = []

        async def fetch(url):
            calls.append(url)
            return 302, "https://www.bilibili.com/video/" + BV

        self.assertEqual(await expand_short_link("http://127.0.0.1/b23.tv/x", fetch=fetch), "")
        self.assertEqual(calls, [])


class WatchOrderTests(unittest.IsolatedAsyncioTestCase):
    """旁听那条链路：先展开、再问额度、最后才看；任何一步不过就不看。"""

    def service(self, *, allowed=True):
        events = []

        # 桩要跟着真实签名走：群聊支持后这两个方法都多了一个 from_group 关键字。
        class Service:
            def shared_link_allowed(self, bvid, *, from_group=False):
                events.append(("gate", bvid))
                return allowed

            async def watch_shared_link(self, bvid, *, from_group=False):
                events.append(("watch", bvid))

        return Service(), events

    def shortlink_module(self):
        return importlib.import_module(PACKAGE_NAME + ".companion_v2.bili.shortlink")

    async def test_a_direct_link_is_gated_then_watched(self):
        service, events = self.service()
        await ENTRY._watch_shared_bili(service, bvid=BV)
        self.assertEqual(events, [("gate", BV), ("watch", BV)])

    async def test_the_group_flag_reaches_both_steps(self):
        """群聊标记要一路传到底：额度检查与实际记录都得知道这条来自群聊。"""
        service, events = self.service()
        seen = []
        original_gate = service.shared_link_allowed
        original_watch = service.watch_shared_link

        def gate(bvid, *, from_group=False):
            seen.append(("gate", from_group))
            return original_gate(bvid)

        async def watch(bvid, *, from_group=False):
            seen.append(("watch", from_group))
            await original_watch(bvid)

        service.shared_link_allowed = gate
        service.watch_shared_link = watch
        await ENTRY._watch_shared_bili(service, bvid=BV, from_group=True)
        self.assertEqual(seen, [("gate", True), ("watch", True)])
        self.assertEqual(events, [("gate", BV), ("watch", BV)])

    async def test_the_gate_still_wins(self):
        service, events = self.service(allowed=False)
        await ENTRY._watch_shared_bili(service, bvid=BV)
        self.assertEqual(events, [("gate", BV)])

    async def test_a_short_link_is_expanded_before_the_gate(self):
        service, events = self.service()
        with patch.object(self.shortlink_module(), "expand_short_link",
                          AsyncMock(return_value="BV1yy411c7mE")):
            await ENTRY._watch_shared_bili(service, share_url="https://b23.tv/AbCdEf")
        self.assertEqual(events, [("gate", "BV1yy411c7mE"), ("watch", "BV1yy411c7mE")])

    async def test_a_link_that_cannot_be_expanded_is_ignored(self):
        service, events = self.service()
        with patch.object(self.shortlink_module(), "expand_short_link",
                          AsyncMock(return_value="")):
            await ENTRY._watch_shared_bili(service, share_url="https://b23.tv/AbCdEf")
        self.assertEqual(events, [])

    async def test_a_failing_watch_is_swallowed(self):
        class Service:
            def shared_link_allowed(self, bvid):
                return True

            async def watch_shared_link(self, bvid):
                raise RuntimeError("boom")

        # 后台任务不许把异常抛回事件循环
        await ENTRY._watch_shared_bili(Service(), bvid=BV)


class DetectionTests(unittest.TestCase):
    def test_the_two_patterns_do_not_overlap(self):
        text = "这个好看 https://b23.tv/AbCdEf"
        self.assertIsNone(ENTRY._BILI_VIDEO_LINK.search(text))
        self.assertIsNotNone(ENTRY._BILI_SHORT_LINK.search(text))

    def test_a_direct_link_is_not_treated_as_a_short_one(self):
        text = "https://www.bilibili.com/video/" + BV
        self.assertIsNotNone(ENTRY._BILI_VIDEO_LINK.search(text))
        self.assertIsNone(ENTRY._BILI_SHORT_LINK.search(text))

    def test_a_bare_short_link_is_detected(self):
        self.assertIsNotNone(ENTRY._BILI_SHORT_LINK.search("b23.tv/AbCdEf"))
        self.assertIsNotNone(ENTRY._BILI_SHORT_LINK.search("看 bili2233.cn/Ab1 这个"))
