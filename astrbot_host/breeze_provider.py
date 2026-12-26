"""插件自带的 Breeze Blue TTS Provider 适配器。

官方 AstrBot 主线没有 breezeblue_tts_api 适配器，而插件的「模型与语音服务 →
新建连接」需要该 Provider 类型才能创建连接。本模块在宿主尚未注册同名类型时补一个
最小实现，并提供一份模板供类型下拉与创建校验使用。

模块顶层不导入 astrbot：pytest 环境没有宿主包，所有宿主导入都放在函数内部，
这样本模块可以直接 import 而不会连带拉起宿主依赖。
"""

from __future__ import annotations

import asyncio
from collections import OrderedDict
import io
import json
import logging
import os
import struct
import tempfile
import threading
import time
import weakref
from copy import deepcopy
from urllib.parse import quote, urlsplit

from companion_v2.sources.privacy import redact_text

from .breeze_audio import BREEZE_FALLBACK_INSTRUCTION, BREEZE_PROVIDER_TYPE

logger = logging.getLogger(__name__)
_DEFAULT_LOGGER = logger
_REF_BYTES_UNSET = object()

DEFAULT_API_BASE = "https://api.breeze.blue/v1"
DEFAULT_MODEL = "breeze-tts-2"
DEFAULT_OUTPUT_FORMAT = "wav"
# 宿主 voice 只识别 wav/mp3/ogg/flac：pcm/aac 既查不到时长、也不会走 WAV→MP3 压缩。
ALLOWED_OUTPUT_FORMATS = ("wav", "mp3", "ogg", "flac")
_OUTPUT_FORMAT_WARNED = False
DEFAULT_LANGUAGE_CODE = "zh"
# 合成超时不设 Provider 级参数：由陪伴插件「合成超时与保存 → 合成超时（秒）」
# （voice_reply.timeout_seconds）在调用侧用 asyncio.wait_for 统一接管。
# 适配器不再叠加请求级超时，避免两个超时互相打架。
TEST_TIMEOUT = 15  # 仅用于「测试连接」的连通性自检，与合成超时无关
MAX_RESPONSE_METADATA_BYTES = 64 * 1024
MAX_RESPONSE_AUDIO_BYTES = 64_000_000
# 本地引擎有两种互不兼容的实现，适配器按能力探测自动区分（用户不用手选）：
#   official —— 官方开源仓库 breezeblue-ai/breeze-tts（FastAPI）：有 GET /model，
#               合成走 multipart /audio/speech，返回 mono 16-bit 裸 PCM（无 wav 头），
#               服务端全局单并发，忙时返回 409 "An inference request is already running"；
#   mlx      —— mlx 社区版（Apple Silicon 的 MLX 实现）：没有 GET /model，合成走 JSON
#               /text-to-speech/{voice_id}，返回 wav/mp3 容器。
# 探测规则：GET /model 返回 200、响应体是 JSON dict 且含 frame_rate 或 model_digest
# ⇒ official；404、非 JSON、其它 200 JSON、超时或网络错 ⇒ mlx（等价于本改动之前的
# 唯一行为，探测失败不影响合成）。
LOCAL_IMPL_OFFICIAL = "official"
LOCAL_IMPL_MLX = "mlx"
LOCAL_PROBE_TIMEOUT = 5  # 能力探测的短超时（秒）；合成仍不设请求级超时，由调用侧接管
# 官方合成音频的真实采样率来自响应头 X-Sample-Rate（GET /health 的 sample_rate 同源）；
# GET /model 里的 frame_rate 是 codec 帧率（每秒 token 数，官方为 12.5），**不是**
# 音频采样率，不能拿来补 wav 头。响应头缺失或非法时才回落 24000。
DEFAULT_SAMPLE_RATE = 24000
# 官方实现单并发，而插件最多同时打 3 路分块合成（core_reply_voice.MAX_CONCURRENT_TTS），
# 所以 official 分支必须自己串行化，否则会撞 409。asyncio.Lock 在首次 await 时绑定
# 当前事件循环，跨 loop 复用会抛 "bound to a different event loop"，因此不能 import
# 时建一个模块级 Lock：这里按事件循环懒创建，用弱引用字典存（loop 回收后条目可清）。
_OFFICIAL_LOCKS: "weakref.WeakKeyDictionary" = weakref.WeakKeyDictionary()


def _official_request_lock() -> asyncio.Lock:
    """返回当前事件循环专属的官方请求锁（模块级，所有 Provider 实例共享）。"""
    loop = asyncio.get_running_loop()
    lock = _OFFICIAL_LOCKS.get(loop)
    if lock is None:
        lock = asyncio.Lock()
        _OFFICIAL_LOCKS[loop] = lock
    return lock


# 官方 /audio/speech 文本字段里只有 ref_audio/ref_text 例外：前者走文件上传、后者受
# 成对规则约束（见 _official_ref_pair），其余本地引擎参数一律作为 multipart 文本字段发出。
_OFFICIAL_FORM_SKIP_KEYS = ("ref_audio", "ref_text")
BREEZE_PROVIDER_NAME = "Breeze TTS(API)"
BREEZE_PROVIDER_HINT = (
    "云端与本地部署是同一 Provider 类型，但参数集不同：云端用 guidance_scale 等官方参数，"
    "本地用 cfg_scale 等引擎原生参数，适配器按 API 地址自动区分发送。"
    "新建连接时请按部署形态选择 Breeze TTS(API) 或 Breeze TTS(Local) 模板，两个模板只填自己那套字段。"
)

# 与宿主 default_config_tmpl 同形：注册时由宿主补 type/enable/id。
BREEZE_PROVIDER_TEMPLATE: dict = {
    "type": BREEZE_PROVIDER_TYPE,
    "api_key": "",
    "api_base": DEFAULT_API_BASE,
    "breezeblue-tts-voice-id": "",
    "model": DEFAULT_MODEL,
    "breezeblue-tts-output-format": DEFAULT_OUTPUT_FORMAT,
    "breezeblue-tts-language-code": DEFAULT_LANGUAGE_CODE,
    # 云端 Breeze 服务的官方参数（请求体用官方名）。空串 / False = 未配置，不发该键。
    "breezeblue-tts-guidance-scale": "",
    "breezeblue-tts-speed": "",
    "breezeblue-tts-volume": "",
    "breezeblue-tts-use-speaker-boost": False,
    # 本地引擎真正读取的参数（见其服务端实现），请求体用引擎原生名。空串 / False = 未配置。
    "breezeblue-tts-cfg-scale": "",
    "breezeblue-tts-temperature": "",
    "breezeblue-tts-top-p": "",
    "breezeblue-tts-top-k": "",
    "breezeblue-tts-max-tokens": "",
    "breezeblue-tts-seed": "",
    "breezeblue-tts-ref-audio": "",
    "breezeblue-tts-ref-text": "",
    # 插件侧开关（不是引擎参数）：本轮没有 <pc_instr>…</pc_instr> 说明时补一条内置兜底表演指令。
    "breezeblue-tts-fallback-instruction": False,
}

