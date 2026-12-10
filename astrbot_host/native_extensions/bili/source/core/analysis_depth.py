"""「看视频有多细」的三档预设。

chenlu 原版把这些旋钮散在四处（视觉策略、分段数、帧数、token 预算、两处字数截断），
其中三处还是写死的，用户在 WebUI 里根本调不到。这里收成一份预设表：

- ``subtitle_only`` 只看字幕（完全不看画面）
- ``lean``          省 token
- ``standard``      **等于原版行为**（升级后什么都不变）
- ``deep``          看更细
- ``custom``        用下面各单项的值，等价于老用户逐项调

冲突规则（写进 hint，代码照此实现）：只要不是 ``custom``，预设值**覆盖**单项配置；
``custom`` 时单项配置生效。

``standard`` 的每一项都逐字等于原版默认值，所以默认档不会改变任何现有行为。
"""

from __future__ import annotations

DEFAULT_DEPTH = "standard"
CUSTOM_DEPTH = "custom"
INHERIT = "inherit"

#: 三种看视频来源可以各自覆盖档位（T194）。值只认预设表里真实存在的档位名，
#: ``inherit`` / 空 / 写错一律跟随全局 ``ANALYSIS_DEPTH``。
SOURCE_KEYS = {
    "proactive": "ANALYSIS_DEPTH_PROACTIVE",
    "share": "ANALYSIS_DEPTH_SHARE",
    "local": "ANALYSIS_DEPTH_LOCAL",
}


def source_override(config, source):
    """该来源选中的档位；没有 / inherit / 非法值都返回 None（= 用全局）。"""
    key = SOURCE_KEYS.get(str(source or "").strip().lower())
    if not key:
        return None
    try:
        value = str(config.get(key, INHERIT) or INHERIT).strip()
    except Exception:
        return None
    return value if value in DEPTH_PRESETS else None


class _SourceView:
    """只替换 ``ANALYSIS_DEPTH`` 的 config 视图，其余键原样透传。

    做成视图而不是改配置：``resolve()`` 只用到 ``.get()``，包装一层就能让
    下面所有派生函数（帧数、帧宽、字数、段数、视觉策略）一起跟着变，
    不必把「来源」这个参数穿透到每一个调用点。
    """

    __slots__ = ("_config", "_depth")

    def __init__(self, config, depth):
        self._config = config
        self._depth = depth

    def get(self, key, default=None):
        if key == "ANALYSIS_DEPTH":
            return self._depth
        getter = getattr(self._config, "get", None)
        if callable(getter):
            return getter(key, default)
        return default

    def __getattr__(self, name):
        return getattr(self._config, name)


def with_source(config, source):
    """按来源包装 config；该来源没有覆盖时原样返回，不产生额外对象。"""
    override = source_override(config, source)
    return config if override is None else _SourceView(config, override)

# 预设表。键名与配置项对应，方便对照。
DEPTH_PRESETS: dict[str, dict] = {
    "subtitle_only": {
        "visual_policy": "never",
        "segment_max_count": 0,
        "max_frames": 0,
        "frames_per_segment": 0,
        "frame_scale": 0,
        "token_budget_daily": 20000,
        "subtitle_chars": 6000,
        "result_chars": 3000,
    },
    "lean": {
        "visual_policy": "when_text_insufficient",
        "segment_max_count": 3,
        "max_frames": 4,
        "frames_per_segment": 4,
        "frame_scale": 360,
        "token_budget_daily": 20000,
        "subtitle_chars": 1500,
        "result_chars": 1200,
    },
    # standard 必须与原版硬编码值逐项一致：1500 / 1600 / 10 / 8 / 50000
    "standard": {
        "visual_policy": "when_text_insufficient",
        "segment_max_count": 10,
        "max_frames": 8,
        "frames_per_segment": 5,
        "frame_scale": 360,
        "token_budget_daily": 50000,
        "subtitle_chars": 1500,
        "result_chars": 1600,
    },
    # deep 起帧数减半、分辨率翻倍：同样是「看得更细」，但 4 帧 @640 的
    # 每帧成本（≈310 token）与 8 帧 @360（≈106 token×8）接近，而前者能读出
    # 画面上的字幕条与 UI 文字——360 宽时字高只剩 8 像素左右。
    "deep": {
        "visual_policy": "always",
        "segment_max_count": 20,
        "max_frames": 16,
        "frames_per_segment": 4,
        "frame_scale": 640,
        "token_budget_daily": 150000,
        "subtitle_chars": 6000,
        "result_chars": 3000,
    },
    # 无限制：不看预算、不砍段数、字幕与结果都不截断。
    # 帧数从 12 降到 6、分辨率从 360 提到 720：单段图 token 基本持平
    # （6×392 ≈ 12×106），但每帧可读字，且帧间隔仍是 5 分钟段内的均匀分布。
    "unlimited": {
        "visual_policy": "always",
        "segment_max_count": 360,
        "max_frames": 64,
        "frames_per_segment": 6,
        "frame_scale": 720,
        "token_budget_daily": 2000000,
        "subtitle_chars": 20000,
        "result_chars": 8000,
    },
}

