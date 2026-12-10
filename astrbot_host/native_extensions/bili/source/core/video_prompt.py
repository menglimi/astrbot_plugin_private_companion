"""看视频用的静态提示词：把「与这条视频无关」的部分固定到最前面，好吃提示词缓存。

背景（2026-12-08 复核）：段分析原先把「人设 + 规程 + 变量」全塞在 user 消息的最后一段，
而图片全部排在它前面，于是静态内容落在变化前缀之后——**任何网关都不会命中缓存**。
而且每段都要重复约 330 字规程，段数越多浪费越多。

现在拆两半：
- ``build_static_prefix``：人设 + 观察规程 + 输出约定，**逐字节固定**，放 system 位；
- ``build_segment_prompt``：标题/简介/段号/本段字幕这些真正会变的东西。

缓存规则（实测口径）：DeepSeek 要求「完整匹配一个 cache prefix unit」；OpenAI 最小
1024 token、Anthropic 512 token。所以静态头要做到 1200 token 以上并留余量。
"""

from .video_timeline import TIMELINE_INSTRUCTION

# 观察规程：与具体视频无关，任何一次段分析都逐字相同。
VIDEO_ANALYSIS_PROTOCOL = """【你要做的事】
你正在看的是一条 B站视频的一个片段。你的任务是看完这一段，写出一份「之后还能追问细节」的记录，
而不是一段泛泛的观后感。这份记录会被人格当成自己看过的东西，所以只能写你真的看到、听到的内容。

【观察顺序】
先写画面里实际可见的东西：人物（谁、表情、动作）、物品、场景、构图、以及画面上的文字
（标题条、字幕、弹幕、UI、菜单、价格、代码、页码——原样抄下来，不确定就写「看不清」）。
写完可见事实，再写风格与记忆点：节奏、镜头运动、剪辑方式、名场面、梗、金句。
最后才是你自己的感想，一到两句，不要占主要篇幅。

【载体不是内容】
水印、台标、平台标识、下载源标识、片头片尾动画、进度条、播放器控件、字幕条样式，
这些都属于「载体」。不要描述它们，也不要把它们当成视频内容的证据或评价理由。

【不许脑补】
不要描述没有观察到的声音、对白、配乐或结局。看不见、听不到、读不清的，就明确写「不可读」
「这一段没有出现声音」或「字幕未覆盖」。宁可少写一条，也不要编一条。
不要用「很有意思」「值得一看」「适合放松」这类没有具体所指的话代替内容。

【分段纪律】
这只是一段，不要替整条视频下结论，也不要预测后面会发生什么。
如果本段信息量低（纯静止画面、纯音乐、无对白的过场），就如实写「本段信息量低」并说明看到了什么，
不要为了凑字数而展开。

"""


def build_static_prefix(persona_hint: str = "") -> str:
    """返回段分析用的静态前缀。调用方必须**逐字复用**，不要往里掺变量。"""
    parts = []
    persona = str(persona_hint or "").strip()
    if persona:
        parts.append("【你是谁】\n" + persona)
    parts.append(VIDEO_ANALYSIS_PROTOCOL)
    return "\n\n".join(parts)


def segment_span_text(start_seconds, end_seconds) -> str:
    """把段落在整条视频里的位置写成人话，供提示词用。"""
    def _clock(value):
        try:
            total = max(0, int(float(value)))
        except (TypeError, ValueError):
            total = 0
        return "%d分%02d秒" % (total // 60, total % 60)

    return "这是原视频第 %s 到第 %s 之间的片段。" % (
        _clock(start_seconds), _clock(end_seconds)
    )


def build_segment_prompt(
    video_info,
    label="",
    subtitle_slice="",
    segment_minutes=5,
    span="",
    frame_times=None,
    frame_note="",
) -> str:
    """只装变量：标题、简介、段落位置、帧时间点、本段字幕。静态部分一律走 system。

    ``span`` 与 ``frame_times`` 是 2026-12-08 加的时间锚：在此之前模型不知道自己在
    整条视频的哪个位置，规程里要求的「第 N 分 M 秒」只能是段内相对值，存下来的时间全是错的。
    """
    video_info = video_info or {}
    title = str(video_info.get("title") or "未知")
    desc = str(video_info.get("desc") or "无")[:300]
    if label:
        head = (
            f"这是B站视频《{title}》的{label}，"
            f"按 {segment_minutes} 分钟左右切片后的其中一段。"
        )
    else:
        head = f"这是B站视频《{title}》（完整的短视频）。"
    lines = [head]
    if span:
        lines.append(span)
    lines.append(f"简介：「{desc}」")
    if frame_times:
        lines.append(
            "下面这些画面帧依次约在原视频第 "
            + "、".join("第%d秒" % int(t) for t in frame_times)
            + " 处。"
        )
    if frame_note:
        lines.append(str(frame_note))
    if subtitle_slice:
        lines.append(
            "本段字幕（供与画面对照；可能由B站自动生成，明显不符时以画面为准）："
            + str(subtitle_slice)[:800]
        )
    lines.append("请按系统提示里的观察规程描述这一段。")
    # 时间线的格式要求放最后一条：2026-12-08 实机验证，同一段要求在 system 位里时
    # 模型直接漏掉（14:17 那条成功视频的 analysis 里 0 处【时间线】、缓存 timeline 全空）。
    lines.append(TIMELINE_INSTRUCTION)
    return "\n".join(lines)