# 新建连接时的字段声明，顺序即页面展示顺序。
BREEZE_PROVIDER_FIELDS = (
    {
        "key": "api_key",
        "type": "string",
        "label": "API Key",
        "hint": "Breeze 控制台签发的 API Key。",
        "secret": True,
        "group": "connection",
    },
    {
        "key": "api_base",
        "type": "string",
        "label": "API 地址",
        "hint": "默认 https://api.breeze.blue/v1；本地部署填本地服务地址，留空按默认处理。",
        "secret": False,
        "group": "connection",
    },
    {
        "key": "breezeblue-tts-voice-id",
        "type": "string",
        "label": "音色 ID",
        "hint": "Breeze 音色库中的 voice_id，会拼进合成端点路径。",
        "secret": False,
        "group": "voice",
    },
    {
        "key": "model",
        "type": "string",
        "label": "模型",
        "hint": "默认 breeze-tts-2。",
        "secret": False,
        "group": "voice",
    },
    {
        "key": "breezeblue-tts-output-format",
        "type": "string",
        "label": "输出格式",
        "hint": "合成音频格式，默认 wav；可选 wav、mp3、ogg、flac（其他值回退 wav）。",
        "options": ["wav", "mp3", "ogg", "flac"],
        "secret": False,
        "group": "voice",
    },
    {
        "key": "breezeblue-tts-language-code",
        "type": "string",
        "label": "朗读语种",
        "hint": "ISO 语种代码，默认 zh；留空则交给服务端默认值。",
        "secret": False,
        "group": "voice",
    },
    # ---- 云端 Breeze 官方参数（只有 api_base 指向公网时才发送）----
    {
        "key": "breezeblue-tts-guidance-scale",
        "type": "string",
        "label": "引导强度（guidance_scale）",
        "hint": "云端官方参数 guidance_scale（1–10）；留空不发送，服务端默认 1.0；推荐范围 2–5，越大越贴近表演指令。",
        "secret": False,
        "group": "advanced",
    },
    {
        "key": "breezeblue-tts-speed",
        "type": "string",
        "label": "语速（speed）",
        "hint": "云端 voice_settings.speed（0.5–2.0）；留空不发送，服务端默认 1.0。",
        "secret": False,
        "group": "advanced",
    },
    {
        "key": "breezeblue-tts-volume",
        "type": "string",
        "label": "音量（volume）",
        "hint": "云端 voice_settings.volume；留空不发送，由服务端默认。",
        "secret": False,
        "group": "advanced",
    },
    {
        "key": "breezeblue-tts-use-speaker-boost",
        "type": "bool",
        "label": "音色增强（use_speaker_boost）",
        "hint": "云端 voice_settings.use_speaker_boost：提升与参考音色相似度的音色增强开关，与 guidance_scale 同属云端音色/表现力控制参数；instructions 非空或 guidance_scale > 1 时由服务端忽略。默认关闭。",
        "secret": False,
        "group": "advanced",
    },
    # ---- 本地引擎原生参数（只有 api_base 指向回环/私网时才发送）----
    {
        "key": "breezeblue-tts-cfg-scale",
        "type": "string",
        "label": "CFG 引导强度（cfg_scale）",
        "hint": "本地引擎的 CFG 引导强度：官方开源版默认 1.0（1.0 即关闭 CFG，仅校验 > 0），mlx 社区版带表演指令时缺省兜底 2.0；两版都支持。推荐范围 2–5，留空不发送。",
        "secret": False,
        "group": "advanced",
    },
    {
        "key": "breezeblue-tts-temperature",
        "type": "string",
        "label": "采样温度（temperature）",
        "hint": "本地引擎采样温度，引擎默认 0.9，常用 0.1–2.0；仅 mlx 社区版支持。留空不发送。",
        "secret": False,
        "group": "advanced",
    },
    {
        "key": "breezeblue-tts-top-p",
        "type": "string",
        "label": "top_p",
        "hint": "核采样阈值，引擎默认 1.0；仅 mlx 社区版支持。留空不发送。",
        "secret": False,
        "group": "advanced",
    },
    {
        "key": "breezeblue-tts-top-k",
        "type": "string",
        "label": "top_k",
        "hint": "采样候选数，引擎默认 50；仅 mlx 社区版支持。留空不发送。",
        "secret": False,
        "group": "advanced",
    },
    {
        "key": "breezeblue-tts-max-tokens",
        "type": "string",
        "label": "生成长度上限（max_tokens）",
        "hint": "生成长度上限，引擎默认 max(180, 8×字数)，常用 3000；仅 mlx 社区版支持。留空不发送。",
        "secret": False,
        "group": "advanced",
    },
    {
        "key": "breezeblue-tts-seed",
        "type": "string",
        "label": "随机种子（seed）",
        "hint": "随机种子，官方开源版默认 42、mlx 社区版缺省按文本派生；两版都支持。留空不发送。",
        "secret": False,
        "group": "advanced",
    },
    {
        "key": "breezeblue-tts-ref-audio",
        "type": "string",
        "label": "参考音频路径（ref_audio）",
        "hint": "本地引擎音色参考音频的文件路径；留空则用引擎默认参考音频。",
        "secret": False,
        "group": "advanced",
    },
    {
        "key": "breezeblue-tts-ref-text",
        "type": "string",
        "label": "参考音频文本（ref_text）",
        "hint": "与 ref_audio 配套的参考文本。留空不发送。",
        "secret": False,
        "group": "advanced",
    },
    {
        "key": "breezeblue-tts-fallback-instruction",
        "type": "bool",
        "label": "兜底表演指令",
        "hint": "主回复没有附加表演指令时使用默认的静态表演指令，推荐开启，默认关闭。",
        "secret": False,
        "group": "advanced",
    },
)

# ---------------------------------------------------------------------------
# 两个供应商模板：同一 Provider 类型（breezeblue_tts_api）的两种创建入口。
# 云端模板只含官方参数，本地模板只含本地引擎原生参数，避免用户在一个合并
# 模板里猜「哪些该填」。已存在的旧合并配置不走模板重建，仍按 api_base 分流，
# 因此这里只影响「新建连接」的默认值，不改变任何运行时参数契约。
# ---------------------------------------------------------------------------

