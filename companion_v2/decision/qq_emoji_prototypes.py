"""Natural-language QQ reply reaction prototypes from PR #1356."""

from .prototype_router import PrototypeRoute


# Utterance examples classify the current message before any reply is written.
# The examples are public, synthetic text. No conversation history builds these centroids.
_REACTION_PROTOTYPES = (
    ('thumbs_up', 76, (
        '我今天一口气把拖了一整周的难题全部理顺并且一次性跑通了。',
        '这个主意太靠谱了，省了一大半折腾时间，直接照你说的方案来吧。',
        '刚才顺手帮朋友把那台卡死的旧电脑彻底修好了，感觉特别有成就感。',
        'Finally got the whole project running smoothly on the first try today!',
    )),
    ('heart', 66, (
        '有你在身边陪着聊天真的觉得好安心，每天和你说话都很温暖。',
        '今天路过你喜欢的甜品店特意带了小蛋糕，想第一时间分享给你。',
        '谢谢你一直这么耐心地听我啰嗦，感觉心里暖洋洋的超开心。',
        'Having you around really warms my heart, thank you for always being so sweet.',
    )),
    ('finger_heart', 319, (
        '最喜欢你啦，今天也想悄悄给你比个大大爱心表白一下下。',
        '你刚刚夸我的那句话太会哄人开心了，必须回赠你一万个小心心。',
        '哇居然还记得我随口提过的小愿望，贴贴爱你哟今天心情起飞啦。',
        'You are literally the sweetest person ever, sending you a tiny finger heart!',
    )),
    ('joy_laugh', 182, (
        '哈哈哈哈笑死我了，刚才走路光顾着看手机结果对着玻璃门鞠了一躬。',
        '救命这个离谱名场面我能笑一整年，眼泪都要笑出来了实在绷不住。',
        '我室友把盐当成白糖倒进奶茶里还喝了三大口，全宿舍笑到拍桌子。',
        'I am literally crying laughing right now, that plot twist was completely unhinged!',
    )),
    ('cute_smile', 21, (
        '早安呀，今天早上推开窗户阳光洒进来微风吹着感觉心情特别好。',
        '下午在街角咖啡店偶遇一只晒太阳的橘猫，软乎乎的看着好治愈。',
        '忙完一上午泡了杯热乎乎的桂花乌龙茶，整个人都放松下来啦。',
        'Good morning! The sunshine outside feels lovely today and I am in such a nice mood.',
    )),
    ('thinking', 212, (
        '你说如果人类真的可以保存全部梦境回放，大家还会愿意活在现实里吗。',
        '我一直在反复琢磨这两个方向到底哪一个更适合长期发展，挺耐人寻味的。',
        '刚才突然想到一个挺有意思的脑洞假设，咱们可以顺着往下推演看看。',
        'That is a surprisingly thought-provoking dilemma, I wonder which tradeoff works better.',
    )),
    ('ok_confirm', 124, (
        '那就这么愉快地约定好啦，周末下午两点我们在书店门口准时碰面！',
        '没问题包在我身上，出发前我把零食和门票都提前备好带着走。',
        '放心吧咱们按刚刚商量好的顺序分工合作，保证稳稳当当搞定。',
        "Sounds like a solid plan, let's lock it in for Saturday afternoon right away!",
    )),
    ('celebrate', 320, (
        '天哪我终于收到梦寐以求的大厂正式录用通知了，努力这么久总算上岸啦！',
        '哇塞十连抽居然直接双黄蛋毕业了，今天运气爆棚必须开香槟庆祝一下！',
        '刚刚查完分竟然高分一次通过了资格考试，开心得差点从椅子上跳起来！',
        'Huge news! I just got the dream job offer and passed my final exam with flying colors!',
    )),
    ('cheers', 144, (
        '今晚全队一起吃顿火锅干杯庆功，这一仗打得实在太解气太痛快了！',
        '我们社团筹备半年的演出全场爆满掌声不断，大家举杯欢呼吧！',
        '冲冲冲终于迎来期待已久的长假，今晚必须好好举杯狂欢放松一下！',
        'Let us raise a glass and cheer tonight, this victory feels absolutely electric!',
    )),
    ('clap', 99, (
        '坚持每天早起打卡跑完五公里，今天终于攒够连续一百天记录啦。',
        '花了整整三个周末自己动手拼装的微缩模型刚刚彻底完工亮灯了！',
        '上台做完汇报后老师和同事都夸思路清晰准备得特别充分，真开心。',
        'I kept up my daily practice streak for a hundred days straight and finished the showcase!',
    )),
    ('surprised', 0, (
        '卧槽你敢信吗，刚才在街头居然迎面偶遇了十年没见的小学同桌！',
        '什么情况？！原本官宣停更五年的神作居然在今天零点突然放出了续集预告！',
        '万万没想到幕后反转竟然藏在第一集开头那句台词里，直接把我惊呆了。',
        'Wait what?! No way that actually happened out of nowhere, my jaw just dropped!',
    )),
    ('question', 32, (
        '诶等一下我刚才是不是漏看了什么重要剧情，怎么画风突然拐到外太空去了？',
        '奇怪啊我明明把钥匙放在玄关托盘里，转眼怎么跑到冰箱顶上去了？',
        '满脑子问号完全没看懂群里刚才都在刷什么神秘暗号，到底发生啥了？',
        'Hold on, I am genuinely confused—how on earth did that bizarre situation even happen?',
    )),
    ('hug', 49, (
        '今天连续加班到晚上九点累得快散架了，好想求个暖暖的抱抱充充电。',
        '外面下好大雨鞋子全湿透了，回家只想窝在沙发里抱一抱歇口气。',
        '忙了一整天感觉电量彻底见底有点小委屈，需要摸摸头安慰一下。',
        'I am completely exhausted after a long rough day and could really use a warm hug.',
    )),
    ('cheer_on', 30, (
        '明天上午就要走进终面考场了，深呼吸紧张得手心冒汗，祝我旗开得胜吧！',
        '还有最后两章复习完就上战场了，今晚打起精神再冲刺一把绝不放弃！',
        '准备报名人生第一场半程马拉松啦，接下来两个月要好好训练冲鸭！',
        'My big interview and exam are tomorrow morning—wish me luck, I am going to give it my all!',
    )),
    ('chuckle', 20, (
        '嘿嘿偷偷告诉你，我其实早就猜到你藏在背后准备的小惊喜啦。',
        '刚才不小心把老板名字喊成外卖小哥，幸好他没听清我赶紧捂嘴溜走了。',
        '我趁室友睡着悄悄帮他把乱七八糟的桌面摆成了对称强迫症阵型，哈哈。',
        "Hehe I secretly figured out your little surprise ahead of time, don't tell anyone!",
    )),
    ('grin', 28, (
        '被大家轮流夸得有点不好意思啦，挠挠头嘿嘿傻笑个不停。',
        '吃到了心心念念的草莓圣代，感觉快乐就是这么简单纯粹哈哈哈。',
        '周末睡到自然醒什么烦恼都没有，咧着嘴在被窝里乐呵了好半天。',
        'Feeling goofy and beaming ear to ear over simple weekend ice cream and sunshine!',
    )),
    ('awkward', 10, (
        '社死了刚才在电梯里对着陌生人的背影拍肩膀打招呼，回头发现认错人了。',
        '群里发完一段超长吐槽才突然发现老板也在同一个群里，脚趾抠出三室一厅。',
        '讲了个自以为很精彩的冷笑话结果全场安静了整整十秒钟，好尴尬擦汗。',
        'Well that was hilariously awkward—I waved enthusiastically at a total stranger by mistake.',
    )),
    ('teary', 5, (
        '刚看完那部动画大结局，重逢那一幕太戳泪点了害我偷偷抹了半包纸巾。',
        '翻出几年前老朋友临别时手写的明信片，读着读着眼眶一下子就湿润了。',
        '看到流浪小狗终于被好心人收养后摇尾巴的样子，心里软软的感动得想哭。',
        'That heartwarming movie ending completely got me, my eyes are all misty and teary.',
    )),
    ('dramatic_sob', 9, (
        '呜呜呜攒了三个月的限定卡池大保底居然歪出了最不需要的常驻角色，天塌了！',
        '排了四十分钟队买到的最后一杯限定奶茶刚出门就手滑全洒地上了呜呜呜！',
        '写了两小时的攻略忘了保存电脑突然自动重启，我的心在滴血啊救命！',
        'Noooo I dropped my limited-edition iced coffee right after waiting forty minutes in line!',
    )),
    ('rose', 63, (
        '今晚的晚霞染成了温柔的粉紫色，站在阳台上吹着风感觉格外浪漫唯美。',
        '挑了一束刚盛开的香槟玫瑰摆在书桌花瓶里，屋子里顿时充满优雅花香。',
        '祝你生日快乐呀，愿新的一岁永远被温柔鲜花和美好星光包围。',
        'Picked up fresh blossoms under a pastel sunset tonight, wishing you a graceful evening.',
    )),
    ('kiss', 109, (
        '晚安啦宝贝，睡前一定要记得隔着屏幕收下我甜甜的飞吻和亲亲哟。',
        '嘿嘿想你想到睡不着觉，快过来让我亲一口贴贴再继续忙嘛。',
        '你说话怎么这么甜呀，奖励你一个超响亮的么么哒好不好！',
        'Goodnight sweetheart, sending you a big affectionate kiss before falling asleep!',
    )),
    ('cute_wink', 175, (
        '哼哼本天才稍微动动小脑筋就搞定啦，快夸夸我是不是超级机灵可爱呀。',
        '眨眨无辜的大眼睛看着你，今天能不能破例让我多偷懒半小时嘛~',
        '那当然啦，这可是我独家珍藏的秘密小妙招，一般人我才不告诉呢。',
        'Wink wink, I totally solved it with my secret genius charm—do I earn extra snacks now?',
    )),
    ('doge', 179, (
        '真棒啊周一早上八点开三小时无效复盘会，我感动得差点主动申请住公司里。',
        '放心吧我这次减肥绝对认真，先吃完眼前这顿夜宵烧烤明天就正式开始。',
        '你这波操作堪称教科书级别的反向示范，我愿称之为当代整活大师。',
        'Oh fantastic, another three-hour Monday morning meeting—truly living the absolute dream!',
    )),
    ('star_eyes', 318, (
        '天哪快看我刚拍到的星空银河延时摄影，满天繁星像撒了碎钻一样美翻了！',
        '这位画师新作的光影质感简直神仙下凡，每一帧都能直接当壁纸收藏！',
        '刚入手限量版典藏手办，细节涂装精致到让人挪不开眼睛太惊艳啦！',
        'Look at this breathtaking gallery artwork and starry night photo—I am totally in awe!',
    )),
    ('candy', 324, (
        '刚才看到他们俩互相牵手分吃同一根冰淇淋，甜得我嘴角疯狂上扬像在嗑糖。',
        '这集恋爱番终于发官方大糖了，温柔对视那一幕甜到我满床打滚！',
        '老爷爷给老奶奶系好围巾还顺手擦掉嘴角糕点渣，这种神仙爱情也太甜了吧。',
        'That wholesome couple scene was pure sugar, I am grinning like crazy watching them!',
    )),
    ('playful_knock', 351, (
        '怎么又在那里一本正经胡说八道逗我玩啦，信不信我敲你小脑壳哟！',
        '哈哈你这个冷笑话谐音梗也太欠揍了，罚你请我喝一杯珍珠奶茶赎罪。',
        '好家伙居然敢趁我没注意偷吃最后一块炸鸡，皮痒了是不是快老实交代！',
        'Hey stop teasing me with those terrible dad jokes or you are getting a playful bonk!',
    )),
    ('check_done', 9989, (
        '清单上所有行前准备已经逐项核对完毕，护照机票酒店全部确认无误啦！',
        '刚才提交的作业和材料已经顺利审核通过，总算可以划掉这项待办了！',
        '整套布置任务完美收官全部达标，所有检查项一个不落全都搞定咯。',
        'Every single checklist item is verified, approved, and cleanly wrapped up!',
    )),
    ('eyes_watching', 128064, (
        '诶先别睡，我刚才听说了一个超级劲爆的圈内大瓜，你猜猜到底是谁干的？',
        '刚刚官方神秘账号突然删光了旧动态只留下一串倒计时代码，感觉要有大动作！',
        '悄悄凑过来跟你分享个绝密小道消息，后续发展简直比电视剧还精彩。',
        'Psst, something super intriguing is unfolding right now—wait until you hear the gossip!',
    )),
    ('hourglass', 9203, (
        '成绩要等到下周五下午才正式放榜，这几天只能按捺住期待慢慢倒计时啦。',
        '刚把面包面团放进烤箱里发酵烘烤，还要耐心等上四十分钟才能出炉。',
        '快递显示已经在派送途中了，坐在窗边翘首以盼等门铃响起来。',
        'Counting down patiently while the cake bakes and waiting for the big announcement!',
    )),
    ('fire_hype', 128293, (
        '刚才决赛最后三秒钟压哨绝杀逆风翻盘，全场观众直接炸裂燃到鸡皮疙瘩起来了！',
        '这首摇滚现场吉他独奏简直帅爆了，气势拉满听得我整个人热血沸腾！',
        '新赛季这段高燃混剪特效炸裂，每一秒都帅得让人忍不住原地起立欢呼！',
        'That last-second comeback clutch play was absolute fire, the whole arena exploded!',
    )),
    ('thanks_plea', 128591, (
        '这次真的太感谢你救场帮忙了，没有你的细致指点我肯定要绕好多弯路！',
        '双手合十诚心祈祷明天下单秒杀顺利抢到心仪门票，拜托好运降临吧！',
        '非常谢谢你特意花时间整理这份超实用的经验笔记，真是帮了我天大的忙。',
        'Thank you so much for saving the day and sharing such generous help, truly grateful!',
    )),
    ('perfect_100', 128175, (
        '你刚才总结的那三点直接一针见血说到我心坎里，简直是满分神级见解！',
        '这家私房菜无论火候摆盘还是味道都无可挑剔，我愿意直接给它打一百分！',
        '这套穿搭和配乐审美太在线了，从头到尾毫无瑕疵堪称完美典范。',
        'Spot on in every single detail—that take is genuinely an impeccable one hundred percent!',
    )),
)


_ABSTAIN_PROTOTYPES = (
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

QQ_EMOJI_FOR_ROUTE = {name: emoji for name, emoji, _anchors in _REACTION_PROTOTYPES}
QQ_REACTION_ROUTES = (
    *(PrototypeRoute(name=name, anchors=anchors) for name, _emoji, anchors in _REACTION_PROTOTYPES),
    *_ABSTAIN_PROTOTYPES,
)
