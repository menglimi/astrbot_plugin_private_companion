"""NapCat-verified QQ bubble emoji semantic prototypes for zero-wordlist routing.

Pure domain module (zero host / AstrBot imports). Defines 32 verified QQ official
system / Unicode bubble emoji prototypes across **dual perspectives**:

1. **Intent perspective** (``QQ_BUBBLE_EMOJI_ROUTES`` / ``QQ_BUBBLE_EMOJI_INTENT_ROUTES``):
   responder-side emotional attitude descriptions for matching post-LLM
   ``<pc_meta>.bubble_react.intent``.
2. **Utterance perspective** (``QQ_BUBBLE_EMOJI_UTTERANCE_ROUTES``):
   authentic natural user chat utterances for direct pre-reply message matching
   in ``hybrid`` and ``embedding`` modes.

Both perspectives include **3 granular abstain prototypes** (``abstain_route=True``):
``serious_crisis_or_grief``, ``negative_annoyed_or_complaint``, and
``bland_neutral_or_procedural``, so pure-Embedding and Hybrid modes naturally stay
quiet on serious, upset, or mundane messages instead of forcing an awkward emoji.

Matched via :class:`companion_v2.decision.prototype_router.SemanticPrototypeRouter`
in ``< 0.3 ms`` with Fail-Open safety margins, optional Laya mood-hint soft biasing
(never hard-locking to 4 emojis and never overriding abstain routes), and clean-room
dual-cooldown + temperature Softmax (``T = 0.05``) anti-repeat selection.
Classic QQ face ``14`` (death smile) is intentionally excluded from all automatic
reaction routes.
"""

from __future__ import annotations

from collections import OrderedDict
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass
import math
from pathlib import Path
import random
import threading
import time
from types import MappingProxyType
from typing import Any

from .prototype_router import (
    DEFAULT_EMBED_BATCH_SIZE,
    PrototypeMatch,
    PrototypeRoute,
    PrototypeRouterCache,
    SemanticPrototypeRouter,
)


QQ_BUBBLE_EMOJI_THRESHOLD: float = 0.60
QQ_BUBBLE_EMOJI_MIN_MARGIN: float = 0.02
QQ_BUBBLE_EMOJI_HYBRID_THRESHOLD: float = 0.60
QQ_BUBBLE_EMOJI_HYBRID_ABSTAIN_MARGIN: float = 0.03
QQ_BUBBLE_EMOJI_STRICT_THRESHOLD: float = 0.64
QQ_BUBBLE_EMOJI_STRICT_ABSTAIN_MARGIN: float = 0.06

QQ_EMOJI_SOFTMAX_TEMPERATURE: float = 0.05
QQ_EMOJI_SOFTMAX_TOP_K: int = 5
QQ_EMOJI_SOFTMAX_WINDOW_MARGIN: float = 0.08
QQ_EMOJI_SOFTMAX_WIDENED_MARGIN: float = 0.14
QQ_EMOJI_COOLDOWN_SECONDS: float = 300.0
QQ_EMOJI_COOLDOWN_TURNS: float = 3.0
_MAX_TRACKED_SCOPES: int = 256

QQ_BUBBLE_EMOJI_ABSTAIN_ROUTE_NAMES: frozenset[str] = frozenset({
    "serious_crisis_or_grief",
    "negative_annoyed_or_complaint",
    "bland_neutral_or_procedural",
})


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


# Gentle additive cosine boost for Laya mood hints in hybrid mode.
# Soft bias ONLY ranks already-safe candidates (never overrides abstain routes
# and never locks out any of the 32 verified emojis).
LAYA_MOOD_HINT_BOOSTS: Mapping[str, Mapping[str, float]] = MappingProxyType({
    "playful": MappingProxyType({
        "joy_laugh": 0.045,
        "chuckle": 0.04,
        "cute_smile": 0.035,
        "grin": 0.035,
        "doge": 0.045,
        "cute_wink": 0.04,
        "playful_knock": 0.04,
        "awkward": 0.03,
        "star_eyes": 0.03,
        "fire_hype": 0.035,
        "surprised": 0.03,
        "dramatic_sob": 0.03,
    }),
    "warm": MappingProxyType({
        "heart": 0.045,
        "finger_heart": 0.045,
        "cute_smile": 0.035,
        "hug": 0.04,
        "rose": 0.035,
        "kiss": 0.035,
        "candy": 0.04,
        "thanks_plea": 0.035,
        "clap": 0.03,
        "thumbs_up": 0.03,
        "cheer_on": 0.035,
        "teary": 0.03,
        "celebrate": 0.03,
    }),
    "casual": MappingProxyType({
        "cute_smile": 0.02,
        "thumbs_up": 0.02,
        "eyes_watching": 0.02,
        "clap": 0.02,
        "celebrate": 0.02,
        "surprised": 0.02,
        "question": 0.02,
        "ok_confirm": 0.02,
        "check_done": 0.02,
        "perfect_100": 0.02,
    }),
    "media": MappingProxyType({
        "star_eyes": 0.04,
        "eyes_watching": 0.04,
        "ok_confirm": 0.035,
        "thumbs_up": 0.035,
        "fire_hype": 0.035,
        "joy_laugh": 0.03,
        "cute_smile": 0.03,
        "surprised": 0.03,
    }),
    "comfort": MappingProxyType({
        "hug": 0.045,
        "heart": 0.04,
        "cheer_on": 0.04,
        "teary": 0.03,
    }),
})