LOCAL_API_BASE = "http://127.0.0.1:8000/v1"
BREEZE_CLOUD_TEMPLATE_NAME = "Breeze TTS(API)"
BREEZE_LOCAL_TEMPLATE_NAME = "Breeze TTS(Local)"
_BREEZE_VARIANT_NAMES = {
    "cloud": BREEZE_CLOUD_TEMPLATE_NAME,
    "local": BREEZE_LOCAL_TEMPLATE_NAME,
}
# 模板字段顺序即「新建连接」预览顺序。
BREEZE_CLOUD_FIELD_KEYS = (
    "api_key",
    "api_base",
    "breezeblue-tts-voice-id",
    "model",
    "breezeblue-tts-output-format",
    "breezeblue-tts-language-code",
    "breezeblue-tts-guidance-scale",
    "breezeblue-tts-speed",
    "breezeblue-tts-volume",
    "breezeblue-tts-use-speaker-boost",
    "breezeblue-tts-fallback-instruction",
)
BREEZE_LOCAL_FIELD_KEYS = (
    "api_base",
    "model",
    "breezeblue-tts-output-format",
    "breezeblue-tts-language-code",
    "breezeblue-tts-cfg-scale",
    "breezeblue-tts-temperature",
    "breezeblue-tts-top-p",
    "breezeblue-tts-top-k",
    "breezeblue-tts-max-tokens",
    "breezeblue-tts-seed",
    "breezeblue-tts-ref-audio",
    "breezeblue-tts-ref-text",
    "breezeblue-tts-fallback-instruction",
)
_BREEZE_VARIANT_FIELD_KEYS = {
    "cloud": BREEZE_CLOUD_FIELD_KEYS,
    "local": BREEZE_LOCAL_FIELD_KEYS,
}
# 各模板的默认值：未列出的键不属于该模板，创建时不会写进配置。
BREEZE_CLOUD_DEFAULTS = {
    "type": BREEZE_PROVIDER_TYPE,
    "api_key": "",
    "api_base": DEFAULT_API_BASE,
    "breezeblue-tts-voice-id": "",
    "model": DEFAULT_MODEL,
    "breezeblue-tts-output-format": DEFAULT_OUTPUT_FORMAT,
    "breezeblue-tts-language-code": DEFAULT_LANGUAGE_CODE,
    "breezeblue-tts-guidance-scale": "",
    "breezeblue-tts-speed": "",
    "breezeblue-tts-volume": "",
    "breezeblue-tts-use-speaker-boost": False,
    "breezeblue-tts-fallback-instruction": False,
}
BREEZE_LOCAL_DEFAULTS = {
    "type": BREEZE_PROVIDER_TYPE,
    "api_base": LOCAL_API_BASE,
    "model": DEFAULT_MODEL,
    "breezeblue-tts-output-format": DEFAULT_OUTPUT_FORMAT,
    "breezeblue-tts-language-code": DEFAULT_LANGUAGE_CODE,
    "breezeblue-tts-cfg-scale": "",
    "breezeblue-tts-temperature": "",
    "breezeblue-tts-top-p": "",
    "breezeblue-tts-top-k": "",
    "breezeblue-tts-max-tokens": "",
    "breezeblue-tts-seed": "",
    "breezeblue-tts-ref-audio": "",
    "breezeblue-tts-ref-text": "",
    "breezeblue-tts-fallback-instruction": False,
}
_BREEZE_VARIANT_DEFAULTS = {
    "cloud": BREEZE_CLOUD_DEFAULTS,
    "local": BREEZE_LOCAL_DEFAULTS,
}
# api_base 的提示语随模板变化（默认值已由上面的 defaults 预填）。
_BREEZE_VARIANT_API_BASE_HINTS = {
    "cloud": "云端 Breeze 官方接口地址，默认 https://api.breeze.blue/v1；留空回落到该默认地址。",
    "local": (
        "本地引擎服务地址，默认 http://127.0.0.1:8000/v1；留空会回落到云端默认地址，按本地部署请勿留空。"
        "该地址上的官方开源版与 mlx 社区版由适配器自动识别，无需手选。"
    ),
}
_BREEZE_VARIANT_HINTS = {
    "cloud": "云端 Breeze 官方接口：填写 API Key 与音色 ID 后即可合成；控制参数留空表示不发送，由服务端取默认值。",
    "local": (
        "本地部署：Windows 推荐 Breeze 官方开源仓库（breezeblue-ai/breeze-tts）；"
        "macOS（Apple Silicon）推荐 mlx 社区仓库的 MLX 版。两种实现由适配器自动识别，无需手选。"
        "采样温度、top_p、top_k、max_tokens 仅 mlx 社区版支持，seed 两版都支持。"
    ),
}
_FIELD_BY_KEY = {descriptor["key"]: descriptor for descriptor in BREEZE_PROVIDER_FIELDS}
_ALL_FIELD_KEYS = tuple(descriptor["key"] for descriptor in BREEZE_PROVIDER_FIELDS)


def _text(value, default: str = "") -> str:
    """把任意配置值归一成去空白的字符串。"""
    text = str(value if value is not None else "").strip()
    return text or default


def _config_text(config: dict, *keys: str, default: str = "") -> str:
    """按优先级读取第一个非空配置值。"""
    for key in keys:
        value = _text(config.get(key))
        if value:
            return value
    return default


def _normalize_api_base(value) -> str:
    """去空白与尾部斜杠；留空回落到官方默认地址。"""
    text = _text(value)
    return text.rstrip("/") if text else DEFAULT_API_BASE


# ---------------------------------------------------------------------------
# 参数契约：云端 Breeze 与本地部署引擎各有一套互不通用的参数。
# 两套参数按名字互不相同，因此必须按 api_base 形态隔离发送：
# 云端只发官方参数，本地只发引擎原生参数，绝不交叉。
# ---------------------------------------------------------------------------

# 云端官方参数（请求体用官方名）。
CLOUD_PARAM_KEYS = ("guidance_scale", "speed", "volume", "use_speaker_boost")

# 本地引擎真实读取的请求字段（按其服务端实现逐个读取的键名）。
LOCAL_PARAM_KEYS = (
    "cfg_scale",
    "temperature",
    "top_p",
    "top_k",
    "max_tokens",
    "seed",
    "ref_audio",
    "ref_text",
)

# 每个参数的值类型：决定配置字符串如何还原成引擎能接受的 JSON 类型。
_PARAM_TYPES = {
    "guidance_scale": "float",
    "speed": "float",
    "volume": "float",
    "use_speaker_boost": "bool",
    "cfg_scale": "float",
    "temperature": "float",
    "top_p": "float",
    "top_k": "int",
    "max_tokens": "int",
    "seed": "int",
    "ref_audio": "str",
    "ref_text": "str",
}

_UNSET = object()

_LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1", "0.0.0.0"}
_LOCAL_SUFFIXES = (".local", ".lan", ".internal")


def _engine_kind(api_base) -> str:
    """按 API 地址判定引擎形态：回环/私网 ⇒ "local"，其余（含默认官方地址）⇒ "cloud"。

    纯函数、不抛异常：地址解析不了时按云端处理，宁可少发参数也不误发本地参数。
    """
    text = _text(api_base)
    if not text:
        return "cloud"
    try:
        parsed = urlsplit(text if "://" in text else "//" + text)
        host = (parsed.hostname or "").strip().lower().rstrip(".")
    except ValueError:
        return "cloud"
    if not host:
        return "cloud"
    if host in _LOCAL_HOSTS or host.endswith(_LOCAL_SUFFIXES):
        return "local"
    if host.startswith("127.") or host.startswith("10.") or host.startswith("192.168."):
        return "local"
    if host.startswith("169.254."):
        return "local"
    if host.startswith("172."):
        try:
            second = int(host.split(".")[1])
        except (IndexError, ValueError):
            return "cloud"
        if 16 <= second <= 31:
            return "local"
    if host.startswith(("fe80", "fc", "fd")):  # IPv6 链路本地/唯一本地地址
        return "local"
    return "cloud"


