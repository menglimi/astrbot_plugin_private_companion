"""B站 API 交互：Cookie管理、WBI签名、扫码登录、评论、视频信息、互动。"""
import contextvars
import json
import re
import time
import hashlib
import uuid
from collections import Counter
from urllib.parse import urlencode
import aiohttp
from .cookie_keeper import WriteGuard
from .subtitle_guard import (
    order_tracks,
    parse_subtitle_url,
    subtitle_url_belongs_to,
    validate_segments,
)
from .network import plugin_http_session
from .verify import schedule_verify
from functools import reduce
from .safe_logger import logger
from .config import (
    BILI_COOKIE_CONFIRM_URL, BILI_COOKIE_INFO_URL, BILI_COOKIE_REFRESH_URL,
    BILI_DYNAMIC_IMAGE_URL, BILI_DYNAMIC_TEXT_URL, BILI_NAV_URL,
    BILI_PRIVATE_MSG_SEND_URL, BILI_QR_GENERATE_URL, BILI_QR_POLL_URL,
    BILI_REPLY_URL,
    BILI_RSA_PUBLIC_KEY, BILI_UPLOAD_IMAGE_URL,
    MIXIN_KEY_ENC_TAB, USER_AGENT,
)
import os


# 写操作失败时回给 LLM 的可读原因。B站 的 code 才是用户能据此行动的信息
# （Cookie 过期 / 风控 / 评论区关闭），而这些原本只写进日志。
_WRITE_ERROR_HINTS = {
    -101: "Cookie 已失效（SESSDATA 过期），需要重新扫码登录",
    -111: "CSRF 校验失败（bili_jct 不正确）",
    -403: "访问被限制，可能触发风控，稍后再试",
    12002: "评论区已关闭",
    12015: "访问被限制，可能触发风控，稍后再试",
    12025: "评论内容包含敏感词，被B站拒绝",
}


# 动作队列在跑 handler 期间把「这次动作的失败原因收集器」放进上下文变量，
# 写操作即使没显式传 sink 也能记录——这样 actions.detail 才能写清 Cookie 失效 /
# 风控 / 评论区关闭，而不是永远一句 handler_returned_unsuccessful。
_write_error_sink = contextvars.ContextVar("bilibili_write_error_sink", default=None)


def _record_write_error(sink, code, message=""):
    """把一次写操作的失败原因写进调用方私有的 sink 字典。

    sink 必须由调用方每次新建、在 await 之后读取：动作队列是串行的，但调用方
    恢复执行时下一条动作可能已经跑过，用实例字段共享状态会有竞态。
    ``sink`` 传 None 时退回到当前动作的上下文变量（见 ``_write_error_sink``）。
    """
    if sink is None:
        sink = _write_error_sink.get()
    if sink is None:
        return
    try:
        code_int = int(code) if str(code if code is not None else "").strip() else None
    except (TypeError, ValueError):
        code_int = None
    detail = str(message or "").strip()
    hint = _WRITE_ERROR_HINTS.get(code_int) if code_int is not None else ""
    if not hint:
        hint = f"B站返回 code={code_int} {detail}".strip() if code_int is not None else (detail or "未知原因")
    sink.clear()
    sink.update({"code": code_int, "message": detail, "hint": hint})


def _screen_write_call(owner, kind, error_sink=None):
    """写操作闸门。调用方可能没有闸门（测试桩、早期实现），一律放行。"""
    gate = getattr(owner, "_screen_write", None)
    return gate(kind, error_sink) if callable(gate) else True


def _note_write_call(owner, kind, code, error_sink=None):
    recorder = getattr(owner, "_note_write_result", None)
    if callable(recorder):
        recorder(kind, code, error_sink)