# custom 档（以及没配置时）读这些键
_CUSTOM_KEYS = {
    "visual_policy": ("VIDEO_VISUAL_ANALYSIS_POLICY", "when_text_insufficient", str),
    "segment_max_count": ("VIDEO_SEGMENT_MAX_COUNT", 10, int),
    "max_frames": ("MEDIA_MAX_FRAMES", 8, int),
    "token_budget_daily": ("MEDIA_TOKEN_BUDGET_DAILY", 50000, int),
    "subtitle_chars": ("ANALYSIS_SUBTITLE_CHARS", 1500, int),
    "result_chars": ("ANALYSIS_RESULT_CHARS", 1600, int),
    "frame_scale": ("MEDIA_FRAME_SCALE", 360, int),
}

VALID_VISUAL_POLICIES = ("when_text_insufficient", "always", "never")


def _clamp_int(value, *, low: int, high: int, fallback: int) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError):
        return fallback
    return max(low, min(high, number))


def _read_custom(config) -> dict:
    out: dict = {}
    for name, (key, default, caster) in _CUSTOM_KEYS.items():
        raw = config.get(key, default)
        if caster is str:
            text = str(raw or default).strip()
            out[name] = text if text in VALID_VISUAL_POLICIES else default
        elif name == "segment_max_count":
            out[name] = _clamp_int(raw, low=0, high=50, fallback=int(default))
        elif name == "max_frames":
            out[name] = _clamp_int(raw, low=0, high=64, fallback=int(default))
        elif name == "token_budget_daily":
            out[name] = _clamp_int(raw, low=1000, high=2_000_000, fallback=int(default))
        elif name == "subtitle_chars":
            out[name] = _clamp_int(raw, low=200, high=20000, fallback=int(default))
        elif name == "frame_scale":
            out[name] = _clamp_int(raw, low=144, high=1080, fallback=int(default))
        else:  # result_chars
            out[name] = _clamp_int(raw, low=200, high=8000, fallback=int(default))
    # 自定义档没有独立键：每段帧数沿用 MEDIA_MAX_FRAMES（0 = 不抽帧）
    out["frames_per_segment"] = out["max_frames"]
    return out


def resolve(config) -> dict:
    """算出这一轮真正生效的一组参数。任何异常都退回 standard，不抛给调用方。"""
    try:
        depth = str(config.get("ANALYSIS_DEPTH", DEFAULT_DEPTH) or DEFAULT_DEPTH).strip()
    except Exception:
        depth = DEFAULT_DEPTH

    preset = DEPTH_PRESETS.get(depth)
    if depth != CUSTOM_DEPTH and preset is not None:
        return {"depth": depth, **preset}

    effective_depth = CUSTOM_DEPTH if depth == CUSTOM_DEPTH else DEFAULT_DEPTH
    try:
        custom = _read_custom(config)
    except Exception:
        custom = dict(DEPTH_PRESETS[DEFAULT_DEPTH])
    return {"depth": effective_depth, **custom}


def visual_policy(config) -> str:
    return resolve(config)["visual_policy"]


def frames_per_segment(config) -> int:
    """每段送多少帧给视觉模型（已由 resolve 保证是 0~64 的整数）。"""
    return int(resolve(config)["frames_per_segment"])


def subtitle_chars(config) -> int:
    return resolve(config)["subtitle_chars"]


def frame_scale(config) -> int:
    """抽帧的宽度像素。360 读不出字幕条，720 才勉强能读。"""
    return int(resolve(config)["frame_scale"])


def result_chars(config) -> int:
    return resolve(config)["result_chars"]