def _param_config_key(param: str) -> str:
    """引擎原生参数名 → 配置键名（沿用 breezeblue-tts-* 前缀，下划线转连字符）。"""
    return "breezeblue-tts-" + param.replace("_", "-")


def _is_truthy(value) -> bool:
    """布尔配置归一：字符串 "0/false/off/否/关" 视为关闭。"""
    if isinstance(value, bool):
        return value
    return _text(value).lower() not in ("", "0", "false", "no", "off", "否", "关")


def _coerce_param(param: str, raw):
    """把配置值转成引擎可接受的类型；无法转换时返回 _UNSET（该键不发）。"""
    kind = _PARAM_TYPES.get(param, "str")
    if kind == "bool":
        return True if _is_truthy(raw) else _UNSET
    if kind == "str":
        text = _text(raw)
        return text if text else _UNSET
    cast = int if kind == "int" else float
    try:
        return cast(_text(raw))
    except (TypeError, ValueError):
        return _UNSET


def _request_params(config_values, kind: str) -> dict:
    """只挑「用户显式配置过」的参数，按引擎形态返回请求体键。

    - kind == "local"：只返回本地引擎原生参数（cfg_scale/temperature/...）；
    - 其它：只返回云端官方参数（guidance_scale/speed/volume/use_speaker_boost）。

    未配置的判定：值为空串/None（模板默认即空串），或布尔参数为关闭。值无法转换成
    目标类型时同样不发（交给引擎默认），绝不把坏值送到服务端。纯函数、不抛异常。
    """
    params: dict = {}
    if not isinstance(config_values, dict):
        return params
    names = LOCAL_PARAM_KEYS if kind == "local" else CLOUD_PARAM_KEYS
    for name in names:
        raw = config_values.get(_param_config_key(name))
        if raw is None or _text(raw) == "":
            raw = config_values.get(name)  # 容忍裸原生键写法
        if raw is None or _text(raw) == "":
            continue
        value = _coerce_param(name, raw)
        if value is not _UNSET:
            params[name] = value
    return params


def _official_ref_pair(params: dict) -> tuple:
    """官方 /audio/speech 要求 ref_audio 与 ref_text 成对出现，单独给一个必 400。

    返回 (ref_audio_path, ref_text)：两者都配置、且 ref_audio 是存在的本地文件时
    才返回非空；否则返回 ("", "") 并记一行 debug（不抛错，本次合成按普通模式
    继续）。只配其一时两个都不发，避免官方实现直接 400。
    """
    ref_audio = _text(params.get("ref_audio"))
    ref_text = _text(params.get("ref_text"))
    if not ref_audio and not ref_text:
        return "", ""
    if not ref_audio or not ref_text:
        _DEFAULT_LOGGER.debug(
            "[Breeze TTS] 官方实现要求 ref_audio 与 ref_text 成对配置，"
            "当前只配了 %s，本次两者都不发送。",
            "ref_text" if ref_text else "ref_audio")
        return "", ""
    if not os.path.isfile(ref_audio):
        _DEFAULT_LOGGER.debug(
            "[Breeze TTS] ref_audio 文件不存在，ref_audio/ref_text 本次都不发送: %s",
            ref_audio)
        return "", ""
    return ref_audio, ref_text


def _official_form_values(
    text: str, instructions: str, params: dict, ref_text: str = ""
) -> dict:
    """官方 /audio/speech 的 multipart 文本字段（只发用户显式配置过的键）。

    除 ref_audio/ref_text 外，params 里所有键都作为文本字段发出。官方开源实现是
    FastAPI，只读取它声明过的表单字段，未声明字段被静默忽略；而mlx 社区版也
    提供 GET /model 与 multipart /audio/speech（能力探测会判为 official），它需要
    temperature/top_p/top_k/max_tokens 这些参数（温度与采样）。若在这里按官方字段
    过滤，用户刚配好的本地采样参数会在探测判为 official 后全部失效，且多传对官方
    实现无害。
    multipart 文本部分只接受字符串，数值统一转成 str。
    ref_audio/ref_text 不在此处发送：ref_audio 走文件上传，ref_text 由调用方按成对
    规则决定是否传入（见 _official_ref_pair），避免只发一个触发官方 400。
    纯函数、不抛异常。
    """
    values = {"text": text}
    instruction = _text(instructions)
    if instruction:
        values["instruction"] = instruction
    for name, value in params.items():
        if name in _OFFICIAL_FORM_SKIP_KEYS:
            continue
        values[name] = str(value)
    if ref_text:
        values["ref_text"] = ref_text
    return values


def _normalize_output_format(output_format) -> str:
    """把 output_format 收敛到宿主能识别的集合；非法值回退 wav 并只告警一次。"""
    global _OUTPUT_FORMAT_WARNED
    fmt = _text(output_format, DEFAULT_OUTPUT_FORMAT).lower()
    for allowed in ALLOWED_OUTPUT_FORMATS:
        if fmt.startswith(allowed):
            return allowed
    if not _OUTPUT_FORMAT_WARNED:
        _OUTPUT_FORMAT_WARNED = True
        logger.warning(
            "[Breeze TTS] 不支持的输出格式 %r，已回退 wav（可选 %s）",
            fmt, "/".join(ALLOWED_OUTPUT_FORMATS))
    return DEFAULT_OUTPUT_FORMAT


def _output_suffix(output_format) -> str:
    """把 output_format 映射成音频文件后缀（非法值回退 wav）。"""
    return _normalize_output_format(output_format)


def _host_temp_dir() -> str:
    """宿主临时目录：插件只读取该目录内的 Provider 音频文件。

    voice._read_audio 对 Provider 返回的路径有目录白名单，写在系统临时目录的
    文件会被判定为不可读（表现为 TTS 降级为文字）。宿主导入放函数内，保持
    本模块顶层不依赖 astrbot。
    """
    try:
        from astrbot.core.utils.astrbot_path import get_astrbot_temp_path

        directory = str(get_astrbot_temp_path())
        os.makedirs(directory, exist_ok=True)
        return directory
    except Exception:
        return ""


def _schedule_cleanup(path: str, delay: float = 60.0) -> None:
    """延迟兜底删除，避免在宿主临时目录里堆积一次性音频。"""
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        return

    def _unlink() -> None:
        try:
            os.unlink(path)
        except OSError:
            pass

    try:
        loop.call_later(delay, _unlink)
    except Exception:
        pass


_LOCAL_PROBE_CACHE_LOCK = threading.Lock()
_LOCAL_PROBE_CACHE: dict[str, tuple[str, dict | None, float]] = {}
_LOCAL_PROBE_TTL_SECONDS = 300.0
_REF_AUDIO_CACHE_LOCK = threading.Lock()
_REF_AUDIO_CACHE: OrderedDict[tuple[str, int, int], bytes] = OrderedDict()
_REF_AUDIO_CACHE_MAX_ITEMS = 8
_REF_AUDIO_CACHE_MAX_BYTES = 8 * 1024 * 1024


def clear_local_probe_cache(api_base: str | None = None) -> None:
    """Clear shared Breeze local probe cache (for tests or server switches)."""
    with _LOCAL_PROBE_CACHE_LOCK:
        if api_base is None:
            _LOCAL_PROBE_CACHE.clear()
        else:
            _LOCAL_PROBE_CACHE.pop(str(api_base).strip().rstrip("/"), None)