class BilibiliAPIMixin:
    """所有 B站 HTTP API 调用。"""

    # ── buvid3 设备标识 ──
    async def _ensure_buvid(self):
        """获取并缓存 buvid3，减少风控触发概率"""
        if self.config.get("BUVID3", ""):
            return
        try:
            d, _ = await self._http_get("https://api.bilibili.com/x/frontend/finger/spi")
            if d.get("code") == 0:
                buvid3 = d["data"].get("b_3", "")
                buvid4 = d["data"].get("b_4", "")
                if buvid3:
                    self.config["BUVID3"] = buvid3
                    if buvid4:
                        self.config["BUVID4"] = buvid4
                    self.config.save_config()
                    logger.info(f"[BiliBot] 已获取 buvid3: {buvid3[:16]}...")
        except Exception as e:
            logger.warning(f"[BiliBot] 获取 buvid3 失败（不影响基本功能）: {e}")

    # ── Cookie 检查 / 刷新 ──
    async def check_cookie(self):
        s = self.config.get("SESSDATA", "")
        if not s:
            return False, "SESSDATA 为空"
        try:
            d, _ = await self._http_get(BILI_NAV_URL)
            if d["code"] == 0:
                return True, f"✅ {d['data'].get('uname', '?')} (UID:{d['data'].get('mid', '')}) LV{d['data'].get('level_info', {}).get('current_level', 0)}"
            return False, f"❌ Cookie 已失效 (code:{d['code']})"
        except Exception as e:
            return False, f"❌ 检查失败: {e}"

    async def check_need_refresh(self):
        # 返回 (True, msg)=需要刷新 / (False, msg)=确认无需刷新 / (None, msg)=检查出错，无法判断
        try:
            d, _ = await self._http_get(BILI_COOKIE_INFO_URL, params={"csrf": self.config.get("BILI_JCT", "")})
            if d["code"] != 0:
                return None, f"检查失败: {d.get('message', '')}"
            return (True, "需要刷新") if d["data"].get("refresh", False) else (False, "Cookie 仍然有效")
        except Exception as e:
            return None, f"检查出错: {e}"

    def _generate_correspond_path(self, ts):
        from cryptography.hazmat.primitives.asymmetric import padding
        from cryptography.hazmat.primitives import hashes, serialization
        pk = serialization.load_pem_public_key(BILI_RSA_PUBLIC_KEY.encode())
        return pk.encrypt(
            f"refresh_{ts}".encode(),
            padding.OAEP(mgf=padding.MGF1(algorithm=hashes.SHA256()), algorithm=hashes.SHA256(), label=None),
        ).hex()

    async def generate_qr(self):
        """生成扫码登录二维码"""
        try:
            d, _ = await self._http_get("https://passport.bilibili.com/x/passport-login/web/qrcode/generate")
            if d["code"] == 0:
                return {
                    "url": d["data"]["url"],
                    "key": d["data"]["qrcode_key"],
                }
            else:
                raise Exception(f"生成二维码失败: {d.get('message', d['code'])}")
        except Exception as e:
            logger.error(f"[BiliBot] generate_qr 失败: {e}")
            raise

    async def poll_qr_status(self, key):
        """轮询扫码状态"""
        try:
            d, resp = await self._http_get(
                "https://passport.bilibili.com/x/passport-login/web/qrcode/poll",
                params={"qrcode_key": key}
            )
            code = d.get("data", {}).get("code", -1)

            if code == 0:  # 扫码成功
                # 从 Set-Cookie 中提取 Cookie
                cookies = {}
                if resp and hasattr(resp, 'cookies'):
                    for cookie in resp.cookies.jar:
                        cookies[cookie.name] = cookie.value

                return {"status": "success", "data": cookies}
            elif code == 86038:  # 二维码已失效
                return {"status": "expired"}
            elif code == 86090:  # 已扫码但未确认
                return {"status": "scanned"}
            elif code == 86101:  # 未扫码
                return {"status": "waiting"}
            else:
                return {"status": "error", "message": d.get("message", "未知错误")}
        except Exception as e:
            logger.error(f"[BiliBot] poll_qr_status 失败: {e}")
            return {"status": "error", "message": str(e)}

    # ── 写操作闸门 ──
    def _write_guard(self):
        """写操作限额与风控熔断（进程内状态，重启清零，避免把限额写进配置）。"""
        guard = getattr(self, "_bili_write_guard", None)
        if guard is None:
            try:
                cooldown = max(1, int(self.config.get("RISK_COOLDOWN_MINUTES", 60) or 60)) * 60
            except (TypeError, ValueError):
                cooldown = 3600
            guard = WriteGuard(
                limits={
                    "comment": self.config.get("WRITE_LIMIT_COMMENT", 10),
                    "reply": self.config.get("WRITE_LIMIT_REPLY", 30),
                    "dynamic": self.config.get("WRITE_LIMIT_DYNAMIC", 3),
                    "like": self.config.get("WRITE_LIMIT_LIKE", 50),
                },
                cooldown_seconds=cooldown,
            )
            self._bili_write_guard = guard
        return guard

    def _screen_write(self, kind, error_sink=None):
        """写操作前过闸门；被拒时把面向用户的一句话写进 error_sink。"""
        ok, reason = self._write_guard().allowed(kind)
        if not ok:
            logger.info(f"[BiliBot] 写操作被闸门拦下（{kind}）：{reason}")
            _record_write_error(error_sink, None, reason)
        return ok

    _RISK_CODES = (-352, -412, -403, -509)

    def _note_write_result(self, kind, code, error_sink=None):
        """成功计一次；撞风控则进入冷却窗口并把原因写进 error_sink。"""
        guard = self._write_guard()
        if code == 0:
            guard.record(kind)
            return
        if code in self._RISK_CODES:
            span = guard.trip()
            logger.warning(
                f"[BiliBot] ⛔ 触发B站风控(code={code})，写操作暂停 {max(1, span // 60)} 分钟"
            )
            _record_write_error(error_sink, code, "被B站限流了，先停一会儿")

    async def refresh_cookie(self):
        rt = self.config.get("REFRESH_TOKEN", "")
        if not rt:
            return False, "没有 REFRESH_TOKEN"
        bjct = self.config.get("BILI_JCT", "")
        if not self.config.get("SESSDATA", ""):
            return False, "SESSDATA 为空"
        try:
            need, msg = await self.check_need_refresh()
            if need is None:
                return False, f"无法确认是否需要刷新（{msg}），本次跳过"
            if not need:
                return True, msg
            cp = self._generate_correspond_path(int(time.time() * 1000))
            html, _ = await self._http_get_text(f"https://www.bilibili.com/correspond/1/{cp}")
            m = re.search(r'<div\s+id="1-name"\s*>([^<]+)</div>', html)
            if not m:
                return False, "无法提取 refresh_csrf"
            async with plugin_http_session(self.config) as s:
                async with s.post(
                    BILI_COOKIE_REFRESH_URL,
                    headers=self._headers(),
                    data={"csrf": bjct, "refresh_csrf": m.group(1).strip(), "source": "main_web", "refresh_token": rt},
                    timeout=aiohttp.ClientTimeout(total=10),
                ) as resp:
                    result = await resp.json(content_type=None)
                    if result["code"] != 0:
                        return False, f"刷新失败: {result.get('message', result['code'])}"
                    updates = {}
                    nrt = result["data"].get("refresh_token", "")
                    if nrt:
                        updates["REFRESH_TOKEN"] = nrt
                    for k, cookie in resp.cookies.items():
                        if k == "SESSDATA":
                            updates["SESSDATA"] = cookie.value
                        elif k == "bili_jct":
                            updates["BILI_JCT"] = cookie.value
                        elif k == "DedeUserID":
                            updates["DEDE_USER_ID"] = cookie.value
            if "SESSDATA" not in updates:
                return False, "刷新响应中未找到新 SESSDATA"
            try:
                ch = dict(self._headers())
                ch["Cookie"] = f"SESSDATA={updates['SESSDATA']}; bili_jct={updates.get('BILI_JCT', bjct)}"
                await self._http_post(BILI_COOKIE_CONFIRM_URL, headers=ch, data={"csrf": updates.get("BILI_JCT", bjct), "refresh_token": rt})
            except Exception:
                pass
            for k, v in updates.items():
                self.config[k] = v
            self.config.save_config()
            return True, "✅ Cookie 刷新成功！"
        except Exception as e:
            return False, f"刷新出错: {e}"

    # ── WBI 签名 ──
    async def _get_wbi_keys(self):
        # wbi key 官方约一天一换，缓存 6 小时避免每次签名都请求 nav 接口
        cached = getattr(self, "_wbi_keys_cache", None)
        if cached and time.time() - cached[0] < 6 * 3600:
            return cached[1], cached[2]
        d, _ = await self._http_get(BILI_NAV_URL)
        d = d["data"]["wbi_img"]
        ik = d["img_url"].rsplit("/", 1)[1].split(".")[0]
        sk = d["sub_url"].rsplit("/", 1)[1].split(".")[0]
        self._wbi_keys_cache = (time.time(), ik, sk)
        return ik, sk

    def _get_mixin_key(self, orig):
        return reduce(lambda s, i: s + orig[i], MIXIN_KEY_ENC_TAB, "")[:32]

    async def sign_wbi_params(self, params):
        try:
            ik, sk = await self._get_wbi_keys()
            mk = self._get_mixin_key(ik + sk)
            # B站 wbi：先过滤参数值里的 !'()*，加 wts 后按键排序，再用 urlencode 拼串签名。
            # 不能直接按原值拼串：参数值含 JSON（如 pagination_str）时签名与服务端不一致，接口返回 -403。
            clean = {
                k: "".join(ch for ch in str(v) if ch not in "!'()*")
                for k, v in params.items()
            }
            clean["wts"] = int(time.time())
            clean = dict(sorted(clean.items()))
            query = urlencode(clean)
            clean["w_rid"] = hashlib.md5((query + mk).encode()).hexdigest()
            return clean
        except Exception as e:
            logger.warning(f"[BiliBot] WBI 签名失败，将以未签名参数请求（接口大概率返回 -352）: {e}")
            return params

    async def _wbi_get(self, url, params):
        """签名并请求 wbi 接口；遇 -352 时清缓存、用原始参数重新签名并立即重试一次。"""
        raw = dict(params)
        d, r = await self._http_get(url, params=await self.sign_wbi_params(dict(raw)))
        if isinstance(d, dict) and d.get("code") == -352:
            self._wbi_keys_cache = None
            logger.warning("[BiliBot] wbi 接口返回 -352，重新签名重试一次")
            d, r = await self._http_get(url, params=await self.sign_wbi_params(dict(raw)))
        return d, r

    # ── 扫码登录 ──
    async def _qr_login_generate(self):
        try:
            d, _ = await self._http_get(BILI_QR_GENERATE_URL, headers={"User-Agent": USER_AGENT})
            if d["code"] == 0:
                return d["data"]["url"], d["data"]["qrcode_key"]
        except Exception as e:
            logger.error(f"生成二维码失败: {e}")
        return None, None

    async def _qr_login_poll(self, qrcode_key):
        try:
            async with plugin_http_session(self.config) as s:
                async with s.get(
                    BILI_QR_POLL_URL,
                    params={"qrcode_key": qrcode_key},
                    headers={"User-Agent": USER_AGENT},
                    timeout=aiohttp.ClientTimeout(total=10),
                ) as resp:
                    d_full = await resp.json(content_type=None)
                    d = d_full["data"]
                    code = d["code"]
                    mm = {0: "登录成功", 86038: "二维码已失效", 86090: "已扫码，请在手机上确认", 86101: "等待扫码中..."}
                    cookies = {}
                    if code == 0:
                        url = d.get("url", "")
                        rt = d.get("refresh_token", "")
                        if url:
                            from urllib.parse import urlparse, parse_qs
                            p = parse_qs(urlparse(url).query)
                            cookies = {"SESSDATA": p.get("SESSDATA", [""])[0], "bili_jct": p.get("bili_jct", [""])[0], "DedeUserID": p.get("DedeUserID", [""])[0], "REFRESH_TOKEN": rt}
                        for k, cookie in resp.cookies.items():
                            if k in ("SESSDATA", "bili_jct", "DedeUserID"):
                                cookies[k] = cookie.value
                    return code, mm.get(code, f"未知({code})"), cookies
        except Exception as e:
            return -1, f"轮询失败: {e}", {}

    # ── 评论 ──
    async def _send_reply(self, oid, rpid, reply_type, content):
        msg = (content or "").strip()
        # B站不接受空内容 / 纯标点 / 纯符号（会报「不可发送单个标点符号」），
        # 至少要含一个文字或数字，否则提前拦掉，省一次必然失败的请求
        if not msg or not re.search(r'[0-9A-Za-z一-鿿]', msg):
            logger.warning(f"[BiliBot] 回复内容无效（空/纯标点），跳过发送：{content!r}")
            return False
        try:
            d, _ = await self._http_post(
                BILI_REPLY_URL,
                data={"oid": oid, "type": reply_type, "root": rpid, "parent": rpid, "message": msg, "csrf": self.config.get("BILI_JCT", "")},
                retries=0,
            )
            if d["code"] == 0:
                try:
                    reply_rpid = int((d.get("data") or {}).get("rpid") or 0)
                except (TypeError, ValueError, AttributeError):
                    reply_rpid = 0
                # 回复也是一条公开评论：成功后就按它自己的 rpid 排一次可见性复核。
                if reply_rpid:
                    schedule_verify(
                        self, oid, reply_rpid, kind="reply",
                        type_id=reply_type, root_rpid=rpid,
                    )
                return reply_rpid or True
            elif d["code"] == -101:
                logger.error("[BiliBot] SESSDATA 失效！")
            elif d["code"] == -111:
                logger.error("[BiliBot] bili_jct 错误！")
            else:
                logger.warning(f"[BiliBot] 回复失败: {d.get('message', d['code'])}")
            return False
        except Exception as e:
            logger.error(f"[BiliBot] 回复出错: {e}")
            return False

    def _strip_at_prefix(self, content):
        content = (content or "").strip()
        content = re.sub(r'^@[^ \t\n\r]+\s*', '', content)
        return content.strip()

    async def _send_comment(self, oid, comment_text, oid_type=1, at_name_to_mid=None, error_sink=None):
        """发一条顶级评论。

        ``at_name_to_mid`` 传 ``{昵称: uid}`` 时，请求体会带上同名字段；
        B站 只有收到它才会把正文里的 ``@昵称`` 解析成真实提及（读回评论时
        ``content.members`` 会有值），否则只是纯文本。映射由 ``core/mention.py`` 构造。
        ``error_sink`` 传一个空字典时，失败原因（B站 code / 可读提示）会写进去，
        供工具层回给 LLM——返回值仍只表达成功与否，调用方无需改动。
        """
        if not _screen_write_call(self, "comment", error_sink):
            return False
        data = {
            "oid": oid,
            "type": oid_type,
            "message": comment_text,
            "csrf": self.config.get("BILI_JCT", ""),
        }
        if at_name_to_mid:
            # 与 Web 端一致：带 at 映射时同时带 plat=1
            data["at_name_to_mid"] = json.dumps(at_name_to_mid, ensure_ascii=False)
            data["plat"] = 1
        try:
            d, _ = await self._http_post(BILI_REPLY_URL, data=data, retries=0)
            code = d.get("code", -1)
            if code == 0:
                try:
                    rpid = int((d.get("data") or {}).get("rpid") or 0)
                except (TypeError, ValueError, AttributeError):
                    rpid = 0
                # 所有成功发出的评论都复核，不只看带 @ 的：普通评论也会被折叠或吞掉。
                # 带 @ 的 30 秒更早确认一次，普通评论 90 秒。
                if rpid:
                    schedule_verify(
                        self, oid, rpid, kind="comment",
                        has_at=bool(at_name_to_mid), type_id=oid_type,
                    )
                _note_write_call(self, "comment", 0, error_sink)
                # 返回 rpid（真值）或 True：调用方原本就只判真假，行为不变
                return rpid or True
            if code == -101:
                logger.warning("[BiliBot] 发评论失败：Cookie 已失效")
            elif code == -403 or code == 12015:
                logger.warning("[BiliBot] 发评论失败：访问被限制（可能触发风控）")
            elif code == 12002:
                logger.warning("[BiliBot] 发评论失败：评论区已关闭")
            elif code == 12025:
                logger.warning("[BiliBot] 发评论失败：评论内容包含敏感词")
            elif at_name_to_mid:
                # 带 @ 的请求失败时不做纯文本重试：重发会多出一条公开评论，
                # 比少一条 @ 更糟。调用方按失败处理即可。
                logger.warning(
                    f"[BiliBot] 带 @ 的评论失败({oid}): code={code} {d.get('message', '')}"
                    f"（未降级重发，避免重复评论）"
                )
            else:
                logger.warning(f"[BiliBot] 发评论失败({oid}): code={code} {d.get('message', '')}")
            _note_write_call(self, "comment", code, error_sink)
            if code not in self._RISK_CODES:
                _record_write_error(error_sink, code, d.get("message", ""))
            return False
        except Exception as e:
            logger.error(f"[BiliBot] 发送评论异常: {e}")
            _record_write_error(error_sink, None, f"请求异常：{e}")
            return False

    async def _resolve_self_mid(self):
        """Bot 自己的 B站 UID。``DEDE_USER_ID`` 没填时从 nav 接口取一次。

        私信接口要求 ``msg[sender_uid]`` 有效，缺了它就发不出去；
        而 nav 接口本来就要带 Cookie 才通，所以这一步不引入新的凭据要求。
        结果只缓存在实例上，不回写配置——配置由用户决定。
        """
        cached = getattr(self, "_self_mid_cache", "")
        if str(cached).isdigit():
            return str(cached)
        try:
            d, _ = await self._http_get(BILI_NAV_URL)
            mid = str(((d or {}).get("data") or {}).get("mid") or "").strip()
            if mid.isdigit():
                self._self_mid_cache = mid
                logger.info(f"[BiliBot] 已从 nav 接口识别 Bot UID：{mid}（建议填进 DEDE_USER_ID）")
                return mid
        except Exception as exc:
            logger.warning(f"[BiliBot] 解析 Bot UID 失败：{exc}")
        return ""

    async def _send_bili_private_payload(self, receiver_mid, msg_type, content, label="私信"):
        """发送 B站网页私信载荷；写操作不自动重试，避免重复发送。"""
        sender_mid = str(self.config.get("DEDE_USER_ID", "") or "").strip()
        if not sender_mid.isdigit():
            # DEDE_USER_ID 没填时从 nav 接口取一次自己的 UID（只缓存，不回写配置）
            sender_mid = await self._resolve_self_mid()
        receiver_mid = str(receiver_mid or "").strip()
        csrf = str(self.config.get("BILI_JCT", "") or "").strip()
        if not self._has_cookie() or not csrf or not sender_mid.isdigit():
            logger.warning(f"[BiliBot] 发送B站{label}失败：登录 Cookie、CSRF 或 Bot UID 不完整")
            return False
        if not receiver_mid.isdigit():
            logger.warning(f"[BiliBot] 发送B站{label}失败：接收 UID 未填写或格式错误")
            return False
        if sender_mid == receiver_mid:
            logger.warning(f"[BiliBot] 发送B站{label}失败：接收 UID 与 Bot UID 相同")
            return False
        if not isinstance(content, dict) or not content:
            logger.warning(f"[BiliBot] 发送B站{label}失败：消息内容为空")
            return False
        payload = {
            "msg[sender_uid]": sender_mid,
            "msg[receiver_id]": receiver_mid,
            "msg[receiver_type]": 1,
            "msg[msg_type]": int(msg_type),
            "msg[msg_status]": 0,
            "msg[dev_id]": str(uuid.uuid4()).upper(),
            "msg[timestamp]": int(time.time()),
            "msg[new_face_version]": 0,
            "msg[content]": json.dumps(
                content,
                ensure_ascii=False,
                separators=(",", ":"),
            ),
            "csrf": csrf,
            "csrf_token": csrf,
            "from_firework": 0,
            "build": 0,
            "mobi_app": "web",
        }
        headers = {
            **self._headers(),
            "Origin": "https://message.bilibili.com",
            "Referer": "https://message.bilibili.com/",
        }
        try:
            result, _ = await self._http_post(
                BILI_PRIVATE_MSG_SEND_URL,
                headers=headers,
                data=payload,
                retries=0,
            )
            code = result.get("code", -1)
            if code == 0:
                return True
            logger.warning(
                f"[BiliBot] 发送B站{label}失败({receiver_mid}): "
                f"code={code} {result.get('message', '')}"
            )
            return False
        except Exception as e:
            logger.warning(f"[BiliBot] 发送B站{label}异常({receiver_mid}): {e}")
            return False

    async def _send_bili_private_message(self, receiver_mid, text):
        """通过 B站网页私信发送纯文本；写操作不自动重试，避免重复发送。"""
        message = str(text or "").strip()
        if not message:
            logger.warning("[BiliBot] 发送B站私信失败：消息为空")
            return False
        return await self._send_bili_private_payload(
            receiver_mid,
            1,
            {"content": message},
        )

    async def _send_bili_private_video_share(self, receiver_mid, video_info):
        """通过 B站网页私信发送原生视频分享卡片。"""
        info = video_info if isinstance(video_info, dict) else {}
        bvid = str(info.get("bvid", "") or "").strip()
        aid = info.get("aid") or info.get("oid") or info.get("id")
        try:
            aid = int(aid)
        except (TypeError, ValueError):
            aid = 0
        if not bvid or aid <= 0:
            logger.warning("[BiliBot] 发送B站视频私信失败：视频 BV 号或 aid 无效")
            return False
        content = {
            "author": str(info.get("owner_name", "") or ""),
            "headline": "",
            "id": aid,
            "source": 5,
            "thumb": str(info.get("pic", "") or ""),
            "title": str(info.get("title", "") or bvid),
            "bvid": bvid,
        }
        return await self._send_bili_private_payload(
            receiver_mid,
            7,
            content,
            label="视频私信",
        )

    # ── 关注列表 ──
    async def get_followings(self, mid=None):
        target = mid or self.config.get("DEDE_USER_ID", "")
        try:
            d, _ = await self._http_get("https://api.bilibili.com/x/relation/followings", params={"vmid": target, "ps": 50, "pn": 1})
            if d["code"] == 0:
                return [i["mid"] for i in d.get("data", {}).get("list", [])]
        except Exception as e:
            logger.error(f"[BiliBot] 获取关注列表失败: {e}")
        return []

    # ── 视频信息 ──
    async def _oid_to_bvid(self, oid):
        try:
            d, _ = await self._http_get("https://api.bilibili.com/x/web-interface/view", params={"aid": oid})
            if d["code"] == 0:
                return d["data"].get("bvid", "")
        except Exception:
            pass
        return ""

    async def _get_video_info(self, oid):
        try:
            d, _ = await self._http_get("https://api.bilibili.com/x/web-interface/view", params={"aid": oid})
            if d["code"] == 0:
                v = d["data"]
                return {
                    "bvid": v.get("bvid", ""), "title": v.get("title", ""), "desc": v.get("desc", ""),
                    "owner_name": v.get("owner", {}).get("name", ""), "owner_mid": v.get("owner", {}).get("mid", ""),
                    "tname": v.get("tname", ""), "duration": v.get("duration", 0), "pic": v.get("pic", ""),
                    "cid": v.get("cid", 0),
                }
        except Exception as e:
            logger.error(f"[BiliBot] 获取视频信息失败：{e}")
        return None

    async def _get_video_subtitles_timed(self, bvid, cid, duration=0.0):
        """取字幕并保留时间轴，返回 [{"from": 秒, "to": 秒, "text": str}, ...]。

        旧实现把 body 的 content 拼成一整段就丢了 from/to，于是两件事做不了：
        ①长视频只能保留开头（只能按字数硬截，无法按段取）；
        ②分段看画面时没法把「这一段的字幕」配给这一段。
        这里只负责取全量，截断交给调用方按档位决定（subtitle_chars）。
        """
        if not bvid or not cid:
            return []
        try:
            d, _ = await self._http_get(
                "https://api.bilibili.com/x/player/v2",
                params={"bvid": bvid, "cid": cid},
            )
            if not isinstance(d, dict) or d.get("code") != 0:
                return []
            subtitles = (d.get("data") or {}).get("subtitle", {}).get("subtitles", [])
            if not subtitles:
                return []
            # 按优先级逐条尝试，而不是「取第一条命中」。原先单取第一条时，一条坏轨
            # 就让整条视频哑掉，哪怕后面还有一条正常的中文轨（2026-12-08 复核）。
            rejected = []
            for candidate in order_tracks(subtitles):
                lan = str(candidate.get("lan") or "?")
                subtitle_id = candidate.get("id_str") or candidate.get("id", "?")
                sub_url = candidate.get("subtitle_url", "")
                if not sub_url:
                    rejected.append(f"{lan}:no_url")
                    continue
                # AI 字幕 URL 里带着 aid+cid：stem 里找不到当前 cid 基本就是别条视频的字幕。
                belongs, why = subtitle_url_belongs_to(sub_url, cid)
                if belongs is False:
                    rejected.append(f"{lan}:{why}")
                    continue
                segments = await self._fetch_subtitle_segments(sub_url)
                if not segments:
                    rejected.append(f"{lan}:parse_empty")
                    continue
                ok, reason = validate_segments(segments, duration)
                if not ok:
                    rejected.append(f"{lan}:{reason}")
                    continue
                total_chars = sum(len(s["text"]) for s in segments)
                logger.info(
                    f"[BiliBot] 📝 获取候选字幕: bvid={bvid} cid={cid} "
                    f"lan={lan} id={subtitle_id} {len(segments)}条 {total_chars}字"
                )
                if rejected:
                    logger.info(f"[BiliBot] 已跳过不可用字幕轨: {', '.join(rejected)}")
                return segments
            if rejected:
                logger.warning(
                    f"[BiliBot] 字幕轨全部未通过校验 bvid={bvid} cid={cid}: {', '.join(rejected)}"
                )
            return []
        except Exception as e:
            logger.debug(f"[BiliBot] 字幕获取失败: {e}")
            return []

    async def _fetch_subtitle_segments(self, sub_url):
        """下载并解析字幕 JSON。URL 归一（补协议、剥查询串）交给 subtitle_guard。"""
        url = parse_subtitle_url(sub_url)
        if not url:
            return []
        sub_data, _ = await self._http_get(url)
        if not isinstance(sub_data, dict):
            return []
        body = sub_data.get("body", [])
        if not body:
            return []
        segments = []
        for item in body:
            # 单条轨道里可能混进非对象片段：跳过它，不要让它连累整条轨道。
            if not isinstance(item, dict):
                continue
            text = str(item.get("content") or "").strip()
            if not text:
                continue
            try:
                begin = float(item.get("from") or 0)
            except (TypeError, ValueError):
                begin = 0.0
            try:
                end = float(item.get("to") or 0)
            except (TypeError, ValueError):
                end = begin
            segments.append({"from": begin, "to": end, "text": text})
        return segments

    async def _get_video_subtitles(self, bvid, cid, limit=20000, duration=0.0):
        """取字幕纯文本（兼容旧调用方）。截断上限由调用方按档位决定。

        原先这里硬编码 2000 字，把 unlimited 档 20000 字的配置整个吃掉。
        """
        segments = await self._get_video_subtitles_timed(bvid, cid, duration=duration)
        if not segments:
            return ""
        full_text = " ".join(s["text"] for s in segments)
        try:
            limit = max(0, int(limit))
        except (TypeError, ValueError):
            limit = 20000
        if limit and len(full_text) > limit:
            return full_text[:limit] + "…（字幕过长已截断）"
        return full_text

    @staticmethod
    def _subtitle_slice_timed(segments, start, end, limit=800):
        """同 _subtitle_slice，但每句带 ``[mm:ss]``（原视频绝对时间）。

        没有时间戳时，画面与对白是两份无法对齐的证据；模型只能写「这一段在说话」。
        """
        if not segments:
            return ""
        lines = []
        total = 0
        for item in segments:
            try:
                begin = float(item.get("from") or 0)
                finish = float(item.get("to") or begin)
            except (TypeError, ValueError):
                continue
            if begin >= end or finish < start:
                continue
            text = str(item.get("text") or "")
            if not text:
                continue
            stamp = int(max(0, begin))
            line = "[%02d:%02d] %s" % (stamp // 60, stamp % 60, text)
            if total + len(line) > max(0, int(limit)):
                break
            lines.append(line)
            total += len(line) + 1
        return "\n".join(lines)

    @staticmethod
    def _subtitle_slice(segments, start, end, limit=600):
        """取 [start, end) 区间内的字幕并限长。分段看画面时配给该段。"""
        if not segments:
            return ""
        picked = []
        for item in segments:
            try:
                begin = float(item.get("from") or 0)
                finish = float(item.get("to") or begin)
            except (TypeError, ValueError):
                continue
            if begin < end and finish >= start:
                text = str(item.get("text") or "")
                if text:
                    picked.append(text)
        return " ".join(picked)[:max(0, int(limit))]

    async def _get_official_ai_summary(self, bvid, cid, up_mid=0):
        """B站官方 AI 总结：0 token 拿到带时间戳的分段提纲。

        匿名请求返回 -403（需要登录态），小 UP / 新稿也可能没生成；任何失败都返回 {}，
        不影响主链路。返回 {"summary": str, "outline": [{"t": 秒, "title", "points"}]}。
        """
        if not bvid or not cid:
            return {}
        try:
            d, _ = await self._wbi_get(
                "https://api.bilibili.com/x/web-interface/view/conclusion/get",
                {"bvid": bvid, "cid": cid, "up_mid": up_mid or 0},
            )
            data = (d or {}).get("data") or {}
            if data.get("code") != 0:
                return {}
            model = data.get("model_result") or {}
            summary = str(model.get("summary") or "").strip()
            outline = []
            for item in (model.get("outline") or []):
                points = [
                    str(p.get("content") or "").strip()
                    for p in (item.get("part_outline") or [])
                ]
                try:
                    at = int(item.get("timestamp") or 0)
                except (TypeError, ValueError):
                    at = 0
                outline.append({
                    "t": at,
                    "title": str(item.get("title") or "").strip(),
                    "points": [p for p in points if p],
                })
            if not summary and not outline:
                return {}
            logger.info(
                f"[BiliBot] 🧠 官方AI总结: bvid={bvid} 摘要{len(summary)}字 {len(outline)}段提纲"
            )
            return {"summary": summary, "outline": outline}
        except Exception as e:
            logger.debug(f"[BiliBot] 官方AI总结获取失败: {e}")
            return {}

    async def _get_video_chapters(self, bvid, cid):
        """取章节看点（view_points）。匿名可读；没有章节的视频返回 []。"""
        if not bvid or not cid:
            return []
        try:
            d, _ = await self._wbi_get(
                "https://api.bilibili.com/x/player/wbi/v2",
                {"bvid": bvid, "cid": cid},
            )
            if not isinstance(d, dict) or d.get("code") != 0:
                return []
            chapters = []
            for item in ((d.get("data") or {}).get("view_points") or []):
                content = str(item.get("content") or "").strip()
                if not content:
                    continue
                try:
                    begin = int(item.get("from") or 0)
                except (TypeError, ValueError):
                    begin = 0
                chapters.append({"from": begin, "content": content})
            if chapters:
                logger.info(f"[BiliBot] 📑 章节: bvid={bvid} {len(chapters)}段")
            return chapters
        except Exception as e:
            logger.debug(f"[BiliBot] 章节获取失败: {e}")
            return []

    async def _get_video_danmaku(self, cid):
        """取视频弹幕（匿名可用，实测 1200 条 / 131KB）。返回 [{"t": 秒, "text": str}]。"""
        if not cid:
            return []
        try:
            text, _ = await self._http_get_text(
                "https://api.bilibili.com/x/v1/dm/list.so",
                params={"oid": int(cid)},
            )
            rows = []
            for head, content in re.findall(
                r'<d p="([^"]*)"[^>]*>([^<]*)</d>', str(text or "")
            ):
                body = content.strip()
                if not body:
                    continue
                try:
                    at = int(float(str(head).split(",")[0] or 0))
                except (TypeError, ValueError):
                    at = 0
                rows.append({"t": at, "text": body})
            if rows:
                logger.info(f"[BiliBot] 💬 弹幕: cid={cid} {len(rows)}条")
            return rows
        except Exception as e:
            logger.debug(f"[BiliBot] 弹幕获取失败: {e}")
            return []

    # 低信号弹幕：只在样本足够多时才启用过滤，避免把冷门视频的有效信息滤没。
    _DANMAKU_LOW_SIGNAL = (
        "打卡", "考古", "空降", "前排", "第一", "666", "233", "哈哈哈", "泪目",
        "签到", "路过", "来了", "好看", "好听", "喜欢", "沙发",
    )
    _DANMAKU_LOW_SIGNAL_MIN_TOTAL = 200

    @staticmethod
    def _danmaku_norm(text):
        """笑声归一与去噪：把同一种反应的不同写法收敛成一条。"""
        body = str(text or "").strip()
        if not body:
            return ""
        # 连续「哈」压到 3 个、连续同一字符压到 3 个（「啊啊啊啊」→「啊啊啊」）
        body = re.sub(r"[哈]{4,}", "哈哈哈", body)
        body = re.sub(r"([啊呀哇嗯哦诶])\1{2,}", r"\1\1\1", body)
        return body.strip()

    @staticmethod
    def _danmaku_similar(a, b):
        """短句近似判重：字符集合 Jaccard。长句一律视为不同，避免误合并。"""
        left, right = str(a or ""), str(b or "")
        if not left or not right:
            return False
        if len(left) > 12 or len(right) > 12:
            return left == right
        la, lb = set(left), set(right)
        if not la or not lb:
            return False
        return len(la & lb) / len(la | lb) >= 0.6

    @classmethod
    def _pick_danmaku_peaks(cls, buckets, bucket_sec, peak_windows):
        """挑弹幕密度最高的若干**不相邻**时间窗。

        原实现把所有桶按时间顺序铺开后 ``[:max_chars]`` 截断，长视频（200+ 桶）
        等于只保留开头，后半段的高潮全被砍掉（2026-12-08 复核）。
        """
        ordered = sorted(buckets.items(), key=lambda kv: (-len(kv[1]), kv[0]))
        picked = []
        for key, _items in ordered:
            if len(picked) >= max(1, int(peak_windows)):
                break
            if any(abs(key - other) < bucket_sec * 2 for other in picked):
                continue
            picked.append(key)
        picked.sort()
        return picked

    @classmethod
    def _digest_danmaku(cls, rows, bucket_sec=30, per_bucket=3, max_chars=1200, peak_windows=3):
        """把弹幕压成「时间段 → 高频反应」，绝不原文投喂。

        弹幕的价值是「观众在哪一刻炸了」，不是逐条内容。这里只保留密度最高的几个
        时间窗（而不是按时间平铺再截断），并在窗口内做归一与近重复合并。
        """
        if not rows:
            return ""
        bucket_sec = max(1, int(bucket_sec))
        buckets = {}
        for item in rows:
            try:
                at = int(item.get("t") or 0)
            except (TypeError, ValueError):
                continue
            key = (at // bucket_sec) * bucket_sec
            body = cls._danmaku_norm(item.get("text"))
            if body:
                buckets.setdefault(key, []).append(body)
        if not buckets:
            return ""
        total = sum(len(v) for v in buckets.values())
        drop_low_signal = total > cls._DANMAKU_LOW_SIGNAL_MIN_TOTAL
        lines = []
        for key in cls._pick_danmaku_peaks(buckets, bucket_sec, peak_windows):
            pool = buckets[key]
            if drop_low_signal:
                filtered = [
                    t for t in pool
                    if not any(word in t for word in cls._DANMAKU_LOW_SIGNAL)
                ]
                # 全被滤掉就退回原池，避免该窗口彻底消失。
                pool = filtered or pool
            picked = []
            for text, _count in Counter(pool).most_common(per_bucket * 4):
                if any(cls._danmaku_similar(text, kept) for kept in picked):
                    continue
                picked.append(text)
                if len(picked) >= max(1, int(per_bucket)):
                    break
            if picked:
                lines.append("%02d:%02d %s" % (key // 60, key % 60, " / ".join(picked)))
        return "\n".join(lines)[:max(0, int(max_chars))]

    async def _get_video_tags(self, bvid):
        try:
            d, _ = await self._http_get("https://api.bilibili.com/x/tag/archive/tags", params={"bvid": bvid})
            if d["code"] == 0:
                return [t.get("tag_name", "") for t in d.get("data", []) if t.get("tag_name")]
        except Exception:
            pass
        return []

    async def _get_hot_comments(self, oid, limit=10):
        """取热评正文（含楼中楼预览）喂给 LLM。

        只打一次列表接口、不额外翻页；``replies`` 里挂的是二级回复的预览，
        也就是楼中楼里真正在对话的那部分，丢掉会让 LLM 看不到评论区上下文。
        """

        def _texts(items, depth=0):
            out = []
            if not isinstance(items, list) or depth > 3:
                return out
            for item in items:
                if not isinstance(item, dict):
                    continue
                content = item.get("content")
                message = str((content if isinstance(content, dict) else {}).get("message") or "").strip()
                if message:
                    out.append(message[:100])
                out.extend(_texts(item.get("replies"), depth + 1))
            return out

        try:
            d, _ = await self._http_get("https://api.bilibili.com/x/v2/reply/main", params={"oid": oid, "type": 1, "mode": 3, "ps": limit})
            if d["code"] == 0:
                return _texts(d.get("data", {}).get("replies", []) or [])
        except Exception:
            pass
        return []

    async def _get_video_oid(self, bvid):
        try:
            d, _ = await self._http_get("https://api.bilibili.com/x/web-interface/view", params={"bvid": bvid})
            if d.get("code") == 0:
                return d["data"]["aid"]
        except Exception:
            pass
        return None

    async def _resolve_video_aid(self, raw):
        """把模型或用户给的视频标识解析成数字 aid。

        标识形态并不统一：``watch_video`` 给的是 aid，``search_bilibili`` 给的是
        BV 号，用户还可能直接贴整条链接。写操作接口只收 aid，所以统一在这里收口；
        解析失败要返回可读原因，不能留给调用方 ``int()`` 崩掉——那样异常会被
        外层吞成「操作失败」，日志里只剩一句 int() 报错。

        返回 ``(aid, error)``：成功时 error 为空串。
        """
        text = str(raw or "").strip()
        if not text:
            return None, "缺少视频标识"
        if text.isdigit():
            return int(text), ""
        av_match = re.search(r"(?:^|[^0-9A-Za-z])av(\d+)", text, re.IGNORECASE)
        if av_match:
            return int(av_match.group(1)), ""
        aid_param = re.search(r"[?&]aid=(\d+)", text)
        if aid_param:
            return int(aid_param.group(1)), ""
        match = re.search(r"BV[0-9A-Za-z]{10}", text)
        if match:
            # BV 号本身大小写敏感，只归一化前缀，后缀原样保留
            bvid = "BV" + match.group(0)[2:]
            aid = await self._get_video_oid(bvid)
            if aid:
                return int(aid), ""
            return None, f"BV 号 {bvid} 解析失败（视频不存在或接口异常）"
        return None, f"无法识别的视频标识「{text[:40]}」（需要数字 aid、BV 号或视频链接）"

    # ── 互动 ──
    async def _like_video(self, aid, error_sink=None):
        if not _screen_write_call(self, "like", error_sink):
            return False
        try:
            d, _ = await self._http_post("https://api.bilibili.com/x/web-interface/archive/like", data={"aid": aid, "like": 1, "csrf": self.config.get("BILI_JCT", "")}, retries=0)
            code = d.get("code", -1)
            if code == 0:
                _note_write_call(self, "like", 0, error_sink)
                return True
            if code == -101:
                logger.warning("[BiliBot] 点赞失败：Cookie 已失效")
            elif code == -403:
                logger.warning("[BiliBot] 点赞失败：访问被限制（可能触发风控）")
            else:
                logger.warning(f"[BiliBot] 点赞失败({aid}): code={code} {d.get('message', '')}")
            _note_write_call(self, "like", code, error_sink)
            if code not in self._RISK_CODES:
                _record_write_error(error_sink, code, d.get("message", ""))
            return False
        except Exception as e:
            logger.warning(f"[BiliBot] 点赞异常({aid}): {e}")
            _record_write_error(error_sink, None, f"请求异常：{e}")
            return False

    async def _coin_video(self, aid, num=1, error_sink=None):
        try:
            d, _ = await self._http_post("https://api.bilibili.com/x/web-interface/coin/add", data={"aid": aid, "multiply": num, "select_like": 0, "csrf": self.config.get("BILI_JCT", "")}, retries=0)
            code = d.get("code", -1)
            if code == 0:
                return True
            if code == -101:
                logger.warning("[BiliBot] 投币失败：Cookie 已失效")
            elif code == -403:
                logger.warning("[BiliBot] 投币失败：访问被限制（可能触发风控）")
            else:
                logger.warning(f"[BiliBot] 投币失败({aid}): code={code} {d.get('message', '')}")
            _record_write_error(error_sink, code, d.get("message", ""))
            return False
        except Exception as e:
            logger.warning(f"[BiliBot] 投币异常({aid}): {e}")
            _record_write_error(error_sink, None, f"请求异常：{e}")
            return False

    async def _fav_video(self, aid, error_sink=None):
        try:
            d, _ = await self._http_get("https://api.bilibili.com/x/v3/fav/folder/created/list-all", params={"up_mid": self.config.get("DEDE_USER_ID", ""), "type": 2})
            if d["code"] != 0:
                if d["code"] == -101:
                    logger.warning("[BiliBot] 获取收藏夹失败：Cookie 已失效")
                _record_write_error(error_sink, d.get("code"), d.get("message", ""))
                return False
            fav_list = d.get("data", {}).get("list") or []
            if not fav_list:
                logger.warning("[BiliBot] 收藏夹列表为空，无法收藏")
                _record_write_error(error_sink, None, "收藏夹列表为空，需要先在B站建一个收藏夹")
                return False
            fav_id = fav_list[0]["id"]
            d2, _ = await self._http_post("https://api.bilibili.com/x/v3/fav/resource/deal", data={"rid": aid, "type": 2, "add_media_ids": fav_id, "csrf": self.config.get("BILI_JCT", "")}, retries=0)
            code = d2.get("code", -1)
            if code == 0:
                return True
            logger.warning(f"[BiliBot] 收藏失败({aid}): code={code} {d2.get('message', '')}")
            _record_write_error(error_sink, code, d2.get("message", ""))
            return False
        except Exception as e:
            logger.warning(f"[BiliBot] 收藏异常({aid}): {e}")
            _record_write_error(error_sink, None, f"请求异常：{e}")
            return False

    async def _follow_user(self, mid, error_sink=None):
        try:
            d, _ = await self._http_post("https://api.bilibili.com/x/relation/modify", data={"fid": mid, "act": 1, "re_src": 11, "csrf": self.config.get("BILI_JCT", "")}, retries=0)
            code = d.get("code", -1)
            if code == 0:
                return True
            _record_write_error(error_sink, code, d.get("message", ""))
            if code == -101:
                logger.warning("[BiliBot] 关注失败：Cookie 已失效")
            elif code == -403:
                logger.warning("[BiliBot] 关注失败：访问被限制（可能触发风控）")
            else:
                logger.warning(f"[BiliBot] 关注失败({mid}): code={code} {d.get('message', '')}")
            return False
        except Exception as e:
            _record_write_error(error_sink, None, f"请求异常：{e}")
            logger.warning(f"[BiliBot] 关注异常({mid}): {e}")
            return False

    # ── 图片上传 ──
    async def _upload_image_to_bilibili(self, image_path):
        try:
            with open(image_path, "rb") as f:
                img_data = f.read()
            form = aiohttp.FormData()
            form.add_field('file_up', img_data, filename='image.png', content_type='image/png')
            form.add_field('category', 'daily')
            form.add_field('csrf', self.config.get("BILI_JCT", ""))
            headers = {"Cookie": self._headers()["Cookie"], "User-Agent": USER_AGENT, "Referer": "https://www.bilibili.com"}
            async with plugin_http_session(self.config) as s:
                async with s.post(BILI_UPLOAD_IMAGE_URL, headers=headers, data=form, timeout=aiohttp.ClientTimeout(total=30)) as r:
                    result = await r.json()
            if result.get("code") == 0:
                img_info = result["data"]
                logger.info("[BiliBot] 📤 图片上传成功")
                return {"img_src": img_info["image_url"], "img_width": img_info["image_width"], "img_height": img_info["image_height"], "img_size": int(os.path.getsize(image_path))}
            else:
                logger.warning(f"[BiliBot] 图片上传失败: {result}")
                return None
        except Exception as e:
            logger.error(f"[BiliBot] 图片上传异常: {e}")
            return None

    # ── 动态发送 ──
    async def _post_dynamic_text(self, text):
        data = {
            "dynamic_id": 0, "type": 4, "rid": 0, "content": text,
            "up_choose_comment": 0, "up_close_comment": 0,
            "extension": '{"emoji_type":1,"from":{"emoji_type":1},"flag_cfg":{}}',
            "at_uids": "", "ctrl": "[]",
            "csrf_token": self.config.get("BILI_JCT", ""), "csrf": self.config.get("BILI_JCT", ""),
        }
        try:
            result, _ = await self._http_post(BILI_DYNAMIC_TEXT_URL, data=data, retries=0)
            if result.get("code") == 0:
                logger.info("[BiliBot] ✅ 纯文字动态发送成功")
                return True
            else:
                logger.warning(f"[BiliBot] 动态发送失败: {result}")
                return False
        except Exception as e:
            logger.error(f"[BiliBot] 动态发送异常: {e}")
            return False

    async def _post_dynamic_with_image(self, text, img_info, image_state=None):
        params = {"csrf": self.config.get("BILI_JCT", "")}
        payload = {"dyn_req": {"content": {"contents": [{"raw_text": text, "type": 1, "biz_id": ""}]}, "pics": [img_info], "scene": 2}}
        if isinstance(image_state, dict):
            image_state.setdefault("sent", False)
        try:
            headers = {**self._headers(), "Content-Type": "application/json"}
            async with plugin_http_session(self.config) as s:
                async with s.post(BILI_DYNAMIC_IMAGE_URL, params=params, headers=headers, json=payload, timeout=aiohttp.ClientTimeout(total=30)) as r:
                    result = await r.json()
            if result.get("code") == 0:
                if isinstance(image_state, dict):
                    image_state["sent"] = True
                logger.info("[BiliBot] ✅ 带图动态发送成功")
                return True
            else:
                logger.warning(f"[BiliBot] 带图动态失败: {result}，尝试纯文字...")
                return await self._post_dynamic_text(text)
        except Exception as e:
            # 请求可能已在服务端生效、只是响应没读到；再补发纯文字会变成两条动态。
            if isinstance(image_state, dict):
                image_state["sent"] = None
            logger.error(f"[BiliBot] 带图动态异常（不补发纯文字）: {e}")
            return False

    # ── UP主最新视频 ──
    async def _get_up_latest_video(self, mid):
        try:
            d, _ = await self._wbi_get("https://api.bilibili.com/x/space/wbi/arc/search", {"mid": mid, "ps": 1, "pn": 1, "order": "pubdate"})
            if d.get("code") != 0:
                return None
            vlist = d.get("data", {}).get("list", {}).get("vlist", [])
            if not vlist:
                return None
            v = vlist[0]
            return {"bvid": v["bvid"], "title": v["title"], "desc": v.get("description", ""), "up_name": v["author"], "up_mid": mid, "pubdate": v["created"], "pic": v.get("pic", "")}
        except Exception as e:
            logger.error(f"[BiliBot] 获取UP主最新视频失败: {e}")
            return None

    # ── B站搜索 & UP主查询 API ──

    async def search_bilibili_videos(self, keyword, ps=5):
        """搜索B站视频，返回视频列表"""
        try:
            d, _ = await self._wbi_get("https://api.bilibili.com/x/web-interface/wbi/search/type", {
                "keyword": keyword, "search_type": "video",
                "page": 1, "page_size": ps, "order": "totalrank",
            })
            if d.get("code") != 0:
                logger.debug(f"[BiliBot] 搜索视频失败: code={d.get('code')} msg={d.get('message')}")
                return []
            results = []
            for v in (d.get("data") or {}).get("result", [])[:ps]:
                title = re.sub(r"<[^>]+>", "", v.get("title", ""))
                results.append({
                    "bvid": v.get("bvid", ""),
                    "title": title,
                    "author": v.get("author", ""),
                    "mid": v.get("mid", ""),
                    "play": v.get("play", 0),
                    "danmaku": v.get("video_review", 0),
                    "desc": v.get("description", "")[:100],
                    "duration": v.get("duration", ""),
                    "pubdate": v.get("pubdate", 0),
                })
            return results
        except Exception as e:
            logger.error(f"[BiliBot] 搜索视频异常: {e}")
            return []

    async def search_bilibili_users(self, keyword, ps=3):
        """搜索B站用户/UP主"""
        try:
            d, _ = await self._wbi_get("https://api.bilibili.com/x/web-interface/wbi/search/type", {
                "keyword": keyword, "search_type": "bili_user",
                "page": 1, "page_size": ps,
            })
            if d.get("code") != 0:
                return []
            results = []
            for u in (d.get("data") or {}).get("result", [])[:ps]:
                results.append({
                    "mid": u.get("mid", ""),
                    "uname": u.get("uname", ""),
                    "fans": u.get("fans", 0),
                    "videos": u.get("videos", 0),
                    "sign": u.get("usign", "")[:80],
                    "level": u.get("level", 0),
                })
            return results
        except Exception as e:
            logger.error(f"[BiliBot] 搜索用户异常: {e}")
            return []

    async def get_up_info(self, mid):
        """获取UP主详细信息"""
        try:
            d, _ = await self._wbi_get("https://api.bilibili.com/x/space/wbi/acc/info", {"mid": mid})
            if d.get("code") != 0:
                return None
            data = d.get("data") or {}
            return {
                "mid": data.get("mid"),
                "name": data.get("name", ""),
                "sign": data.get("sign", ""),
                "level": data.get("level", 0),
                "fans_badge": data.get("fans_badge", False),
                "official_title": (data.get("official") or {}).get("title", ""),
                "vip_label": (data.get("vip") or {}).get("label", {}).get("text", ""),
            }
        except Exception as e:
            logger.error(f"[BiliBot] 获取UP主信息失败: {e}")
            return None

    async def get_up_recent_videos(self, mid, ps=5):
        """获取UP主最近的N个视频"""
        try:
            d, _ = await self._wbi_get("https://api.bilibili.com/x/space/wbi/arc/search", {
                "mid": mid, "ps": ps, "pn": 1, "order": "pubdate",
            })
            if d.get("code") != 0:
                return []
            vlist = (d.get("data") or {}).get("list", {}).get("vlist", [])
            results = []
            for v in vlist[:ps]:
                results.append({
                    "bvid": v.get("bvid", ""),
                    "title": v.get("title", ""),
                    "desc": v.get("description", "")[:80],
                    "play": v.get("play", 0),
                    "created": v.get("created", 0),
                })
            return results
        except Exception as e:
            logger.error(f"[BiliBot] 获取UP主视频列表失败: {e}")
            return []

    async def get_up_recent_dynamics(self, mid, limit=5):
        """获取UP主最近的动态"""
        try:
            d, _ = await self._http_get(
                "https://api.bilibili.com/x/polymer/web-dynamic/v1/feed/space",
                params={
                    "host_mid": mid, "offset": "",
                    "timezone_offset": -480,
                    "features": "itemOpusStyle,listOnlyfans,opusBigCover,onlyfansVote",
                },
            )
            if d.get("code") != 0:
                return []
            results = []
            for item in ((d.get("data") or {}).get("items") or [])[:limit]:
                modules = item.get("modules") or {}
                author = modules.get("module_author") or {}
                dynamic = modules.get("module_dynamic") or {}
                desc = (dynamic.get("desc") or {}).get("text", "")
                # opus格式
                major = dynamic.get("major") or {}
                if not desc and major.get("type") == "MAJOR_TYPE_OPUS":
                    opus = major.get("opus") or {}
                    desc = (opus.get("summary") or {}).get("text", "") or opus.get("title", "")
                results.append({
                    "dynamic_id": item.get("id_str", ""),
                    "type": item.get("type", ""),
                    "text": desc[:120] if desc else "",
                    "pub_time": author.get("pub_time", ""),
                })
            return results
        except Exception as e:
            logger.error(f"[BiliBot] 获取UP主动态失败: {e}")
            return []

    async def get_following_updates(self, limit=20):
        """获取关注列表的最新动态流（今日更新）"""
        try:
            try:
                limit = int(limit)
            except (TypeError, ValueError):
                limit = 20
            limit = max(1, min(50, limit))
            d, _ = await self._http_get(
                "https://api.bilibili.com/x/polymer/web-dynamic/v1/feed/all",
                params={
                    "timezone_offset": -480, "type": "all", "offset": "",
                    "features": "itemOpusStyle,listOnlyfans,opusBigCover,onlyfansVote",
                },
            )
            if d.get("code") != 0:
                logger.debug(f"[BiliBot] 关注动态流获取失败: code={d.get('code')}")
                return []
            results = []
            from datetime import datetime
            today = datetime.now().strftime("%Y-%m-%d")
            for item in ((d.get("data") or {}).get("items") or [])[:limit]:
                modules = item.get("modules") or {}
                author = modules.get("module_author") or {}
                dynamic = modules.get("module_dynamic") or {}
                # 时间戳
                raw_pub_ts = author.get("pub_ts", 0)
                try:
                    pub_ts = int(float(str(raw_pub_ts).strip())) if raw_pub_ts else 0
                    if pub_ts > 10_000_000_000:  # 兼容毫秒时间戳
                        pub_ts //= 1000
                except (TypeError, ValueError, OverflowError):
                    pub_ts = 0
                if pub_ts:
                    try:
                        pub_date = datetime.fromtimestamp(pub_ts).strftime("%Y-%m-%d")
                    except (OSError, OverflowError, ValueError):
                        logger.debug(f"[BiliBot] 已忽略异常动态时间戳: {raw_pub_ts!r}")
                        pub_date = today
                    if pub_date != today:
                        continue  # 只要今天的
                pub_time = author.get("pub_time", "")
                up_name = author.get("name", "")
                up_mid = str(author.get("mid", ""))
                # 动态文字
                desc = (dynamic.get("desc") or {}).get("text", "")
                major = dynamic.get("major") or {}
                major_type = major.get("type", "")
                if not desc and (major_type == "MAJOR_TYPE_OPUS" or "opus" in major):
                    opus = major.get("opus") or {}
                    desc = (opus.get("summary") or {}).get("text", "") or opus.get("title", "")
                # 视频投稿
                video_title = ""
                video_bvid = ""
                if major_type == "MAJOR_TYPE_ARCHIVE":
                    archive = major.get("archive") or {}
                    video_title = archive.get("title", "")
                    video_bvid = archive.get("bvid", "")
                # 直播动态
                live_title = ""
                if major_type in ("MAJOR_TYPE_LIVE", "MAJOR_TYPE_LIVE_RCMD"):
                    live = major.get("live") or major.get("live_rcmd") or {}
                    # live_rcmd 的内容可能嵌套在 content 里（JSON字符串）
                    if "content" in live:
                        try:
                            import json
                            live_content = json.loads(live["content"]) if isinstance(live["content"], str) else live["content"]
                            live_title = live_content.get("title", "") or live_content.get("live_play_info", {}).get("title", "")
                        except Exception:
                            live_title = ""
                    else:
                        live_title = live.get("title", "")
                dyn_type = item.get("type", "")
                # 未识别的类型打日志
                if not desc and not video_title and not live_title:
                    logger.debug(f"[BiliBot] 关注动态无内容: up={up_name} type={dyn_type} major_type={major_type} keys={list(major.keys())}")
                image_urls = []
                opus = major.get("opus") or {}
                image_urls.extend(pic.get("url", "") for pic in (opus.get("pics") or []) if pic.get("url"))
                draw = major.get("draw") or {}
                image_urls.extend(pic.get("src", "") for pic in (draw.get("items") or []) if pic.get("src"))
                results.append({
                    "dynamic_id": str(item.get("id_str") or item.get("id") or ""),
                    "up_name": up_name,
                    "up_mid": up_mid,
                    "type": dyn_type,
                    "major_type": major_type,
                    "text": desc[:500] if desc else "",
                    "image_urls": image_urls[:9],
                    "video_title": video_title,
                    "video_bvid": video_bvid,
                    "live_title": live_title,
                    "pub_time": pub_time,
                })
            return results
        except Exception as e:
            logger.error(f"[BiliBot] 获取关注动态流失败: {e}")
            return []

    async def get_following_live(self):
        """查看关注的人谁在直播"""
        try:
            d, _ = await self._http_get(
                "https://api.live.bilibili.com/xlive/web-ucenter/v1/xfetter/FeedList",
                params={"page": 1, "pagesize": 20},
            )
            if not isinstance(d, dict) or d.get("code") != 0:
                logger.debug(f"[BiliBot] 直播列表获取失败: {d.get('code') if isinstance(d, dict) else type(d)}")
                return []
            results = []
            for item in ((d.get("data") or {}).get("list") or []):
                results.append({
                    "uname": item.get("uname", ""),
                    "mid": str(item.get("uid", "")),
                    "title": item.get("title", ""),
                    "room_id": item.get("roomid", ""),
                    "area_name": item.get("area_v2_name", "") or item.get("area_name", ""),
                    "online": item.get("online", 0),
                    "link": f"https://live.bilibili.com/{item.get('roomid', '')}",
                })
            return results
        except Exception as e:
            logger.error(f"[BiliBot] 获取关注直播列表失败: {e}")
            return []
