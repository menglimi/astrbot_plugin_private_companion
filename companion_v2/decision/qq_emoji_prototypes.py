"""NapCat-verified QQ bubble emoji semantic prototypes for zero-wordlist routing.

Pure domain module (zero host / AstrBot imports). Defines 32 verified QQ official
system / Unicode bubble emoji prototypes using full natural-language semantic
anchor sentences (NEVER keyword lists) plus an explicit abstain prototype for
serious/conflict contexts.

Matched via :class:`companion_v2.decision.prototype_router.SemanticPrototypeRouter`
in ``< 0.3 ms`` with strict Fail-Open threshold ``tau = 0.60`` and margin check.
Classic QQ face ``14`` (death smile) is intentionally excluded from all automatic
reaction routes.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass
from types import MappingProxyType
from typing import Any

from .prototype_router import (
    PrototypeMatch,
    PrototypeRoute,
    PrototypeRouterCache,
    SemanticPrototypeRouter,
)


QQ_BUBBLE_EMOJI_THRESHOLD: float = 0.60
QQ_BUBBLE_EMOJI_MIN_MARGIN: float = 0.02


@dataclass(frozen=True)
class QQEmojiSpec:
    """Verified OneBot v11 / NapCat ``set_msg_emoji_like`` target specification."""

    name: str
    emoji_id: int
    emoji_type: str
    label: str


@dataclass(frozen=True)
class QQEmojiMatch:
    """Resolved QQ bubble emoji match from sub-millisecond prototype routing."""

    route: str
    emoji_id: int
    emoji_type: str
    label: str
    score: float
    margin: float
    elapsed_ms: float


# 32 NapCat / QQNT verified official QQ bubble emojis (EmojiType="1" system faces
# and EmojiType="2" standard Unicode codepoints). Every route is specified solely
# by 3-5 full natural-language semantic anchor sentences; face 14 is excluded.
_QQ_BUBBLE_EMOJI_ENTRIES: tuple[tuple[QQEmojiSpec, tuple[str, ...]], ...] = (
    (
        QQEmojiSpec("thumbs_up", 76, "1", "赞"),
        (
            "觉得对方说得特别有道理或者做得非常出色，真心竖起大拇指点赞认可。",
            "对这个靠谱的提议或精彩成果表示赞赏肯定，忍不住夸一句干得漂亮。",
            "看到令人佩服的表现或好主意，干脆地给出正面支持和好评。",
            "That is awesome and well done, genuinely approving and giving a thumbs up.",
        ),
    ),
    (
        QQEmojiSpec("heart", 66, "1", "爱心"),
        (
            "被对方真诚温柔的话语深深打动，心里满是温暖喜爱与感动。",
            "表达发自内心的喜欢、珍惜与深切感谢，回应这份温暖的陪伴。",
            "感受到满满的善意和贴心照顾，温柔地回馈一颗红心表达爱意。",
            "Deeply touched by the warmth and kindness, responding with genuine love and gratitude.",
        ),
    ),
    (
        QQEmojiSpec("finger_heart", 319, "1", "比心"),
        (
            "带着甜甜的亲近感向对方比个心，表达俏皮可爱的喜爱与支持。",
            "轻松愉快地表达好感与宠溺，笑盈盈地朝对方比心回应。",
            "收到贴心的小惊喜或暖心鼓励，开心地比心表示特别喜欢。",
            "Sending a cute playful finger heart to show sweet affection and appreciation.",
        ),
    ),
    (
        QQEmojiSpec("joy_laugh", 182, "1", "笑哭"),
        (
            "被对方发的内容或画面逗得笑到眼泪都出来了，实在太有喜剧效果。",
            "遇到让人捧腹大笑的离谱段子或神反转，忍不住笑哭着吐槽接梗。",
            "这波操作搞笑到完全绷不住，一边狂笑一边擦眼泪。",
            "Bursting into uncontrollable laughter with tears of joy at how hilarious this is.",
        ),
    ),
    (
        QQEmojiSpec("cute_smile", 21, "1", "可爱微笑"),
        (
            "心情轻松愉快地露出自然友善的微笑，温和亲切地回应日常分享。",
            "听到舒服惬意的小日常，眉眼弯弯地微笑着表示开心和认同。",
            "氛围融洽又放松，带着淡淡的善意微笑轻快打招呼。",
            "Responding with a warm, genuine, and friendly smile to pleasant everyday news.",
        ),
    ),
    (
        QQEmojiSpec("thinking", 212, "1", "托腮"),
        (
            "托着下巴若有所思地琢磨对方提出的问题，认真思考其中的细节。",
            "觉得这个观点挺耐人寻味，先停下来细细思索一番再回应。",
            "遇到需要动脑筋权衡的有趣话题，露出专心沉思的模样。",
            "Pondering thoughtfully with chin in hand, carefully considering the idea or question.",
        ),
    ),
    (
        QQEmojiSpec("ok_confirm", 124, "1", "OK"),
        (
            "清楚收到对方的安排或提醒，干脆利落地表示没问题就这么定。",
            "完全明白并答应这个约定，给出爽快确认让对方放心。",
            "对具体计划和分工表示收到并同意配合执行。",
            "Got it loud and clear, confirming agreement and readiness without hesitation.",
        ),
    ),
    (
        QQEmojiSpec("celebrate", 320, "1", "庆祝"),
        (
            "听到对方顺利拿下重要里程碑或天大好消息，拉响礼花热烈庆祝恭喜。",
            "值得开香槟撒花纪念的喜讯，满心欢喜地为这份成功庆贺。",
            "终于达成期待已久的目标，送上热热闹闹的节日般祝贺。",
            "Popping confetti to celebrate wonderful news, a big milestone, or a joyful achievement.",
        ),
    ),
    (
        QQEmojiSpec("cheers", 144, "1", "喝彩"),
        (
            "为眼前燃爆全场的精彩瞬间高声喝彩欢呼，气氛一下子热闹起来。",
            "看到超棒的好消息激动地举杯助威，热情洋溢地跟着欢呼叫好。",
            "大声为对方助兴起哄，分享这份痛快淋漓的畅快感。",
            "Cheering enthusiastically and raising a toast to an exciting triumph.",
        ),
    ),
    (
        QQEmojiSpec("clap", 99, "1", "鼓掌"),
        (
            "为对方扎实付出的努力和漂亮成果热烈鼓掌，由衷表示敬佩赞叹。",
            "看完精彩展示或认真完成的成品，忍不住拍手叫好送上掌声。",
            "肯定对方一步步坚持下来的进步，真诚地为其鼓掌喝彩。",
            "Applauding warmly in genuine admiration for impressive effort and results.",
        ),
    ),
    (
        QQEmojiSpec("surprised", 0, "1", "惊讶"),
        (
            "看到完全出乎意料的画面或惊人消息，瞪大眼睛感到十分震惊意外。",
            "居然发生这么意想不到的神展开，一时愣住忍不住发出惊叹。",
            "被这个突然揭晓的事实吓了一跳，满脸不可思议地表示吃惊。",
            "Genuinely shocked and wide-eyed at an unexpected twist or astonishing revelation.",
        ),
    ),
    (
        QQEmojiSpec("question", 32, "1", "疑问"),
        (
            "对刚看到的奇怪情况或没头没尾的话满脑子问号，好奇到底发生了什么。",
            "一时没看懂其中的逻辑或梗点，歪着头露出困惑不解的神情。",
            "觉得眼前这一幕有点匪夷所思，带着好奇发出疑惑追问。",
            "Puzzled and curious with a head full of question marks, wondering what just happened.",
        ),
    ),
    (
        QQEmojiSpec("hug", 49, "1", "拥抱"),
        (
            "看到对方累坏了或受了点小委屈，温柔张开双臂给一个暖心的抱抱安慰。",
            "想轻轻拍拍对方的背安抚低落情绪，用拥抱传达无声的陪伴与支持。",
            "心疼对方今天忙碌辛苦，送上一个踏实温暖的贴贴拥抱。",
            "Offering a gentle, comforting hug to reassure someone who feels tired or a bit down.",
        ),
    ),
    (
        QQEmojiSpec("cheer_on", 30, "1", "加油"),
        (
            "在对方准备迎接考试、面试或挑战前打气鼓劲，祝愿一切顺利冲鸭。",
            "鼓励对方打起精神继续坚持下去，相信一定能够顺利攻克难关。",
            "充满元气地挥拳加油助威，给对方注入满满的干劲和信心。",
            "Rooting energetically for someone before a challenge, encouraging them to keep going.",
        ),
    ),
    (
        QQEmojiSpec("chuckle", 20, "1", "偷笑"),
        (
            "发现对方可爱的小心思或无伤大雅的小糗事，忍不住捂嘴偷笑打趣。",
            "带着几分调皮坏笑地暗自发笑，觉得这个小细节实在太逗趣。",
            "轻轻抿嘴憋笑，用轻松俏皮的态度顺着话题小小调侃一下。",
            "Giggling mischievously behind a hand at a cute slip-up or playful secret.",
        ),
    ),
    (
        QQEmojiSpec("grin", 28, "1", "憨笑"),
        (
            "被夸奖或者想到开心的趣事后露出大大咧咧、毫无防备的灿烂傻笑。",
            "心情格外明朗畅快，咧开嘴乐呵呵地分享这份简单直接的喜悦。",
            "觉得气氛特别轻松好玩，开怀大笑显得格外真诚憨厚。",
            "Flashing a bright, carefree, goofy grin full of simple unguarded happiness.",
        ),
    ),
    (
        QQEmojiSpec("awkward", 10, "1", "尴尬"),
        (
            "碰到让人哭笑不得的社死小插曲或冷场瞬间，无奈擦汗略显尴尬。",
            "面对离谱又好笑的窘迫局面无言以对，只好尴尬又不失礼貌地流汗。",
            "一时不知道该怎么接这个奇怪的梗，露出略带窘迫的苦笑。",
            "Sweating slightly in amused awkwardness over a mildly embarrassing or speechlessly funny moment.",
        ),
    ),
    (
        QQEmojiSpec("teary", 5, "1", "流泪"),
        (
            "被戳中泪点的感人画面或故事弄得眼眶湿润，忍不住感动落泪。",
            "遇到有点心酸遗憾的小插曲，带着同理心眼角含泪轻声感叹。",
            "看到温馨治愈又带点酸涩的瞬间，心里软软地泛起泪花。",
            "Eyes welling up with gentle tears from a moving, bittersweet, or sympathetic moment.",
        ),
    ),
    (
        QQEmojiSpec("dramatic_sob", 9, "1", "大哭"),
        (
            "遇到抽卡歪了、外卖打翻或错失好机会之类的惨痛倒霉事，夸张地放声大哭哀嚎。",
            "替对方遭遇的戏剧性小灾难感到痛心疾首，陪着一起夸张泪奔。",
            "实在太惨太好笑又心疼，忍不住发出委屈巴巴的呜呜大哭。",
            "Weeping dramatically in comic despair or exaggerated empathy over an unlucky mishap.",
        ),
    ),
    (
        QQEmojiSpec("rose", 63, "1", "玫瑰"),
        (
            "满怀仪式感与浪漫情调地送上一朵玫瑰，表达优雅的赞美或感谢。",
            "看到精致美好的风景、作品或温柔心意，含蓄浪漫地献花致意。",
            "用一枝鲜花传递细腻的欣赏、祝福与体面的礼貌敬意。",
            "Presenting a graceful rose as a warm, polite, or gently romantic gesture of appreciation.",
        ),
    ),
    (
        QQEmojiSpec("kiss", 109, "1", "亲亲"),
        (
            "在亲密撒娇的互动里甜甜地送上亲亲飞吻，表达满溢的依恋和宠爱。",
            "被对方的甜言蜜语哄得心花怒放，亲昵地回以一个可爱飞吻。",
            "带着满满的亲近感向熟悉亲密的伙伴卖萌亲亲。",
            "Blowing a sweet, affectionate kiss during warm, close, and playful banter.",
        ),
    ),
    (
        QQEmojiSpec("cute_wink", 175, "1", "卖萌"),
        (
            "眨眨眼睛俏皮卖萌，带着一点小机灵和小撒娇跟对方互动。",
            "故意装作无辜可爱的样子逗对方开心，活跃轻松俏皮的聊天氛围。",
            "用古灵精怪的小眼神眨眼示意，流露活泼淘气的少女感或俏皮感。",
            "Giving a playful, mischievous wink while acting cute and lighthearted.",
        ),
    ),
    (
        QQEmojiSpec("doge", 179, "1", "狗头"),
        (
            "一本正经地讲反话玩梗或阴阳怪气吐槽，附带狗头保命说明纯属开玩笑。",
            "用略带滑稽的冷幽默调侃离谱现象，大家都心照不宣地跟着玩梗。",
            "摆出一副看透一切又带点戏谑的表情，轻松反讽打趣。",
            "Delivering deadpan ironic humor or playful sarcastic banter clearly meant in jest.",
        ),
    ),
    (
        QQEmojiSpec("star_eyes", 318, "1", "崇拜"),
        (
            "看到超级惊艳的图、神仙作品或厉害技能，眼睛亮晶晶满脸崇拜期待。",
            "被眼前炫酷又好看的内容彻底吸引，露出两眼放光的星星眼赞叹。",
            "满怀憧憬和惊喜地注视着对方展示的宝贝，佩服得五体投地。",
            "Staring with starry-eyed awe, thrilled amazement, and eager admiration.",
        ),
    ),
    (
        QQEmojiSpec("candy", 324, "1", "吃糖"),
        (
            "嗑到了超级甜的日常或浪漫狗粮，笑眯眯地在一旁开心吃糖围观。",
            "被甜滋滋的温柔画面或甜蜜互动甜到心里，露出满足享受的笑意。",
            "看到让人嘴角疯狂上扬的温馨小甜饼，悠哉地吃糖看戏。",
            "Happily munching candy while enjoying an adorably sweet or wholesome moment.",
        ),
    ),
    (
        QQEmojiSpec("playful_knock", 351, "1", "敲敲"),
        (
            "对方说了个欠揍的冷笑话或调皮欠打的吐槽，笑着轻轻敲一下对方脑壳。",
            "半开玩笑地佯装嗔怪，用可爱的小锤子轻轻敲敲表示别闹啦。",
            "在熟人互怼打趣时温柔地敲打一下，表达哭笑不得的俏皮抗议。",
            "Giving a lighthearted playful bonk on the head to tease a cheeky or silly remark.",
        ),
    ),
    (
        QQEmojiSpec("check_done", 9989, "2", "✅"),
        (
            "确认任务已经圆满完成或信息核对无误，打上一个利落的对勾标记。",
            "表示事项办妥、校验通过或者完全达标，简洁明了地确认完成。",
            "清单上的这一项已经搞定，爽快划勾表示一切就绪。",
            "Marking a task or check as cleanly completed, verified, and ready.",
        ),
    ),
    (
        QQEmojiSpec("eyes_watching", 128064, "2", "👀"),
        (
            "发现一个很有意思的八卦、新动态或悬念，悄悄探头过来好奇围观。",
            "饶有兴致地盯着对方刚抛出的线索，睁大眼睛等着看后续进展。",
            "竖起耳朵吃瓜看热闹，表达我正全神贯注在看的意思。",
            "Peeking curiously with wide eyes, intrigued and closely watching what unfolds next.",
        ),
    ),
    (
        QQEmojiSpec("hourglass", 9203, "2", "⏳"),
        (
            "表示耐心等待后续更新、倒计时或者慢慢酝酿结果，不着急催促。",
            "正在静候事情水落石出或约定的时刻到来，从容等待下一步。",
            "事情还在进行中需要一点时间沉淀，安静守候进展。",
            "Patiently waiting for an upcoming update, countdown, or work in progress.",
        ),
    ),
    (
        QQEmojiSpec("fire_hype", 128293, "2", "🔥"),
        (
            "看到燃炸、炸裂、气势十足的超绝表现或热门话题，感觉气氛直接拉满。",
            "这件事太酷太燃太有激情了，瞬间点燃全场热情让人热血沸腾。",
            "对极致帅气或火爆出圈的内容送上火热欢呼。",
            "Hyped up by something blazingly cool, intense, or excitingly on fire.",
        ),
    ),
    (
        QQEmojiSpec("thanks_plea", 128591, "2", "🙏"),
        (
            "双手合十诚恳地向对方道谢、致敬，或者带着礼貌祈愿保佑一切顺利。",
            "感激对方帮了大忙或分享了宝贵经验，郑重又亲切地表达感谢。",
            "怀着真诚的心意祈祷好运降临、万事顺遂。",
            "Pressing hands together in sincere gratitude, respectful appreciation, or hopeful wishes.",
        ),
    ),
    (
        QQEmojiSpec("perfect_100", 128175, "2", "💯"),
        (
            "觉得对方的回答、审美或表现无可挑剔，直接给出满分一百分的极高评价。",
            "精准说到心坎里去了，完全赞同并且觉得这个水准堪称满分。",
            "方方面面都做到极致出色，毫不吝啬地打出满分肯定。",
            "Completely agreeing and rating an impeccable take or performance a full one hundred percent.",
        ),
    ),
)

_ABSTAIN_SERIOUS_ROUTE = PrototypeRoute(
    name="serious_or_skip",
    abstain_route=True,
    anchors=(
        "当前处于严肃争执、真实冲突、愤怒指责或郑重划清界限的语境，绝对不适合贴任何气泡表情。",
        "对方正在倾诉沉重悲伤、健康危急、危机求助或要求纯文字严谨说明，应当保持克制静默不贴表情。",
        "纯粹的系统通知、代码报错排查、冷淡敷衍或毫无互动必要的内容，直接跳过不要贴表情。",
        "Serious conflict, acute distress, crisis, technical debugging, or text-only context where no emoji should be reacted.",
    ),
    description="Abstain prototype suppressing bubble reactions in serious/conflict/non-reactive intents",
)

QQ_BUBBLE_EMOJI_SPECS: Mapping[str, QQEmojiSpec] = MappingProxyType({
    spec.name: spec for spec, _anchors in _QQ_BUBBLE_EMOJI_ENTRIES
})

QQ_BUBBLE_EMOJI_ROUTES: tuple[PrototypeRoute, ...] = (
    *(
        PrototypeRoute(
            name=spec.name,
            anchors=anchors,
            threshold=QQ_BUBBLE_EMOJI_THRESHOLD,
            description=f"QQ bubble emoji {spec.emoji_id} ({spec.label})",
        )
        for spec, anchors in _QQ_BUBBLE_EMOJI_ENTRIES
    ),
    _ABSTAIN_SERIOUS_ROUTE,
)


class QQBubbleEmojiMatcher:
    """Sub-millisecond embedding prototype matcher for 32 verified QQ bubble emojis."""

    def __init__(
        self,
        *,
        routes: Sequence[PrototypeRoute] = QQ_BUBBLE_EMOJI_ROUTES,
        specs: Mapping[str, QQEmojiSpec] = QQ_BUBBLE_EMOJI_SPECS,
        threshold: float = QQ_BUBBLE_EMOJI_THRESHOLD,
        min_margin: float = QQ_BUBBLE_EMOJI_MIN_MARGIN,
        cache: PrototypeRouterCache | None = None,
    ) -> None:
        self.routes = tuple(routes)
        self.specs = specs
        self.threshold = float(threshold)
        self.min_margin = max(0.0, float(min_margin))
        self.cache = cache if cache is not None else PrototypeRouterCache()

    def build_from_centroids(
        self,
        centroids: Mapping[str, Sequence[float]],
        *,
        model_id: str = "",
        threshold: float | None = None,
        min_margin: float | None = None,
    ) -> SemanticPrototypeRouter:
        return SemanticPrototypeRouter(
            routes=self.routes,
            centroids=centroids,
            threshold=self.threshold if threshold is None else float(threshold),
            model_id=model_id,
            min_margin=self.min_margin if min_margin is None else max(0.0, float(min_margin)),
        )

    def match_vector(
        self,
        query_vector: Any,
        *,
        router: SemanticPrototypeRouter | None,
        threshold: float | None = None,
        min_margin: float | None = None,
    ) -> QQEmojiMatch | None:
        """Route one query embedding vector in ``< 0.3 ms`` with Fail-Open threshold & margin."""
        if router is None or not router.is_ready or query_vector is None:
            return None
        eff_threshold = self.threshold if threshold is None else float(threshold)
        eff_margin = self.min_margin if min_margin is None else max(0.0, float(min_margin))
        hit: PrototypeMatch = router.route_vector(query_vector, threshold=eff_threshold)
        if not hit.matched or not hit.route:
            return None
        if hit.margin < eff_margin:
            return None
        spec = self.specs.get(hit.route)
        if spec is None:
            return None
        return QQEmojiMatch(
            route=spec.name,
            emoji_id=spec.emoji_id,
            emoji_type=spec.emoji_type,
            label=spec.label,
            score=hit.score,
            margin=hit.margin,
            elapsed_ms=hit.elapsed_ms,
        )

    async def match_intent(
        self,
        intent_text: str,
        *,
        embed_fn: Callable[[list[str]], Awaitable[Sequence[Any]]] | None,
        model_id: str = "",
        router: SemanticPrototypeRouter | None = None,
        query_vector: Any = None,
        threshold: float | None = None,
        min_margin: float | None = None,
    ) -> QQEmojiMatch | None:
        """Match a short attitude intent (e.g. ``<pc_meta>.bubble_react.intent``) Fail-Open."""
        if router is not None and query_vector is not None:
            return self.match_vector(
                query_vector,
                router=router,
                threshold=threshold,
                min_margin=min_margin,
            )
        cleaned = " ".join(str(intent_text or "").split()).strip()
        if not cleaned or not callable(embed_fn):
            return None
        eff_threshold = self.threshold if threshold is None else float(threshold)
        eff_margin = self.min_margin if min_margin is None else max(0.0, float(min_margin))
        active_router = router
        if active_router is None:
            try:
                active_router = await self.cache.get_or_build(
                    model_id=model_id,
                    routes=self.routes,
                    embed_fn=embed_fn,
                    threshold=eff_threshold,
                    min_margin=eff_margin,
                )
            except Exception:
                return None
        if not active_router.is_ready:
            return None
        vec = query_vector
        if vec is None:
            try:
                vectors = await embed_fn([cleaned])
                if not isinstance(vectors, Sequence) or not vectors:
                    return None
                vec = vectors[0]
            except Exception:
                return None
        return self.match_vector(
            vec,
            router=active_router,
            threshold=eff_threshold,
            min_margin=eff_margin,
        )


DEFAULT_QQ_BUBBLE_EMOJI_MATCHER = QQBubbleEmojiMatcher()


__all__ = [
    "DEFAULT_QQ_BUBBLE_EMOJI_MATCHER",
    "QQBubbleEmojiMatcher",
    "QQEmojiMatch",
    "QQEmojiSpec",
    "QQ_BUBBLE_EMOJI_MIN_MARGIN",
    "QQ_BUBBLE_EMOJI_ROUTES",
    "QQ_BUBBLE_EMOJI_SPECS",
    "QQ_BUBBLE_EMOJI_THRESHOLD",
]