def _read_ref_audio_cached(path: str) -> bytes | None:
    """Read reference audio bytes off-loop with bounded (path, mtime_ns, size) caching."""
    try:
        st = os.stat(path)
    except OSError:
        return None
    if st.st_size <= 0 or st.st_size > MAX_RESPONSE_AUDIO_BYTES:
        return None
    cache_key = (path, st.st_mtime_ns, st.st_size)
    if st.st_size <= _REF_AUDIO_CACHE_MAX_BYTES:
        with _REF_AUDIO_CACHE_LOCK:
            cached = _REF_AUDIO_CACHE.get(cache_key)
            if cached is not None:
                _REF_AUDIO_CACHE.move_to_end(cache_key)
                return cached
    try:
        with open(path, "rb") as handle:
            data = handle.read(MAX_RESPONSE_AUDIO_BYTES + 1)
    except OSError:
        return None
    if not data or len(data) > MAX_RESPONSE_AUDIO_BYTES:
        return None
    if len(data) <= _REF_AUDIO_CACHE_MAX_BYTES:
        with _REF_AUDIO_CACHE_LOCK:
            _REF_AUDIO_CACHE[cache_key] = data
            _REF_AUDIO_CACHE.move_to_end(cache_key)
            while len(_REF_AUDIO_CACHE) > _REF_AUDIO_CACHE_MAX_ITEMS:
                _REF_AUDIO_CACHE.popitem(last=False)
    return data


def _write_pcm_wav_file(pcm_body: bytes, sample_rate: int) -> str:
    return _write_audio_file(_pcm_to_wav(pcm_body, sample_rate), "wav")


def _write_audio_file(data: bytes, output_format) -> str:
    """把裸音频字节写入临时文件并返回路径。

    优先写入宿主临时目录（白名单内、插件读得到）；拿不到宿主目录时才退回
    系统临时目录。
    """
    suffix = "." + _output_suffix(output_format)
    directory = _host_temp_dir()
    fd, path = tempfile.mkstemp(
        prefix="breeze_tts_", suffix=suffix, dir=directory or None
    )
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
    except Exception:
        try:
            os.unlink(path)
        except OSError:
            pass
        raise
    if directory:
        _schedule_cleanup(path)
    return path


def _normalize_sample_rate(value) -> int:
    """把官方 /audio/speech 响应头 X-Sample-Rate 归一成正整数采样率。

    官方真实采样率只从这里取（GET /health 的 sample_rate 同源）；缺失或非法时
    回落 DEFAULT_SAMPLE_RATE(24000)。注意 GET /model 的 frame_rate 是 codec 帧率
    （每秒 token 数，官方 12.5），不是音频采样率，不能用于 wav 头。
    """
    if isinstance(value, bool):
        return DEFAULT_SAMPLE_RATE
    try:
        rate = int(float(_text(value)))
    except (TypeError, ValueError):
        return DEFAULT_SAMPLE_RATE
    return rate if rate > 0 else DEFAULT_SAMPLE_RATE


def _pcm_to_wav(pcm: bytes, sample_rate) -> bytes:
    """把 mono 16-bit 裸 PCM 包成标准 wav 容器（44 字节 RIFF 头 + data）。

    官方 /audio/speech 返回的是无 wav 头的 mono s16le 裸 PCM，采样率取该响应头
    X-Sample-Rate（缺失/非法回落 24000）；宿主只认 wav/mp3/ogg/flac，所以落盘前
    补一个 RIFF 头。
    """
    rate = _normalize_sample_rate(sample_rate)
    data = bytes(pcm or b"")
    block_align = 2  # mono × 16 bit
    header = struct.pack(
        "<4sI4s4sIHHIIHH4sI",
        b"RIFF", 36 + len(data), b"WAVE",
        b"fmt ", 16, 1, 1, rate, rate * block_align, block_align, 16,
        b"data", len(data),
    )
    return header + data


async def _read_body(response, limit):
    body = bytearray()
    async for chunk in response.content.iter_chunked(64 * 1024):
        if len(body) + len(chunk) > limit:
            raise ValueError("Breeze TTS 响应超出接收上限。")
        body.extend(chunk)
    return bytes(body)


def _body_preview(body: bytes, *, api_key: str = "") -> str:
    detail = body.decode("utf-8", "replace")
    if api_key:
        detail = detail.replace(api_key, "[REDACTED]")
    return " ".join(redact_text(detail).split())[:200]


def _field_entry(descriptor: dict, defaults: dict, variant: str = "") -> dict:
    """把一个字段声明变成页面可直接渲染的字段条目（含该模板的默认值）。

    options 统一归一成 [{value, label}] 对象数组：页面与 model_api 的字段渲染
    都按对象取 option.value / option.label，纯字符串会渲染成 undefined。
    """
    hint = descriptor["hint"]
    if descriptor["key"] == "api_base" and variant in _BREEZE_VARIANT_API_BASE_HINTS:
        hint = _BREEZE_VARIANT_API_BASE_HINTS[variant]
    options = []
    for option in descriptor.get("options") or []:
        if isinstance(option, dict):
            value = str(option.get("value", "") or "")
            options.append({"value": value, "label": str(option.get("label") or value)})
        else:
            value = str(option or "")
            options.append({"value": value, "label": value})
    return {
        "key": descriptor["key"],
        "type": descriptor["type"],
        "label": descriptor["label"],
        "hint": hint,
        "options": options,
        "secret": bool(descriptor["secret"]),
        "default": deepcopy(defaults.get(descriptor["key"])),
        "group": descriptor["group"],
        "min": None,
        "max": None,
        "step": None,
    }


def _breeze_template_entry() -> dict:
    """构造编辑既有连接用的「合并模板」条目（宿主编辑表单的超集）。

    这个条目只用于「已存在连接」的编辑区，继续展示云端 + 本地全部字段：
    旧合并配置里的两套参数都要能看见、能改。它不再出现在新建连接下拉里。
    """
    defaults = {key: deepcopy(value) for key, value in BREEZE_PROVIDER_TEMPLATE.items()}
    fields = [_field_entry(descriptor, defaults) for descriptor in BREEZE_PROVIDER_FIELDS]
    return {
        "name": BREEZE_PROVIDER_NAME,
        "label": BREEZE_PROVIDER_NAME,
        "type": BREEZE_PROVIDER_TYPE,
        "provider": "",
        "hint": BREEZE_PROVIDER_HINT,
        "default_id": "",
        "defaults": defaults,
        "fields": fields,
    }


def breeze_editor_template() -> dict:
    """编辑既有连接时使用的合并模板（与宿主 default_config_tmpl 同形）。"""
    return _breeze_template_entry()