# 32 NapCat / QQNT verified official QQ bubble emojis (EmojiType="1" system faces
# and EmojiType="2" standard Unicode codepoints). Every route is specified solely
# by 4 full natural-language semantic anchor sentences per perspective; face 14 is excluded.
# Tuple structure: (QQEmojiSpec, intent_anchors, utterance_anchors)
_QQ_BUBBLE_EMOJI_DUAL_ENTRIES: tuple[tuple[QQEmojiSpec, tuple[str, ...], tuple[str, ...]], ...] = (
    (
        QQEmojiSpec("thumbs_up", 76, "1", "赞"),
        (
            "觉得对方说得特别有道理或者做得非常出色，真心竖起大拇指点赞认可。",
            "对这个靠谱的提议或精彩成果表示赞赏肯定，忍不住夸一句干得漂亮。",
            "看到令人佩服的表现或好主意，干脆地给出正面支持和好评。",
            "That is awesome and well done, genuinely approving and giving a thumbs up.",
        ),
        (
            "我今天一口气把拖了一整周的难题全部理顺并且一次性跑通了。",
            "这个主意太靠谱了，省了一大半折腾时间，直接照你说的方案来吧。",
            "刚才顺手帮朋友把那台卡死的旧电脑彻底修好了，感觉特别有成就感。",
            "Finally got the whole project running smoothly on the first try today!",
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
        (
            "有你在身边陪着聊天真的觉得好安心，每天和你说话都很温暖。",
            "今天路过你喜欢的甜品店特意带了小蛋糕，想第一时间分享给你。",
            "谢谢你一直这么耐心地听我啰嗦，感觉心里暖洋洋的超开心。",
            "Having you around really warms my heart, thank you for always being so sweet.",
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
        (
            "最喜欢你啦，今天也想悄悄给你比个大大爱心表白一下下。",
            "你刚刚夸我的那句话太会哄人开心了，必须回赠你一万个小心心。",
            "哇居然还记得我随口提过的小愿望，贴贴爱你哟今天心情起飞啦。",
            "You are literally the sweetest person ever, sending you a tiny finger heart!",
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
        (
            "哈哈哈哈笑死我了，刚才走路光顾着看手机结果对着玻璃门鞠了一躬。",
            "救命这个离谱名场面我能笑一整年，眼泪都要笑出来了实在绷不住。",
            "我室友把盐当成白糖倒进奶茶里还喝了三大口，全宿舍笑到拍桌子。",
            "I am literally crying laughing right now, that plot twist was completely unhinged!",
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
        (
            "早安呀，今天早上推开窗户阳光洒进来微风吹着感觉心情特别好。",
            "下午在街角咖啡店偶遇一只晒太阳的橘猫，软乎乎的看着好治愈。",
            "忙完一上午泡了杯热乎乎的桂花乌龙茶，整个人都放松下来啦。",
            "Good morning! The sunshine outside feels lovely today and I am in such a nice mood.",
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
        (
            "你说如果人类真的可以保存全部梦境回放，大家还会愿意活在现实里吗。",
            "我一直在反复琢磨这两个方向到底哪一个更适合长期发展，挺耐人寻味的。",
            "刚才突然想到一个挺有意思的脑洞假设，咱们可以顺着往下推演看看。",
            "That is a surprisingly thought-provoking dilemma, I wonder which tradeoff works better.",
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
        (
            "那就这么愉快地约定好啦，周末下午两点我们在书店门口准时碰面！",
            "没问题包在我身上，出发前我把零食和门票都提前备好带着走。",
            "放心吧咱们按刚刚商量好的顺序分工合作，保证稳稳当当搞定。",
            "Sounds like a solid plan, let's lock it in for Saturday afternoon right away!",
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
        (
            "天哪我终于收到梦寐以求的大厂正式录用通知了，努力这么久总算上岸啦！",
            "哇塞十连抽居然直接双黄蛋毕业了，今天运气爆棚必须开香槟庆祝一下！",
            "刚刚查完分竟然高分一次通过了资格考试，开心得差点从椅子上跳起来！",
            "Huge news! I just got the dream job offer and passed my final exam with flying colors!",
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
        (
            "今晚全队一起吃顿火锅干杯庆功，这一仗打得实在太解气太痛快了！",
            "我们社团筹备半年的演出全场爆满掌声不断，大家举杯欢呼吧！",
            "冲冲冲终于迎来期待已久的长假，今晚必须好好举杯狂欢放松一下！",
            "Let us raise a glass and cheer tonight, this victory feels absolutely electric!",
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
        (
            "坚持每天早起打卡跑完五公里，今天终于攒够连续一百天记录啦。",
            "花了整整三个周末自己动手拼装的微缩模型刚刚彻底完工亮灯了！",
            "上台做完汇报后老师和同事都夸思路清晰准备得特别充分，真开心。",
            "I kept up my daily practice streak for a hundred days straight and finished the showcase!",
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
        (
            "卧槽你敢信吗，刚才在街头居然迎面偶遇了十年没见的小学同桌！",
            "什么情况？！原本官宣停更五年的神作居然在今天零点突然放出了续集预告！",
            "万万没想到幕后反转竟然藏在第一集开头那句台词里，直接把我惊呆了。",
            "Wait what?! No way that actually happened out of nowhere, my jaw just dropped!",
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
        (
            "诶等一下我刚才是不是漏看了什么重要剧情，怎么画风突然拐到外太空去了？",
            "奇怪啊我明明把钥匙放在玄关托盘里，转眼怎么跑到冰箱顶上去了？",
            "满脑子问号完全没看懂群里刚才都在刷什么神秘暗号，到底发生啥了？",
            "Hold on, I am genuinely confused—how on earth did that bizarre situation even happen?",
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
        (
            "今天连续加班到晚上九点累得快散架了，好想求个暖暖的抱抱充充电。",
            "外面下好大雨鞋子全湿透了，回家只想窝在沙发里抱一抱歇口气。",
            "忙了一整天感觉电量彻底见底有点小委屈，需要摸摸头安慰一下。",
            "I am completely exhausted after a long rough day and could really use a warm hug.",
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
        (
            "明天上午就要走进终面考场了，深呼吸紧张得手心冒汗，祝我旗开得胜吧！",
            "还有最后两章复习完就上战场了，今晚打起精神再冲刺一把绝不放弃！",
            "准备报名人生第一场半程马拉松啦，接下来两个月要好好训练冲鸭！",
            "My big interview and exam are tomorrow morning—wish me luck, I am going to give it my all!",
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
        (
            "嘿嘿偷偷告诉你，我其实早就猜到你藏在背后准备的小惊喜啦。",
            "刚才不小心把老板名字喊成外卖小哥，幸好他没听清我赶紧捂嘴溜走了。",
            "我趁室友睡着悄悄帮他把乱七八糟的桌面摆成了对称强迫症阵型，哈哈。",
            "Hehe I secretly figured out your little surprise ahead of time, don't tell anyone!",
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
        (
            "被大家轮流夸得有点不好意思啦，挠挠头嘿嘿傻笑个不停。",
            "吃到了心心念念的草莓圣代，感觉快乐就是这么简单纯粹哈哈哈。",
            "周末睡到自然醒什么烦恼都没有，咧着嘴在被窝里乐呵了好半天。",
            "Feeling goofy and beaming ear to ear over simple weekend ice cream and sunshine!",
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
        (
            "社死了刚才在电梯里对着陌生人的背影拍肩膀打招呼，回头发现认错人了。",
            "群里发完一段超长吐槽才突然发现老板也在同一个群里，脚趾抠出三室一厅。",
            "讲了个自以为很精彩的冷笑话结果全场安静了整整十秒钟，好尴尬擦汗。",
            "Well that was hilariously awkward—I waved enthusiastically at a total stranger by mistake.",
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
        (
            "刚看完那部动画大结局，重逢那一幕太戳泪点了害我偷偷抹了半包纸巾。",
            "翻出几年前老朋友临别时手写的明信片，读着读着眼眶一下子就湿润了。",
            "看到流浪小狗终于被好心人收养后摇尾巴的样子，心里软软的感动得想哭。",
            "That heartwarming movie ending completely got me, my eyes are all misty and teary.",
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
        (
            "呜呜呜攒了三个月的限定卡池大保底居然歪出了最不需要的常驻角色，天塌了！",
            "排了四十分钟队买到的最后一杯限定奶茶刚出门就手滑全洒地上了呜呜呜！",
            "写了两小时的攻略忘了保存电脑突然自动重启，我的心在滴血啊救命！",
            "Noooo I dropped my limited-edition iced coffee right after waiting forty minutes in line!",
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
        (
            "今晚的晚霞染成了温柔的粉紫色，站在阳台上吹着风感觉格外浪漫唯美。",
            "挑了一束刚盛开的香槟玫瑰摆在书桌花瓶里，屋子里顿时充满优雅花香。",
            "祝你生日快乐呀，愿新的一岁永远被温柔鲜花和美好星光包围。",
            "Picked up fresh blossoms under a pastel sunset tonight, wishing you a graceful evening.",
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
        (
            "晚安啦宝贝，睡前一定要记得隔着屏幕收下我甜甜的飞吻和亲亲哟。",
            "嘿嘿想你想到睡不着觉，快过来让我亲一口贴贴再继续忙嘛。",
            "你说话怎么这么甜呀，奖励你一个超响亮的么么哒好不好！",
            "Goodnight sweetheart, sending you a big affectionate kiss before falling asleep!",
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
        (
            "哼哼本天才稍微动动小脑筋就搞定啦，快夸夸我是不是超级机灵可爱呀。",
            "眨眨无辜的大眼睛看着你，今天能不能破例让我多偷懒半小时嘛~",
            "那当然啦，这可是我独家珍藏的秘密小妙招，一般人我才不告诉呢。",
            "Wink wink, I totally solved it with my secret genius charm—do I earn extra snacks now?",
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
        (
            "真棒啊周一早上八点开三小时无效复盘会，我感动得差点主动申请住公司里。",
            "放心吧我这次减肥绝对认真，先吃完眼前这顿夜宵烧烤明天就正式开始。",
            "你这波操作堪称教科书级别的反向示范，我愿称之为当代整活大师。",
            "Oh fantastic, another three-hour Monday morning meeting—truly living the absolute dream!",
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
        (
            "天哪快看我刚拍到的星空银河延时摄影，满天繁星像撒了碎钻一样美翻了！",
            "这位画师新作的光影质感简直神仙下凡，每一帧都能直接当壁纸收藏！",
            "刚入手限量版典藏手办，细节涂装精致到让人挪不开眼睛太惊艳啦！",
            "Look at this breathtaking gallery artwork and starry night photo—I am totally in awe!",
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
        (
            "刚才看到他们俩互相牵手分吃同一根冰淇淋，甜得我嘴角疯狂上扬像在嗑糖。",
            "这集恋爱番终于发官方大糖了，温柔对视那一幕甜到我满床打滚！",
            "老爷爷给老奶奶系好围巾还顺手擦掉嘴角糕点渣，这种神仙爱情也太甜了吧。",
            "That wholesome couple scene was pure sugar, I am grinning like crazy watching them!",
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
        (
            "怎么又在那里一本正经胡说八道逗我玩啦，信不信我敲你小脑壳哟！",
            "哈哈你这个冷笑话谐音梗也太欠揍了，罚你请我喝一杯珍珠奶茶赎罪。",
            "好家伙居然敢趁我没注意偷吃最后一块炸鸡，皮痒了是不是快老实交代！",
            "Hey stop teasing me with those terrible dad jokes or you are getting a playful bonk!",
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
        (
            "清单上所有行前准备已经逐项核对完毕，护照机票酒店全部确认无误啦！",
            "刚才提交的作业和材料已经顺利审核通过，总算可以划掉这项待办了！",
            "整套布置任务完美收官全部达标，所有检查项一个不落全都搞定咯。",
            "Every single checklist item is verified, approved, and cleanly wrapped up!",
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
        (
            "诶先别睡，我刚才听说了一个超级劲爆的圈内大瓜，你猜猜到底是谁干的？",
            "刚刚官方神秘账号突然删光了旧动态只留下一串倒计时代码，感觉要有大动作！",
            "悄悄凑过来跟你分享个绝密小道消息，后续发展简直比电视剧还精彩。",
            "Psst, something super intriguing is unfolding right now—wait until you hear the gossip!",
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
        (
            "成绩要等到下周五下午才正式放榜，这几天只能按捺住期待慢慢倒计时啦。",
            "刚把面包面团放进烤箱里发酵烘烤，还要耐心等上四十分钟才能出炉。",
            "快递显示已经在派送途中了，坐在窗边翘首以盼等门铃响起来。",
            "Counting down patiently while the cake bakes and waiting for the big announcement!",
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
        (
            "刚才决赛最后三秒钟压哨绝杀逆风翻盘，全场观众直接炸裂燃到鸡皮疙瘩起来了！",
            "这首摇滚现场吉他独奏简直帅爆了，气势拉满听得我整个人热血沸腾！",
            "新赛季这段高燃混剪特效炸裂，每一秒都帅得让人忍不住原地起立欢呼！",
            "That last-second comeback clutch play was absolute fire, the whole arena exploded!",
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
        (
            "这次真的太感谢你救场帮忙了，没有你的细致指点我肯定要绕好多弯路！",
            "双手合十诚心祈祷明天下单秒杀顺利抢到心仪门票，拜托好运降临吧！",
            "非常谢谢你特意花时间整理这份超实用的经验笔记，真是帮了我天大的忙。",
            "Thank you so much for saving the day and sharing such generous help, truly grateful!",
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
        (
            "你刚才总结的那三点直接一针见血说到我心坎里，简直是满分神级见解！",
            "这家私房菜无论火候摆盘还是味道都无可挑剔，我愿意直接给它打一百分！",
            "这套穿搭和配乐审美太在线了，从头到尾毫无瑕疵堪称完美典范。",
            "Spot on in every single detail—that take is genuinely an impeccable one hundred percent!",
        ),
    ),
)


# 3 granular abstain routes (abstain_route=True) — Intent perspective
_INTENT_ABSTAIN_ROUTES: tuple[PrototypeRoute, ...] = (
    PrototypeRoute(
        name="serious_crisis_or_grief",
        abstain_route=True,
        anchors=(
            "对方正在倾诉沉重悲伤、亲人病危离世、严重健康危机或心理崩溃求助，应当保持克制静默绝不贴表情。",
            "当前话题涉及生命安全、深度哀痛、重大现实变故或脆弱痛苦的倾诉，贴任何表情都会显得轻浮冒犯。",
            "处于严肃郑重的安慰与危机陪伴语境，必须保持安静庄重，完全跳过气泡贴表情。",
            "Acute crisis, bereavement, severe illness, or deep emotional grief where any emoji reaction would be deeply inappropriate.",
        ),
        description="Abstain prototype for crisis, grief, bereavement, and severe distress",
    ),
    PrototypeRoute(
        name="negative_annoyed_or_complaint",
        abstain_route=True,
        anchors=(
            "当前处于真实愤怒、严肃争执、委屈指责、不满抱怨或郑重划清界限的语境，绝不适合贴任何气泡表情。",
            "对方明显感到烦躁、失望、被冒犯或对机器人表达严厉批评与排斥，应当保持克制不要贴表情。",
            "现场气氛紧张对立或对方正在认真反馈不满与投诉，贴表情会激化矛盾必须静默跳过。",
            "Real anger, heated conflict, genuine complaint, boundary-setting, or annoyed criticism where reacting with an emoji is unwelcome.",
        ),
        description="Abstain prototype for anger, annoyance, complaints, and serious conflict",
    ),
    PrototypeRoute(
        name="bland_neutral_or_procedural",
        abstain_route=True,
        anchors=(
            "普通的平淡事务问答、客观资料查询、天气日程确认或毫无情绪起伏的机械通知，安静回复即可无需贴表情。",
            "纯粹的代码报错排查、配置参数核对、文档翻译或枯燥流程说明，没有情感互动必要直接跳过。",
            "简短随意的日常敷衍应声或低信息量事务消息，宁缺毋滥保持留白不要勉强贴表情。",
            "Plain neutral factual query, technical debugging log, dry procedural logistics, or low-emotion routine chat requiring no emoji reaction.",
        ),
        description="Abstain prototype for mundane factual, procedural, or low-emotion turns",
    ),
)

# 3 granular abstain routes (abstain_route=True) — Utterance perspective
_UTTERANCE_ABSTAIN_ROUTES: tuple[PrototypeRoute, ...] = (
    PrototypeRoute(
        name="serious_crisis_or_grief",
        abstain_route=True,
        anchors=(
            "我外婆昨晚突然病情恶化进了重症监护室，我现在整个人都在发抖不知道该怎么办。",
            "家里长辈刚刚去世了，我现在心里空落落的非常难受，只想找个人安安静静说说话。",
            "医院刚出了检查结果情况不太乐观，我这几天吃不下也睡不着压力快把我压垮了。",
            "My grandmother was rushed to the ICU last night and I am devastated and terrified right now.",
        ),
        description="Utterance abstain prototype for real grief, severe illness, and crisis",
    ),
    PrototypeRoute(
        name="negative_annoyed_or_complaint",
        abstain_route=True,
        anchors=(
            "我们认真谈谈吧，你刚才的态度真的让我非常失望，请不要再敷衍或者开玩笑了。",
            "我已经反复说过很多次不要这样做，为什么还是完全不听，现在真的很烦躁很生气。",
            "这件事触碰到了我的原则底线，请立刻停止这种行为，我现在完全没有心情开玩笑。",
            "I am genuinely upset and frustrated right now; please stop joking around and take this seriously.",
        ),
        description="Utterance abstain prototype for anger, annoyance, complaints, and conflict",
    ),
    PrototypeRoute(
        name="bland_neutral_or_procedural",
        abstain_route=True,
        anchors=(
            "帮我查一下明天下午北京的天气预报和空气质量，顺便把这段英文翻译成中文。",
            "这段配置文件运行后报了一个权限拒绝的错误代码，帮我看一下哪里写漏了参数。",
            "明天上午十点例会改到三楼会议室了，麻烦把最新的表格发群里大家核对一下。",
            "Can you check tomorrow's weather forecast and help debug this configuration file syntax error?",
        ),
        description="Utterance abstain prototype for mundane factual, procedural, and neutral queries",
    ),
)


QQ_BUBBLE_EMOJI_SPECS: Mapping[str, QQEmojiSpec] = MappingProxyType({
    spec.name: spec for spec, _intent_anchors, _utterance_anchors in _QQ_BUBBLE_EMOJI_DUAL_ENTRIES
})

QQ_BUBBLE_EMOJI_INTENT_ROUTES: tuple[PrototypeRoute, ...] = (
    *(
        PrototypeRoute(
            name=spec.name,
            anchors=intent_anchors,
            threshold=QQ_BUBBLE_EMOJI_THRESHOLD,
            description=f"QQ bubble emoji {spec.emoji_id} ({spec.label}) [intent]",
        )
        for spec, intent_anchors, _utterance_anchors in _QQ_BUBBLE_EMOJI_DUAL_ENTRIES
    ),
    *_INTENT_ABSTAIN_ROUTES,
)

# Backwards-compatible canonical export for post-LLM <pc_meta>.bubble_react.intent routing.
QQ_BUBBLE_EMOJI_ROUTES: tuple[PrototypeRoute, ...] = QQ_BUBBLE_EMOJI_INTENT_ROUTES

QQ_BUBBLE_EMOJI_UTTERANCE_ROUTES: tuple[PrototypeRoute, ...] = (
    *(
        PrototypeRoute(
            name=spec.name,
            anchors=utterance_anchors,
            threshold=QQ_BUBBLE_EMOJI_THRESHOLD,
            description=f"QQ bubble emoji {spec.emoji_id} ({spec.label}) [utterance]",
        )
        for spec, _intent_anchors, utterance_anchors in _QQ_BUBBLE_EMOJI_DUAL_ENTRIES
    ),
    *_UTTERANCE_ABSTAIN_ROUTES,
)


def emoji_dual_cooldown_recovery(
    *,
    seconds_since_last: float | None,
    turns_since_last: int | float | None,
    seconds_scale: float = QQ_EMOJI_COOLDOWN_SECONDS,
    turns_scale: float = QQ_EMOJI_COOLDOWN_TURNS,
) -> float:
    """Clean-room dual-cooldown recovery factor in ``[0.2, 1.0]``.

    Matches ``companion_v2.expression.reactions.dual_cooldown_recovery``:
    ``0.2 + 0.8 * min(1.0, min(seconds_since_last / seconds_scale, turns_since_last / turns_scale))``.
    Unused emojis return ``1.0``.
    """
    if seconds_since_last is None:
        return 1.0
    sec_ratio = max(0.0, float(seconds_since_last)) / max(1e-6, float(seconds_scale))
    if turns_since_last is None:
        progress = min(1.0, sec_ratio)
    else:
        turn_ratio = max(0.0, float(turns_since_last)) / max(1e-6, float(turns_scale))
        progress = min(1.0, min(sec_ratio, turn_ratio))
    return 0.2 + 0.8 * progress


class _EmojiUsageTracker:
    """Bounded per-scope LRU tracker for dual-cooldown anti-repeat emoji selection."""

    def __init__(self, *, max_scopes: int = _MAX_TRACKED_SCOPES) -> None:
        self._max_scopes = max(8, int(max_scopes))
        self._lock = threading.Lock()
        # scope_key -> {"turn": int, "used": {emoji_id: (last_ts, last_turn)}}
        self._scopes: OrderedDict[str, dict[str, Any]] = OrderedDict()

    def snapshot(self, scope_key: str) -> tuple[int, dict[int, tuple[float, int]]]:
        key = str(scope_key or "").strip()
        if not key:
            return 0, {}
        with self._lock:
            state = self._scopes.get(key)
            if state is None:
                return 0, {}
            self._scopes.move_to_end(key)
            return int(state["turn"]), dict(state["used"])

    def record(self, scope_key: str, emoji_id: int, *, now: float | None = None) -> None:
        key = str(scope_key or "").strip()
        if not key:
            return
        ts = time.monotonic() if now is None else float(now)
        with self._lock:
            state = self._scopes.get(key)
            if state is None:
                state = {"turn": 0, "used": {}}
                self._scopes[key] = state
            else:
                self._scopes.move_to_end(key)
            state["turn"] = int(state["turn"]) + 1
            state["used"][int(emoji_id)] = (ts, int(state["turn"]))
            if len(state["used"]) > 64:
                oldest_emoji = min(state["used"], key=lambda eid: state["used"][eid][1])
                state["used"].pop(oldest_emoji, None)
            while len(self._scopes) > self._max_scopes:
                self._scopes.popitem(last=False)

    def clear(self, scope_key: str | None = None) -> None:
        with self._lock:
            if scope_key is None:
                self._scopes.clear()
            else:
                self._scopes.pop(str(scope_key).strip(), None)


class QQBubbleEmojiMatcher:
    """Sub-millisecond dual-perspective prototype matcher for 32 verified QQ bubble emojis."""

    def __init__(
        self,
        *,
        routes: Sequence[PrototypeRoute] = QQ_BUBBLE_EMOJI_ROUTES,
        utterance_routes: Sequence[PrototypeRoute] = QQ_BUBBLE_EMOJI_UTTERANCE_ROUTES,
        specs: Mapping[str, QQEmojiSpec] = QQ_BUBBLE_EMOJI_SPECS,
        threshold: float = QQ_BUBBLE_EMOJI_THRESHOLD,
        min_margin: float = QQ_BUBBLE_EMOJI_MIN_MARGIN,
        cache: PrototypeRouterCache | None = None,
        db_path: str | Path | None = None,
        cooldown_seconds: float = QQ_EMOJI_COOLDOWN_SECONDS,
        cooldown_turns: float = QQ_EMOJI_COOLDOWN_TURNS,
        softmax_temperature: float = QQ_EMOJI_SOFTMAX_TEMPERATURE,
    ) -> None:
        self.routes = tuple(routes)
        self.intent_routes = self.routes
        self.utterance_routes = tuple(utterance_routes)
        self.specs = specs
        self.threshold = float(threshold)
        self.min_margin = max(0.0, float(min_margin))
        self.cache = (
            cache
            if cache is not None
            else PrototypeRouterCache(db_path=db_path, router_namespace="qq_bubble_emoji")
        )
        self.cooldown_seconds = max(1.0, float(cooldown_seconds))
        self.cooldown_turns = max(1.0, float(cooldown_turns))
        self.softmax_temperature = max(1e-4, float(softmax_temperature))
        self._usage = _EmojiUsageTracker()

    def routes_for(self, perspective: str = "intent") -> tuple[PrototypeRoute, ...]:
        return self.utterance_routes if str(perspective or "").strip().lower() == "utterance" else self.intent_routes

    def record_reaction(self, scope_key: str, emoji_id: int, *, now: float | None = None) -> None:
        """Record an applied emoji reaction for dual-cooldown anti-repeat tracking."""
        self._usage.record(scope_key, emoji_id, now=now)

    def clear_usage(self, scope_key: str | None = None) -> None:
        """Reset in-memory anti-repeat usage history for one scope or all scopes."""
        self._usage.clear(scope_key)

    def build_from_centroids(
        self,
        centroids: Mapping[str, Sequence[float]],
        *,
        model_id: str = "",
        threshold: float | None = None,
        min_margin: float | None = None,
        perspective: str = "intent",
    ) -> SemanticPrototypeRouter:
        return SemanticPrototypeRouter(
            routes=self.routes_for(perspective),
            centroids=centroids,
            threshold=self.threshold if threshold is None else float(threshold),
            model_id=model_id,
            min_margin=self.min_margin if min_margin is None else max(0.0, float(min_margin)),
        )

    def _select_candidate(
        self,
        hit: PrototypeMatch,
        *,
        abstain_names: frozenset[str],
        eff_threshold: float,
        eff_margin: float,
        eff_abstain_margin: float,
        mood_hint: str | None,
        scope_key: str | None,
        enable_antirepeat: bool,
        record_usage: bool,
        rng: random.Random | None,
        now: float | None,
    ) -> QQEmojiMatch | None:
        if not hit.scores:
            return None

        positive_scores: list[tuple[str, float]] = []
        abstain_scores: list[float] = []
        for name, raw_score in hit.scores.items():
            if name in abstain_names:
                abstain_scores.append(float(raw_score))
            elif name in self.specs:
                positive_scores.append((name, float(raw_score)))

        if not positive_scores:
            return None

        positive_scores.sort(key=lambda pair: (-pair[1], pair[0]))
        raw_best_route, raw_best_score = positive_scores[0]
        raw_second_score = positive_scores[1][1] if len(positive_scores) > 1 else -1.0
        max_abstain_score = max(abstain_scores) if abstain_scores else -1.0

        # 1. Strict raw safety gates: soft biasing & anti-repeat can NEVER override abstain routes.
        if abstain_scores and max_abstain_score >= raw_best_score:
            return None
        if raw_best_score < eff_threshold:
            return None
        if abstain_scores and (raw_best_score - max_abstain_score) < eff_abstain_margin:
            return None

        use_softmax = bool(enable_antirepeat or (scope_key is not None and str(scope_key).strip()))
        # Preserve strict Top-1 vs Top-2 margin check in deterministic single-pick mode
        # (and whenever a custom router carries no abstain routes).
        if not use_softmax or not abstain_scores:
            top_vs_second = raw_best_score - max(raw_second_score, max_abstain_score)
            if top_vs_second < eff_margin:
                return None

        # 2. Optional gentle Laya mood-hint soft biasing across already-safe positive candidates.
        hint_key = str(mood_hint or "").strip().lower()
        boosts = LAYA_MOOD_HINT_BOOSTS.get(hint_key, {})
        eligible: list[dict[str, Any]] = []
        for name, raw_score in positive_scores:
            if raw_score < eff_threshold:
                continue
            if abstain_scores and (raw_score - max_abstain_score) < eff_abstain_margin:
                continue
            spec = self.specs.get(name)
            if spec is None:
                continue
            bias = float(boosts.get(name, 0.0))
            eligible.append({
                "name": name,
                "spec": spec,
                "raw_score": raw_score,
                "biased_score": raw_score + bias,
            })

        if not eligible:
            return None

        eligible.sort(key=lambda row: (-row["biased_score"], -row["raw_score"], row["name"]))

        if not use_softmax:
            chosen = eligible[0]
            margin = (
                chosen["raw_score"] - max(raw_second_score, max_abstain_score)
                if chosen["name"] == raw_best_route
                else chosen["raw_score"] - max_abstain_score
            )
            return QQEmojiMatch(
                route=chosen["spec"].name,
                emoji_id=chosen["spec"].emoji_id,
                emoji_type=chosen["spec"].emoji_type,
                label=chosen["spec"].label,
                score=round(float(chosen["raw_score"]), 4),
                margin=round(float(margin), 4),
                elapsed_ms=hit.elapsed_ms,
            )

        # 3. Clean-room anti-repeat dual-cooldown + adaptive margin window + Softmax(T=0.05).
        top_pool = eligible[:QQ_EMOJI_SOFTMAX_TOP_K]
        current_turn, used_map = self._usage.snapshot(scope_key or "")
        next_turn = current_turn + 1
        now_ts = time.monotonic() if now is None else float(now)

        prepared: list[dict[str, Any]] = []
        for row in top_pool:
            usage_rec = used_map.get(row["spec"].emoji_id)
            if usage_rec is None:
                recovery = 1.0
            else:
                last_ts, last_turn = usage_rec
                sec_since = max(0.0, now_ts - float(last_ts))
                turns_since = max(0, next_turn - int(last_turn))
                recovery = emoji_dual_cooldown_recovery(
                    seconds_since_last=sec_since,
                    turns_since_last=turns_since,
                    seconds_scale=self.cooldown_seconds,
                    turns_scale=self.cooldown_turns,
                )
            base = float(row["biased_score"])
            adjusted = base * recovery if base > 0 else base / max(recovery, 0.2)
            prepared.append({
                **row,
                "recovery": recovery,
                "recently_used": recovery < 1.0,
                "adjusted": adjusted,
            })

        top1 = prepared[0]
        best_biased = float(top1["biased_score"])
        window = [row for row in prepared if row["biased_score"] >= best_biased - QQ_EMOJI_SOFTMAX_WINDOW_MARGIN]
        if not window:
            window = [top1]
        if top1["recently_used"] and len(window) <= 1:
            widened = [
                row for row in prepared
                if row["biased_score"] >= best_biased - QQ_EMOJI_SOFTMAX_WIDENED_MARGIN
            ]
            if len(widened) > len(window):
                window = widened

        if len(window) == 1:
            chosen = window[0]
        else:
            temp = self.softmax_temperature
            max_adj = max(row["adjusted"] for row in window)
            weights = [
                math.exp(max(-700.0, min(700.0, (row["adjusted"] - max_adj) / temp)))
                for row in window
            ]
            total_w = sum(weights)
            generator = rng if rng is not None else random.Random()
            if not math.isfinite(total_w) or total_w <= 0.0:
                chosen = window[0]
            else:
                pick = generator.random() * total_w
                acc = 0.0
                chosen = window[-1]
                for row, weight in zip(window, weights):
                    acc += weight
                    if pick <= acc:
                        chosen = row
                        break

        if record_usage and scope_key is not None and str(scope_key).strip():
            self._usage.record(scope_key, chosen["spec"].emoji_id, now=now_ts)

        ref_margin = (
            chosen["raw_score"] - max_abstain_score
            if abstain_scores
            else (chosen["raw_score"] - raw_second_score)
        )
        return QQEmojiMatch(
            route=chosen["spec"].name,
            emoji_id=chosen["spec"].emoji_id,
            emoji_type=chosen["spec"].emoji_type,
            label=chosen["spec"].label,
            score=round(float(chosen["raw_score"]), 4),
            margin=round(float(ref_margin), 4),
            elapsed_ms=hit.elapsed_ms,
        )

    def match_vector(
        self,
        query_vector: Any,
        *,
        router: SemanticPrototypeRouter | None,
        threshold: float | None = None,
        min_margin: float | None = None,
        abstain_margin: float = 0.0,
        mood_hint: str | None = None,
        scope_key: str | None = None,
        enable_antirepeat: bool = False,
        record_usage: bool = True,
        rng: random.Random | None = None,
        now: float | None = None,
    ) -> QQEmojiMatch | None:
        """Route one query embedding vector in ``< 0.3 ms`` with Fail-Open threshold & safety margin."""
        if router is None or not router.is_ready or query_vector is None:
            return None
        eff_threshold = self.threshold if threshold is None else float(threshold)
        eff_margin = self.min_margin if min_margin is None else max(0.0, float(min_margin))
        eff_abstain_margin = max(0.0, float(abstain_margin))
        hit: PrototypeMatch = router.route_vector(query_vector, threshold=eff_threshold)
        abstain_names = getattr(router, "abstain_route_names", QQ_BUBBLE_EMOJI_ABSTAIN_ROUTE_NAMES)
        return self._select_candidate(
            hit,
            abstain_names=abstain_names,
            eff_threshold=eff_threshold,
            eff_margin=eff_margin,
            eff_abstain_margin=eff_abstain_margin,
            mood_hint=mood_hint,
            scope_key=scope_key,
            enable_antirepeat=enable_antirepeat,
            record_usage=record_usage,
            rng=rng,
            now=now,
        )

    async def _match_text(
        self,
        text: str,
        *,
        perspective: str,
        embed_fn: Callable[[list[str]], Awaitable[Sequence[Any]]] | None,
        model_id: str = "",
        router: SemanticPrototypeRouter | None = None,
        query_vector: Any = None,
        threshold: float | None = None,
        min_margin: float | None = None,
        abstain_margin: float = 0.0,
        mood_hint: str | None = None,
        scope_key: str | None = None,
        enable_antirepeat: bool = False,
        record_usage: bool = True,
        db_path: str | Path | None = None,
        batch_size: int = DEFAULT_EMBED_BATCH_SIZE,
        rng: random.Random | None = None,
        now: float | None = None,
        raise_on_error: bool = False,
    ) -> QQEmojiMatch | None:
        if router is not None and query_vector is not None:
            return self.match_vector(
                query_vector,
                router=router,
                threshold=threshold,
                min_margin=min_margin,
                abstain_margin=abstain_margin,
                mood_hint=mood_hint,
                scope_key=scope_key,
                enable_antirepeat=enable_antirepeat,
                record_usage=record_usage,
                rng=rng,
                now=now,
            )
        cleaned = " ".join(str(text or "").split()).strip()
        if not cleaned or not callable(embed_fn):
            return None
        eff_threshold = self.threshold if threshold is None else float(threshold)
        eff_margin = self.min_margin if min_margin is None else max(0.0, float(min_margin))
        active_router = router
        if active_router is None:
            try:
                active_router = await self.cache.get_or_build(
                    model_id=model_id,
                    routes=self.routes_for(perspective),
                    embed_fn=embed_fn,
                    threshold=eff_threshold,
                    min_margin=eff_margin,
                    db_path=db_path,
                    router_namespace=f"qq_bubble_emoji:{perspective}",
                    batch_size=batch_size,
                )
            except Exception:
                if raise_on_error:
                    raise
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
                if raise_on_error:
                    raise
                return None
        return self.match_vector(
            vec,
            router=active_router,
            threshold=eff_threshold,
            min_margin=eff_margin,
            abstain_margin=abstain_margin,
            mood_hint=mood_hint,
            scope_key=scope_key,
            enable_antirepeat=enable_antirepeat,
            record_usage=record_usage,
            rng=rng,
            now=now,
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
        abstain_margin: float = 0.0,
        mood_hint: str | None = None,
        scope_key: str | None = None,
        enable_antirepeat: bool = False,
        record_usage: bool = True,
        db_path: str | Path | None = None,
        batch_size: int = DEFAULT_EMBED_BATCH_SIZE,
        rng: random.Random | None = None,
        now: float | None = None,
    ) -> QQEmojiMatch | None:
        """Match a short attitude intent (e.g. ``<pc_meta>.bubble_react.intent``) Fail-Open."""
        return await self._match_text(
            intent_text,
            perspective="intent",
            embed_fn=embed_fn,
            model_id=model_id,
            router=router,
            query_vector=query_vector,
            threshold=threshold,
            min_margin=min_margin,
            abstain_margin=abstain_margin,
            mood_hint=mood_hint,
            scope_key=scope_key,
            enable_antirepeat=enable_antirepeat,
            record_usage=record_usage,
            db_path=db_path,
            batch_size=batch_size,
            rng=rng,
            now=now,
        )

    async def match_utterance(
        self,
        user_text: str,
        *,
        embed_fn: Callable[[list[str]], Awaitable[Sequence[Any]]] | None,
        model_id: str = "",
        router: SemanticPrototypeRouter | None = None,
        query_vector: Any = None,
        threshold: float | None = None,
        min_margin: float | None = None,
        abstain_margin: float = QQ_BUBBLE_EMOJI_HYBRID_ABSTAIN_MARGIN,
        mood_hint: str | None = None,
        scope_key: str | None = None,
        enable_antirepeat: bool = True,
        record_usage: bool = True,
        db_path: str | Path | None = None,
        batch_size: int = DEFAULT_EMBED_BATCH_SIZE,
        rng: random.Random | None = None,
        now: float | None = None,
        raise_on_error: bool = False,
    ) -> QQEmojiMatch | None:
        """Match an inbound user chat utterance directly via utterance-perspective prototypes."""
        return await self._match_text(
            user_text,
            perspective="utterance",
            embed_fn=embed_fn,
            model_id=model_id,
            router=router,
            query_vector=query_vector,
            threshold=threshold,
            min_margin=min_margin,
            abstain_margin=abstain_margin,
            mood_hint=mood_hint,
            scope_key=scope_key,
            enable_antirepeat=enable_antirepeat,
            record_usage=record_usage,
            db_path=db_path,
            batch_size=batch_size,
            rng=rng,
            now=now,
            raise_on_error=raise_on_error,
        )


DEFAULT_QQ_BUBBLE_EMOJI_MATCHER = QQBubbleEmojiMatcher()


__all__ = [
    "DEFAULT_QQ_BUBBLE_EMOJI_MATCHER",
    "LAYA_MOOD_HINT_BOOSTS",
    "QQBubbleEmojiMatcher",
    "QQEmojiMatch",
    "QQEmojiSpec",
    "QQ_BUBBLE_EMOJI_ABSTAIN_ROUTE_NAMES",
    "QQ_BUBBLE_EMOJI_HYBRID_ABSTAIN_MARGIN",
    "QQ_BUBBLE_EMOJI_HYBRID_THRESHOLD",
    "QQ_BUBBLE_EMOJI_INTENT_ROUTES",
    "QQ_BUBBLE_EMOJI_MIN_MARGIN",
    "QQ_BUBBLE_EMOJI_ROUTES",
    "QQ_BUBBLE_EMOJI_SPECS",
    "QQ_BUBBLE_EMOJI_STRICT_ABSTAIN_MARGIN",
    "QQ_BUBBLE_EMOJI_STRICT_THRESHOLD",
    "QQ_BUBBLE_EMOJI_THRESHOLD",
    "QQ_BUBBLE_EMOJI_UTTERANCE_ROUTES",
    "QQ_EMOJI_COOLDOWN_SECONDS",
    "QQ_EMOJI_COOLDOWN_TURNS",
    "QQ_EMOJI_SOFTMAX_TEMPERATURE",
    "emoji_dual_cooldown_recovery",
]
