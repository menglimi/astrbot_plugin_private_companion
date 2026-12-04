"""Operator-editable expression templates, independent of event and policy imports."""

from string import Formatter

from .cadence import DEFAULT_EXPRESSION_STYLE


CASUAL_IM_EXPRESSION_INSTRUCTION = """像真人顺手给熟人发私聊消息那样自然开口：结合 recent_timing、近期对话和角色当下状态判断是接续话头还是另起一句，保留人格的用词和关系距离。
允许直接发一条 5–25 字的独立短句、小观察、小吐槽或念头碎片，不必强行铺垫起因、补写中段解释，也不必在句尾硬加问号或邀请；自然陈述、感叹或留白收尾往往更像真人。
短时间内刚联系过时，不用郑重重开场、不强调突然想起对方；避免反复用「刚/刚才/刚刚」起头、机械汇报状态、泛泛的陪伴保证和服务式结尾。
内容确有展开价值时再顺势多说一两句，不为显得完整硬拉篇幅；语意转折处保留自然标点，消息气泡按本轮分段设置处理，不靠删逗号或堆空格制造口语感。"""

CLASSIC_EXPRESSION_INSTRUCTION = """像角色自然加入日常交流时发出的消息：结合 recent_timing、近期对话和角色当下状态判断是接续话头还是另起话题，保留人格的用词和关系距离。
短时间内刚联系过时，不用郑重重开场、不强调刚想到对方或像隔了很久才见；可以顺着刚聊的内容说，也可以像随手发条消息那样带来一个具体的新念头或生活切片。围绕一个由头说完整，可以有主观感受、小吐槽、联想、轻巧的问题或邀请；长短随内容和当下精力变化，不强压成一句，也不为热闹另起无关话题。避免固定开场、机械汇报、泛泛的陪伴保证和服务式结尾。
语意转折处保留自然标点和段落，称呼、事实、数值及因果关系说连贯；消息气泡按本轮分段设置处理，不靠删逗号或堆空格制造口语感。开口尽量就带出实际内容，让首段独立读来也知道你想说什么；语气词、称呼和紧接的问题通常放在一起，一个完整意思不必拆成多个气泡，停顿留给确有转折的地方。"""

EXPRESSION_INSTRUCTION = CASUAL_IM_EXPRESSION_INSTRUCTION

NEWS_SHARING_INSTRUCTION = """把新闻当作看到值得分享的内容后想说的一段话。保持当前人格的年龄感、用词和关系距离，挑一个真正吸引你的亮点，说清发生了什么，再给一点具体感想或好奇，不改写成早报清单或缩短的新闻稿。
事实只取本次标题和摘要；想象、疑问用主观语气，不补剧情、背景、数字或结论。轻松内容可以有惊喜，严肃、伤亡和风险消息按内容认真回应；不固定兴奋、卖萌、堆感叹号或每条追问。
亮点和感想有转折时自然分段，一个意思也可以一段说完。保留标点，不拆开数值、事实或紧密相连的解释，不为凑段数加内容；实际气泡遵循本轮分段设置。text 只写聊天正文，准确来源、原日期和链接留到对方追问时再给。"""

CASUAL_IM_LENGTH_INSTRUCTION = (
    "这次主动正文控制在 {chars} 字以内（这只是上限而非目标长度）；"
    "普通日常聊天优先 5–25 字的随口短句或观察碎片，一句能说完就自然收住，不硬凑段落、不补多余解释或尾随问句。"
)

CLASSIC_LENGTH_INSTRUCTION = (
    "这次主动正文按当前强度档位控制在 {chars} 字以内；把想说的意思和有内容的感想自然说完整，"
    "保留必要的解释和段落。无需压成一句，也不为凑长度补充内容。"
)

LENGTH_INSTRUCTION = CASUAL_IM_LENGTH_INSTRUCTION

NEWS_LENGTH_INSTRUCTION = ("这次新闻分享的全部正文合计控制在 {chars} 字以内；挑一个亮点轻快地说清，"
                           "保留有内容的感想和自然停顿，无需压成一句。不要为凑字数补充事实、话题或追问。")

PROMPT_DEFAULTS = {
    "expression_prompt": EXPRESSION_INSTRUCTION,
    "news_sharing_prompt": NEWS_SHARING_INSTRUCTION,
    "length_prompt": LENGTH_INSTRUCTION,
    "news_length_prompt": NEWS_LENGTH_INSTRUCTION,
}

STYLE_DEFAULTS = {
    "expression_prompt": {
        "casual_im": CASUAL_IM_EXPRESSION_INSTRUCTION,
        "classic_full": CLASSIC_EXPRESSION_INSTRUCTION,
    },
    "length_prompt": {
        "casual_im": CASUAL_IM_LENGTH_INSTRUCTION,
        "classic_full": CLASSIC_LENGTH_INSTRUCTION,
    },
}

_BUILTIN_TEMPLATE_VALUES = {
    field: frozenset(mapping.values())
    for field, mapping in STYLE_DEFAULTS.items()
}

LENGTH_FIELDS = frozenset(("length_prompt", "news_length_prompt"))


def checked_template(field, value):
    if type(value) is not str or not value.strip() or len(value) > 8000:
        raise ValueError("expression templates require nonempty text within 8000 characters")
    if field in LENGTH_FIELDS:
        variables = []
        for _, name, spec, conversion in Formatter().parse(value):
            if name is not None:
                if name != "chars" or spec or conversion:
                    raise ValueError("length templates only support the plain {chars} variable")
                variables.append(name)
        if not variables:
            raise ValueError("length templates must retain {chars}")
    return value.replace("\r\n", "\n").replace("\r", "\n")


def effective_template(values, field):
    raw = values.get(field)
    if field in STYLE_DEFAULTS:
        style = str(values.get("proactive_expression_style") or DEFAULT_EXPRESSION_STYLE).strip().lower()
        default_for_style = STYLE_DEFAULTS[field].get(style, PROMPT_DEFAULTS[field])
        if raw is None or raw in _BUILTIN_TEMPLATE_VALUES[field]:
            return checked_template(field, default_for_style)
    return checked_template(field, PROMPT_DEFAULTS[field] if raw is None else raw)