def _breeze_variant_entry(variant: str) -> dict:
    """构造一个「新建连接」模板条目（云端或本地）。"""
    defaults = {key: deepcopy(value) for key, value in _BREEZE_VARIANT_DEFAULTS[variant].items()}
    fields = [
        _field_entry(_FIELD_BY_KEY[key], defaults, variant)
        for key in _BREEZE_VARIANT_FIELD_KEYS[variant]
    ]
    return {
        "name": _BREEZE_VARIANT_NAMES[variant],
        "label": _BREEZE_VARIANT_NAMES[variant],
        "type": BREEZE_PROVIDER_TYPE,
        "variant": variant,
        "provider": "",
        "hint": _BREEZE_VARIANT_HINTS[variant],
        "default_id": "",
        "defaults": defaults,
        "fields": fields,
    }


def breeze_template_entries() -> list:
    """返回新建连接用的两个模板：云端 API、本地引擎。"""
    return [_breeze_variant_entry("cloud"), _breeze_variant_entry("local")]


def breeze_variant_for_api_base(api_base) -> str:
    """按 API 地址给出应使用的模板形态（与 _engine_kind 同一判定）。"""
    return _engine_kind(api_base)


def breeze_label_for_config(config_values) -> str:
    """既有连接的显示名：按 api_base 判定云端/本地，避免两个连接同名。"""
    values = config_values if isinstance(config_values, dict) else {}
    return _BREEZE_VARIANT_NAMES[breeze_variant_for_api_base(values.get("api_base"))]


_LEGACY_IGNORED_KEYS = frozenset({"timeout", "breezeblue-tts-instructions"})


def breeze_field_keys() -> frozenset:
    """合并模板覆盖的全部配置键（用于编辑区不把已知键当未知扩展字段）。

    旧配置里可能残留 timeout（Provider 级超时已废弃）与 breezeblue-tts-instructions
    （静态「表演指令」已从 UI 移除，该键只作为逐轮 <pc_instr>…</pc_instr> 说明的运行时通道），
    也算已知键，编辑区不再把它们当未知扩展字段展示。
    """
    return frozenset(_ALL_FIELD_KEYS) | _LEGACY_IGNORED_KEYS


def _is_configured(value) -> bool:
    """判断配置值是否真的被设置过（布尔 False / 空串都算未设置）。"""
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return True
    return _text(value) != ""


def breeze_fields_for_config(config_values) -> list:
    """为一条既有连接挑选编辑字段：按 api_base 选模板，只展示该模板的字段。

    旧合并配置里另一套参数若被显式赋值过（例如本地地址下还留着 guidance_scale），
    也一并保留展示，避免隐藏用户已配置的数据。
    """
    values = config_values if isinstance(config_values, dict) else {}
    variant = breeze_variant_for_api_base(values.get("api_base"))
    keys = list(_BREEZE_VARIANT_FIELD_KEYS[variant])
    extras = [
        key for key in _ALL_FIELD_KEYS
        if key not in keys and _is_configured(values.get(key))
    ]
    return [_field_entry(_FIELD_BY_KEY[key], _BREEZE_VARIANT_DEFAULTS[variant], variant)
            for key in keys + extras]


def merge_breeze_template(templates) -> bool:
    """把两个 Breeze 模板合并进 TTS 模板集合，返回是否真的写入。

    已存在同类型条目时保持原样并返回 False（对旧配置幂等）；templates 支持
    内核常见的 list（页面模板列表）与 dict（按显示名索引的 config_template）
    两种形状。本函数是纯函数且不抛异常，形状不认识时返回 False。
    """
    try:
        if isinstance(templates, list):
            if any(isinstance(item, dict) and item.get("type") == BREEZE_PROVIDER_TYPE for item in templates):
                return False
            templates.extend(breeze_template_entries())
            return True
        if isinstance(templates, dict):
            if any(isinstance(item, dict) and item.get("type") == BREEZE_PROVIDER_TYPE for item in templates.values()):
                return False
            for entry in breeze_template_entries():
                templates[entry["name"]] = {
                    key: deepcopy(value) for key, value in entry["defaults"].items()
                }
            return True
    except Exception:
        return False
    return False


def ensure_breeze_provider(logger=None) -> str:
    """幂等注册插件自带的 Breeze TTS Provider 适配器。

    Returns:
        下列状态之一：

        - "registered"：本次调用完成注册；
        - "already"：宿主已有同名类型，未重复注册；
        - "unavailable"：宿主包不可导入（如 pytest 环境）；
        - "failed"：注册过程出错，已记录日志。

    本函数吞掉一切异常，绝不把错误抛给插件加载流程。
    """
    log = logger if logger is not None else _DEFAULT_LOGGER
    try:
        try:
            from astrbot.core.provider.entities import ProviderType
            from astrbot.core.provider.provider import TTSProvider
            from astrbot.core.provider.register import (
                provider_cls_map,
                register_provider_adapter,
            )
        except ImportError:
            return "unavailable"

        if BREEZE_PROVIDER_TYPE in provider_cls_map:
            return "already"

        # 4.30.0 与当前主线叫 TEXT_TO_SPEECH，部分版本叫 TTS，两者都兼容。
        tts_provider_type = getattr(ProviderType, "TTS", None) or getattr(
            ProviderType, "TEXT_TO_SPEECH", None
        )
        if tts_provider_type is None:
            raise AttributeError("ProviderType 缺少 TTS/TEXT_TO_SPEECH 取值")

        @register_provider_adapter(
            BREEZE_PROVIDER_TYPE,
            BREEZE_PROVIDER_NAME,
            provider_type=tts_provider_type,
            default_config_tmpl=deepcopy(BREEZE_PROVIDER_TEMPLATE),
            provider_display_name=BREEZE_PROVIDER_NAME,
        )
        class BreezeTTSProvider(TTSProvider):
            """Breeze Blue HTTP 协议的最小 TTS Provider 实现。"""

            def __init__(self, provider_config, provider_settings) -> None:
                super().__init__(provider_config, provider_settings)
                config = provider_config if isinstance(provider_config, dict) else {}
                self.api_key = _text(config.get("api_key"))
                self.api_base = _normalize_api_base(config.get("api_base"))
                self.voice_id = _config_text(config, "breezeblue-tts-voice-id", "voice_id")
                self.model_id = _config_text(config, "model", default=DEFAULT_MODEL)
                # 键名与公开自建适配器一致（breezeblue-tts-*），同时容忍裸键写法。
                self.output_format = _normalize_output_format(_config_text(
                    config,
                    "breezeblue-tts-output-format",
                    "output_format",
                    default=DEFAULT_OUTPUT_FORMAT,
                ))
                self.language_code = _config_text(
                    config,
                    "breezeblue-tts-language-code",
                    "language-code",
                    default=DEFAULT_LANGUAGE_CODE,
                )
                self.instructions = _config_text(
                    config, "breezeblue-tts-instructions", "instructions"
                )
                # 兜底表演指令：仅当高级参数开关打开、且本轮没有 <pc_instr>…</pc_instr>
                # 说明（instructions 为空）时补一条内置指令；模型写了就以模型为准。
                if not self.instructions and _is_truthy(
                    config.get("breezeblue-tts-fallback-instruction")
                ):
                    self.instructions = BREEZE_FALLBACK_INSTRUCTION
                # 形态判定与原始配置值：_payload 据此决定发哪一套参数。
                self.config_values = dict(config)
                self.engine_kind = _engine_kind(self.api_base)
                # 本地引擎实现形态（"official"/"mlx"）与 /model 探测到的元信息：
                # 惰性探测、每个 Provider 实例只探一次，见 _probe_local。
                # 探测只判实现，不缓存采样率（采样率在合成响应头 X-Sample-Rate 里）。
                self._local_impl = None
                self._local_probe_info = None
                self._shared_client_owner = None
                self.client = None
                set_model = getattr(self, "set_model", None)
                if callable(set_model):
                    set_model(self.model_id)

            def _request_headers(self, *, json_body: bool = True) -> dict:
                """在宿主通用请求头之上补 xi-api-key 与 JSON 声明。

                multipart 请求（官方 /audio/speech）必须由 aiohttp 自己生成带
                boundary 的 Content-Type，因此 json_body=False 时不写 JSON 声明。
                """
                headers = dict(getattr(self, "request_headers", None) or {})
                if self.api_key:  # 本地引擎不校验鉴权，空 key 时不发空头
                    headers["xi-api-key"] = self.api_key
                if json_body:
                    headers["Content-Type"] = "application/json"
                return headers

            def _payload(self, text: str) -> dict:
                """按官方契约组装请求体；instructions 为空时不发该键。

                控制参数按引擎形态分流（见 _request_params）：云端只发 guidance_scale
                等官方参数，本地只发 cfg_scale 等引擎原生参数，只发用户显式配置的值。
                text/model_id/language_code/instructions 保持原有逻辑（本地引擎忽略前两者，
                但发过去无副作用，保持与云端同一份代码路径）。

                云端 TtsRequest 是 additionalProperties:false，只允许
                text/model_id/language_code/instructions/voice_settings：控制参数必须
                整包嵌进 voice_settings，平铺到 body 顶层会被服务端 422 拒绝。
                一个都没配置时不出现 voice_settings 键（保持与改动前的请求一致）。
                """
                payload: dict = {"text": text}
                if self.model_id:
                    payload["model_id"] = self.model_id
                if self.language_code:
                    payload["language_code"] = self.language_code
                if self.instructions:
                    payload["instructions"] = self.instructions
                params = _request_params(self.config_values, self.engine_kind)
                if self.engine_kind != "cloud":
                    payload.update(params)
                elif params:
                    payload["voice_settings"] = params
                return payload

            async def _session(self):
                """延迟创建 aiohttp 会话，克隆体复用原型长连接并检查关闭状态。"""
                if self.client is not None and not getattr(self.client, "closed", False):
                    return self.client
                owner = getattr(self, "_shared_client_owner", None)
                if owner is not None and owner is not self:
                    return await owner._session()
                if self.client is None or getattr(self.client, "closed", False):
                    import aiohttp

                    # 不设请求级超时：合成超时由陪伴插件在调用侧接管
                    # （voice_reply.timeout_seconds，见 asyncio.wait_for）。
                    self.client = aiohttp.ClientSession(
                        timeout=aiohttp.ClientTimeout(total=None)
                    )
                return self.client

            async def _probe_local(self) -> str:
                """惰性探测本地引擎实现：确定结果按 base_url 共享缓存，瞬时失败不永锁 mlx。"""
                owner = getattr(self, "_shared_client_owner", None) or self
                if self._local_impl is not None:
                    return self._local_impl
                if owner is not self and getattr(owner, "_local_impl", None) is not None:
                    self._local_impl = owner._local_impl
                    self._local_probe_info = getattr(owner, "_local_probe_info", None)
                    return self._local_impl

                import aiohttp

                session = await self._session()
                real_session = isinstance(session, aiohttp.ClientSession)
                base_key = str(self.api_base or "").rstrip("/")
                now = time.monotonic()
                if real_session and base_key:
                    with _LOCAL_PROBE_CACHE_LOCK:
                        cached = _LOCAL_PROBE_CACHE.get(base_key)
                    if cached is not None and cached[2] > now:
                        self._local_impl = cached[0]
                        self._local_probe_info = cached[1]
                        if owner is not self:
                            owner._local_impl = cached[0]
                            owner._local_probe_info = cached[1]
                        return cached[0]

                impl = LOCAL_IMPL_MLX
                probe_info = None
                deterministic = False
                try:
                    async with session.get(
                        f"{self.api_base}/model",
                        headers=self._request_headers(),
                        timeout=aiohttp.ClientTimeout(total=LOCAL_PROBE_TIMEOUT),
                        allow_redirects=False,
                    ) as response:
                        status = int(getattr(response, "status", 0) or 0)
                        body = await _read_body(response, MAX_RESPONSE_METADATA_BYTES) if status == 200 else b""
                    if status == 200:
                        info = json.loads(body)
                        deterministic = True
                        if isinstance(info, dict) and (
                            "frame_rate" in info or "model_digest" in info
                        ):
                            impl = LOCAL_IMPL_OFFICIAL
                            probe_info = info
                    elif status in (400, 404, 405):
                        # 404/405/400 definitively indicate an MLX/non-official endpoint;
                        # 401/403 (auth failure) or 429 (rate limit) must not be cached as MLX.
                        deterministic = True
                except Exception as error:  # 探测只是择优，瞬时失败当次按 mlx 兜底但不永锁
                    _DEFAULT_LOGGER.debug(
                        "[Breeze TTS] 本地引擎能力探测瞬时失败，本次按 MLX 兜底（不永久锁定）: %s",
                        type(error).__name__)
                    return LOCAL_IMPL_MLX

                if deterministic:
                    self._local_impl = impl
                    self._local_probe_info = probe_info
                    if owner is not self:
                        owner._local_impl = impl
                        owner._local_probe_info = probe_info
                    if real_session and base_key:
                        with _LOCAL_PROBE_CACHE_LOCK:
                            _LOCAL_PROBE_CACHE[base_key] = (
                                impl,
                                probe_info,
                                now + _LOCAL_PROBE_TTL_SECONDS,
                            )
                return impl

            def _official_form(self, text: str, *, ref_bytes: Any = _REF_BYTES_UNSET, ref_audio_name: str = ""):
                """构造官方 /audio/speech 的 multipart 表单，返回 (form, 文件流句柄)。"""
                import aiohttp

                params = _request_params(self.config_values, "local")
                ref_audio, ref_text = _official_ref_pair(params)
                handle = None
                uploaded_payload = None
                uploaded_filename = ref_audio_name
                if ref_audio:
                    if ref_bytes is _REF_BYTES_UNSET:
                        data = _read_ref_audio_cached(ref_audio)
                    else:
                        data = ref_bytes
                    if data is not None:
                        uploaded_payload = data
                        uploaded_filename = uploaded_filename or os.path.basename(ref_audio) or "ref_audio.wav"
                    else:
                        ref_text = ""  # 音频发不出去，ref_text 也不能单独发
                        _DEFAULT_LOGGER.debug(
                            "[Breeze TTS] ref_audio 无法打开，ref_audio/ref_text 本次都不发送"
                        )
                form = aiohttp.FormData()
                for name, value in _official_form_values(
                    text, self.instructions, params, ref_text
                ).items():
                    form.add_field(name, value, content_type="text/plain")
                if uploaded_payload is not None:
                    handle = io.BytesIO(uploaded_payload)
                    form.add_field(
                        "ref_audio",
                        handle,
                        filename=uploaded_filename or "ref_audio.wav",
                        content_type="audio/wav",
                    )
                return form, handle

            async def _get_audio_official(self, text: str) -> str:
                """官方开源仓库合成路径：multipart /audio/speech + 裸 PCM 补 wav 头。"""
                params = _request_params(self.config_values, "local")
                ref_audio, _ref_text = _official_ref_pair(params)
                ref_bytes = await asyncio.to_thread(_read_ref_audio_cached, ref_audio) if ref_audio else None
                form, handle = self._official_form(
                    text,
                    ref_bytes=ref_bytes,
                    ref_audio_name=os.path.basename(ref_audio) if ref_audio else "",
                )
                try:
                    session = await self._session()
                    async with _official_request_lock():
                        async with session.post(
                            f"{self.api_base}/audio/speech",
                            data=form,
                            headers=self._request_headers(json_body=False),
                            allow_redirects=False,
                        ) as response:
                            status = int(getattr(response, "status", 0) or 0)
                            sample_rate = _normalize_sample_rate(
                                (getattr(response, "headers", None) or {}).get(
                                    "X-Sample-Rate"))
                            limit = MAX_RESPONSE_AUDIO_BYTES - 44 if status == 200 else MAX_RESPONSE_METADATA_BYTES
                            body = await _read_body(response, limit)
                finally:
                    if handle is not None:
                        try:
                            handle.close()
                        except OSError:
                            pass
                if status == 409:
                    # 不静默重试：把官方响应体原样带出来，便于定位并发/配置问题。
                    raise RuntimeError(
                        "Breeze TTS 官方实现忙（HTTP 409，官方服务单请求串行），"
                        f"响应体: {_body_preview(body, api_key=self.api_key)}"
                    )
                if status != 200:
                    raise RuntimeError(
                        f"Breeze TTS 合成失败: HTTP {status}: {_body_preview(body, api_key=self.api_key)}"
                    )
                if not body:
                    raise RuntimeError("Breeze TTS 返回了空音频数据。")
                return await asyncio.to_thread(_write_pcm_wav_file, body, sample_rate)

            def _validate_cloud_config(self) -> None:
                """云端前置校验（test 与 get_audio 共用同一组条件与文案）。

                本地实现通常无鉴权、忽略音色（安装时按需自行加反代鉴权），因此本地
                允许留空，路径用 "default" 占位。
                """
                if self.engine_kind == "cloud" and not self.api_key:
                    raise ValueError("Breeze TTS 未配置 API Key（api_key）。")
                if self.engine_kind == "cloud" and not self.voice_id:
                    raise ValueError(
                        "Breeze TTS 未配置音色 ID（breezeblue-tts-voice-id）。"
                    )

            async def get_audio(self, text: str) -> str:
                """合成语音并返回落盘后的音频文件路径。

                云端只走官方 JSON 契约；本地先探测实现形态：官方开源仓库走
                multipart /audio/speech（返回裸 PCM，补 wav 头后落盘），MLX 封装
                保持原有的 JSON /text-to-speech/{voice_id} 路径。
                """
                text = _text(text)
                if not text:
                    raise ValueError("Breeze TTS 不支持空文本。")
                self._validate_cloud_config()
                if self.engine_kind == "local":
                    if await self._probe_local() == LOCAL_IMPL_OFFICIAL:
                        return await self._get_audio_official(text)
                voice = self.voice_id or "default"
                url = f"{self.api_base}/text-to-speech/{quote(voice, safe='')}"
                session = await self._session()
                async with session.post(
                    url,
                    params={"output_format": self.output_format},
                    json=self._payload(text),
                    headers=self._request_headers(),
                    allow_redirects=False,
                ) as response:
                    status = int(getattr(response, "status", 0) or 0)
                    limit = MAX_RESPONSE_AUDIO_BYTES if status == 200 else MAX_RESPONSE_METADATA_BYTES
                    body = await _read_body(response, limit)
                if status != 200:
                    raise RuntimeError(
                        f"Breeze TTS 合成失败: HTTP {status}: {_body_preview(body, api_key=self.api_key)}"
                    )
                if not body:
                    raise RuntimeError("Breeze TTS 返回了空音频数据。")
                return await asyncio.to_thread(_write_audio_file, body, self.output_format)

            async def test(self) -> None:
                """连通性与鉴权自检：本地按探测结果选 /model（官方）或 /models（MLX）。

                前置校验与 get_audio 完全一致，避免「测试通过、合成必失败」。
                """
                self._validate_cloud_config()
                if self.engine_kind == "local":
                    # 官方实现没有 /models：探测本身就是 GET /model 且已判 200，
                    # 到这里即自检通过，不重复请求；顺手记下探测到的关键字段便于诊断。
                    if await self._probe_local() == LOCAL_IMPL_OFFICIAL:
                        info = self._local_probe_info
                        info = info if isinstance(info, dict) else {}
                        _DEFAULT_LOGGER.debug(
                            "[Breeze TTS] 官方本地实现自检通过（GET /model）："
                            "model_digest=%r, frame_rate=%r（codec 帧率，非采样率）",
                            info.get("model_digest"), info.get("frame_rate"))
                        return
                import aiohttp

                session = await self._session()
                async with session.get(
                    f"{self.api_base}/models",
                    headers=self._request_headers(),
                    timeout=aiohttp.ClientTimeout(total=TEST_TIMEOUT),
                    allow_redirects=False,
                ) as response:
                    status = int(getattr(response, "status", 0) or 0)
                    body = await _read_body(response, MAX_RESPONSE_METADATA_BYTES) if status != 200 else b""
                if status != 200:
                    raise RuntimeError(
                        f"Breeze TTS 连通性测试失败: HTTP {status}: {_body_preview(body, api_key=self.api_key)}"
                    )

            async def terminate(self) -> None:
                """释放懒创建的 HTTP 会话，并关闭所有逐轮覆盖克隆体的会话。"""
                # 逐轮覆盖克隆体由 voice._provider_with_overrides 登记在本实例上；
                # 它们懒创建自己的 aiohttp 会话，不在这里关闭就永远泄漏。
                clones = getattr(self, "_tts_override_clones", None)
                if isinstance(clones, dict):
                    for clone in list(clones.values()):
                        clone_client = getattr(clone, "client", None)
                        try:
                            setattr(clone, "client", None)
                        except Exception:
                            pass
                        close = getattr(clone_client, "close", None)
                        if callable(close):
                            try:
                                await close()
                            except Exception as error:
                                log.debug(
                                    "[Breeze TTS] 关闭覆盖克隆体会话失败: %s",
                                    type(error).__name__)
                    clones.clear()
                client, self.client = self.client, None
                if client is not None:
                    close = getattr(client, "close", None)
                    if callable(close):
                        await close()

        return "registered"
    except Exception as error:
        try:
            log.warning("[Breeze TTS] 适配器注册失败，继续加载插件: %s", error)
        except Exception:
            pass
        return "failed"
