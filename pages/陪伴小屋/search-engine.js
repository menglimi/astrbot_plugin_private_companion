/* Zero-dependency fuzzy search engine and unified search registry for Companion V2.
 *
 * Five-layer fusion scoring (< 5ms for 1,500+ entries):
 *   1. Exact / prefix / substring across title, field key, aliases, section/breadcrumb, help
 *   2. Bidirectional synonym and legacy-name alias expansion
 *   3. Unspaced Chinese segmentation / 2-gram soft recall coverage
 *   4. Full-pinyin (syllable-aligned) and pinyin-initials matching (with polyphone support)
 *   5. 1-char typo tolerance (Damerau-Levenshtein <= 1 + compact ordered subsequence)
 */
"use strict";
(() => {
  const PINYIN_BY_SYLLABLE = {"a":"啊阿","ai":"哀哎唉埃挨暧爱癌皑矮碍艾蔼隘霭","an":"俺安岸按暗案氨胺鞍","ang":"昂盎肮","ao":"傲凹奥懊敖澳熬翱袄","ba":"八叭吧坝巴扒把拔捌爸疤笆罢耙芭跋霸靶","bai":"佰拜摆柏白百稗败","ban":"伴办半扮扳拌搬斑板版班瓣绊般颁","bang":"傍帮梆棒榜磅绑膀蚌谤邦镑","bao":"保包堡宝报抱暴爆胞苞薄褒豹雹饱鲍","bei":"倍北卑备悲惫杯焙狈碑背被贝辈钡","ben":"奔本笨苯","beng":"崩泵甭绷蹦迸","bi":"壁币庇弊彼必敝比毕毖毙痹碧笔臂蓖蔽逼避鄙闭陛鼻","bian":"便卞变扁编贬辨辩辫边遍鞭","biao":"彪标膘表","bie":"别憋瘪鳖","bin":"宾彬摈斌滨濒","bing":"丙兵冰并柄炳病秉饼","bo":"伯剥勃博卜帛拨搏播波渤玻箔脖膊舶菠钵铂驳","bu":"不哺埠布怖捕步簿补部","ca":"擦","cai":"彩才材猜睬菜蔡裁财踩采","can":"参惨惭掺残灿蚕餐","cang":"仓沧舱苍藏","cao":"操曹槽糙草","ce":"侧册厕测策","ceng":"层曾蹭","cha":"叉察岔差插搽查碴茬茶诧","chai":"拆柴豺","chan":"产搀禅缠蝉谗铲阐颤馋","chang":"倡偿厂唱场尝常敞昌猖畅肠长","chao":"吵嘲巢抄朝潮炒超钞","che":"彻扯掣撤澈车","chen":"尘忱晨沉臣衬趁辰郴陈","cheng":"乘呈城惩成承撑橙澄秤称程诚逞骋","chi":"侈吃尺弛持斥池炽痴翅耻赤迟驰齿","chong":"充冲宠崇虫重","chou":"丑仇愁抽畴瞅稠筹绸臭踌酬","chu":"储出初厨处搐楚橱滁畜矗础触躇锄除雏","chuai":"揣","chuan":"串传喘川椽穿船","chuang":"创幢床疮窗闯","chui":"吹垂捶椎炊锤","chun":"唇春椿淳纯蠢醇","chuo":"戳绰","ci":"伺刺慈次此瓷疵磁茨词赐辞雌","cong":"丛从匆囱聪葱","cou":"凑","cu":"促簇粗醋","cuan":"窜篡蹿","cui":"催崔摧淬瘁粹翠脆","cun":"存寸村","cuo":"挫措搓撮磋错","da":"大打搭瘩答达","dai":"代傣呆带待怠戴歹殆袋贷逮","dan":"丹但单惮担掸旦氮淡耽胆蛋诞郸","dang":"党当挡档荡","dao":"倒刀到导岛悼捣盗祷稻蹈道","de":"得德的","deng":"凳灯登瞪等蹬邓","di":"低地堤嫡帝底弟抵敌涤滴狄笛第缔翟蒂迪递","dian":"佃典垫奠巅店惦掂殿淀滇点电甸碘靛颠","diao":"凋刁叼吊掉碉钓雕","die":"叠爹碟蝶谍跌迭","ding":"丁叮定盯订钉锭顶鼎","diu":"丢","dong":"东侗冬冻动恫懂栋洞董","dou":"兜抖斗痘豆逗都陡","du":"堵妒度杜毒渡犊独督睹肚读赌镀","duan":"断段短端缎锻","dui":"兑堆对队","dun":"吨囤墩敦盾蹲遁钝顿","duo":"剁哆垛堕多夺惰掇朵舵跺躲","e":"俄厄娥峨恶扼蛾讹遏鄂额饿鹅","en":"恩","er":"二儿尔洱而耳贰饵","fa":"乏伐发法珐筏罚阀","fan":"凡反帆樊泛烦犯番矾繁翻范藩贩返钒饭","fang":"仿坊妨房放方纺肪芳访防","fei":"匪吠啡废沸肥肺菲诽费非飞","fen":"份分吩坟奋忿愤氛汾焚粉粪纷芬酚","feng":"丰冯凤奉封峰枫烽疯缝蜂讽逢锋风","fou":"否","fu":"付伏佛俘俯傅副咐复夫妇孵富幅府弗扶抚拂敷斧服氟浮涪父甫福符缚肤腐腑腹袱覆讣负赋赴辅辐釜阜附","ga":"嘎噶","gai":"改概溉盖该钙","gan":"干感敢杆柑甘秆竿肝赣赶","gang":"冈刚岗杠港纲缸肛钢","gao":"告搞皋稿篙糕羔膏镐高","ge":"个個割各咯哥戈搁格歌疙胳葛铬阁隔革鸽","gei":"给","gen":"根跟","geng":"埂庚更梗羹耕耿","gong":"供公共功宫工巩弓恭拱攻汞贡躬龚","gou":"勾垢够构沟狗苟购钩","gu":"估古咕固姑孤故沽箍股菇蛊谷辜雇顾骨鼓","gua":"刮剐寡挂瓜褂","guai":"乖怪拐","guan":"关冠官惯棺灌管罐观贯馆","guang":"光广逛","gui":"傀刽圭归柜桂炔瑰癸硅规诡贵跪轨闺鬼龟","gun":"棍滚辊","guo":"国果裹过郭锅","ha":"哈蛤","hai":"亥孩害氦海骇骸","han":"函含喊寒悍憨憾捍撼旱汉汗涵焊罕翰邯酣韩","hang":"夯杭航","hao":"号嚎壕好毫浩耗號豪貉郝","he":"何合呵和喝核河涸盒禾荷菏褐贺赫阂鹤","hei":"嘿黑","hen":"很恨狠痕","heng":"亨哼恒桁横衡","hong":"哄宏弘洪烘红虹轰鸿","hou":"侯候厚后吼喉猴","hu":"乎互呼唬壶弧忽户护沪湖狐琥瑚糊胡葫虎蝴","hua":"划化华哗滑猾画花话","huai":"坏徊怀槐淮","huan":"唤宦幻患换桓欢涣焕环痪缓豢还","huang":"凰幌恍惶慌晃煌皇磺簧荒蝗谎黄","hui":"会卉回徽恢悔惠慧挥晦毁汇灰烩秽绘蛔讳诲贿辉","hun":"婚昏浑混荤魂","huo":"伙惑或活火祸获豁货霍","ji":"伎冀几击剂即及吉圾基妓姬嫉季寂寄己忌急悸技挤既机极棘汲济激畸疾祭积稽箕籍级纪继绩缉肌脊蓟藉计讥记辑迹际集饥鸡","jia":"价佳假加嘉夹嫁家岬架枷甲稼茄荚贾钾颊驾","jian":"件俭健兼减剑剪坚奸尖建拣捡柬检歼涧渐溅煎监硷碱笺简箭缄肩舰艰茧荐见贱践鉴键间饯","jiang":"僵匠奖姜将桨江浆疆蒋讲酱降","jiao":"交侥剿叫娇搅教校椒浇焦狡矫礁窖绞缴胶脚蕉轿较郊酵铰饺骄","jie":"介借劫姐届戒截捷接揭杰洁界疥皆睫秸竭结节芥街解诫阶","jin":"仅今劲尽巾斤晋津浸烬禁筋紧襟谨近进金锦靳","jing":"井京兢净境径惊敬景晶痉睛竞竟粳精经茎荆警镜阱靖静颈鲸","jiong":"炯窘","jiu":"久九厩咎就揪救旧灸玖疚究纠臼舅舊酒韭","ju":"举俱具剧句咀局居巨惧拒拘据桔橘沮炬狙疽矩聚菊距踞锯鞠驹","juan":"倦卷娟捐眷绢鹃","jue":"倔决嚼抉掘撅攫爵绝觉角诀","jun":"俊军君均峻浚竣菌郡钧骏","ka":"卡咖喀","kai":"凯开慨揩楷","kan":"刊勘坎堪槛看瞰砍","kang":"亢康慷扛抗炕糠","kao":"拷烤考靠","ke":"克刻可咳坷壳客柯棵渴磕科苛课颗","ken":"啃垦恳肯","keng":"吭坑","kong":"孔恐控空","kou":"口寇扣抠","ku":"哭库枯窟苦裤酷","kua":"垮夸挎胯跨","kuai":"侩块快筷","kuan":"宽款","kuang":"况匡旷框狂眶矿筐","kui":"亏奎岿愧溃盔窥葵馈魁","kun":"困坤捆昆","kuo":"廓扩括阔","la":"啦喇垃拉腊蜡辣","lai":"来莱赖","lan":"兰婪懒拦揽栏滥澜烂篮缆蓝览谰阑","lang":"廊朗榔浪狼琅郎","lao":"佬劳姥捞涝潦烙牢老酪","le":"乐了肋","lei":"儡勒垒擂泪磊类累蕾镭雷","leng":"冷棱楞","li":"丽例俐傈利力励历厉厘吏哩曆李栗梨沥漓犁狸理璃痢砾礼离立篱粒荔莉里隶鲤黎","lia":"俩","lian":"帘廉怜恋敛涟炼练联脸莲连链镰","liang":"两亮凉晾梁粮粱良谅辆量","liao":"僚寥廖撂撩料燎疗聊辽镣","lie":"冽列劣烈猎裂","lin":"临凛吝拎林淋琳磷粼赁邻霖鳞","ling":"令伶凌另岭灵玲羚菱铃陵零领龄","liu":"六刘柳榴流浏溜琉留瘤硫馏","long":"咙垄拢窿笼聋胧陇隆龙","lou":"娄搂楼漏篓陋","lu":"卢卤庐录戮掳潞炉碌禄芦虏赂路辘陆露颅鲁鹿麓","luan":"乱卵孪峦挛滦","lun":"仑伦抡沦纶论轮","luo":"洛箩络罗萝落螺裸逻锣骆骡","lv":"侣吕屡履律旅氯滤率绿缕虑铝驴","lve":"掠略","ma":"吗嘛妈玛码蚂马骂麻","mai":"买卖埋脉迈霾麦","man":"慢曼满漫瞒蔓蛮谩馒","mang":"忙氓盲芒茫莽","mao":"冒卯帽毛猫矛茂茅貌贸铆锚","me":"么","mei":"妹媒媚寐昧枚梅每没煤玫眉美酶镁霉","men":"们门闷","meng":"孟朦梦檬猛盟萌蒙锰","mi":"密幂弥泌眯秘米糜蜜觅谜谧迷醚靡","mian":"免冕勉娩棉眠绵缅面","miao":"妙庙描渺瞄秒苗藐","mie":"灭蔑","min":"悯抿敏民皿闽","ming":"名命明螟铭鸣","miu":"谬","mo":"墨寞抹摩摸摹末模沫漠磨膜莫蘑陌魔默","mou":"某牟谋","mu":"亩募墓姆幕慕拇暮木母牡牧目睦穆","n":"嗯","na":"呐哪娜拿纳那钠","nai":"乃奈奶氖耐","nan":"南男难","nang":"囊","nao":"恼挠淖脑闹","ne":"呢","nei":"内馁","nen":"嫩","neng":"能","ni":"你倪匿妮尼拟昵泥溺腻逆霓","nian":"年廿念拈捻撵碾蔫辗黏","niang":"娘酿","niao":"尿鸟","nie":"啮孽捏涅聂镊镍","nin":"您","ning":"凝宁拧柠泞狞","niu":"扭牛纽钮","nong":"农弄浓脓農","nu":"努奴怒","nuan":"暖","nuo":"懦挪糯诺","nv":"女","nve":"疟虐","o":"哦","ou":"偶呕欧殴沤耦藕鸥","pa":"啪帕怕爬琶趴","pai":"徘拍排派湃牌","pan":"判叛攀潘畔盘盼磐","pang":"乓庞旁耪胖","pao":"刨咆抛泡炮袍跑","pei":"佩呸培沛胚裴赔配陪","pen":"喷盆","peng":"彭抨捧朋棚澎烹砰硼碰篷膨蓬鹏","pi":"僻劈匹啤坯屁批披毗琵疲痞癖皮砒脾譬辟霹","pian":"偏片篇骗","piao":"漂瓢票飘","pie":"撇瞥","pin":"品拼聘贫频","ping":"乒凭坪屏平瓶苹萍评","po":"坡婆泊泼珀破粕迫颇魄","pou":"剖","pu":"仆圃埔扑普曝朴浦瀑脯莆菩葡蒲谱铺","qi":"七乞企其凄启器奇契妻岂崎弃戚旗期柒栖棋欺歧气汽沏泣漆畦砌祁祈脐讫起迄骑齐","qia":"恰掐洽","qian":"乾仟前千堑嵌扦欠歉浅潜牵签谦谴迁遣钎钱钳铅黔","qiang":"呛墙强抢枪羌腔蔷","qiao":"乔侨俏峭巧悄撬敲桥橇瞧窍翘锹鞘","qie":"且切怯窃","qin":"亲侵勤寝擒沁琴禽秦芹钦","qing":"倾卿庆情擎晴氢氰清请轻青顷","qiong":"琼穷","qiu":"丘囚求泅球秋邱酋","qu":"区去取娶屈曲渠蛆趋趣躯驱龋","quan":"全券劝圈拳权泉犬痊醛颧","que":"却榷瘸确缺雀鹊","qun":"群裙","ran":"冉染然燃","rang":"嚷壤攘瓤让","rao":"扰绕饶","re":"惹热","ren":"人仁任刃壬妊忍纫认韧","reng":"仍扔","ri":"日","rong":"冗容戎溶熔绒茸荣蓉融","rou":"揉柔肉","ru":"乳儒入如孺汝茹蠕褥辱","ruan":"软阮","rui":"瑞蕊锐","run":"润閏闰","ruo":"弱若","sa":"卅撒洒萨","sai":"塞腮赛鳃","san":"三伞叁散","sang":"丧嗓桑","sao":"嫂扫搔骚","se":"涩瑟色","sen":"森","seng":"僧","sha":"傻刹厦啥杀沙煞砂纱莎","shai":"晒筛","shan":"删善山扇擅杉汕煽珊缮膳苫衫赡闪陕","shang":"上伤商墒尚晌裳赏","shao":"勺哨少捎梢烧稍绍芍邵韶","she":"奢射慑摄涉社舌舍蛇设赊赦","shen":"什伸呻娠婶审慎沈深渗甚申砷神绅肾身","sheng":"剩升圣声牲生甥盛省绳胜","shi":"世事仕使侍势匙十史嗜噬士失始实室尸屎市师式恃拭拾施时是柿氏湿狮矢石示虱蚀视誓识试诗适逝释食饰驶","shou":"兽受售守寿手授收瘦首","shu":"书叔墅孰属庶恕戍抒数暑曙术束枢树梳殊淑漱熟疏竖署舒蔬薯蜀赎输述黍鼠","shua":"刷耍","shuai":"帅摔甩衰","shuan":"拴栓","shuang":"双爽霜","shui":"水睡税谁","shun":"吮瞬舜顺","shuo":"朔烁硕说","si":"丝似司嗣嘶四寺巳思撕斯死私肆饲","song":"宋怂松耸讼诵送颂","sou":"嗽搜擞艘","su":"俗僳塑宿溯粟素肃苏诉速酥","suan":"算蒜酸","sui":"岁碎祟穗绥虽遂隋随隧髓","sun":"孙损笋","suo":"唆所梭琐索缩蓑锁","ta":"他塌塔她它挞榻獭踏蹋","tai":"台太态抬汰泰胎苔酞","tan":"叹坍坛坦弹探摊檀毯滩潭炭痰瘫碳袒谈谭贪","tang":"倘唐堂塘搪棠汤淌烫糖膛趟躺","tao":"套掏桃涛淘滔绦萄讨逃陶","te":"特","teng":"疼腾藤誊","ti":"体剃剔啼嚏屉惕提替梯涕踢蹄锑题","tian":"填天恬添甜田腆舔","tiao":"挑条眺调跳迢","tie":"帖贴铁","ting":"亭停厅听庭廷挺汀烃艇","tong":"同彤捅桐桶痛瞳童筒统通酮铜","tou":"偷头投透骰","tu":"兔凸吐图土屠徒涂秃突途","tuan":"团湍","tui":"推腿蜕褪退颓","tun":"吞屯臀","tuo":"唾坨妥托拓拖椭脱陀驮驼鸵","wa":"哇娃挖洼瓦蛙袜","wai":"外歪","wan":"万丸婉完宛弯惋挽晚湾烷玩皖碗腕豌顽","wang":"亡妄往忘旺望枉汪王网","wei":"为伟伪位卫危味唯喂围委威尉尾巍微惟慰未桅渭潍畏纬维胃苇萎蔚谓违韦魏","wen":"吻文温瘟稳紊纹蚊问闻","weng":"嗡瓮翁","wo":"卧我挝握斡沃涡窝蜗","wu":"乌五伍侮兀务勿午吴吾呜坞屋巫悟戊捂无晤梧武毋污物舞芜诬误钨雾","xi":"习吸喜嘻夕媳希席息悉惜戏昔晰析檄汐洗溪烯熄熙牺犀矽硒稀系细膝袭西铣锡隙","xia":"下侠匣吓夏峡暇狭瞎虾辖霞","xian":"仙先县咸嫌宪弦掀显涎献现纤线羡腺舷衔贤锨闲限险陷馅鲜","xiang":"乡享像厢向响巷想橡湘相祥箱翔襄详象镶项香","xiao":"哮啸嚣孝宵小效晓消淆硝笑肖萧销霄","xie":"些写协卸屑懈挟携斜械楔歇泄泻胁蝎蟹谐谢邪鞋","xin":"信心忻新欣芯薪衅辛锌","xing":"兴刑型姓幸形性惺星杏猩腥行邢醒","xiong":"兄凶匈汹熊胸雄","xiu":"休修嗅朽秀绣羞袖锈","xu":"叙吁嘘墟婿序徐恤戌旭絮绪续蓄虚许酗需须","xuan":"喧宣悬旋暄渲玄癣眩绚轩选","xue":"削学穴薛血雪靴","xun":"勋寻巡循旬殉汛熏薰训讯询迅逊驯","ya":"丫亚压呀哑崖押涯牙芽蚜衙讶轧雅鸦鸭","yan":"严厌咽唁堰奄宴岩延彦掩檐沿淹演炎烟焉焰燕盐眼研砚艳蜒衍言谚阉阎雁颜验","yang":"仰佯养央扬杨样殃氧洋漾疡痒秧羊阳陽鸯","yao":"咬妖姚尧摇瑶窑耀腰舀药要谣遥邀钥","ye":"业也冶叶噎夜掖曳椰液爷耶腋野页","yi":"一义乙亦亿以仪伊依倚医壹夷姨宜屹已异彝役忆意抑揖易椅毅沂溢漪疑疫益矣移绎翌翼肄胰臆艺蚁衣裔议译诣谊逸遗邑铱颐","yin":"印吟因姻寅尹引殷淫茵荫银阴陰隐音饮","ying":"婴应影映樱盈硬缨英荧莹萤营蝇赢迎颖鹰","yo":"哟","yong":"佣勇咏庸恿拥永泳涌用痈臃蛹踊雍","you":"优佑又友右尤幼幽忧悠有油游犹由诱邮酉釉铀","yu":"与予于余俞喻域娱宇寓屿峪御愈愉愚榆欲浴淤渔渝狱玉盂禹羽育舆芋虞裕誉语豫迂逾遇郁阈隅雨预驭鱼","yuan":"元冤原员园圆垣怨愿援渊源猿缘苑袁辕远院鸳","yue":"岳悦曰月粤约越跃阅","yun":"云允匀孕晕耘蕴运郧酝陨韵","za":"匝咋杂砸","zai":"仔再哉在宰栽灾载","zan":"咱攒暂赞","zang":"脏葬赃","zao":"凿噪早枣澡灶燥皂糟藻蚤躁造遭","ze":"则择泽责","zei":"贼","zen":"怎","zeng":"增憎赠","zha":"乍喳扎札柞栅榨渣炸眨诈铡闸","zhai":"债宅寨摘斋窄","zhan":"占展崭战斩栈毡沾湛盏瞻站粘绽蘸詹","zhang":"丈仗帐张彰掌杖樟涨漳瘴章胀账障","zhao":"兆召找招昭沼照爪罩肇赵","zhe":"哲折浙着者蔗蛰辙这遮锗","zhen":"侦帧振斟枕珍甄疹真砧臻诊贞针镇阵震","zheng":"争征怔拯挣政整正狰症睁蒸证郑","zhi":"之侄值制只吱址峙帜志执指挚掷支旨智枝植止殖汁治滞炙痔直知秩稚窒纸织置职肢脂至致芝蜘质趾","zhong":"中仲众忠盅种终肿衷钟","zhou":"周咒宙州帚昼洲皱粥肘舟诌轴骤","zhu":"主住助嘱拄朱柱株注烛煮猪珠瞩祝竹筑著蛀蛛诛诸贮逐铸驻","zhua":"抓","zhuai":"拽","zhuan":"专撰砖篆赚转","zhuang":"壮妆庄撞桩状装","zhui":"坠缀赘追锥","zhun":"准谆","zhuo":"卓啄拙捉桌浊灼茁酌","zi":"兹咨姿子字孜淄渍滋滓籽紫自资","zong":"宗总棕纵综踪鬃","zou":"奏揍走邹","zu":"卒族祖租组诅足阻","zuan":"纂钻","zui":"嘴最罪醉","zun":"尊遵","zuo":"佐作做坐左座昨琢"};
  const POLYPHONES = {
    "角": ["jue", "jiao"],
    "重": ["chong", "zhong"],
    "调": ["tiao", "diao"],
    "行": ["xing", "hang"],
    "长": ["chang", "zhang"],
    "还": ["huan", "hai"],
    "传": ["chuan", "zhuan"],
    "觉": ["jue", "jiao"],
    "率": ["lv", "shuai"],
    "乐": ["le", "yue"],
    "参": ["can", "shen"],
    "弹": ["tan", "dan"],
    "露": ["lu", "lou"],
    "藏": ["cang", "zang"],
    "省": ["sheng", "xing"],
    "降": ["jiang", "xiang"],
    "校": ["jiao", "xiao"],
    "称": ["cheng", "chen"],
    "数": ["shu", "shuo"],
    "读": ["du", "dou"],
    "便": ["bian", "pian"],
    "宿": ["su", "xiu"],
    "朝": ["chao", "zhao"],
    "差": ["cha", "chai"],
    "强": ["qiang", "jiang"],
    "系": ["xi", "ji"],
    "落": ["luo", "la"],
    "解": ["jie", "xie"],
    "和": ["he", "huo"],
    "会": ["hui", "kuai"],
    "模": ["mo", "mu"],
    "着": ["zhe", "zhao"],
    "得": ["de", "dei"],
    "地": ["di", "de"],
    "度": ["du", "duo"],
    "粘": ["nian", "zhan"],
    "圈": ["quan", "juan"],
    "卡": ["ka", "qia"],
    "屏": ["ping", "bing"],
    "削": ["xue", "xiao"],
    "折": ["zhe", "she"],
    "提": ["ti", "di"],
    "攒": ["zan", "cuan"],
  };

  let charToPinyin = null;
  function getCharMap() {
    if (charToPinyin) return charToPinyin;
    charToPinyin = Object.create(null);
    for (const [py, chars] of Object.entries(PINYIN_BY_SYLLABLE)) {
      for (let i = 0; i < chars.length; i += 1) {
        charToPinyin[chars[i]] = py;
      }
    }
    return charToPinyin;
  }

  const HAS_CJK = /[\u3400-\u9fff]/;
  const IS_CJK_CHAR = ch => {
    const code = ch.charCodeAt(0);
    return code >= 0x3400 && code <= 0x9fff;
  };
  const PURE_ASCII_LETTERS = /^[a-z]{2,}$/;

  function escapeHTML(value) {
    return String(value ?? "").replace(/[&<>"']/g, ch => ({
      "&": "&amp;",
      "<": "&lt;",
      ">": "&gt;",
      '"': "&quot;",
      "'": "&#39;",
    }[ch]));
  }

  function escapePattern(value) {
    return String(value).replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  }

  function normalize(text) {
    return String(text ?? "").normalize("NFKC").toLocaleLowerCase();
  }

  function tokenize(query) {
    return normalize(query).trim().split(/[\s,，;；、\/|›>]+/).filter(Boolean);
  }

  /* Extract CJK runs and their 2-grams for soft unspaced Chinese recall. */
  function cjkRuns(text) {
    const matches = normalize(text).match(/[\u3400-\u9fff]+/g);
    return matches || [];
  }

  function cjkNgrams(text) {
    const grams = [];
    const seen = new Set();
    for (const run of cjkRuns(text)) {
      if (run.length === 1) {
        if (!seen.has(run)) { seen.add(run); grams.push(run); }
        continue;
      }
      for (let i = 0; i < run.length - 1; i += 1) {
        const g = run.slice(i, i + 2);
        if (!seen.has(g)) { seen.add(g); grams.push(g); }
      }
    }
    return grams;
  }

  function normalizeUmlautSyllable(syl) {
    if (syl === "lv" || syl === "lve" || syl === "nv" || syl === "nve") {
      return syl.replace("v", "u");
    }
    return syl;
  }

  /* Convert text to syllable-aligned full pinyin & initials (with ü→u and per-char polyphone variants). */
  function toPinyin(text) {
    const map = getCharMap();
    const norm = normalize(text);
    const tokenReadings = [];
    let asciiBuf = "";
    const flushAscii = () => {
      if (!asciiBuf) return;
      tokenReadings.push([asciiBuf]);
      asciiBuf = "";
    };
    for (let i = 0; i < norm.length; i += 1) {
      const ch = norm[i];
      if ((ch >= "a" && ch <= "z") || (ch >= "0" && ch <= "9")) {
        asciiBuf += ch;
        continue;
      }
      flushAscii();
      if (IS_CJK_CHAR(ch)) {
        const primary = map[ch];
        if (primary) {
          const list = [primary];
          const uPrimary = normalizeUmlautSyllable(primary);
          if (uPrimary !== primary) list.push(uPrimary);
          const poly = POLYPHONES[ch];
          if (poly && poly.length > 1) {
            for (const reading of poly) {
              if (reading && !list.includes(reading)) list.push(reading);
              const uReading = normalizeUmlautSyllable(reading);
              if (uReading && !list.includes(uReading)) list.push(uReading);
            }
          }
          tokenReadings.push(list);
        }
      }
    }
    flushAscii();
    const buildMeta = list => {
      const starts = [];
      let pos = 0;
      let initials = "";
      for (let i = 0; i < list.length; i += 1) {
        starts.push(pos);
        pos += list[i].length;
        initials += list[i][0] || "";
      }
      return { syllables: list, joined: list.join(""), initials, starts };
    };
    const primaryList = tokenReadings.map(r => r[0]);
    const variants = [];
    const seenJoined = new Set();
    const pushVariant = list => {
      const joined = list.join("");
      if (seenJoined.has(joined)) return;
      seenJoined.add(joined);
      variants.push(buildMeta(list));
    };
    pushVariant(primaryList);

    /* Always include full ü→u variant (e.g. celue / zhenglicelue / guolu / beilu / nuxing). */
    const uList = primaryList.map(normalizeUmlautSyllable);
    pushVariant(uList);

    /* Include full secondary-polyphone variant plus per-character combinations (capped at 8). */
    const polyPositions = [];
    for (let i = 0; i < tokenReadings.length; i += 1) {
      if (tokenReadings[i].length > 1) polyPositions.push(i);
    }
    if (polyPositions.length) {
      const allAlt = tokenReadings.map(r => r[r.length > 1 ? 1 : 0]);
      pushVariant(allAlt);
      pushVariant(allAlt.map(normalizeUmlautSyllable));
      for (const pos of polyPositions) {
        if (variants.length >= 8) break;
        for (let ri = 1; ri < tokenReadings[pos].length && variants.length < 8; ri += 1) {
          const singleAlt = primaryList.slice();
          singleAlt[pos] = tokenReadings[pos][ri];
          pushVariant(singleAlt);
          const singleAltU = uList.slice();
          singleAltU[pos] = normalizeUmlautSyllable(tokenReadings[pos][ri]);
          pushVariant(singleAltU);
        }
      }
    }
    const primary = variants[0];
    const alt = variants.length > 1 ? variants[1] : null;
    return { ...primary, alt, variants };
  }

  /* Match pure-ASCII pinyin query against a compiled pinyin metadata object.
   * Syllable-aligned prefix/full matching avoids noisy mid-syllable false positives. */
  function matchPinyinMeta(meta, query) {
    if (!meta || !meta.joined || !query) return 0;
    const scoreSingle = m => {
      if (!m || !m.joined) return 0;
      if (m.joined === query) return 1.0;
      if (m.initials === query) return 0.96;
      // Full, abbreviated and mixed matches all start at a syllable boundary.
      if (!m.initials.includes(query[0])) return 0;
      if (m.joined.startsWith(query)) {
        /* Prefer full syllable boundary or prefix of a syllable starting at 0 */
        return 0.88;
      }
      if (m.initials.startsWith(query)) return 0.84;
      const initIdx = m.initials.indexOf(query);
      if (initIdx >= 0) return 0.72;
      /* Check syllable-boundary aligned match inside joined pinyin */
      for (let i = 0; i < m.starts.length; i += 1) {
        const start = m.starts[i];
        if (m.joined.startsWith(query, start)) {
          return start === 0 ? 0.88 : 0.76;
        }
      }
      /* Mixed syllable + next-initials shorthand (e.g. "beiyongmx" -> bei+yong+m+x) */
      if (query.length >= 3 && m.syllables.length >= 2) {
        for (let startIdx = 0; startIdx < m.syllables.length; startIdx += 1) {
          if (m.syllables[startIdx][0] !== query[0]) continue;
          let qi = 0;
          let matched = 0;
          let ok = true;
          for (let si = startIdx; si < m.syllables.length && qi < query.length; si += 1) {
            const syl = m.syllables[si];
            if (query.startsWith(syl, qi)) {
              qi += syl.length;
              matched += 1;
            } else if (syl.startsWith(query.slice(qi))) {
              qi = query.length;
              matched += 1;
            } else if (query[qi] === syl[0]) {
              qi += 1;
              matched += 1;
            } else {
              ok = false;
              break;
            }
          }
          if (ok && qi === query.length && matched >= 2) {
            return startIdx === 0 ? 0.8 : 0.68;
          }
        }
      }
      return 0;
    };
    const candidates = Array.isArray(meta.variants) && meta.variants.length
      ? meta.variants
      : (meta.alt ? [meta, meta.alt] : [meta]);
    let best = 0;
    for (let i = 0; i < candidates.length; i += 1) {
      const sc = scoreSingle(candidates[i]);
      if (sc > best) best = sc;
      if (best >= 1.0) break;
    }
    return best;
  }

  /* Bidirectional synonym / legacy-name dictionary. */
  const SYNONYM_GROUPS = [
    ["陪伴通用模型", "共享启动模型", "插件启动模型", "全局默认模型", "全局默认", "插件任务模型 provider", "插件任务模型", "通用模型", "默认模型", "初始主 provider", "model.provider_id", "provider_id"],
    ["备用模型", "回退模型", "全局备用模型", "回复任务的回退 provider", "回退 provider", "fallback", "fallback_provider_id", "model.fallback_provider_id", "替补模型"],
    ["免打扰", "防打扰", "安静时段", "静默时段", "勿扰", "quiet"],
    ["防骚扰", "骚扰拦截", "边界语义分诊", "骚扰分诊", "骚扰阈值", "防骚扰阈值", "防骚扰判定灵敏度", "judge_enabled", "judge_threshold", "harassment"],
    ["递话", "转告", "传话", "跨窗口递话", "跨群递话", "relay"],
    ["生图", "画图", "图像生成", "文生图", "出图", "配图", "画画", "comfyui", "sd webui"],
    ["戳一戳", "拍一拍", "回戳", "纯回戳", "poke"],
    ["语音", "朗读", "tts", "发音人", "音色", "配音", "voice"],
    ["日记", "手账", "生活记录", "diary", "journal"],
    ["睡眠", "作息", "入睡", "熬夜", "休息", "sleep", "rest"],
    ["群聊睡眠静默", "睡眠静默群聊", "睡眠一键静默群聊", "睡着屏蔽群聊", "睡眠屏蔽群消息", "睡着不回群", "闭麦静听", "睡眠静默期间允许破冰", "sleep_mute_group_enabled", "sleep_mute_group_allow_wake"],
    ["时区", "角色时区", "时区策略", "同频陪伴", "异地时区", "timezone", "timezone_mode", "follow_user", "role_city"],
    ["qq空间", "qq 空间", "空间", "说说", "好友动态", "qzone"],
    ["记忆", "事实", "经历", "回忆", "memory"],
    ["复盘", "反思", "自我复盘", "每日复盘", "self_review"],
    ["衣柜", "穿搭", "换装", "参考图", "wardrobe", "outfit"],
    ["屏幕", "截屏", "截图", "看屏", "屏幕解读", "screen"],
    ["摄像头", "相机", "拍照", "camera"],
    ["米家", "家居", "智能家居", "家电", "mihome", "米家登录", "米家设备", "家电控制"],
    ["手机", "安卓", "adb", "移动端", "手机端", "phone", "mobile"],
    ["华为健康", "华为运动健康", "运动健康", "心率", "步数", "血氧", "睡眠提醒", "huawei", "health"],
    ["ysm", "角色工坊", "ysm角色", "体素角色", "三视图", "bbmodel", "模型包导入", "试住"],
    ["主动生命力", "预算水库", "三时段预算水库", "晚间黄金档", "时段留池", "vitality", "budget_reservoir"],
    ["情绪余温", "两段式追问", "轻唤敲门", "pre-poke", "afterglow", "微续念", "微续念走廊"],
    ["短起手", "首泡短句", "2-4字起手", "短反应起手", "allow_short_lead_bubble"],
    ["去尾句号", "剥离尾句号", "短气泡去句号", "气泡句号", "strip_trailing_bubble_period"],
    ["独立延迟表情包", "纯图气泡", "表情延迟发", "2-5.5秒纯图", "post_reply_sticker_inline_after_text"],
    ["批量冻结", "Epoch冻结", "工具结果批折叠", "tool_result_epoch_min_chars", "tool_result_epoch_min_items"],
    ["群图看图思考", "群图低思考", "后台识图思考", "group_vision_thinking_effort"],
    ["防互刷", "机器人互刷", "Peer-Bot", "互刷熔断", "group_peer_bot_ids"],
    ["表达预审", "安全预审", "批量预审", "表达自动预审", "7天回滚", "prereview_mode"],
    ["低IO", "4C4G", "关闭mmap", "sqlite_low_io"],
    ["主动换头像", "QQ头像", "改个性签名", "改QQ昵称", "改群名片", "主动改资料", "self_profile"],
    ["慢热攻略", "慢热模式", "关系慢热", "relationship_slow_burn_enabled"],
    ["双轨稳态", "生理负荷", "活跃度与应激", "homeostasis"],
    ["灵动工作台", "灵动中心", "极客高配", "稳妥经典", "真人灵魂推荐", "ldsj"],
    ["天气", "气温", "预报", "和风", "weather"],
    ["历法", "节气", "黄历", "日历", "农历", "节假日", "calendar", "solar"],
    ["余额", "费用", "计价", "汇率", "预算", "单价", "成本", "token", "budget", "pricing", "额度看板", "多站点", "中转站", "quota"],
    ["主站", "指定主站", "主站点", "切换主站", "默认站点", "余额感知主站", "primary_station", "primary_station_id"],
    ["备份", "还原", "恢复", "快照", "backup", "restore"],
    ["迁移", "旧版", "v1", "迁入", "legacy", "migration"],
    ["导入导出", "导出配置", "导入配置", "配置快照", "config port"],
    ["主题", "外观", "深色模式", "暗色", "字号", "圆角", "密度", "动效", "theme", "appearance"],
    ["配置视图", "新手核心", "新手核心 6 项", "核心 6 项", "常用进阶", "专家实验室", "配置层级", "分级配置", "分层配置", "渐进配置", "config_tier"],
    ["直播", "live2d", "vts", "vtube", "obs", "弹幕", "live"],
    ["一起房间", "共处电话", "一起看", "一起读", "小说", "together"],
    ["现实触及", "叫醒", "闹钟", "reality"],
    ["群聊", "插话", "复读", "接话", "旁听", "话题线", "interjection"],
    ["性能调优", "性能档位", "关闭 3D", "关闭3D", "3D 小屋", "轻量模式", "轻量文字入口", "低配", "低配机", "低配设备", "省内存", "兼容稳妥", "机械硬盘", "hdd", "nas", "卡顿", "防卡顿", "流畅", "performance", "tuning"],
    ["分段", "拆句", "多条发送", "segmentation", "segment"],
    ["表情", "表情包", "贴纸", "reaction", "emoji"],
    ["贴表情", "气泡贴表情", "表情回应", "表情上限", "连贴", "贴满表情", "表情限频", "连贴间隔", "私聊贴表情", "qq_emoji_react", "set_msg_emoji_like"],
    ["联网", "搜索服务", "网页搜索", "deepseek"],
    ["人设", "人格", "角色档案", "角色设定", "persona", "role_profile"],
    ["私聊工具", "工具档位", "工具组", "private_tool_profile", "private_tool_groups"],
    ["拒答", "替换规则", "敏感词", "审查", "refusal", "replacement"],
    ["合并转发", "转发消息", "forward", "forward_intake"],
    ["撤回", "防撤回", "recall"],
    ["存储", "清理", "缓存", "磁盘", "storage"],
    ["数据库瘦身", "数据库体检", "一键瘦身", "瘦身", "体检", "压缩", "释放空间", "空闲页", "vacuum", "去重", "冷归档", "compact"],
    ["连库数", "查库通道", "连接池", "内存映射", "mmap", "写盘策略", "synchronous", "wal", "写入合并", "后台并发", "语音并发"],
    ["强度档位", "主动节奏档位", "主动联系强度", "联系强度", "三圈强度", "节奏档位", "proactive_intensity_preset"],
    ["日程细化", "提前细化时间", "日程密度", "日程编排", "planning_refine_minutes", "planning_density"],
    ["订阅余量", "订阅窗口", "滚动窗口", "5小时窗口", "每周限额", "用量窗口"],
    ["感知仪表盘", "感知总览", "感知功能板"],
    ["频控与主题策略", "空间频控", "主题策略", "发帖频控"],
    ["主动检视", "素材与主动检视", "外部素材", "主动素材池"],
    ["事实治理", "事实更正", "钉选事实", "遗忘事实"],
    ["系统提示词", "提示词预览", "核心回复策略", "上下文预算", "注入位置", "触发条件", "reply_policy", "proactive_judge"],
    ["仅带当前感受", "状态注入模式", "私聊状态注入", "主动状态注入", "feeling_only", "reply_state_injection_mode", "proactive_state_injection_mode"],
    ["普通聊天阶段表达建议", "聊天阶段建议", "周期阶段建议", "仅用角色阶段偏好", "关闭额外阶段建议", "reply_cycle_hint_mode", "phase_preference"],
    ["本轮指导", "本轮指导模式", "自定义本轮指导", "关闭内置表达引导", "round_guidance", "guidance_mode", "guidance_prompt"],
    ["日常对话防单调节奏引擎", "防单调", "防单调节奏", "节奏守卫", "防追问", "反问句连击", "防刚开头", "客服腔", "长文漂移", "laya jev", "passive_cadence", "passive_cadence_engine", "passive_cadence_enabled"],
    ["智能触发门控", "多模态门控", "语音门控", "语音触发门控", "表情包门控", "表情包触发门控", "配图门控", "配图触发门控", "主动生图门控", "multimodal_gate_engine", "voice_gate_engine", "sticker_gate_engine", "visual_gate_engine", "laya jev"],
    ["自然人格开口提醒", "自然提醒", "主动提醒", "人格提醒", "提醒自然开口", "reminder_persona_voice_enabled"],
    ["未回复温和追催", "提醒追催", "未回复追催", "温和追催", "reminder_followup_enabled"],
    ["追催间隔", "提醒追催间隔", "reminder_followup_interval_minutes"],
    ["最多追催次数", "追催次数", "提醒追催次数", "reminder_followup_max_count"],
    ["缓存共享主动", "复用前台缓存", "纯净角色前缀", "主动前缀缓存", "cache_sharing_proactive", "cache_sharing_history_turns"],
    ["主动消息起草协议", "多轮热续写", "主动热续写", "热续写", "纯文本主动", "复用前台语感", "经典结构化", "compose_protocol", "reactive_continuation_v2", "legacy_json"],
    ["技能", "内置技能", "部署技能", "技能成长", "自定义技能域", "skill", "skills", "agent skill", "companion-deployment"],
    ["gemini decision", "gemini-decision-1", "gemini_decision", "laya", "jev", "决策模型", "多模态预审"],
    ["laya", "jev", "laya jev", "决策模型", "外置决策", "决策分类模型", "控制中心", "决策中心", "决策控制中心", "统一配置", "laya 控制中心", "laya 决策控制中心", "一键预设"],
    ["世界观时代适配", "世界观适配", "古风架空", "奇幻异世", "现代日常", "worldview", "worldview_adaptation"],
    ["内心独白声线", "内心声线", "日记口吻", "梦境声线", "自省声线", "persona_inner_voice_prompt", "inner_voice"],
    ["互动情绪温度", "回复温度", "关系弧光", "关系里程碑", "情绪外溢", "affect_dynamics", "reply_temperature"],
    ["投递状态审计账本", "投递账本", "收发审计", "投递统计", "投递回执", "delivery_audit"],
    ["为什么不回消息", "不回消息", "消息没发出去", "吞消息", "跳过原因", "回复诊断", "开口闸门", "私聊接话判断", "投递账本"],
    ["太费钱", "省钱", "省流", "降本", "计价与汇率", "高价时段替代", "闲时省钱替代", "每日 Token 软限额", "省Token工具模式", "精简工具", "lean"],
    ["爆显存", "显存不足", "显存占满", "释放显存", "自动释放显存", "ComfyUI", "生图模型", "comfyui_idle_unload_seconds"],
    ["多TTS故障转移", "TTS故障转移", "语音备用链", "语音失败备用", "TTS容灾", "fallback_provider_ids", "zh_fallback_provider_ids", "ja_fallback_provider_ids", "en_fallback_provider_ids"],
    ["语音转文字", "听写", "识别我说话", "语音识别", "stt", "stt_mode", "stt_provider_id"],
    ["全双工", "随时打断", "边听边说", "实时对讲", "realtime_duplex_enabled"],
    ["说话时压低电影声音", "避让降音", "播放降音", "duck_video_volume"],
    ["皮套", "虚拟形象", "嘴型对口型", "面部捕捉", "vts", "vtube", "l2dstudio", "facs", "soullink"],
    ["醒目留言", "打赏感谢", "superchat", "提词字幕", "透明字幕", "overlay", "推流开播", "obs", "bili_live", "laplace", "twitch"],
    ["等我说完再回", "连发合并", "语义补话", "防抖", "本地ONNX", "private_debounce", "private_debounce_semantic", "私聊接话判断", "接话判断", "private_reply_decision"],
    ["群聊防抖", "群防抖", "群聊连发合并", "群消息防抖", "刷屏防抖", "高峰防抖", "刷屏合并", "高峰合并", "按发言人防抖", "全群背景聚合", "group_debounce", "group_debounce_preset", "group_high_intensity_queue"],
    ["法定节假日", "节假日", "节假日调休", "农历", "节气", "holiday_enabled", "holiday_country"],
    ["海外时区", "夏令时", "角色所在地时间", "本地时间策略", "calendar_timezone"],
    ["每日穿搭", "今日穿搭", "衣柜", "多槽位衣柜", "参考图库", "wardrobe"],
    ["关联人物", "关联人物参考图", "配角参考图", "双人合照参考", "同框参考图", "co_character"],
    ["前台应用摘要", "屏幕上报", "手机画面上报", "screen_upload_enabled", "activity_enabled"],
    ["局域网直连", "手机访问地址", "手机连不上", "手机端连接", "配对令牌", "public_base_url", "Tailscale", "组网地址"],
    ["二维码", "扫码", "扫一扫", "扫码配对", "二维码配对", "配对二维码", "手机扫码", "手机配对", "连接手机", "手机二维码", "companion://pair"],
    ["已配对设备", "已连接设备", "吊销设备", "断开手机", "踢掉设备", "30天刷新令牌", "刷新令牌", "持久会话", "重启掉配对"],
    ["设置层管理", "删除设置层", "配置层级", "空壳层", "幽灵层", "恢复继承", "清除覆盖"],
  ];

  /* Precompile synonym map & pinyin for synonym phrases. */
  const SYNONYM_INDEX = SYNONYM_GROUPS.map(group => {
    const normalized = group.map(item => normalize(item).trim()).filter(Boolean);
    const entries = normalized.map((phrase, idx) => ({
      raw: group[idx],
      phrase,
      pinyin: HAS_CJK.test(phrase) ? toPinyin(phrase) : null,
    }));
    return { entries };
  });

  const MULTIWORD_SYNONYM_PHRASES = (() => {
    const set = new Set();
    for (const group of SYNONYM_INDEX) {
      for (const item of group.entries) {
        if (item.phrase.includes(" ")) set.add(item.phrase);
      }
    }
    return [...set].map(phrase => ({ phrase, parts: phrase.split(/\s+/) }))
      .sort((a, b) => b.parts.length - a.parts.length || b.phrase.length - a.phrase.length);
  })();

  function expandExactAliases(rawPhrase) {
    const phrase = normalize(rawPhrase).trim();
    if (!phrase) return [];
    const results = [];
    const seen = new Set([phrase]);
    for (const group of SYNONYM_INDEX) {
      if (!group.entries.some(item => item.phrase === phrase)) continue;
      for (const item of group.entries) {
        if (seen.has(item.phrase)) continue;
        seen.add(item.phrase);
        results.push({ phrase: item.phrase, label: item.raw, mode: "exact" });
      }
    }
    return results;
  }

  function coalesceKnownPhrases(terms) {
    if (!Array.isArray(terms) || terms.length <= 1 || !MULTIWORD_SYNONYM_PHRASES.length) return terms;
    const merged = [];
    let i = 0;
    while (i < terms.length) {
      let matched = null;
      for (const candidate of MULTIWORD_SYNONYM_PHRASES) {
        const len = candidate.parts.length;
        if (i + len > terms.length) continue;
        let ok = true;
        for (let j = 0; j < len; j += 1) {
          if (terms[i + j] !== candidate.parts[j]) { ok = false; break; }
        }
        if (ok) { matched = candidate; break; }
      }
      if (matched) {
        merged.push(matched.phrase);
        i += matched.parts.length;
      } else {
        merged.push(terms[i]);
        i += 1;
      }
    }
    return merged;
  }

  function expandAliases(rawTerm) {
    const term = normalize(rawTerm).trim();
    if (!term) return [];
    const results = [];
    const seen = new Set([term]);
    const isAsciiPinyin = PURE_ASCII_LETTERS.test(term);
    for (const group of SYNONYM_INDEX) {
      let matched = false;
      let matchMode = "";
      for (const item of group.entries) {
        if (item.phrase === term) {
          matched = true; matchMode = "exact"; break;
        }
        if (term.length >= 2 && item.phrase.length >= 2 && (item.phrase.includes(term) || term.includes(item.phrase))) {
          /* Only trigger substring expansion when substantial overlap, or exact
           * whitespace-delimited token match for 3+ char acronyms (e.g. "jev" in "laya jev"). */
          const shorter = Math.min(term.length, item.phrase.length);
          const longer = Math.max(term.length, item.phrase.length);
          const isWholeWordToken = term.length >= 3
            && item.phrase.includes(" ")
            && item.phrase.split(/\s+/).includes(term);
          if (shorter >= 2 && (shorter / longer >= 0.5 || isWholeWordToken || (HAS_CJK.test(term) && term.length >= 2 && item.phrase.includes(term)))) {
            matched = true; matchMode = "sub"; break;
          }
        }
        if (isAsciiPinyin && item.pinyin && matchPinyinMeta(item.pinyin, term) >= 0.84) {
          matched = true; matchMode = "pinyin"; break;
        }
      }
      if (!matched) continue;
      for (const item of group.entries) {
        if (seen.has(item.phrase)) continue;
        seen.add(item.phrase);
        results.push({ phrase: item.phrase, label: item.raw, mode: matchMode });
      }
    }
    return results;
  }

  /* Exact Damerau-Levenshtein <= 1 check in O(len) time, zero allocations. */
  function editDistanceAtMostOne(a, b) {
    const la = a.length, lb = b.length;
    if (Math.abs(la - lb) > 1) return false;
    if (a === b) return true;
    let i = 0, j = 0, edits = 0;
    while (i < la && j < lb) {
      if (a[i] === b[j]) { i += 1; j += 1; continue; }
      edits += 1;
      if (edits > 1) return false;
      /* Check adjacent transposition (swap) */
      if (i + 1 < la && j + 1 < lb && a[i] === b[j + 1] && a[i + 1] === b[j]) {
        i += 2; j += 2; continue;
      }
      if (la > lb) i += 1;
      else if (lb > la) j += 1;
      else { i += 1; j += 1; }
    }
    if (i < la || j < lb) edits += 1;
    return edits <= 1;
  }

  /* Check if needle matches any sliding window of haystack within edit distance <= 1.
   * Returns: 0 = no match, 1 = generic 1-edit match, 2 = homophone-assisted 1-edit match. */
  function fuzzyWindowMatch(needle, haystack) {
    if (!needle || !haystack) return 0;
    const nLen = needle.length;
    const hLen = haystack.length;
    if (hLen < nLen - 1) return 0;
    const isCjk = HAS_CJK.test(needle);
    if (isCjk && nLen < 2) return 0;
    if (!isCjk && nLen < 4) return 0;

    /* For 2-char CJK typo (e.g. "递画" vs "递话", "倍用" vs "备用"):
     * require edit distance 1 AND same pinyin on the swapped char (homophone typo)
     * so we catch real Chinese IME typos without noisy false positives. */
    if (isCjk && nLen === 2) {
      const map = getCharMap();
      const nPy0 = map[needle[0]] || "";
      const nPy1 = map[needle[1]] || "";
      let bestHit = 0;
      for (let i = 0; i <= hLen - 2; i += 1) {
        const sub = haystack.slice(i, i + 2);
        if (sub === needle) return i === 0 ? 3 : 2;
        if ((sub[0] === needle[0] && nPy1 && map[sub[1]] === nPy1)
            || (sub[1] === needle[1] && nPy0 && map[sub[0]] === nPy0)) {
          if (i === 0) return 3;
          bestHit = 2;
        }
      }
      return bestHit;
    }

    /* Fast O(needle) missing-char prefilter: if >=2 chars of needle are absent from haystack,
     * Damerau-Levenshtein distance is guaranteed >= 2, skipping 99%+ of non-matches instantly. */
    let missing = 0;
    for (let k = 0; k < nLen; k += 1) {
      if (haystack.indexOf(needle[k]) < 0) {
        missing += 1;
        if (missing > 1) return 0;
      }
    }

    const map = isCjk ? getCharMap() : null;
    let best = 0;
    for (let winLen = Math.max(2, nLen - 1); winLen <= Math.min(hLen, nLen + 1); winLen += 1) {
      for (let i = 0; i <= hLen - winLen; i += 1) {
        const sub = haystack.slice(i, i + winLen);
        if (!editDistanceAtMostOne(needle, sub)) continue;
        if (isCjk && winLen === nLen && map) {
          /* Check if the single substituted char shares pinyin (homophone IME typo) */
          let diffIdx = -1;
          for (let p = 0; p < nLen; p += 1) {
            if (needle[p] !== sub[p]) { diffIdx = p; break; }
          }
          if (diffIdx >= 0 && map[needle[diffIdx]] && map[needle[diffIdx]] === map[sub[diffIdx]]) {
            return 2;
          }
        }
        best = 1;
      }
    }
    return best;
  }

  /* Compact ordered subsequence check (e.g. "陪伴模型" inside "陪伴通用模型"). */
  function orderedSubsequenceScore(needle, haystack) {
    if (!needle || !haystack || needle.length < 2 || needle.length >= haystack.length) return 0;
    let first = -1, last = -1, ni = 0;
    for (let hi = 0; hi < haystack.length && ni < needle.length; hi += 1) {
      if (haystack[hi] === needle[ni]) {
        if (first < 0) first = hi;
        last = hi;
        ni += 1;
      }
    }
    if (ni < needle.length) return 0;
    const span = last - first + 1;
    const maxSpan = needle.length + Math.max(3, Math.ceil(needle.length * 0.75));
    if (span > maxSpan) return 0;
    return Math.max(0.45, Math.min(0.85, needle.length / span));
  }

  function directScore(haystack, needle, weights) {
    if (!haystack || !needle) return 0;
    if (haystack === needle) return weights[0];
    if (haystack.startsWith(needle)) return weights[1];
    if (haystack.includes(needle)) return weights[2];
    return 0;
  }

  /* Precompile an array of arbitrary items into fast searchable entries. */
  function prepare(items, options = {}) {
    const getTitle = options.getTitle || (item => item.title || item.label || "");
    const getDesc = options.getDesc || (item => item.desc || item.help || item.description || "");
    const getKey = options.getKey || (item => item.key || item.field || "");
    const getAliases = options.getAliases || (item => item.aliases || []);
    const getGroup = options.getGroup || (item => item.group || item.sectionTitle || item.groupTitle || "");
    const getBreadcrumb = options.getBreadcrumb || (item => item.breadcrumb || "");

    return (Array.isArray(items) ? items : []).map((item, order) => {
      const rawTitle = String(getTitle(item) ?? "");
      const rawDesc = String(getDesc(item) ?? "");
      const rawKey = String(getKey(item) ?? "");
      const rawGroup = String(getGroup(item) ?? "");
      const rawBreadcrumb = String(getBreadcrumb(item) ?? "");
      const rawAliases = (Array.isArray(getAliases(item)) ? getAliases(item) : [])
        .map(a => String(a ?? "").trim())
        .filter(Boolean);

      const title = normalize(rawTitle);
      const desc = normalize(rawDesc);
      const key = normalize(rawKey);
      const group = normalize(rawGroup);
      const breadcrumb = normalize(rawBreadcrumb);
      const aliases = rawAliases.map(a => ({ raw: a, norm: normalize(a), pinyin: HAS_CJK.test(a) ? toPinyin(a) : null }));
      const aliasJoined = aliases.map(a => a.norm).join(" ");
      const combined = `${title}\n${key}\n${aliasJoined}\n${group}\n${breadcrumb}\n${desc}`;

      return {
        item,
        order,
        rawTitle,
        rawDesc,
        rawKey,
        rawGroup,
        rawBreadcrumb,
        title,
        desc,
        key,
        group,
        breadcrumb,
        aliases,
        combined,
        titlePinyin: HAS_CJK.test(title) ? toPinyin(title) : null,
        groupPinyin: HAS_CJK.test(group) ? toPinyin(group) : null,
        descPinyin: HAS_CJK.test(desc) && desc.length <= 80 ? toPinyin(desc) : null,
      };
    });
  }

  function parseQuery(rawQuery) {
    const normalized = normalize(rawQuery).trim();
    const rawTerms = tokenize(rawQuery);
    const terms = coalesceKnownPhrases(rawTerms);
    const expandedByTerm = terms.map(term => {
      const isCjk = HAS_CJK.test(term);
      const isPureCjkHomophoneTarget = isCjk && !term.includes(" ") && term.length >= 2 && term.length <= 4 && /^[\u3400-\u9fff]+$/.test(term);
      return {
        term,
        isAsciiPinyin: PURE_ASCII_LETTERS.test(term),
        isCjk,
        termPinyin: isPureCjkHomophoneTarget ? toPinyin(term) : null,
        ngrams: isCjk && !term.includes(" ") && term.length >= 3 ? cjkNgrams(term) : [],
        synonyms: term.includes(" ") ? expandExactAliases(term) : expandAliases(term),
      };
    });
    /* Whole-query synonym shortcut ONLY when the entire query is an exact
     * multi-word synonym phrase (e.g. "qq 空间", "sd webui"), never substring-
     * matching longer multi-term queries like "qq 空间 评论". */
    const wholeSynonyms = rawTerms.length > 1 ? expandExactAliases(normalized) : [];
    return { raw: String(rawQuery ?? ""), normalized, terms, expandedByTerm, wholeSynonyms };
  }

  function scoreOneTerm(entry, termInfo) {
    const { term, isAsciiPinyin, isCjk, termPinyin, ngrams, synonyms } = termInfo;
    let best = 0;
    let matchKind = "";
    let reason = "";
    const matchedTerms = [];

    /* Layer 1: Direct exact / prefix / substring (fast combined pre-check) */
    if (entry.combined.includes(term)) {
      const sTitle = directScore(entry.title, term, [128, 104, 78]);
      const sKey = directScore(entry.key, term, [90, 72, 54]);
      const sGroup = directScore(entry.group, term, [62, 48, 36]);
      const sBread = directScore(entry.breadcrumb, term, [56, 44, 32]);
      const sDesc = directScore(entry.desc, term, [24, 19, 14]);
      let sAlias = 0;
      let hitAliasRaw = "";
      for (const al of entry.aliases) {
        const sc = directScore(al.norm, term, [92, 72, 52]);
        if (sc > sAlias) { sAlias = sc; hitAliasRaw = al.raw; }
      }
      const directBest = Math.max(sTitle, sKey, sGroup, sBread, sDesc, sAlias);
      if (directBest > 0) {
        best = directBest;
        matchedTerms.push(term);
        if (sAlias > 0 && sTitle === 0 && sKey === 0 && sAlias >= sGroup) {
          matchKind = "alias";
          reason = `别名：${hitAliasRaw}`;
        } else {
          matchKind = sTitle === 128 || sKey === 90 ? "exact" : "direct";
        }
      }
    }

    /* Layer 4 (early for pure ASCII pinyin): Pinyin full & initials directly on item */
    if (best < 72 && isAsciiPinyin) {
      let pyBest = 0;
      let pyReason = "拼音匹配";
      if (entry.titlePinyin) {
        const r = matchPinyinMeta(entry.titlePinyin, term);
        if (r > 0) pyBest = Math.max(pyBest, Math.round(r * 82));
      }
      for (const al of entry.aliases) {
        if (al.pinyin) {
          const r = matchPinyinMeta(al.pinyin, term);
          if (r > 0) {
            const sc = Math.round(r * 72);
            if (sc > pyBest) { pyBest = sc; pyReason = `拼音：${al.raw}`; }
          }
        }
      }
      if (entry.groupPinyin) {
        const r = matchPinyinMeta(entry.groupPinyin, term);
        if (r > 0) pyBest = Math.max(pyBest, Math.round(r * 48));
      }
      if (entry.descPinyin && term.length >= 3) {
        const r = matchPinyinMeta(entry.descPinyin, term);
        if (r >= 0.72) pyBest = Math.max(pyBest, Math.round(r * 26));
      }
      if (pyBest > best) {
        best = pyBest;
        matchKind = "pinyin";
        reason = pyReason;
      }
    }

    /* Layer 2: Bidirectional synonyms (fast combined pre-check per synonym) */
    if (best < 90 && synonyms.length) {
      for (const syn of synonyms) {
        if (!entry.combined.includes(syn.phrase)) continue;
        const factor = syn.mode === "exact" ? 0.88 : syn.mode === "pinyin" ? 0.78 : 0.76;
        const scT = directScore(entry.title, syn.phrase, [104, 82, 64]) * factor;
        const scK = directScore(entry.key, syn.phrase, [76, 60, 46]) * factor;
        const scG = directScore(entry.group, syn.phrase, [54, 42, 30]) * factor;
        const scD = directScore(entry.desc, syn.phrase, [22, 18, 13]) * factor;
        let scA = 0;
        let aliasLabel = syn.label;
        for (const al of entry.aliases) {
          const sa = directScore(al.norm, syn.phrase, [84, 66, 48]) * factor;
          if (sa > scA) { scA = sa; aliasLabel = al.raw; }
        }
        const synBest = Math.round(Math.max(scT, scK, scG, scD, scA));
        if (synBest > best) {
          best = synBest;
          matchKind = syn.mode === "pinyin" ? "pinyin" : "synonym";
          reason = syn.mode === "pinyin" ? `拼音：${aliasLabel}` : `别名：${aliasLabel}`;
          matchedTerms.push(syn.phrase);
        }
      }
    }

    /* Layer 5a: 1-char typo tolerance (homophone-assisted outranks generic 1-edit so "倍用模型" ranks "备用模型" #1;
     * never overwrite a direct title/key/alias match with a misleading "容错" badge) */
    if (best < 40) {
      let typoScore = 0;
      let typoReason = "容错匹配";
      const titleFuzzy = fuzzyWindowMatch(term, entry.title);
      if (titleFuzzy) {
        typoScore = titleFuzzy === 3 ? 82 : titleFuzzy === 2 ? 76 : 68;
      }
      if (typoScore < 79) {
        for (const al of entry.aliases) {
          const aliasFuzzy = fuzzyWindowMatch(term, al.norm);
          if (aliasFuzzy) {
            const sc = aliasFuzzy >= 2 && al.norm.length === term.length ? 79
              : aliasFuzzy === 3 ? 76 : aliasFuzzy === 2 ? 72 : 62;
            if (sc > typoScore) { typoScore = sc; typoReason = `容错：${al.raw}`; }
          }
        }
      }
      if (!typoScore && !isCjk && term.length >= 4 && fuzzyWindowMatch(term, entry.key)) {
        typoScore = 52;
      }
      if (!typoScore && isCjk && term.length >= 3 && fuzzyWindowMatch(term, entry.group)) {
        typoScore = 44;
      }
      if (typoScore > best) {
        best = typoScore;
        matchKind = "fuzzy";
        reason = typoReason;
      }
    }

    /* Layer 5a+: 2-4 char CJK homophone pinyin fallback (catches multi-char IME typos
     * like "声图"→"生图", "语因"→"语音", "防豆"→"防抖", "节加日"→"节假日"). */
    if (best < 40 && termPinyin && termPinyin.joined) {
      const qVariants = Array.isArray(termPinyin.variants) && termPinyin.variants.length
        ? termPinyin.variants.slice(0, 3)
        : [termPinyin];
      let homoBest = 0;
      let homoReason = "同音容错";
      for (const qv of qVariants) {
        if (!qv.joined) continue;
        if (entry.titlePinyin) {
          const r = matchPinyinMeta(entry.titlePinyin, qv.joined);
          if (r >= 0.76) homoBest = Math.max(homoBest, Math.round(r * 74));
        }
        for (const al of entry.aliases) {
          if (al.pinyin) {
            const r = matchPinyinMeta(al.pinyin, qv.joined);
            if (r >= 0.76) {
              const sc = Math.round(r * 68);
              if (sc > homoBest) { homoBest = sc; homoReason = `同音：${al.raw}`; }
            }
          }
        }
        if (entry.groupPinyin && homoBest < 46) {
          const r = matchPinyinMeta(entry.groupPinyin, qv.joined);
          if (r >= 0.76) homoBest = Math.max(homoBest, Math.round(r * 46));
        }
      }
      if (homoBest > best) {
        best = homoBest;
        matchKind = "fuzzy";
        reason = homoReason;
      }
    }

    /* Layer 3: Unspaced Chinese 2-gram soft recall */
    if (best === 0 && isCjk && ngrams.length >= 2) {
      const matchedGrams = [];
      let titleHits = 0;
      let otherHits = 0;
      for (const g of ngrams) {
        if (!entry.combined.includes(g)) continue;
        if (entry.title.includes(g) || entry.aliases.some(a => a.norm.includes(g))) {
          titleHits += 1;
          matchedGrams.push(g);
        } else {
          otherHits += 1;
          matchedGrams.push(g);
        }
      }
      const totalHits = titleHits + otherHits;
      const coverage = totalHits / ngrams.length;
      if (totalHits >= 2 && coverage >= 0.45) {
        const ngramScore = Math.round((titleHits * 22 + otherHits * 9) * (0.6 + 0.5 * coverage));
        if (ngramScore > best) {
          best = Math.min(58, ngramScore);
          matchKind = "ngram";
          reason = "分词匹配";
          for (const g of matchedGrams) matchedTerms.push(g);
        }
      }
    }

    /* Layer 5b: Compact ordered subsequence (e.g. "陪伴模型" inside "陪伴通用模型") */
    if (best === 0 && isCjk && term.length >= 2) {
      let subScore = 0;
      let subReason = "近似匹配";
      const subTitle = orderedSubsequenceScore(term, entry.title);
      if (subTitle > 0) {
        subScore = Math.round(subTitle * 54);
        for (const ch of term) if (IS_CJK_CHAR(ch)) matchedTerms.push(ch);
      } else {
        for (const al of entry.aliases) {
          const subAlias = orderedSubsequenceScore(term, al.norm);
          if (subAlias > 0) {
            subScore = Math.round(subAlias * 46);
            subReason = `别名：${al.raw}`;
            break;
          }
        }
      }
      if (subScore > best) {
        best = subScore;
        matchKind = "fuzzy";
        reason = subReason;
      }
    }

    return { score: best, matchKind, reason, matchedTerms };
  }

  function scoreEntry(entry, parsedQuery, options = {}) {
    if (!parsedQuery.terms.length) {
      return { score: 0, matchKind: "empty", reason: "", matchedTerms: [] };
    }
    let total = 0;
    let primaryKind = "";
    let primaryReason = "";
    const matchedTerms = [];
    const kindPriority = { exact: 5, direct: 4, alias: 3, synonym: 3, pinyin: 2, ngram: 2, fuzzy: 1 };

    let failedTerm = false;
    for (const termInfo of parsedQuery.expandedByTerm) {
      const res = scoreOneTerm(entry, termInfo);
      if (res.score <= 0) { failedTerm = true; break; }
      total += res.score;
      for (const mt of res.matchedTerms) {
        if (mt && !matchedTerms.includes(mt)) matchedTerms.push(mt);
      }
      if (!primaryKind || (res.reason && !primaryReason)
          || (kindPriority[res.matchKind] || 0) < (kindPriority[primaryKind] || 99)) {
        if (res.reason) { primaryKind = res.matchKind; primaryReason = res.reason; }
        else if (!primaryKind) { primaryKind = res.matchKind; }
      }
    }

    if (failedTerm) {
      if (!Array.isArray(parsedQuery.wholeSynonyms) || !parsedQuery.wholeSynonyms.length) {
        return { score: -1, matchKind: "", reason: "", matchedTerms: [] };
      }
      let wholeBest = 0;
      let wholeReason = "";
      let wholeTerm = "";
      for (const syn of parsedQuery.wholeSynonyms) {
        if (!entry.combined.includes(syn.phrase)) continue;
        const scT = directScore(entry.title, syn.phrase, [104, 82, 64]) * 0.88;
        const scK = directScore(entry.key, syn.phrase, [76, 60, 46]) * 0.88;
        const scG = directScore(entry.group, syn.phrase, [54, 42, 30]) * 0.88;
        const scD = directScore(entry.desc, syn.phrase, [22, 18, 13]) * 0.88;
        let scA = 0;
        let aliasLabel = syn.label;
        for (const al of entry.aliases) {
          const sa = directScore(al.norm, syn.phrase, [84, 66, 48]) * 0.88;
          if (sa > scA) { scA = sa; aliasLabel = al.raw; }
        }
        const cand = Math.round(Math.max(scT, scK, scG, scD, scA));
        if (cand > wholeBest) {
          wholeBest = cand;
          wholeReason = `别名：${aliasLabel}`;
          wholeTerm = syn.phrase;
        }
      }
      if (wholeBest <= 0) return { score: -1, matchKind: "", reason: "", matchedTerms: [] };
      total = wholeBest;
      primaryKind = "synonym";
      primaryReason = wholeReason;
      if (wholeTerm && !matchedTerms.includes(wholeTerm)) matchedTerms.push(wholeTerm);
    }

    /* Exact full-title bonus & current-tab contextual boost */
    if (entry.title === parsedQuery.normalized) total += 32;
    else if (entry.aliases.some(al => al.norm === parsedQuery.normalized)) total += 24;
    if (typeof options.bonus === "function") total += Number(options.bonus(entry.item)) || 0;

    return { score: total, matchKind: primaryKind || "direct", reason: primaryReason, matchedTerms };
  }

  function search(index, rawQuery, options = {}) {
    const parsed = parseQuery(rawQuery);
    const list = Array.isArray(index) ? index : [];
    if (!parsed.terms.length) {
      return list.map(entry => ({
        item: entry.item,
        score: 0,
        order: entry.order,
        matchKind: "empty",
        reason: "",
        matchedTerms: [],
      }));
    }
    const hits = [];
    for (let i = 0; i < list.length; i += 1) {
      const entry = list[i];
      const scored = scoreEntry(entry, parsed, options);
      if (scored.score > 0) {
        hits.push({
          item: entry.item,
          score: scored.score,
          order: entry.order,
          matchKind: scored.matchKind,
          reason: scored.reason,
          matchedTerms: scored.matchedTerms,
        });
      }
    }
    hits.sort((a, b) => b.score - a.score || a.order - b.order);
    const limit = Number(options.limit);
    return Number.isInteger(limit) && limit > 0 ? hits.slice(0, limit) : hits;
  }

  /* XSS-safe <mark> highlighter preserving original text case and literal regex chars. */
  function highlight(value, matchedTerms, escapeFn = escapeHTML) {
    const text = String(value ?? "");
    const rawTerms = (Array.isArray(matchedTerms) ? matchedTerms : [matchedTerms])
      .map(t => String(t ?? "").trim())
      .filter(Boolean);
    if (!rawTerms.length) return escapeFn(text);
    /* Sort longer terms first so multi-char matches take precedence over single-char fragments */
    const unique = [...new Set(rawTerms)].sort((a, b) => b.length - a.length);
    const pattern = new RegExp(`(${unique.map(escapePattern).join("|")})`, "gi");
    return text.split(pattern)
      .map((part, idx) => (idx % 2 ? `<mark>${escapeFn(part)}</mark>` : escapeFn(part)))
      .join("");
  }

  /* =========================================================================
   * CompanionSearchRegistry: unified auto-coverage registry + backend catalog
   * ========================================================================= */
  const registrySources = new Map();
  const registryListeners = new Set();
  let backendCatalog = (typeof window !== "undefined"
    && window.CompanionStaticSearchCatalog
    && typeof window.CompanionStaticSearchCatalog === "object")
    ? window.CompanionStaticSearchCatalog
    : null;
  let catalogSource = backendCatalog ? "static" : "none";

  function notifyRegistryChange() {
    for (const listener of registryListeners) {
      try { listener(); } catch (_) { /* isolate listener failure */ }
    }
  }

  function registerSource(sourceId, providerFn) {
    if (!sourceId || typeof providerFn !== "function") return false;
    registrySources.set(String(sourceId), providerFn);
    notifyRegistryChange();
    return true;
  }

  function unregisterSource(sourceId) {
    const removed = registrySources.delete(String(sourceId));
    if (removed) notifyRegistryChange();
    return removed;
  }

  function onRegistryChange(listener) {
    if (typeof listener !== "function") return () => {};
    registryListeners.add(listener);
    return () => registryListeners.delete(listener);
  }

  const STORAGE_FIELD_SELECTORS = {
    path: 'input[name="path"]',
    backup_path: 'input[name="backup_path"]',
    auto_backup_enabled: "[data-storage-auto-toggle]",
    auto_backup_interval_minutes: 'input[name="auto_backup_interval_minutes"]',
    retention_count: 'input[name="retention_count"]',
    retention_days: 'input[name="retention_days"]',
    sqlite_low_io: '[data-storage-low-io-toggle], [data-search-key="storage.sqlite_low_io"]',
  };

  const HOST_OPTION_VOICE_FIELDS = new Set([
    "enabled", "singsing_enabled", "probability", "private_probability", "group_probability",
  ]);
  const HOST_ONLY_VOICE_COOLDOWN_FIELDS = new Set([
    "private_cooldown_seconds", "group_cooldown_seconds",
  ]);
  const HOST_ONLY_VOICE_BRIDGE_FIELDS = new Set([
    "drift_bridge_mode", "group_ambient_max_stale_seconds", "stream_read_idle_timeout_seconds",
  ]);

  /* Resolve the canonical in-cottage entry that already edits a given `_conf_schema.json`
   * key, so global search merges schema aliases onto the real workspace entry instead of
   * emitting duplicate rows or polling 4s for a dotted data-wb-field. */
  const VOICE_MODEL_CENTER_FIELDS = new Set([
    "provider_id", "zh_provider_id", "ja_provider_id", "en_provider_id",
    "fallback_provider_ids", "zh_fallback_provider_ids", "ja_fallback_provider_ids", "en_fallback_provider_ids",
    "private_zh_provider_id", "private_ja_provider_id", "private_en_provider_id",
    "group_zh_provider_id", "group_ja_provider_id", "group_en_provider_id",
  ]);
  function pluginConfigCanonicalOwner(itemOrPath) {
    const path = typeof itemOrPath === "string" ? itemOrPath : String(itemOrPath?.path || itemOrPath?.field || "");
    if (!path) return null;
    if (path === "trim_historical_reasoning" || path === "trim_signed_historical_reasoning" || path === "keep_recent_reasoning_turns") {
      return { group: "host.reasoning_trim", field: path };
    }
    if (!path.includes(".")) return null;
    const dot = path.indexOf(".");
    const section = path.slice(0, dot);
    const field = path.slice(dot + 1);
    if (path === "model.provider_id" || path === "model.fallback_provider_id") {
      return { group: "host.workspace", field: path };
    }
    if (path === "model.streaming") {
      return { group: "conversation.presentation", field: "streaming" };
    }
    if (path === "model.background_reasoning_policy") {
      return { group: "models.surface", field: "background_reasoning_policy" };
    }
    if (path === "model.background_thinking_max_output_tokens") {
      return { group: "models.surface", field: "background_thinking_max_output_tokens" };
    }
    if (path === "model.background_streaming_policy") {
      return { group: "models.surface", field: "background_streaming_policy" };
    }
    if (path === "model.conversation_temperature") {
      return { group: "models.surface", field: "conversation_temperature" };
    }
    if (path === "model.background_temperature_locked") {
      return { group: "models.surface", field: "background_temperature_locked" };
    }
    if (path === "runtime.group_talk_value") {
      return { group: "conversation.presentation", field: "group_talk_value" };
    }
    if (path === "runtime.group_auto_quote_policy") {
      return { group: "conversation.presentation", field: "group_auto_quote_policy" };
    }
    if (path === "runtime.group_zone_c_temporal_elision_enabled"
        || path === "runtime.group_laya_peer_framing_enabled"
        || path === "runtime.group_voluntary_silence_enabled"
        || path === "runtime.group_post_gen_freshness_gate_enabled"
        || path === "runtime.passive_cadence_opener_diversity_enabled") {
      return { group: "conversation.presentation", field };
    }
    if (section === "private_debounce_semantic" && ["threshold", "maximum_wait_ms", "inference_timeout_ms"].includes(field)) {
      return { group: "decision.laya", field: path };
    }
    if (path === "private_debounce_semantic.model_dir") {
      return { group: "models.surface", field: "laya.local_onnx_model_dir" };
    }
    if (section === "segmentation") {
      return { group: "conversation.presentation", field };
    }
    if (section === "voice_reply") {
      if (HOST_OPTION_VOICE_FIELDS.has(field)) return { group: "voice_reply", field };
      if (VOICE_MODEL_CENTER_FIELDS.has(field)) return { group: "models.surface", field: `voice_${field}` };
      if (HOST_ONLY_VOICE_COOLDOWN_FIELDS.has(field)
          || HOST_ONLY_VOICE_BRIDGE_FIELDS.has(field) || field.startsWith("voice_")) {
        return null;
      }
      return { group: "conversation.presentation", field: `voice_${field}` };
    }
    if (section === "poke") {
      return { group: "poke", field };
    }
    if (path === "runtime.enable_daily_token_soft_limit" || path === "runtime.daily_token_soft_limit") {
      return { group: "budget", field };
    }
    if (path === "runtime.background_slots") {
      return { group: "tuning.page", field: "background_slots" };
    }
    if (section === "runtime" && field.startsWith("forward_")) {
      return { group: "forward_intake", field: field.slice("forward_".length) };
    }
    if (section === "runtime" && field.startsWith("group_banter_fast_path_")) {
      return { group: "group_banter_fast_path", field };
    }
    if (section === "runtime" && field.startsWith("kv_history_compaction_")) {
      return { group: "kv_history_compaction", field };
    }
    if (path === "runtime.pre_first_token_steering_enabled" || (section === "runtime" && field.startsWith("async_subagent_"))) {
      return { group: "host.model_runtime", field };
    }
    if (path === "media.layered_image_decay_enabled" || path === "media.layered_image_active_max_edge") {
      return { group: "host.layered_image", field };
    }
    if (path === "model.thinking_empty_reply_continuation_enabled") {
      return { group: "host.model_resilience", field };
    }
    return null;
  }

  /* Map backend _conf_schema.json section prefixes to their exact in-cottage target. */
  function pluginConfigLocation(item) {
    const path = String(item?.path || "");
    const section = String(item?.section || "");
    const field = String(item?.field || "");
    /* Direct cottage controls that supersede stale host_config_only catalog metadata. */
    if (path === "runtime.pre_first_token_steering_enabled" || (section === "runtime" && field.startsWith("async_subagent_"))) {
      return {
        next: "manage", tab: "decision", decisionView: "tempo",
        root: "#groupToolBudgetWorkspace",
        targetField: field,
        selector: `#asyncSubagentWorkspaceSection [data-wb-field="${field}"], #asyncSubagentWorkspaceSection [data-search-key="runtime.${field}"], #asyncSubagentWorkspaceSection`,
        cottageControl: true,
      };
    }
    if (path === "model.thinking_empty_reply_continuation_enabled") {
      return {
        next: "manage", tab: "models", modelsTab: "fn", modelsSub: "cfg",
        root: "#modelWorkspace",
        targetField: field,
        selector: `#modelRuntimeHostWorkspace [data-wb-field="${field}"], #modelResilienceSection, #modelRuntimeHostWorkspace`,
        cottageControl: true,
      };
    }
    if (path === "trim_historical_reasoning" || path === "trim_signed_historical_reasoning" || path === "keep_recent_reasoning_turns") {
      return {
        next: "manage", tab: "maintenance", subtab: "cache",
        root: "#kvCompactionWorkspace",
        targetField: path,
        selector: `#reasoningTrimSection [data-wb-field="${path}"], #reasoningTrimSection [data-search-key="${path}"], #reasoningTrimSection`,
        cottageControl: true,
      };
    }
    if (path === "media.layered_image_decay_enabled" || path === "media.layered_image_active_max_edge") {
      return {
        next: "manage", tab: "understanding", understandingTab: "image",
        root: "#contextImageWorkspace",
        targetField: field,
        selector: `#layeredImageSection [data-wb-field="${field}"], #layeredImageSection [data-search-key="${path}"], #layeredImageHostWorkspace`,
        cottageControl: true,
      };
    }
    if (section === "private_debounce_semantic" && ["threshold", "maximum_wait_ms", "inference_timeout_ms", "model_dir"].includes(field)) {
      const apiField = `semantic_debounce_${field}`;
      return {
        next: "manage", tab: "decision", decisionView: "tempo",
        root: "#groupToolBudgetWorkspace",
        targetField: apiField,
        selector: `#semanticDebounceHostSection [data-wb-field="${apiField}"], #semanticDebounceHostSection [data-search-key="${path}"], #semanticDebounceHostSection`,
        cottageControl: true,
      };
    }
    if (path === "runtime.tool_result_compaction_preset") {
      return {
        next: "manage", tab: "decision", decisionView: "tempo",
        root: "#groupToolBudgetWorkspace",
        targetField: "tool_result_compaction_preset",
        selector: '#groupToolBudgetWorkspace [data-wb-field="tool_result_compaction_preset"], #groupToolBudgetWorkspace',
        cottageControl: true,
      };
    }
    if (path === "runtime.group_natural_view_without_laya_enabled") {
      return {
        next: "manage", tab: "decision", subtab: "laya", decisionView: "laya",
        root: "#layaControlCenter",
        targetField: "group_natural_view_without_laya_enabled",
        selector: '[data-laya-hub-row="group_natural_view_without_laya_enabled"], #layaControlCenter',
        cottageControl: true,
      };
    }
    if (section === "cep_v2_activity_grants" || path === "cep_v2_activity_grants" || path.startsWith("cep_v2_activity_grants.")) {
      return {
        next: "manage", tab: "action",
        root: "#cepAuthorizationWorkspace",
        selector: "#cepAuthorizationWorkspace",
        cottageControl: true,
      };
    }
    if (item && item.location && typeof item.location === "object" && item.location.tab) {
      return { ...item.location };
    }
    if (path === "model.provider_id") {
      return { next: "manage", tab: "host", workspaceFocus: { workspace: "host", selector: "#shared-model-provider" } };
    }
    if (path === "model.fallback_provider_id") {
      return { next: "manage", tab: "host", workspaceFocus: { workspace: "host", selector: "#shared-model-fallback" } };
    }
    if (path === "model.fallback_provider_ids") {
      return {
        next: "manage", tab: "host",
        workspaceFocus: { workspace: "host", selector: "#shared-model-fallback" },
        hostConfigHint: "多备选全局模型链可在「账号与会话 → 全局备用模型」或 AstrBot 后台「插件配置 → 模型」中配置。",
      };
    }
    if (path === "model.streaming") {
      return { next: "manage", tab: "expression", subtab: "segment", expressionModule: "expression-text", root: "#replyWorkspace", targetField: "streaming", selector: '[data-wb-field="streaming"]' };
    }
    if (section === "model") {
      if (field.includes("microusd")) {
        return {
          next: "manage", tab: "models", modelsTab: "pricing", root: "#modelWorkspace",
          selector: "[data-pw-card], [data-pricing-currency], .pw-toolbar, #modelWorkspace",
          hostConfigHint: "插件全局默认费率在 AstrBot 后台「插件配置 → 模型」修改；此处可按模型配置单价与汇率。",
        };
      }
      if (field === "fallback_on_refusal" || field === "replacement_rules") {
        return {
          next: "manage", tab: "models", modelsTab: "fn", modelsSub: "pol", root: "#modelWorkspace",
          selector: '[data-model-sub="pol"], .model-pol-card, [data-rule-card], .model-tabs',
        };
      }
      if (field === "max_output_tokens" || field === "task_prompt") {
        return {
          next: "manage", tab: "models", modelsTab: "fn", root: "#modelWorkspace",
          selector: '[data-model-open="conversation.reply"], .model-rrow, .model-tabs',
        };
      }
      if (field === "background_reasoning_policy") {
        return {
          next: "manage", tab: "models", modelsTab: "fn", modelsSub: "cfg", root: "#modelWorkspace",
          targetField: "background_reasoning_policy",
          selector: '[data-reasoning-policy-card], [data-global-default-field="background_reasoning_policy"]',
        };
      }
      if (field === "background_thinking_max_output_tokens") {
        return {
          next: "manage", tab: "models", modelsTab: "fn", modelsSub: "cfg", root: "#modelWorkspace",
          selector: '[data-global-default-field="background_thinking_max_output_tokens"], [data-reasoning-cap-box], [data-reasoning-policy-card]',
        };
      }
      if (field === "background_streaming_policy") {
        return {
          next: "manage", tab: "models", modelsTab: "fn", modelsSub: "cfg", root: "#modelWorkspace",
          targetField: "background_streaming_policy",
          selector: '[data-global-default-field="background_streaming_policy"], [data-streaming-policy-card]',
        };
      }
      if (field === "conversation_temperature") {
        return {
          next: "manage", tab: "models", modelsTab: "fn", modelsSub: "cfg", root: "#modelWorkspace",
          targetField: "conversation_temperature",
          selector: '[data-global-default-field="conversation_temperature"], .model-temp-card',
        };
      }
      if (field === "background_temperature_locked") {
        return {
          next: "manage", tab: "models", modelsTab: "fn", modelsSub: "cfg", root: "#modelWorkspace",
          targetField: "background_temperature_locked",
          selector: '[data-global-default-field="background_temperature_locked"], .model-temp-card',
        };
      }
      return {
        next: "manage", tab: "models", modelsTab: "fn", root: "#modelWorkspace",
        selector: ".model-global-card, #modelWorkspace",
        hostConfigHint: "全局默认输入估算上限与输出限制参数为插件全局配置，请在 AstrBot 后台「插件配置 → 模型」中修改。",
      };
    }
    if (section === "segmentation") {
      return { next: "manage", tab: "expression", subtab: "segment", expressionModule: "expression-text", root: "#replyWorkspace", targetField: field };
    }
    if (section === "voice_reply") {
      if (HOST_OPTION_VOICE_FIELDS.has(field)) {
        return { next: "manage", tab: "expression", subtab: "voice", expressionModule: "expression-voice", root: "#voiceReplyPolicyWorkspace", targetField: field };
      }
      if (VOICE_MODEL_CENTER_FIELDS.has(field)) {
        const target = `voice_${field}`;
        return {
          next: "manage", tab: "models", modelsTab: "voice", root: "#modelWorkspace",
          targetField: target, selector: `[data-voice-field="${target}"], #modelWorkspace`, cottageControl: true,
        };
      }
      if (HOST_ONLY_VOICE_COOLDOWN_FIELDS.has(field)) {
        return {
          next: "manage", tab: "expression", subtab: "voice", expressionModule: "expression-voice", root: "#replyWorkspace",
          selector: '[data-wb-field="voice_cooldown_seconds"], #voiceReplyPolicyWorkspace',
          hostConfigHint: "私聊/群聊独立语音冷却覆盖在 AstrBot 后台「插件配置 → 回复｜语音强化」中修改；此处可编辑会话基础冷却秒数。",
        };
      }
      if (HOST_ONLY_VOICE_BRIDGE_FIELDS.has(field)) {
        return {
          next: "manage", tab: "expression", subtab: "voice", expressionModule: "expression-voice", root: "#replyWorkspace",
          selector: '[data-wb-field="voice_timeout_seconds"], #voiceReplyPolicyWorkspace',
          hostConfigHint: "群聊语音插楼衔接、自发语音超时放弃与流式空闲超时在 AstrBot 后台「插件配置 → 回复｜语音强化」中修改；此处可编辑语音超时等基础参数。",
        };
      }
      return { next: "manage", tab: "expression", subtab: "voice", expressionModule: "expression-voice", root: "#replyWorkspace", targetField: `voice_${field}` };
    }
    if (section === "poke") {
      return { next: "manage", tab: "expression", subtab: "platform", expressionModule: "expression-platform", root: "#pokePolicyWorkspace", targetField: field };
    }
    if (section === "qq_pre_reply_reaction") {
      if (field === "picker_mode") {
        return {
          next: "manage", tab: "decision", subtab: "laya", decisionView: "laya",
          root: "#layaControlCenter",
          selector: '[data-laya-hub-row="qq_pre_reply_reaction.picker_mode"], #layaControlCenter',
          cottageControl: true,
        };
      }
      return {
        next: "manage", tab: "expression", subtab: "platform", expressionModule: "expression-platform",
        root: "#pokePolicyWorkspace",
        targetField: field,
        selector: `#qqReactionPolicySection [data-wb-field="${field}"], #qqReactionPolicySection, #pokePolicyWorkspace`,
        cottageControl: true,
      };
    }
    if (section === "qq_emoji_react") {
      return {
        next: "manage", tab: "expression", subtab: "platform", expressionModule: "expression-platform",
        root: "#pokePolicyWorkspace",
        targetField: field,
        selector: `#qqEmojiReactPolicySection [data-wb-field="${field}"], #qqEmojiReactPolicySection, #pokePolicyWorkspace`,
        cottageControl: true,
      };
    }
    if (section === "mobile") {
      return {
        next: "manage", tab: "mobile",
        nativeExtension: { id: "reality", field: `mobile.${field}`, inline: true },
        root: "#mobileConnectionWorkspace",
        targetField: `mobile.${field}`,
        selector: "#mobileConnectionWorkspace",
      };
    }
    if (section === "dsh_tasks") {
      if (field === "summary_provider_id") {
        return {
          next: "manage", tab: "models", modelsTab: "fn", root: "#modelWorkspace",
          selector: ".model-tabs, #modelWorkspace",
          hostConfigHint: "「DSH 前置摘要模型」为实验性桥接全局配置，请在 AstrBot 后台「插件配置 → DSH 任务桥接」中修改；留空沿用陪伴通用模型。",
        };
      }
      return {
        next: "manage", tab: "all", root: ".all-functions-head",
        selector: ".all-functions-head",
        hostConfigHint: "「DSH 任务桥接（实验性）」为插件全局配置，请在 AstrBot 后台「插件配置 → DSH 任务桥接」中修改并重载插件。",
      };
    }
    if (section === "qzone_credential_watch") {
      return {
        next: "manage", tab: "action", root: "#qzoneConfigWorkspace",
        selector: "#qzoneConfigWorkspace",
        hostConfigHint: "「QQ 空间凭据自动恢复」为插件全局配置，请在 AstrBot 后台「插件配置 → QQ 空间凭据自动恢复」中修改。",
      };
    }
    if (section === "private_debounce_semantic") {
      return {
        next: "manage", tab: "decision", decisionView: "tempo", root: "#decisionReplyWorkspace",
        targetField: "private_debounce_semantic_mode",
        selector: '[data-wb-field="private_debounce_semantic_mode"], #decisionReplyWorkspace',
        hostConfigHint: "私聊语义防抖本地 ONNX 目录、阈值与超时在 AstrBot 后台「插件配置 → 私聊语义防抖」中修改；此处可切换语义补话判断模式。",
      };
    }
    if (section === "group_high_intensity_queue") {
      return {
        next: "manage", tab: "decision", decisionView: "tempo", root: "#decisionReplyWorkspace",
        targetField: "group_debounce_preset",
        selector: '[data-wb-field="group_debounce_preset"], #decisionReplyWorkspace',
        hostConfigHint: "此处为全局安装默认兜底；推荐直接在「陪伴小屋 → 群聊回应决策 → 参与节奏 → 群聊防抖」按角色或单个群聊一键选择预设档位。",
      };
    }
    if (section === "runtime") {
      if (field === "enable_daily_token_soft_limit" || field === "daily_token_soft_limit") {
        return { next: "manage", tab: "models", modelsTab: "fn", root: "#budgetConfigWorkspace", targetField: field };
      }
      if (field === "background_slots") {
        return {
          next: "manage", tab: "data", subtab: "tuning", root: "#tuningWorkspace",
          tuningField: "background_slots", selector: '[data-tuning-field="background_slots"]',
        };
      }
      if (field.includes("budget") || field.includes("hard_limit") || field.includes("soft_deferred")) {
        return {
          next: "manage", tab: "models", modelsTab: "fn", root: "#budgetConfigWorkspace",
          selector: "#budgetConfigWorkspace",
          hostConfigHint: "插件每日硬预算与软限额延后任务清单为插件全局配置，请在 AstrBot 后台「插件配置 → 运行」中修改。",
        };
      }
      if (field.startsWith("forward_")) {
        return { next: "manage", tab: "understanding", understandingTab: "forwards", root: "#forwardIntakeWorkspace", targetField: field.slice("forward_".length) };
      }
      if (field === "group_max_tool_steps") {
        return {
          next: "manage", tab: "decision", decisionView: "tempo",
          root: "#groupToolBudgetWorkspace",
          targetField: "group_max_tool_steps",
          selector: '[data-wb-field="group_max_tool_steps"], #groupToolBudgetWorkspace',
        };
      }
      if (field === "group_talk_value") {
        return {
          next: "manage", tab: "decision", decisionView: "tempo",
          root: "#decisionReplyWorkspace",
          targetField: "group_talk_value",
          selector: '[data-wb-field="group_talk_value"], #decisionReplyWorkspace',
        };
      }
      if (field === "group_auto_quote_policy") {
        return {
          next: "manage", tab: "expression", subtab: "components", expressionModule: "expression-platform",
          root: "#replyWorkspace",
          targetField: "group_auto_quote_policy",
          selector: '[data-wb-field="group_auto_quote_policy"], #replyWorkspace',
        };
      }
      if (field === "group_zone_c_temporal_elision_enabled") {
        return {
          next: "manage", tab: "decision", decisionView: "tempo",
          root: "#decisionReplyWorkspace",
          targetField: field,
          selector: '[data-wb-field="group_zone_c_temporal_elision_enabled"], #decisionReplyWorkspace',
          cottageControl: true,
        };
      }
      if (field === "group_laya_peer_framing_enabled" || field === "group_voluntary_silence_enabled" || field === "group_post_gen_freshness_gate_enabled") {
        return {
          next: "manage", tab: "decision", subtab: "laya", decisionView: "laya",
          root: "#layaControlCenter",
          targetField: field,
          selector: `[data-laya-hub-row="${field}"], [data-wb-field="${field}"], #layaControlCenter`,
          cottageControl: true,
        };
      }
      if (field === "passive_cadence_opener_diversity_enabled") {
        return {
          next: "manage", tab: "expression", subtab: "segment", expressionModule: "expression-text",
          root: "#replyWorkspace",
          targetField: field,
          selector: '[data-wb-field="passive_cadence_opener_diversity_enabled"], #replyWorkspace',
          cottageControl: true,
        };
      }
      if (field === "diary_backfill_max_days") {
        return {
          next: "life", tab: "diary", root: "#lifeConfigWorkspace",
          selector: "#lifeConfigWorkspace",
          hostConfigHint: "往日日记补写回看天数为插件全局设置，请在 AstrBot 后台「插件配置 → 运行」中修改。",
        };
      }
      if (field === "qzone_life_publish_diary_lookback_days") {
        return {
          next: "manage", tab: "action", root: "#qzoneConfigWorkspace",
          selector: "#qzoneConfigWorkspace",
          hostConfigHint: "QQ 空间生活说说回看日记天数为插件全局设置，请在 AstrBot 后台「插件配置 → 运行」中修改。",
        };
      }
      if (field === "tool_result_epoch_min_chars" || field === "tool_result_epoch_min_items") {
        return {
          next: "manage", tab: "decision", decisionView: "tempo", root: "#groupToolBudgetWorkspace",
          targetField: field,
          selector: `#groupToolBudgetWorkspace [data-wb-field="${field}"], #groupToolBudgetWorkspace`,
          cottageControl: true,
        };
      }
      if (field.startsWith("post_reply_sticker_")) {
        const isAdv = field === "post_reply_sticker_min_score"
          || field === "post_reply_sticker_probability"
          || field === "post_reply_sticker_aesthetic_min_alignment";
        const isSub = field === "post_reply_sticker_placement_mode"
          || field === "post_reply_sticker_inline_after_text"
          || field === "post_reply_sticker_context_borrow_enabled"
          || field === "post_reply_sticker_aesthetic_gate_enabled";
        return {
          next: "manage", tab: "decision", subtab: "laya", decisionView: "laya", root: "#layaControlCenter",
          targetField: `runtime.${field}`,
          selector: isAdv
            ? `[data-search-key="runtime.${field}"], [data-laya-adv-field="runtime.${field}"], [data-laya-collapsible="advanced_thresholds"], #layaControlCenter`
            : isSub
              ? `[data-search-key="runtime.${field}"], [data-laya-sub-toggle="runtime.${field}"], [data-laya-hub-row="runtime.post_reply_sticker_enabled"], #layaControlCenter`
              : `[data-search-key="runtime.${field}"], [data-laya-hub-row="runtime.${field}"], #layaControlCenter`,
          cottageControl: true,
        };
      }
      if (field.startsWith("kv_history_compaction_")) {
        return {
          next: "manage", tab: "maintenance", subtab: "cache",
          root: "#kvCompactionWorkspace",
          targetField: field,
          selector: `#kvCompactionWorkspace [data-search-key="runtime.${field}"], #kvCompactionWorkspace [data-wb-field="${field}"], #kvCompactionWorkspace`,
        };
      }
      if (field.startsWith("tool_result_compaction_")) {
        return {
          next: "manage", tab: "maintenance", subtab: "cache",
          root: "#maintenanceWorkspace",
          selector: "#maintenanceWorkspace",
          hostConfigHint: "工具结果折叠属于上下文与缓存治理全局配置，请在 AstrBot 后台「插件配置 → 运行」中修改。",
        };
      }
      if (field.startsWith("group_banter_fast_path_")) {
        return {
          next: "manage", tab: "decision", decisionView: "tempo",
          root: "#groupToolBudgetWorkspace",
          targetField: field,
          selector: `#groupToolBudgetWorkspace [data-search-key="runtime.${field}"], #groupToolBudgetWorkspace [data-wb-field="${field}"], #groupBanterFastPathSection`,
        };
      }
      if (field === "group_tool_discovery_enabled") {
        return {
          next: "manage", tab: "decision", decisionView: "tempo",
          root: "#groupToolBudgetWorkspace",
          selector: '#groupToolBudgetWorkspace [data-wb-field="group_tool_discovery_enabled"], #groupToolBudgetWorkspace',
          hostConfigHint: "「群聊 KV 缓存安全延迟工具检索」为插件全局工具治理开关，请在 AstrBot 后台「插件配置 → 运行」中修改。",
        };
      }
      return {
        next: "manage", tab: "maintenance", root: "#maintenanceWorkspace",
        selector: "#maintenanceWorkspace",
        hostConfigHint: "运行期等待超时与任务槽位上限为插件全局配置，请在 AstrBot 后台「插件配置 → 运行」中修改。",
      };
    }
    if (section === "self_profile") {
      return {
        next: "manage", tab: "setup", root: "#setupGuideHost",
        targetField: path,
        selector: '[data-experience-presets-host], #setupGuideHost',
        openExperiencePreset: "natural_upgraded",
        experienceField: path,
        cottageControl: true,
      };
    }
    if (section === "storage") {
      return {
        next: "manage", tab: "data", subtab: "storage", root: "#storageWorkspace",
        selector: STORAGE_FIELD_SELECTORS[field] || "[data-storage-form]",
        ...(field === "sqlite_low_io" ? { cottageControl: true } : {}),
      };
    }
    if (section === "performance") {
      return { next: "manage", tab: "data", subtab: "tuning", root: "#tuningWorkspace", selector: "[data-tuning-profiles]" };
    }
    if (section === "multi_host" || section === "staging" || section === "target") {
      return { next: "manage", tab: "host", workspaceFocus: { workspace: "host", selector: "#binding-editor-heading" } };
    }
    if (section === "weather") {
      return {
        next: "manage", tab: "perception", perceptionTab: "config-environment:perception-detail-place",
        root: "#perceptionWeatherSourceWorkspace",
        selector: `[name="${field}"]`,
        weatherAuthMode: field === "credential" ? "credential" : field.startsWith("jwt_") ? "signed_jwt" : "",
      };
    }
    if (section === "service_balance") {
      const isAdvancedChild = field.startsWith("advanced_") && field !== "advanced_enabled";
      return {
        next: "manage", tab: "perception", perceptionTab: "config-balance:perception-detail-balance-source",
        root: "#perceptionBalanceSourceWorkspace",
        fieldAttr: "data-balance-field",
        targetField: field,
        selector: isAdvancedChild
          ? `[data-balance-field="${field}"], [data-balance-field="advanced_enabled"]`
          : `[data-balance-field="${field}"]`,
        conditionalParentHint: isAdvancedChild ? "此项属于高级余额配置；请先勾选「启用高级设置」后再编辑。" : "",
      };
    }
    if (section === "news") {
      return {
        next: "manage", tab: "perception", perceptionTab: "config-news:perception-detail-external",
        root: "#nativeNewsWorkspace",
        selector: ".native-news-feed, .native-perception-meta, #nativeNewsWorkspace",
        hostConfigHint: "宿主级默认 AI 资讯来源在 AstrBot 后台「插件配置 → AI 资讯来源」修改；下方可直接配置当前角色的外部资讯源。",
      };
    }
    if (section === "solar_terms") {
      return {
        next: "manage", tab: "perception", perceptionTab: "config-environment:perception-detail-calendar",
        root: "#nativeCalendarWorkspace",
        selector: '[data-native-field="automatic_solar_terms_enabled"], #nativeCalendarWorkspace',
        hostConfigHint: "节气表年份边界在 AstrBot 后台「插件配置 → 节气表年份范围」修改；此处可开关节气日期感知。",
      };
    }
    if (section === "legacy") {
      return {
        next: "manage", tab: "data", subtab: "migration", root: "#legacyMigrationWorkspace",
        selector: '[data-setup-legacy="root"], #legacyMigrationWorkspace',
      };
    }
    return {
      next: "manage", tab: "maintenance", root: "#maintenanceWorkspace",
      selector: "#maintenanceWorkspace",
      hostConfigHint: "此项为插件全局配置，请在 AstrBot 后台「插件配置」中修改。",
    };
  }

  /* Built-in canonical entries covering all 7 previously unindexed UI surfaces:
   *   1. setup-guide (陪伴通用模型、引导步骤、快速配置)
   *   2. workspaces/host (陪伴通用模型 / 共享启动模型、备用模型、账号映射、群目标、窗口合并)
   *   3. models-page (all 25 functional tasks + voice TTS + image gen + web search + Laya + pricing)
   *   4. 8 standalone pages (appearance, storage, backup, huawei-health, weather-source, semantic, self-review, behavior)
   *   (5. _conf_schema.json & 6. 4 native extensions come dynamically from /search/catalog;
   *    7. 学习与反思 8 sub-tabs are in searchIndex.) */
  const BUILTIN_MODEL_TASKS = [
    ["conversation.reply", "对话回复", "对话", "AstrBot 核心回复与 V2 附加提示", ["核心回复", "主链回复", "附加提示"]],
    ["conversation.poke_reply", "戳一戳回复", "对话", "收到戳一戳时生成简短自然的回应", ["拍一拍回复", "戳一戳模型"]],
    ["conversation.context_image_caption", "图片摘要", "对话", "为已授权的历史图片提取可见内容", ["历史图片摘要", "看图摘要"]],
    ["conversation.image_narration", "当前图片转述", "对话", "为本轮已授权图片生成简短文字描述", ["图片理解模型", "识图转述"]],
    ["conversation.video_narration", "原生视频转述", "对话", "将原视频或压缩视频交给原生视频或视觉中转模型理解", ["视频理解模型", "看视频"]],
    ["screen.interpretation", "屏幕解读", "感知", "分析已授权截图与摄像头单帧，需要支持图片的模型", ["看屏模型", "截图理解", "摄像头识别"]],
    ["conversation.image_review", "图片审核", "感知", "检查群聊成图的可见内容", ["群图审核", "生图审核"]],
    ["reality.text", "现实提醒文案", "感知", "现实提醒、唤醒回执和短回复的文字生成", ["闹钟文案", "叫醒文案"]],
    ["proactive.plan", "主动联系规划", "主动与整理", "双阶段模式下判断时机并整理新回合切口", ["主动规划模型"]],
    ["proactive.compose", "主动联系写作", "主动与整理", "按所选方式生成主动消息正文", ["主动消息写作", "主动发消息模型"]],
    ["proactive.judge", "主动联系复核", "主动与整理", "复核主动消息是否符合当前人格与来源", ["主动消息复核", "主动审核"]],
    ["memory.reflect", "事实整理", "主动与整理", "从已授权素材整理认识", ["记忆反思模型", "事实反思"]],
    ["calendar.plan", "日程规划", "生活与成长", "基于已有目标规划下一步", ["日程模型", "作息规划"]],
    ["role.state.maintain", "角色状态", "生活与成长", "维护角色的连续生活状态", ["状态维护模型", "心情能量"]],
    ["role.reading.consume", "阅读理解", "生活与成长", "阅读实际提供的原文", ["读书模型", "书架阅读"]],
    ["role.growth.progress", "成长进展", "生活与成长", "根据已完成确认提出进展", ["技能成长模型", "技能", "skill", "skills"]],
    ["role.journal.diary", "日记", "私人书写", "保存私人书写", ["写日记模型"]],
    ["role.journal.dream", "梦境", "私人书写", "保存梦境记录", ["写梦境模型"]],
    ["role.journal.derive", "书写整理", "私人书写", "整理已有文字素材", ["素材整理"]],
    ["role.journal.select", "素材选择", "私人书写", "选择本次书写素材", ["日记选材"]],
    ["role.expression.learn", "表达学习", "学习", "从当前会话的原始素材提炼表达规则", ["语气学习模型", "表达提炼"]],
    ["role.expression.review", "回复表达复核", "学习", "发送前检查规则应用是否自然", ["表达复核"]],
    ["role.expression.contact_review", "主动表达复核", "学习", "主动消息发送前检查表达", ["主动表达检查"]],
    ["role.self_review", "每日复盘", "学习", "从近期执行记录提炼调整", ["自我复盘模型", "每日反思"]],
    ["content.authoring.draft", "内容起草", "内容工作", "根据用户要求与已有素材创作或续写作品", ["创作起草", "写小说模型"]],
    ["image.prompt_authoring", "文生图文案与提示词润色", "内容工作", "将场景意图润色为文生图提示词与画面文案，与地图伴侣共用可回退模型槽位", ["生图提示词模型", "文生图润色", "提示词润色", "地图生图提示词", "image.prompt_authoring"]],
  ];

  function builtinSurfaceEntries() {
    const entries = [
      /* 1. 账号与会话 (workspaces/host) — unified primary entry for 陪伴通用模型 */
      {
        group: "host.workspace",
        groupTitle: "账号与会话",
        section: "shared_model",
        sectionTitle: "陪伴通用模型（全局默认）",
        field: "model.provider_id",
        label: "陪伴通用模型（全局默认）",
        help: "原称「共享启动模型」· 插件后台任务（主动联系、日程、状态、记忆整理等）默认使用的主模型提供方。",
        aliases: ["陪伴通用模型", "共享启动模型", "插件启动模型", "全局默认模型", "全局默认", "插件任务模型 Provider", "初始主 Provider", "provider_id"],
        location: { next: "manage", tab: "host", workspaceFocus: { workspace: "host", selector: "#shared-model-provider" } },
      },
      {
        group: "host.workspace",
        groupTitle: "账号与会话",
        section: "shared_model",
        sectionTitle: "陪伴通用模型（全局默认）",
        field: "model.fallback_provider_id",
        label: "全局备用模型（回退 Provider）",
        help: "当主模型不可用或触发拒答替代时的全局默认备用模型提供方（原称「回复任务的回退 Provider」）。",
        aliases: ["备用模型", "回退模型", "全局备用模型", "回复任务的回退 Provider", "fallback_provider_id", "fallback"],
        location: { next: "manage", tab: "host", workspaceFocus: { workspace: "host", selector: "#shared-model-fallback" } },
      },
      {
        group: "host.workspace",
        groupTitle: "账号与会话",
        section: "runtime",
        sectionTitle: "运行状态与账号",
        field: "account_runtime",
        label: "Bot 账号运行状态与准备启动",
        help: "查看已配置 Bot 账号接入状态，准备并启动 V2 宿主运行。",
        aliases: ["准备并启动", "账号运行状态", "Bot 状态"],
        location: { next: "manage", tab: "host", workspaceFocus: { workspace: "host", selector: "#account-runtime-heading" } },
      },
      {
        group: "host.workspace",
        groupTitle: "账号与会话",
        section: "bindings",
        sectionTitle: "角色与人格映射",
        field: "role_persona_bindings",
        label: "账号下的角色与人格映射",
        help: "将 Bot 账号与 AstrBot 原生人格归入同一伴侣角色，实现私聊与群聊角色联动。",
        aliases: ["角色映射", "人格映射", "绑定角色", "多 Bot 角色"],
        location: { next: "manage", tab: "host", workspaceFocus: { workspace: "host", selector: "#binding-editor-heading" } },
      },
      {
        group: "host.workspace",
        groupTitle: "账号与会话",
        section: "bindings",
        sectionTitle: "角色与人格映射",
        field: "hide_unlinked_personas",
        label: "隐藏未关联窗口的人格",
        help: "在账号与角色映射列表中隐藏尚未关联会话窗口的原生人格。",
        aliases: ["隐藏未关联人格", "未关联窗口"],
        location: { next: "manage", tab: "host", workspaceFocus: { workspace: "host", selector: "#hide-unlinked-personas" } },
      },
      {
        group: "host.workspace",
        groupTitle: "账号与会话",
        section: "topology",
        sectionTitle: "会话拓扑与群目标",
        field: "session_topology",
        label: "账号 → 角色 → 会话窗口拓扑与窗口合并",
        help: "查看私聊与群聊窗口连接拓扑，支持私聊窗口合并与共享角色。",
        aliases: ["窗口合并", "会话窗口", "私聊合并", "拓扑"],
        location: { next: "manage", tab: "host", workspaceFocus: { workspace: "host", selector: "#topology-heading" } },
      },
      {
        group: "host.workspace",
        groupTitle: "账号与会话",
        section: "groups",
        sectionTitle: "群聊目标",
        field: "group_targets",
        label: "群聊目标启用管理",
        help: "选择接入 V2 陪伴的 QQ 群聊目标并保存。",
        aliases: ["群目标", "启用群聊", "群白名单"],
        location: { next: "manage", tab: "host", workspaceFocus: { workspace: "host", selector: "#group-target-panel" } },
      },

      /* 2. 开始使用 (setup-guide.js) */
      {
        group: "setup.guide",
        groupTitle: "开始使用",
        section: "quick_model",
        sectionTitle: "快速配置 · 模型",
        field: "setup_default_model",
        label: "快速配置：陪伴通用模型与常用后台路由",
        help: "在开始使用页原地修改陪伴通用模型（全局默认主/备模型）与主动联系、日程、状态、复盘模型路由。",
        aliases: ["陪伴通用模型", "初始主 Provider", "快速配置模型", "首次模型配置"],
        location: { next: "manage", tab: "setup", setupQuickBlock: "runtime", root: "#setupGuideHost", selector: '[name="setup-provider"]' },
      },
      {
        group: "setup.guide",
        groupTitle: "开始使用",
        section: "wizard",
        sectionTitle: "首次连接与引导",
        field: "setup_core_binding",
        label: "核心管理员窗口绑定与首次引导",
        help: "绑定核心管理员私聊窗口、完成引导步骤并执行主动消息端到端测试。",
        aliases: ["核心窗口绑定", "companion_bind", "主动消息测试", "新手引导"],
        location: { next: "manage", tab: "setup", root: "#setupGuideHost" },
      },
      /* Built-in Agent Skill (superseded dynamically when backendCatalog.builtin_skills is loaded) */
      ...(Array.isArray(backendCatalog?.builtin_skills) && backendCatalog.builtin_skills.length ? [] : [{
        group: "setup.guide",
        groupTitle: "开始使用",
        section: "builtin_skill",
        sectionTitle: "内置部署技能（Skill）",
        field: "builtin_skill.companion-deployment",
        label: "内置部署技能（companion-deployment / Agent Skill）",
        help: "插件内置中文 Agent Skill（skills/companion-deployment/SKILL.md），提供安装升级、窗口绑定、模型/语音配置与故障排查标准流程。",
        aliases: ["skill", "skills", "技能", "内置技能", "agent skill", "companion-deployment", "部署技能", "部署指南", "SKILL.md"],
        location: { next: "manage", tab: "setup", root: "#setupGuideHost" },
      }]),
      {
        group: "learning.skills",
        groupTitle: "学习与反思",
        section: "skills",
        sectionTitle: "角色技能与成长",
        field: "role_growth_skills_overview",
        label: "角色技能成长、技能域与自定义技能策略",
        help: "配置角色技能成长开关、自定义技能域及排定日程时的技能参考权重，并追踪技能成长阶段。",
        aliases: ["skill", "skills", "技能", "技能成长", "自定义技能域", "角色技能", "技能域", "role.growth.skills"],
        location: { next: "manage", tab: "learning", subtab: "strategy", root: "#growthConfigWorkspace" },
      },

      /* 3. 模型与连接 (models-page.js) — 6 tabs + 25 functional model tasks */
      ...BUILTIN_MODEL_TASKS.map(([kind, label, grp, desc, aliases]) => ({
        group: "models.task",
        groupTitle: "模型与连接",
        section: "fn",
        sectionTitle: `功能模型 · ${grp}`,
        field: kind,
        label: `${label}（模型路由）`,
        help: desc,
        aliases: [label, kind, `${label}模型`, `${label}备用模型`, ...aliases],
        location: { next: "manage", tab: "models", modelsTab: "fn", modelsTask: kind, root: "#modelWorkspace" },
      })),
      {
        group: "models.tab",
        groupTitle: "模型与连接",
        section: "voice",
        sectionTitle: "语音模型（TTS）",
        field: "tts_providers",
        label: "TTS 语音服务管理、发音人音色与连接试听",
        help: "配置在线/本地 TTS 语音提供方（Fish Audio / IndexTTS2 / GPT-SoVITS 等）、音色与测试合成。",
        aliases: ["TTS", "语音服务", "发音人", "音色", "Fish Audio", "IndexTTS2", "试听"],
        location: { next: "manage", tab: "models", modelsTab: "voice", root: "#modelWorkspace", selector: "[data-tts-pick], [data-tts-create-toggle], #modelWorkspace" },
      },
      {
        group: "models.tab",
        groupTitle: "模型与连接",
        section: "voice",
        sectionTitle: "语音模型（TTS）",
        field: "tts_create_provider",
        label: "新增或克隆 TTS 语音服务与音色模板",
        help: "从内置模板创建新的 TTS 语音服务、编辑音色参数并测试合成。",
        aliases: ["新增 TTS", "添加语音服务", "克隆语音服务", "新建发音人"],
        location: { next: "manage", tab: "models", modelsTab: "voice", root: "#modelWorkspace", selector: "[data-tts-create-toggle], [data-tts-clone], [data-tts-pick]" },
      },
      {
        group: "models.tab",
        groupTitle: "模型与连接",
        section: "voice",
        sectionTitle: "语音模型（TTS）",
        field: "tts_service_enable",
        label: "启用当前 TTS 语音服务与语音试听",
        help: "启停所选 TTS 语音提供方，调整语速/音色字段并发起试听测试。",
        aliases: ["启用语音服务", "TTS 开关", "语音试听", "测试语音"],
        location: { next: "manage", tab: "models", modelsTab: "voice", root: "#modelWorkspace", selector: "[data-tts-enable], [data-tts-test], [data-tts-pick]" },
      },
      {
        group: "models.tab",
        groupTitle: "模型与连接",
        section: "image",
        sectionTitle: "生图模型",
        field: "image_generation_providers",
        label: "生图模型连接（在线模型 / ComfyUI / SD WebUI）",
        help: "配置文生图与参考图生图服务、生图后端总开关、脱敏密钥、工作流模板、优先级与重连执行器。",
        aliases: ["生图模型", "启用 V2 生图后端", "生图总开关", "重连 V2 执行器", "生图 API Key", "ComfyUI", "SD WebUI", "在线生图", "文生图", "改图", "画图模型", "生图后自动看图复核"],
        location: { next: "manage", tab: "models", modelsTab: "image", root: "#modelWorkspace", selector: "[data-img-route-card], [data-img-config-field], #modelWorkspace" },
      },
      {
        group: "models.tab",
        groupTitle: "模型与连接",
        section: "image",
        sectionTitle: "生图模型",
        field: "image_gen_endpoints",
        label: "生图接口路线、API 地址、模型 ID 与尺寸参数",
        help: "配置在线生图或本地 ComfyUI/SD WebUI 端点、协议、分辨率、比例与工作流参数。",
        aliases: ["生图端点", "生图参数", "生图工作流", "生图 API", "ComfyUI 工作流"],
        location: { next: "manage", tab: "models", modelsTab: "image", root: "#modelWorkspace", selector: "[data-img-config-field], [data-img-route-card], #modelWorkspace" },
      },
      /* Eager static manifest for page surfaces so cold-start search never misses entries */
      {
        group: "models.surface",
        groupTitle: "模型与连接 · 功能模型",
        section: "reasoning",
        sectionTitle: "后台任务思考强度",
        field: "background_reasoning_policy",
        label: "后台任务思考强度（跟随提供商 / 智能省流 / 低思考 / 关闭）",
        help: "控制后台结构化任务的思考强度：默认跟随 AstrBot 模型提供商页配置，也可按需切为智能省流、低思考或尽量关闭思考。",
        aliases: [
          "思考强度", "后台思考", "后台任务思考强度", "后台思考强度", "推理强度",
          "reasoning", "reasoning_policy", "background_reasoning_policy",
          "跟随模型提供商", "智能省流", "低思考省流", "关闭思考",
        ],
        location: {
          next: "manage", tab: "models", modelsTab: "fn", modelsSub: "cfg",
          root: "#modelWorkspace",
          selector: '[data-reasoning-policy-card], [data-global-default-field="background_reasoning_policy"]',
        },
      },
      {
        group: "models.surface",
        groupTitle: "模型与连接 · 功能模型",
        section: "reasoning",
        sectionTitle: "后台思考模型输出上限覆盖",
        field: "background_thinking_max_output_tokens",
        label: "后台思考模型输出上限覆盖（留空/0 自动沿用提供商上限）",
        help: "留空或填 0（推荐）自动沿用模型提供商输出上限，避免思考过程被中途截断导致空回复；仅需硬性封顶单次后台输出时填写正整数。",
        aliases: [
          "思考模型输出上限", "后台思考输出上限", "输出上限覆盖", "思考截断", "空回复",
          "thinking_output_cap", "background_thinking_max_output_tokens", "max_output_tokens",
        ],
        location: {
          next: "manage", tab: "models", modelsTab: "fn", modelsSub: "cfg",
          root: "#modelWorkspace",
          selector: '[data-global-default-field="background_thinking_max_output_tokens"], [data-reasoning-cap-box], [data-reasoning-policy-card]',
        },
      },
      {
        group: "models.surface",
        groupTitle: "模型与连接 · 功能模型",
        section: "pol",
        sectionTitle: "替换策略",
        field: "models_replacement_policy",
        label: "模型替换策略（关键词换模 / 高价时段替代 / 拒答兜底）",
        help: "按关键词、高价高峰时段或模型拒答自动切换备选模型路由，保护体验与成本。",
        aliases: ["替换策略", "关键词换模", "高价时段", "高价时段替代", "拒答兜底", "多备选模型链", "闲时省钱替代"],
        location: { next: "manage", tab: "models", modelsTab: "fn", modelsSub: "pol", root: "#modelWorkspace", selector: '[data-model-pm="peak"], .model-pol-card, #modelWorkspace' },
      },
      {
        group: "models.surface",
        groupTitle: "模型与连接 · 模型体检",
        section: "stale",
        sectionTitle: "失效模型体检与一键替换",
        field: "models_stale_health_replace",
        label: "失效模型体检与一键全局替换（A → B）",
        help: "自动检测已下线或失效的模型 Provider 绑定，支持显式选择新模型一键跨层替换，绝不静默降级。",
        aliases: ["失效模型替换", "失效模型体检", "一键替换失效模型", "模型体检", "失效模型", "一键全局替换", "批量替换模型", "全站模型体检"],
        location: { next: "manage", tab: "models", modelsTab: "fn", root: "#modelWorkspace", selector: "[data-stale-scan], #modelWorkspace" },
      },
      {
        group: "models.surface",
        groupTitle: "模型与连接 · Laya 决策模型",
        section: "laya",
        sectionTitle: "AstrBot 原生判断模型",
        field: "laya_astrbot_provider_mode",
        label: "Laya 接入 AstrBot 原生判断提供商（mode=astrbot）",
        help: "无需独立部署 Laya 服务，直接复用 AstrBot 已配置的轻量判断模型提供方。",
        aliases: ["AstrBot判断", "AstrBot判断提供商", "AstrBot原生判断", "Laya原生判断", "astrbot_provider_id"],
        location: { next: "manage", tab: "models", modelsTab: "laya", root: "#modelWorkspace", selector: '[data-laya-field="mode"]' },
      },
      {
        group: "models.surface",
        groupTitle: "模型与连接 · 语音模型",
        section: "voice",
        sectionTitle: "语音分渠道覆盖",
        field: "voice_channel_overrides",
        label: "语音分渠道覆盖（私聊 / 群聊按语种独立指定 TTS）",
        help: "为私聊或群聊场景及不同语种单独指定朗读语音提供方与发音人。",
        aliases: ["语音渠道覆盖", "语音分渠道覆盖", "分语种语音", "渠道 TTS 覆盖"],
        location: { next: "manage", tab: "models", modelsTab: "voice", root: "#modelWorkspace" },
      },
      {
        group: "models.surface",
        groupTitle: "模型与连接 · 计价与汇率",
        section: "pricing",
        sectionTitle: "阶梯定价与按次计价",
        field: "pricing_tier_and_turn_rules",
        label: "模型阶梯定价、按调用轮次计价与缓存费率细项",
        help: "按上下文长度分阶梯单价、固定按次计费以及提示词缓存读写费率精确核算费用。",
        aliases: ["阶梯定价", "按调用轮次计价", "按次计价", "缓存费率", "阶梯费率"],
        location: { next: "manage", tab: "models", modelsTab: "pricing", root: "#modelWorkspace" },
      },
      {
        group: "materials.surface",
        groupTitle: "产出 · 参考素材与衣柜",
        section: "materials",
        sectionTitle: "每日穿搭与参考图库",
        field: "materials_daily_outfit",
        label: "每日穿搭图（多槽位衣柜、生成今日穿搭与查看记录）",
        help: "为角色生成或查看今日穿搭参考图，支持多槽位衣柜搭配并同步到形象陈设。",
        aliases: ["每日穿搭", "生成今日穿搭", "今日穿搭", "穿搭图", "多槽位衣柜", "上下装穿搭", "连衣裙槽位"],
        location: { next: "manage", tab: "output", outputTab: "materials", root: "#imageMaterialsWorkspace", selector: "#imageMaterialsWorkspace" },
      },
      {
        group: "materials.surface",
        groupTitle: "产出 · 参考素材与衣柜",
        section: "materials",
        sectionTitle: "每日穿搭与参考图库",
        field: "materials_reference_gallery",
        label: "参考图库与全屏灯箱预览（4:5 完整构图）",
        help: "管理角色形象参考图、调整顺序并点击任意参考图全屏缩放查看原图。",
        aliases: ["参考图库", "形象参考图", "参考图灯箱", "参考图预览"],
        location: { next: "manage", tab: "output", outputTab: "materials", root: "#imageMaterialsWorkspace", selector: "#imageMaterialsWorkspace" },
      },
      {
        group: "materials.surface",
        groupTitle: "产出 · 参考素材与衣柜",
        section: "materials",
        sectionTitle: "每日穿搭与参考图库",
        field: "materials_co_character_ref",
        label: "关联人物参考图与同框人物信息（co_character）",
        help: "为双人同框与合照登记关联人物参考图，维护人物姓名、常用称呼与关系备注，与主角色基础身份严格隔离。",
        aliases: ["关联人物", "关联人物参考图", "关联人物信息", "配角参考图", "双人合照参考", "同框参考图", "co_character"],
        location: { next: "manage", tab: "output", outputTab: "materials", root: "#imageMaterialsWorkspace", selector: '[data-im-section="references"], #imageMaterialsWorkspace' },
      },
      {
        group: "materials.surface",
        groupTitle: "产出 · 参考素材与衣柜",
        section: "materials",
        sectionTitle: "每日穿搭与参考图库",
        field: "materials_base_identity_ref",
        label: "基础身份参考图与多槽位衣柜条目管理",
        help: "指定角色画图时的基础身份立绘参考，并维护日常多槽位衣柜装扮条目。",
        aliases: ["基础身份参考", "基础参考图", "衣柜条目", "衣柜条目管理", "多槽位衣柜", "穿搭衣柜"],
        location: { next: "manage", tab: "output", outputTab: "materials", root: "#imageMaterialsWorkspace", selector: "#imageMaterialsWorkspace" },
      },
      {
        group: "maintenance.surface",
        groupTitle: "治理与维护 · 观测与排障",
        section: "observability",
        sectionTitle: "阶段观测与延迟分布",
        field: "maintenance_stage_p50_latency",
        label: "阶段观测覆盖与 P50 响应延迟分布（含 P50 Laya 决策耗时）",
        help: "查看每轮消息上下文构建、工具注入、Laya 决策与模型生成的 P50 延迟与观测覆盖率。",
        aliases: ["阶段观测", "阶段观测覆盖", "阶段耗时", "回复效率", "P50", "P50 延迟", "响应延迟", "耗时分布", "P50 Laya 决策"],
        location: { next: "manage", tab: "maintenance", subtab: "efficiency", root: "#maintenanceWorkspace", selector: ".maint-efficiency-panel, .maint-efficiency-page, #maintenanceWorkspace" },
      },
      {
        group: "maintenance.surface",
        groupTitle: "治理与维护 · 观测与排障",
        section: "cache_telemetry",
        sectionTitle: "Token 与缓存诊断仪表盘",
        field: "maintenance_token_cache_dashboard",
        label: "Token 与缓存诊断仪表盘（真实 KV-Cache 命中率与一键缓存体检）",
        help: "免配置查看 OpenAI / Anthropic / DeepSeek / Gemini 四协议真实缓存命中率、任务与模型拆解、首字延迟 TTFT 与一键中文缓存未命中根因体检。",
        aliases: [
          "Token 仪表盘",
          "缓存命中率",
          "一键缓存体检",
          "KV-Cache",
          "缓存未命中诊断",
          "TTFT",
          "首字延迟",
          "cached_tokens",
          "Zone A 前缀变动",
        ],
        location: {
          next: "manage",
          tab: "maintenance",
          subtab: "cache",
          root: "#tokenCacheDashboardWorkspace",
          selector: ".tcd-panel, #tokenCacheDashboardWorkspace",
        },
      },
      {
        group: "maintenance.surface",
        groupTitle: "治理与维护 · 投递审计",
        section: "delivery-audit",
        sectionTitle: "投递状态审计账本",
        field: "maintenance_delivery_audit_ledger",
        label: "投递状态审计账本（入站 / 回复 / 主动投递与跳过原因）",
        help: "只读统一时间线：集中查看近期入站、回复与主动投递的已送达、已跳过、失败、等待回执、待核实状态与耗时分布。",
        aliases: ["投递状态审计账本", "投递账本", "投递审计", "收发审计", "投递统计", "投递回执", "跳过原因", "delivery_audit"],
        location: { next: "manage", tab: "maintenance", subtab: "delivery-audit", root: "#deliveryAuditWorkspace", selector: "#deliveryAuditWorkspace" },
      },
      {
        group: "role_profile.transfer",
        groupTitle: "自我 · 角色档案",
        section: "transfer",
        sectionTitle: "角色档案导入导出",
        field: "role_profile_import_export",
        label: "角色档案导入 / 导出与角色档案迁移",
        help: "将角色完整设定档案导出为 JSON 文件备份，或导入/迁移到另一角色与实例。",
        aliases: ["角色导出", "导入角色", "角色档案迁移", "角色档案导入导出", "导出角色档案", "导入角色档案"],
        location: {
          next: "manage", tab: "governance", subtab: "profile",
          root: "#roleProfileConfigWorkspace",
          selector: "[data-role-profile-transfer], #selfProfileOrganizer",
        },
      },
      {
        group: "appearance.surface",
        groupTitle: "外观与设置 · 可读性",
        section: "readability",
        sectionTitle: "精简私聊视图",
        field: "appearance_simple_private",
        label: "精简私聊视图",
        help: "收起群聊、手机和高阶设置入口。",
        aliases: ["精简私聊", "最小配置", "完整视图"],
        inlineAction: "simple_private",
        location: { next: "manage", tab: "appearance", root: "#appearanceWorkspace", selector: "[data-ap-simple-private]" },
      },
      {
        group: "appearance.surface",
        groupTitle: "外观与设置 · 可读性",
        section: "readability",
        sectionTitle: "精简视图保留群聊总开关",
        field: "appearance_simple_private_group",
        label: "精简视图保留群聊总开关",
        help: "开启精简私聊视图时，仍在左侧保留「决策（含群聊自主参与总开关）」与「群聊」入口。",
        aliases: ["精简视图保留群聊", "保留群聊总开关", "群聊总开关", "simplePrivateShowGroup"],
        location: { next: "manage", tab: "appearance", root: "#appearanceWorkspace", selector: "[data-ap-simple-private-group]" },
      },
      {
        group: "appearance.surface",
        groupTitle: "外观与设置 · 可读性",
        section: "readability",
        sectionTitle: "辅助文字放大",
        field: "appearance_large_text",
        label: "放大辅助文字（提升说明与详情字号）",
        help: "开启后同步放大陪伴小屋与嵌入式工作区中的辅助说明与详情文本。",
        aliases: ["放大辅助文字", "辅助文字", "大字辅助", "可读性"],
        inlineAction: "large_text",
        location: { next: "manage", tab: "appearance", root: "#appearanceWorkspace", selector: "[data-ap-large]" },
      },
      {
        group: "appearance.surface",
        groupTitle: "外观与设置 · 可读性",
        section: "readability",
        sectionTitle: "关闭 3D 场景渲染",
        field: "appearance_lite_room_3d",
        label: "关闭 3D 小屋场景渲染（仅保留轻量文字入口）",
        help: "仅在当前浏览器关闭首页 3D 画布，全部设置页与管理接口照常可用，随时可恢复、无需重载插件。",
        aliases: ["关闭 3D", "关闭3D", "3D 小屋", "3D 渲染", "轻量文字入口", "轻量模式", "无损 3D 开关", "liteRoom3D", "lite_3d"],
        inlineAction: "lite_3d",
        location: { next: "manage", tab: "appearance", root: "#appearanceWorkspace", selector: "[data-ap-lite-3d]" },
      },
      {
        group: "appearance.surface",
        groupTitle: "外观与设置 · 可读性",
        section: "readability",
        sectionTitle: "系统动效偏好",
        field: "appearance_system_reduced_motion",
        label: "尊重系统减少动态效果（无障碍动效偏好）",
        help: "读取操作系统 prefers-reduced-motion 设置，与页内动效选项取更严格的一项。",
        aliases: ["尊重系统减少动态效果", "系统减少动效", "无障碍动效", "prefers-reduced-motion"],
        location: { next: "manage", tab: "appearance", root: "#appearanceWorkspace", selector: '.ap-assist-panel, [data-ap-dim="motion"], #appearanceWorkspace' },
      },
      {
        group: "appearance.surface",
        groupTitle: "外观与设置 · 提示与引导",
        section: "hints",
        sectionTitle: "记忆搭档提醒",
        field: "appearance_memory_hint",
        label: "显示记忆搭档安装提醒（我会牢牢记住你）",
        help: "控制是否在记忆与管理面板中展示记忆搭档扩展的引导提示条。",
        aliases: ["记忆搭档提醒", "我会牢牢记住你", "提示与引导", "memoryCompanion"],
        location: { next: "manage", tab: "appearance", root: "#appearanceWorkspace", selector: '[data-ap-hint="memoryCompanion"]' },
      },
      {
        group: "models.tab",
        groupTitle: "模型与连接",
        section: "image",
        sectionTitle: "生图模型",
        field: "comfyui_idle_unload_seconds",
        label: "ComfyUI 空闲自动释放显存等待秒数",
        help: "默认 0（关闭）；开启填 60–3600 秒。出图后空闲且队列为空时通过官方 POST /free 安全释放显存，不中断队列、不杀进程。",
        aliases: ["ComfyUI 释放显存", "自动释放显存", "显存释放", "显存清理", "VRAM", "idle_unload_seconds", "POST /free"],
        location: { next: "manage", tab: "models", modelsTab: "image", root: "#modelWorkspace", selector: '[data-img-config-field="comfyui.idle_unload_seconds"], [data-img-route-card="comfyui"], #modelWorkspace' },
      },
      {
        group: "models.tab",
        groupTitle: "模型与连接",
        section: "search",
        sectionTitle: "联网搜索",
        field: "web_search_provider",
        label: "联网搜索模型（DeepSeek / 外部搜索服务）",
        help: "配置角色自主联网检索使用的搜索 Provider 与连接测试。",
        aliases: ["联网搜索", "DeepSeek 搜索", "搜索服务", "网页搜索模型"],
        location: { next: "manage", tab: "models", modelsTab: "search", root: "#modelWorkspace" },
      },
      ...(registrySources.has("laya.control_center") ? [] : [{
        group: "decision.laya",
        groupTitle: "决策",
        section: "laya",
        sectionTitle: "Laya 决策控制中心",
        field: "laya_control_center",
        label: "Laya 决策控制中心（统一管理全部模块开关、进阶阈值与一键预设）",
        help: "一屏查看与切换全部模块 Laya / JEV 决策引擎、一键全局预设、进阶阈值与内置联动门控。",
        aliases: [
          "Laya 控制中心", "Laya 决策控制中心", "控制中心", "决策中心", "决策控制中心",
          "统一配置", "Laya 统一配置", "JEV 控制中心", "一键预设", "laya", "jev", "决策模型",
        ],
        location: {
          next: "manage",
          tab: "decision",
          subtab: "laya",
          decisionView: "laya",
          root: "#layaControlCenter",
          selector: ".laya-hub-presets, #layaControlCenter",
        },
      },
      {
        group: "decision.laya",
        groupTitle: "决策",
        section: "laya",
        sectionTitle: "Laya 决策控制中心",
        field: "laya_health_pulse_and_sandbox",
        label: "Laya 近 24h 健康脉搏与「试测一句话」无副作用沙盒",
        help: "查看近 24 小时 P50/P95 延迟、成功率、熔断器状态与 Top 模块占比，并用真实语料零副作用试测 Laya 决策裁决。",
        aliases: ["试测一句话", "Laya 沙盒", "决策沙盒", "健康脉搏", "24h 健康脉搏", "Laya 健康脉搏", "无副作用试测", "laya", "jev", "决策模型"],
        location: {
          next: "manage",
          tab: "decision",
          subtab: "laya",
          decisionView: "laya",
          root: "#layaControlCenter",
          selector: "[data-laya-hub-pulse], [data-laya-hub-sandbox-open], #layaControlCenter",
        },
      },
      {
        group: "decision.laya",
        groupTitle: "决策 · Laya 控制中心",
        section: "laya",
        sectionTitle: "模块决策开关",
        field: "turn_intent_bundle_enabled",
        path: "laya.turn_intent_bundle_enabled",
        label: "单次意图汇总加速（Laya 控制中心）",
        help: "同阶段多头合并单次推理，并行输出语气、姿态、记忆与收尾等全部语义判断维度，减少固定关键词误判。",
        aliases: ["单次意图汇总", "单次意图汇总加速", "意图路由", "TurnIntentBundle", "turn_intent_bundle_enabled", "laya.turn_intent_bundle_enabled", "laya", "jev", "决策模型"],
        location: {
          next: "manage",
          tab: "decision",
          subtab: "laya",
          decisionView: "laya",
          root: "#layaControlCenter",
          selector: '[data-search-key="turn_intent_bundle_enabled"], [data-laya-hub-row="turn_intent_bundle_enabled"], #layaControlCenter',
        },
      }]),
      {
        group: "models.tab",
        groupTitle: "模型与连接",
        section: "laya",
        sectionTitle: "Laya 判断（引擎机房）",
        field: "laya_decision_model", path: "laya.enabled",
        label: "Laya 决策接口、本地检查点与运行日志",
        help: "配置本地或远程 Laya / Gemini Decision 决策分类模型接入方式、地址、超时、备用容错与运行日志。",
        aliases: ["Laya", "JEV", "外置决策", "决策模型", "决策分类模型", "SystemOne", "Gemini Decision", "gemini-decision-1"],
        location: { next: "manage", tab: "models", modelsTab: "laya", root: "#modelWorkspace", selector: '[data-laya-field="enabled"], #modelWorkspace' },
      },
      {
        group: "models.tab",
        groupTitle: "模型与连接",
        section: "laya",
        sectionTitle: "Laya 判断（引擎机房）",
        field: "laya_connection_mode", path: "laya.mode",
        label: "Laya 接入方式、服务端点与调用超时",
        help: "切换本地 Python 包 / 远程 HTTP / OpenAI 兼容网关 / Cloudflare Workers AI / Google Gemini Decision 并配置超时（远程保底 5.0 秒、Gemini Decision 远程保底 6.5 秒）与代理。",
        aliases: ["Laya 地址", "Laya 超时", "timeout_seconds", "laya.timeout_seconds", "Laya 接入方式", "TypeSafe Jev", "JEV", "决策模型", "Workers AI", "Google Gemini Decision", "gemini-decision-1", "gemini-decision-2", "gemini_decision", "/v1beta/decisions"],
        location: { next: "manage", tab: "models", modelsTab: "laya", root: "#modelWorkspace", selector: '[data-laya-field="mode"], [data-laya-field="timeout_seconds"]' },
      },
      {
        group: "models.tab",
        groupTitle: "模型与连接",
        section: "laya",
        sectionTitle: "Laya 判断（引擎机房）",
        field: "laya_lane_isolation_enabled", path: "laya.lane_isolation_enabled",
        label: "Laya 前后台车道硬隔离",
        help: "将实时聊天决策与后台任务隔离到不同并发车道，避免后台批处理阻塞前台响应。",
        aliases: ["前后台车道硬隔离", "车道隔离", "Laya 车道隔离", "前台防阻塞", "lane_isolation_enabled", "laya.lane_isolation_enabled", "laya", "jev", "决策模型"],
        location: { next: "manage", tab: "models", modelsTab: "laya", root: "#modelWorkspace", selector: '[data-laya-field="lane_isolation_enabled"]' },
      },
      {
        group: "models.tab",
        groupTitle: "模型与连接",
        section: "laya",
        sectionTitle: "Laya 判断（引擎机房）",
        field: "laya_foreground_max_concurrency", path: "laya.foreground_max_concurrency",
        label: "Laya 前台并行决策槽位上限",
        help: "前台实时聊天车道允许同时发起的 Laya 决策并发上限（1–32，默认 8）。",
        aliases: ["前台并发上限", "前台并行决策槽位", "Laya 前台并发", "并发槽位", "foreground_max_concurrency", "laya.foreground_max_concurrency", "laya", "jev", "决策模型"],
        location: { next: "manage", tab: "models", modelsTab: "laya", root: "#modelWorkspace", selector: '[data-laya-field="foreground_max_concurrency"]' },
      },
      {
        group: "models.tab",
        groupTitle: "模型与连接",
        section: "laya",
        sectionTitle: "Laya 判断（引擎机房）",
        field: "laya_max_questions_per_request", path: "laya.max_questions_per_request",
        label: "Laya 单次判断问题数上限",
        help: "0 = 自动适配；超限时自动并行拆批不丢问题。高容量判断模型（如 Google decision-2）可提高到 32–256。",
        aliases: ["单次判断问题数上限", "单次问题上限", "最大问题数", "并行拆批", "问题数上限", "decision-2", "Jev 422", "max_questions_per_request", "laya.max_questions_per_request", "laya", "jev", "决策模型"],
        location: { next: "manage", tab: "models", modelsTab: "laya", root: "#modelWorkspace", selector: '[data-laya-field="max_questions_per_request"]' },
      },
      {
        group: "models.tab",
        groupTitle: "模型与连接",
        section: "laya",
        sectionTitle: "Laya 判断（引擎机房）",
        field: "laya_max_batch_tokens", path: "laya.max_batch_tokens",
        label: "Laya 单次判断批量总 Token 预算",
        help: "0 = 按三档模型自动适配（Gemini Decision 64K / 官方原研 Jev 32K 共享前缀 / 本地与 4B 24K 防 422）；可自定义 0–1000000。",
        aliases: ["单次判断批量总 Token 预算", "批量总Token预算", "批量Token预算", "判断Token预算", "Jev 422", "max_batch_tokens", "laya.max_batch_tokens", "laya", "jev", "决策模型"],
        location: { next: "manage", tab: "models", modelsTab: "laya", root: "#modelWorkspace", selector: '[data-laya-field="max_batch_tokens"]' },
      },
      {
        group: "models.surface",
        groupTitle: "模型与连接 · Laya 判断（引擎机房）",
        section: "laya",
        sectionTitle: "备用容错与自定义请求头",
        field: "laya.fallback_mode",
        label: "Laya 备用容错通道模式（fallback_mode）",
        help: "主通道触发熔断或超时时无缝切换至备用通道（AstrBot / SystemOne / OpenAI 兼容 / Gemini Decision）。",
        aliases: ["备用通道", "备用Laya", "Laya备用通道", "备用容错通道", "故障转移", "fallback_mode", "laya.fallback_mode"],
        location: { next: "manage", tab: "models", modelsTab: "laya", root: "#modelWorkspace", selector: '[data-laya-field="fallback_mode"], [data-collapsible-id="laya-advanced-resilience"]' },
      },
      {
        group: "models.surface",
        groupTitle: "模型与连接 · Laya 判断（引擎机房）",
        section: "laya",
        sectionTitle: "备用容错与自定义请求头",
        field: "laya.fallback_astrbot_provider_id",
        label: "Laya 备用 AstrBot 判断提供商（fallback_astrbot_provider_id）",
        help: "备用通道选择 AstrBot 时，指定用于主通道故障接管的 AstrBot 判断提供商。",
        aliases: ["备用AstrBot提供商", "备用判断提供商", "fallback_astrbot_provider_id", "laya.fallback_astrbot_provider_id"],
        location: { next: "manage", tab: "models", modelsTab: "laya", root: "#modelWorkspace", selector: '[data-laya-field="fallback_astrbot_provider_id"], [data-laya-field="fallback_mode"], [data-collapsible-id="laya-advanced-resilience"]' },
      },
      {
        group: "models.surface",
        groupTitle: "模型与连接 · Laya 判断（引擎机房）",
        section: "laya",
        sectionTitle: "备用容错与自定义请求头",
        field: "laya.fallback_endpoint",
        label: "Laya 备用服务地址（fallback_endpoint）",
        help: "主通道熔断或超时时自动接管的备用服务端点地址（支持末尾 / 原路径直连）。",
        aliases: ["备用服务地址", "Laya备用地址", "备用端点", "fallback_endpoint", "laya.fallback_endpoint"],
        location: { next: "manage", tab: "models", modelsTab: "laya", root: "#modelWorkspace", selector: '[data-laya-field="fallback_endpoint"], [data-laya-field="fallback_mode"], [data-collapsible-id="laya-advanced-resilience"]' },
      },
      {
        group: "models.surface",
        groupTitle: "模型与连接 · Laya 判断（引擎机房）",
        section: "laya",
        sectionTitle: "备用容错与自定义请求头",
        field: "laya.fallback_api_key",
        label: "Laya 备用 API Key（fallback_api_key）",
        help: "备用 Laya 服务通道使用的鉴权密钥，留空表示不鉴权。",
        aliases: ["备用API Key", "备用密钥", "Laya备用密钥", "fallback_api_key", "laya.fallback_api_key"],
        location: { next: "manage", tab: "models", modelsTab: "laya", root: "#modelWorkspace", selector: '[data-laya-field="fallback_api_key"], [data-laya-field="fallback_mode"], [data-collapsible-id="laya-advanced-resilience"]' },
      },
      {
        group: "models.surface",
        groupTitle: "模型与连接 · Laya 判断（引擎机房）",
        section: "laya",
        sectionTitle: "备用容错与自定义请求头",
        field: "laya.fallback_remote_model",
        label: "Laya 备用判断模型名（fallback_remote_model）",
        help: "备用通道覆盖的判断模型名称，留空则沿用该协议默认模型名。",
        aliases: ["备用模型名", "备用判断模型", "Laya备用模型", "fallback_remote_model", "laya.fallback_remote_model"],
        location: { next: "manage", tab: "models", modelsTab: "laya", root: "#modelWorkspace", selector: '[data-laya-field="fallback_remote_model"], [data-laya-field="fallback_mode"], [data-collapsible-id="laya-advanced-resilience"]' },
      },
      {
        group: "models.surface",
        groupTitle: "模型与连接 · Laya 判断（引擎机房）",
        section: "laya",
        sectionTitle: "备用容错与自定义请求头",
        field: "laya.custom_headers",
        label: "Laya 自定义 HTTP 请求头（custom_headers）",
        help: "为需要附加自定义鉴权头或路由标识的中转站配置 JSON 键值对请求头。",
        aliases: ["自定义请求头", "Laya请求头", "HTTP请求头", "custom_headers", "custom_headers_text", "laya.custom_headers"],
        location: { next: "manage", tab: "models", modelsTab: "laya", root: "#modelWorkspace", selector: '[data-laya-field="custom_headers_text"], [data-collapsible-id="laya-advanced-resilience"]' },
      },
      {
        group: "models.surface",
        groupTitle: "模型与连接 · Laya 判断（引擎机房）",
        section: "laya",
        sectionTitle: "运行韧性与多模态能力",
        field: "laya.multimodal_image_enabled",
        label: "Laya 允许原生图片多模态判断（multimodal_image_enabled）",
        help: "端点支持图文判断时启用原生内联图片预审；关闭则强制仅发送文本特征。",
        aliases: ["多模态图片判断", "原生图文判断", "允许图片多模态", "multimodal_image_enabled", "laya.multimodal_image_enabled"],
        location: { next: "manage", tab: "models", modelsTab: "laya", root: "#modelWorkspace", selector: '[data-laya-field="multimodal_image_enabled"]' },
      },
      {
        group: "models.surface",
        groupTitle: "模型与连接 · Laya 判断（引擎机房）",
        section: "laya",
        sectionTitle: "运行韧性与多模态能力",
        field: "laya.breaker_failure_threshold",
        label: "Laya 熔断触发连续失败次数（breaker_failure_threshold）",
        help: "连续失败达到此次数后进入熔断冷却（2–10 次，默认 3），防止持续超时拖慢聊天。",
        aliases: ["熔断阈值", "连续失败次数", "Laya熔断次数", "breaker_failure_threshold", "laya.breaker_failure_threshold"],
        location: { next: "manage", tab: "models", modelsTab: "laya", root: "#modelWorkspace", selector: '[data-laya-field="breaker_failure_threshold"], [data-collapsible-id="laya-advanced-resilience"]' },
      },
      {
        group: "models.surface",
        groupTitle: "模型与连接 · Laya 判断（引擎机房）",
        section: "laya",
        sectionTitle: "运行韧性与多模态能力",
        field: "laya.breaker_cooldown_seconds",
        label: "Laya 熔断初始冷却秒数（breaker_cooldown_seconds）",
        help: "触发熔断后的首轮退避冷却时长（5–120 秒，默认 15）。",
        aliases: ["熔断冷却", "熔断冷却秒数", "Laya熔断冷却", "breaker_cooldown_seconds", "laya.breaker_cooldown_seconds"],
        location: { next: "manage", tab: "models", modelsTab: "laya", root: "#modelWorkspace", selector: '[data-laya-field="breaker_cooldown_seconds"], [data-collapsible-id="laya-advanced-resilience"]' },
      },
      {
        group: "models.surface",
        groupTitle: "模型与连接 · Laya 判断（引擎机房）",
        section: "laya",
        sectionTitle: "运行韧性与多模态能力",
        field: "laya.max_retries",
        label: "Laya 瞬时故障重试次数（max_retries）",
        help: "仅对网络抖动/5xx/429 在总超时预算内重试（0–2 次，默认 0）。",
        aliases: ["重试次数", "瞬时故障重试", "Laya重试", "max_retries", "laya.max_retries"],
        location: { next: "manage", tab: "models", modelsTab: "laya", root: "#modelWorkspace", selector: '[data-laya-field="max_retries"], [data-collapsible-id="laya-advanced-resilience"]' },
      },
      {
        group: "models.surface",
        groupTitle: "模型与连接 · Laya 判断（引擎机房）",
        section: "laya",
        sectionTitle: "运行韧性与多模态能力",
        field: "laya.background_max_concurrency",
        label: "Laya 后台车道最大并发（background_max_concurrency）",
        help: "记忆摘要、状态预筛等后台判定最大并发槽位（1–8，默认 2）。",
        aliases: ["后台并发", "后台车道并发", "Laya后台并发", "background_max_concurrency", "laya.background_max_concurrency"],
        location: { next: "manage", tab: "models", modelsTab: "laya", root: "#modelWorkspace", selector: '[data-laya-field="background_max_concurrency"], [data-collapsible-id="laya-advanced-resilience"]' },
      },
      {
        group: "models.surface",
        groupTitle: "模型与连接 · Laya 判断（引擎机房）",
        section: "laya",
        sectionTitle: "本地模型与关联判断提供商",
        field: "laya.local_onnx_model_dir",
        label: "本地 ONNX 语义防抖模型目录（Laya 判断）",
        help: "配置私聊语义补话「本地 ONNX」模式读取 model.onnx 与 tokenizer.json 的本地目录路径。",
        aliases: ["ONNX模型目录", "本地ONNX目录", "语义防抖模型目录", "semantic_debounce_model_dir", "private_debounce_semantic.model_dir"],
        location: { next: "manage", tab: "models", modelsTab: "laya", root: "#modelWorkspace", selector: '[data-laya-onnx-dir], [data-collapsible-id="laya-local-onnx-models"]' },
      },
      {
        group: "models.surface",
        groupTitle: "模型与连接 · Laya 判断（引擎机房）",
        section: "laya",
        sectionTitle: "本地模型与关联判断提供商",
        field: "laya.related_judgment_providers",
        label: "全站关联判断与门控模型导航（主动自评 / 复读打断 / 视觉 / 语义 / 生态）",
        help: "一屏索引并直达全站其他判断模型 Provider 配置，含主动开口人设自评、群复读打断、视觉理解、语义分析与已安装生态插件拓扑。",
        aliases: ["关联判断模型", "判断模型导航", "生态判断拓扑", "proactive.judge"],
        location: { next: "manage", tab: "models", modelsTab: "laya", root: "#modelWorkspace", selector: '[data-laya-related-providers], [data-collapsible-id="laya-local-onnx-models"]' },
      },
      {
        group: "models.tab",
        groupTitle: "模型与连接",
        section: "pricing",
        sectionTitle: "计价与汇率",
        field: "model_pricing_fx",
        label: "模型单价、缓存费率、币种显示与实时汇率",
        help: "配置各模型输入/缓存/输出百万 Token 单价、展示币种（CNY/USD）与汇率换算。",
        aliases: ["模型单价", "汇率", "计价", "费用统计", "费率", "Token 价格"],
        location: { next: "manage", tab: "models", modelsTab: "pricing", root: "#modelWorkspace", selector: "[data-pricing-currency], [data-pw-card], #modelWorkspace" },
      },
      {
        group: "models.tab",
        groupTitle: "模型与连接",
        section: "pricing",
        sectionTitle: "计价与汇率",
        field: "pricing_display_currency",
        label: "计价展示币种（人民币 / 美元）与汇率模式",
        help: "切换费用统计展示币种（CNY/USD），选择自动同步汇率或手动固定汇率。",
        aliases: ["展示币种", "汇率模式", "自动汇率", "手动汇率", "人民币美元"],
        location: { next: "manage", tab: "models", modelsTab: "pricing", root: "#modelWorkspace", selector: "[data-pricing-currency], [data-pricing-rate-mode]" },
      },
      {
        group: "models.tab",
        groupTitle: "模型与连接",
        section: "pricing",
        sectionTitle: "计价与汇率",
        field: "pricing_catalog_sync",
        label: "模型价格目录自动同步与内置单价预设",
        help: "开启每日自动同步主流模型最新单价，或启用/查看内置模型单价预设。",
        aliases: ["同步模型单价", "自动同步价格", "内置单价预设", "价格目录"],
        location: { next: "manage", tab: "models", modelsTab: "pricing", root: "#modelWorkspace", selector: "[data-pricing-auto-daily], [data-pricing-sync-catalog], [data-pricing-builtin-presets]" },
      },
      {
        group: "models.tab",
        groupTitle: "模型与连接",
        section: "pricing",
        sectionTitle: "计价与汇率",
        field: "pricing_period_schedule",
        label: "模型分时段单价与峰谷优惠费率",
        help: "为指定供应商配置闲时/峰谷分时段折扣单价与生效星期。",
        aliases: ["分时段单价", "闲时优惠", "峰谷费率", "时段价格"],
        location: { next: "manage", tab: "models", modelsTab: "pricing", root: "#modelWorkspace", selector: "[data-pricing-sched-name], [data-pw-card]" },
      },
      {
        group: "models.tab",
        groupTitle: "模型与连接",
        section: "quota",
        sectionTitle: "额度看板",
        field: "model_quota_dashboard",
        label: "多站点额度看板、自动识别接入与余额感知联动",
        help: "统一监控多个中转站与官方 API 剩余余额，支持自动识别站点协议、汇率汇总、双单位切换、订阅余量与滚动窗口查看。",
        aliases: ["额度看板", "多站点余额", "中转站余额", "NewAPI 额度", "神人站", "quota", "余额监控", "余额看板", "账户余额", "双单位", "订阅余量", "订阅窗口", "滚动窗口", "5小时窗口", "每周限额", "用量窗口"],
        location: { next: "manage", tab: "models", modelsTab: "quota", root: "#modelWorkspace", selector: "[data-qw-hero-core], #modelWorkspace" },
      },
      {
        group: "models.tab",
        groupTitle: "模型与连接",
        section: "quota",
        sectionTitle: "额度看板",
        field: "quota_add_station",
        label: "额度看板 · 添加监测站点与自动协议识别",
        help: "通过 AstrBot 供应商或手动地址接入新中转站/官方站，自动探测协议与余额接口。",
        aliases: ["添加站点", "新增额度站点", "接入中转站", "自动识别协议"],
        location: { next: "manage", tab: "models", modelsTab: "quota", root: "#modelWorkspace", selector: "[data-qw-open-wizard], [data-qw-add-station], [data-qw-hero-core]" },
      },
      {
        group: "models.tab",
        groupTitle: "模型与连接",
        section: "quota",
        sectionTitle: "额度看板 · 余额感知",
        field: "quota_awareness_mode",
        label: "额度看板 · 余额感知聚合模式（主站 / 多站汇总 / 任一偏低）",
        help: "配置多站点余额如何汇总反馈给陪伴低余额提醒与账户余额询问。",
        aliases: ["聚合模式", "多站折算汇总", "任一站点偏低", "余额感知聚合"],
        location: {
          next: "manage",
          tab: "models",
          modelsTab: "quota",
          quotaFocus: "awareness",
          quotaField: "mode",
          root: "#modelWorkspace",
          selector: '[data-qw-aw-field="mode"], .qw-awareness-panel',
        },
      },
      {
        group: "models.tab",
        groupTitle: "模型与连接",
        section: "quota",
        sectionTitle: "额度看板 · 余额感知",
        field: "quota_awareness_primary_station",
        label: "额度看板 · 指定主站与陪伴余额感知策略",
        help: "指定陪伴人格主动低余额提醒与账户余额卡读取的主站点，或切换为多站折算汇总 / 任一偏低触发。",
        aliases: ["指定主站", "主站", "主站点", "切换主站", "默认站点", "余额感知主站", "多站点汇总", "余额感知策略", "账户余额主站", "primary_station_id"],
        location: {
          next: "manage",
          tab: "models",
          modelsTab: "quota",
          quotaFocus: "awareness",
          quotaField: "primary_station_id",
          root: "#modelWorkspace",
          selector: '[data-qw-aw-field="primary_station_id"], [data-qw-aw-field="mode"], .qw-awareness-panel',
        },
      },

      /* 4. 8 Independent Standalone Pages */
      /* 4a. appearance-page.js */
      {
        group: "appearance.page",
        groupTitle: "外观与设置",
        section: "theme",
        sectionTitle: "主题色彩",
        field: "appearance_theme",
        label: "小屋配色主题（庭院 / 晨光 / 暮色 / 夜间 / 胡桃 / 高对比）",
        help: "切换陪伴小屋整体配色主题，并与工作区自动同步。",
        aliases: ["主题", "深色模式", "暗色主题", "夜间模式", "鼠尾草绿", "高对比度"],
        inlineAction: "theme",
        location: { next: "manage", tab: "appearance", root: "#appearanceWorkspace", selector: "[data-ap-theme]" },
      },
      {
        group: "appearance.page",
        groupTitle: "外观与设置",
        section: "theme",
        sectionTitle: "自动光照",
        field: "appearance_follow_light",
        label: "跟随小屋光照自动切换深浅主题",
        help: "开启后，小屋进入夜晚时自动切换至深色主题。",
        aliases: ["跟随光照", "自动深色", "昼夜主题"],
        inlineAction: "follow_light",
        location: { next: "manage", tab: "appearance", root: "#appearanceWorkspace", selector: "[data-ap-follow]" },
      },
      {
        group: "appearance.page",
        groupTitle: "外观与设置",
        section: "layout",
        sectionTitle: "排版与动效",
        field: "appearance_density",
        label: "界面密度、圆角、字号与动效偏好",
        help: "调整紧凑/标准/宽松密度、卡片圆角、字号缩放、大字模式与减少动态效果。",
        aliases: ["密度", "圆角", "字号", "大字模式", "减少动效", "动效"],
        location: { next: "manage", tab: "appearance", root: "#appearanceWorkspace", selector: "[data-ap-dim]" },
      },
      {
        group: "appearance.page",
        groupTitle: "外观与设置",
        section: "config_tier",
        sectionTitle: "配置视图层级",
        field: "appearance_config_tier",
        label: "配置视图（新手核心 6 项 / 常用进阶 / 专家实验室）",
        help: "在外观与设置切换三层渐进配置视图，控制左侧导航与各配置页的参数展示密度；修改过的项始终自动保留可见。",
        aliases: ["配置视图", "新手核心", "新手核心 6 项", "核心 6 项", "常用进阶", "专家实验室", "分层配置", "分级配置", "配置层级", "config_tier"],
        location: { next: "manage", tab: "appearance", root: "#appearanceWorkspace", selector: "[data-cfg-tier-shell]" },
      },
      /* 4b. storage-page.js & tuning-page.js */
      {
        group: "storage.page",
        groupTitle: "资料与维护",
        section: "storage",
        sectionTitle: "插件存储管理",
        field: "storage_directory_and_cleanup",
        label: "插件数据目录、自动清理与缓存清理",
        help: "查看 SQLite 数据库与媒体附件空间占用、配置自动清理保留策略并一键清理缓存。",
        aliases: ["存储空间", "数据目录", "清理缓存", "自动清理", "磁盘占用"],
        location: { next: "manage", tab: "data", subtab: "storage", root: "#storageWorkspace", selector: "[data-storage-form], [data-storage-cache-clear]" },
      },
      {
        group: "storage.page",
        groupTitle: "资料与维护",
        section: "storage",
        sectionTitle: "插件存储管理",
        field: "storage_auto_cleanup",
        label: "快照保留与定期自动清理策略",
        help: "按保留份数与保留天数自动清理旧快照与临时缓存。",
        aliases: ["自动清理开关", "定时清理", "快照清理策略"],
        location: { next: "manage", tab: "data", subtab: "storage", root: "#storageWorkspace", selector: ".storage-policy, [data-storage-clean-review]" },
      },
      /* Static offline fallback for performance tuning (superseded dynamically when
       * backend catalog.performance_tuning is loaded to prevent schema drift). */
      ...(Array.isArray(backendCatalog?.performance_tuning) && backendCatalog.performance_tuning.length ? [] : [
      {
        group: "storage.page",
        groupTitle: "资料与维护",
        section: "storage",
        sectionTitle: "数据库体检与瘦身",
        field: "storage_database_health_compaction",
        label: "数据库体检与一键瘦身",
        help: "扫描主库与副库体积、重复上下文、冷遥测明细和空闲页碎片，支持在线常规无损瘦身与全量深度重组（VACUUM）。",
        aliases: ["数据库瘦身", "数据库体检", "一键瘦身", "瘦身", "体检", "压缩", "释放空间", "清理空闲页", "VACUUM", "SQLite 瘦身", "重复上下文去重", "冷遥测归档"],
        location: { next: "manage", tab: "data", subtab: "storage", root: "#storageWorkspace", selector: "[data-db-health-card]" },
      },
      {
        group: "tuning.page",
        groupTitle: "资料与维护",
        section: "tuning",
        sectionTitle: "性能调优",
        field: "performance_tuning_profile",
        label: "性能调优档位（自动 / 省内存 / 平衡 / 高性能 / 兼容稳妥）",
        help: "自动识别本机内存（含容器限额）与 CPU 核心数并推荐档位，支持五档一键切换、机械硬盘兼容稳妥模式与防爆内存保护。",
        aliases: ["性能调优", "性能档位", "极简", "极简网页模式", "自动推荐", "省内存轻量化", "省内存", "低配机", "平衡推荐", "高性能流畅", "高性能", "兼容稳妥", "机械硬盘", "HDD", "NAS", "卡顿", "防卡顿", "auto", "eco", "balanced", "turbo", "compat"],
        location: { next: "manage", tab: "data", subtab: "tuning", root: "#tuningWorkspace", selector: "[data-tuning-profiles]" },
      },
      ...[
        ["cache_size_mb", "主库内存缓存", "数据库读写", "调大翻聊天记录和状态更快但多占内存；调小更省内存。", ["主库缓存", "SQLite缓存", "cache_size", "内存缓存"]],
        ["sidecar_cache_size_mb", "副库内存缓存", "数据库读写", "图库、语义索引与归档等附属库的内存缓存大小。", ["副库缓存", "附属库缓存", "sidecar_cache"]],
        ["mmap_size_mb", "数据库内存映射", "数据库读写", "固态硬盘大库调大可显著提速；设为 0 最省内存且适合机械硬盘与网络盘。", ["内存映射", "mmap", "mmap_size"]],
        ["sidecar_mmap_size_mb", "副库内存映射", "数据库读写", "附属库内存映射上限；设为 0 兼容老旧磁盘与小内存设备。", ["副库映射", "sidecar_mmap"]],
        ["reader_pool_size", "同时查库通道数", "数据库读写", "允许多个页面或群聊并发查库；机械硬盘建议调小防磁头争抢。", ["连库数", "读连接池", "只读连接", "reader_pool_size"]],
        ["journal_size_limit_mb", "写入日志截断阈值", "数据库读写", "WAL 临时写入日志超过阈值后自动截断合并回主库。", ["WAL上限", "日志截断", "journal_size_limit"]],
        ["synchronous", "写盘安全策略", "数据库读写", "常规（NORMAL）兼顾速度与日常安全；最稳（FULL）每笔落盘防断电丢数。", ["写盘策略", "同步模式", "synchronous", "断电保护"]],
        ["write_batch_window_ms", "写入合并等待窗口", "任务与并发", "将毫秒内零碎统计合并成一次写盘，调大更护硬盘，设为 0 即时落盘。", ["批量写入", "合并写入", "write_batch_window_ms"]],
        ["background_slots", "后台并发任务数", "任务与并发", "同时运行日记、反思与主动联系等后台任务的并发槽位数。", ["后台任务并发", "后台槽位", "background_slots"]],
        ["tts_max_concurrency", "语音同时合成数", "任务与并发", "多段语音回复同时合成并发数，调小可避免触发语音接口限流。", ["TTS并发", "语音并发", "tts_max_concurrency"]],
        ["telemetry_ttl_days", "运行明细保留天数", "归档与清理", "超过天数的调用明细在瘦身时归档至冷库，每日统计完整保留。", ["遥测保留", "明细保留", "冷归档天数", "telemetry_ttl_days"]],
      ].map(([field, label, sectionTitle, help, aliases]) => ({
        group: "tuning.page",
        groupTitle: "性能调优",
        section: "tuning",
        sectionTitle,
        field,
        label,
        help,
        aliases,
        location: { next: "manage", tab: "data", subtab: "tuning", root: "#tuningWorkspace", tuningField: field, selector: `[data-tuning-field="${field}"]` },
      })),
      ]),
      /* 4c. backup-page.js */
      {
        group: "backup.page",
        groupTitle: "资料与维护",
        section: "backup",
        sectionTitle: "备份与还原",
        field: "backup_create_and_restore",
        label: "创建数据备份、预览校验与一键还原快照",
        help: "创建插件完整数据快照，支持还原前试算校验与安全隔离旧数据。",
        aliases: ["创建备份", "还原备份", "数据快照", "恢复数据"],
        location: { next: "manage", tab: "data", subtab: "backup", root: "#backupWorkspace", selector: "[data-backup-create]" },
      },
      /* 4d. huawei-health-page.js */
      {
        group: "huawei.health",
        groupTitle: "感知",
        section: "health",
        sectionTitle: "华为运动健康",
        field: "huawei_health_sync",
        label: "华为运动健康账号登录与健康数据同步",
        help: "配置华为运动健康账号/Cookie、自动信任登录与步数/心率/睡眠数据感知。",
        aliases: ["华为健康", "运动健康", "心率", "步数", "睡眠数据", "健康感知"],
        location: { next: "manage", tab: "perception", perceptionTab: "config-health:perception-detail-health", root: "#huaweiHealthWorkspace", selector: "[data-hw-account], [data-hw-action]" },
      },
      {
        group: "huawei.health",
        groupTitle: "感知",
        section: "health",
        sectionTitle: "华为运动健康",
        field: "health_enabled",
        label: "允许角色在聊天中感知华为健康数据",
        help: "开启后允许角色在对话中读取已同步的步数、心率与睡眠健康摘要。",
        aliases: ["华为健康开关", "健康数据感知开关", "健康摘要感知"],
        location: { next: "manage", tab: "perception", perceptionTab: "config-health:perception-detail-health", root: "#huaweiHealthWorkspace", fieldAttr: "data-hw-perception-field", selector: '[data-hw-perception-field="health_enabled"]' },
      },
      {
        group: "huawei.health",
        groupTitle: "感知",
        section: "health",
        sectionTitle: "华为运动健康",
        field: "health_proactive_enabled",
        label: "允许华为健康状态触发主动关心",
        help: "开启后角色可结合近期睡眠或心率变化自然发起健康关心。",
        aliases: ["健康主动关心", "睡眠关心", "华为健康主动联系"],
        location: { next: "manage", tab: "perception", perceptionTab: "config-health:perception-detail-health", root: "#huaweiHealthWorkspace", fieldAttr: "data-hw-perception-field", selector: '[data-hw-perception-field="health_proactive_enabled"]' },
      },
      /* 4e. room-editor.js */
      {
        group: "room.editor",
        groupTitle: "首页与小屋",
        section: "room",
        sectionTitle: "布置房间",
        field: "room_scene_theme",
        label: "小屋场景主题（庭院 / 森林 / 海岸 / 山巅 / 天台 / 和室）",
        help: "打开房间布置工具，切换小屋整体场景氛围与配色风格。",
        aliases: ["场景主题", "房间主题", "小屋主题", "庭院", "森林木屋", "海岸白屋", "竹林和室"],
        location: { next: "life", tab: "home", roomEditor: true, root: "#roomEditor", selector: "[data-room-theme], #roomEditor" },
      },
      {
        group: "room.editor",
        groupTitle: "首页与小屋",
        section: "room",
        sectionTitle: "布置房间",
        field: "room_house_style",
        label: "小屋房屋样式与家具摆放布置",
        help: "打开房间布置工具，调整房屋建筑样式、地面材质与家具陈设位置。",
        aliases: ["布置房间", "房间布置", "家具摆放", "房屋样式", "装修小屋", "小屋布局"],
        location: { next: "life", tab: "home", roomEditor: true, root: "#roomEditor", selector: "[data-room-house], #roomEditor" },
      },
      {
        group: "room.ysm",
        groupTitle: "外观与设置 · YSM 角色工坊",
        section: "ysm",
        sectionTitle: "YSM 角色工坊",
        field: "ysm_studio",
        label: "YSM 角色工坊（三视图转体素 / 模型包导入 / 试住）",
        help: "打开陪伴小屋 YSM 角色工作台，支持上传三视图或 .ysm / .bbmodel 源模型包并实时试住预览。",
        aliases: ["YSM", "YSM角色", "YSM角色工坊", "角色工坊", "三视图", "体素角色", "bbmodel", "模型包导入", "试住", "room.ysm.studio"],
        location: { next: "manage", tab: "appearance", root: "#appearanceWorkspace", selector: "[data-room-animation], #appearanceWorkspace" },
      },
      {
        group: "proactive.vitality",
        groupTitle: "主动联系 · 生命力仪表盘",
        section: "vitality",
        sectionTitle: "主动生命力仪表盘",
        field: "proactive_vitality_panel",
        label: "主动生命力仪表盘（三时段预算水库 / 两段式情绪余温 / 微续念）",
        help: "免配置实时观测主动联系 v6 生命力指标、三时段预算水库余额、情绪余温追问与微续念走廊状态（小屋首页侧栏实时展示，此处直达主动联系总控）。",
        aliases: ["主动生命力", "生命力仪表盘", "预算水库", "三时段预算水库", "两段式情绪余温", "情绪余温", "微续念", "微续念走廊", "proactive.vitality", "proactive_vitality"],
        location: { next: "manage", tab: "contact", contactView: "dial", root: "#contactWorkspace", selector: "#contactWorkspace" },
      },
      /* 4e. weather-source-page.js */
      {
        group: "weather.source",
        groupTitle: "感知",
        section: "weather",
        sectionTitle: "天气数据源",
        field: "weather_source_provider",
        label: "实况天气数据源（和风天气 / Open-Meteo）与鉴权",
        help: "选择实况天气提供方，配置和风专属 API Host、API Key 或 Ed25519 JWT 私钥与缓存间隔。",
        aliases: ["天气数据源", "和风天气", "QWeather", "Open-Meteo", "实况天气", "天气密钥"],
        location: { next: "manage", tab: "perception", perceptionTab: "config-environment:perception-detail-place", root: "#perceptionWeatherSourceWorkspace", selector: "[data-weather-source-form]" },
      },
      /* 4f. semantic-page.js */
      {
        group: "semantic.page",
        groupTitle: "学习与反思",
        section: "semantic",
        sectionTitle: "语义目录",
        field: "semantic_catalog_policy",
        label: "全局语义目录、语义模型与素材归类",
        help: "管理全局语义索引、语义向量策略与观察素材分类。",
        aliases: ["语义目录", "全局语义策略", "语义素材", "语义索引"],
        location: { next: "manage", tab: "learning", subtab: "semantic", root: "#semanticLearningWorkspace" },
      },
      {
        group: "semantic.page",
        groupTitle: "表达",
        section: "expression-reaction",
        sectionTitle: "表情配图",
        field: "vision_review_engine",
        label: "识图复核方式（多模态判断模型 / 视觉对话模型 / 纯文本复核）",
        help: "控制发送表情前的识图复核引擎：自动选择（优先多模态判断模型、边界交由视觉模型复核）、仅多模态判断模型、仅视觉对话模型或仅纯文本判断模型。",
        aliases: ["识图复核方式", "表情复核引擎", "多模态判断复核", "表情视觉审查方式", "Jev 表情复核", "vision_review_engine"],
        location: { next: "manage", tab: "expression", expressionModule: "expression-reaction", root: "#semanticExpressionWorkspace", selector: '[data-semantic-field="vision_review_engine"], select[name="vision_review_engine"]' },
      },
      {
        group: "semantic.page",
        groupTitle: "表达",
        section: "expression-reaction",
        sectionTitle: "表情配图",
        field: "vision_review_provider",
        label: "视觉复核模型（表情发送前识图复核主模型）",
        help: "指定表情发送前视觉复核使用的主视觉模型，留空时沿用视觉与词义分析模型。",
        aliases: ["视觉复核模型", "表情视觉审查主模型", "识图复核模型", "vision_review_provider"],
        location: { next: "manage", tab: "expression", expressionModule: "expression-reaction", root: "#semanticExpressionWorkspace", selector: '[data-semantic-field="vision_review_provider"], select[name="vision_review_provider"]' },
      },
      {
        group: "semantic.page",
        groupTitle: "表达",
        section: "expression-reaction",
        sectionTitle: "表情配图",
        field: "vision_review_fallback_provider",
        label: "视觉复核备用模型（表情发送前识图复核备用）",
        help: "当视觉复核主模型超时或失败时自动切换的备用视觉模型。",
        aliases: ["视觉复核备用模型", "表情视觉审查备用模型", "识图复核备用模型", "vision_review_fallback_provider"],
        location: { next: "manage", tab: "expression", expressionModule: "expression-reaction", root: "#semanticExpressionWorkspace", selector: '[data-semantic-field="vision_review_fallback_provider"], select[name="vision_review_fallback_provider"]' },
      },
      /* 4g. self-review-page.js */
      {
        group: "self.review",
        groupTitle: "学习与反思",
        section: "reflection",
        sectionTitle: "每日复盘",
        field: "self_review_enabled",
        label: "启用每日自我复盘（角色自我反思开关）",
        help: "开启后角色每天从近期执行与互动记录中提炼待确认的改进建议。",
        aliases: ["每日复盘", "自我复盘开关", "每日反思", "self_review"],
        location: { next: "manage", tab: "learning", subtab: "reflection", root: "#selfReviewWorkspace", selector: "[data-review-enabled]" },
      },
      /* 4h. behavior-page.js */
      {
        group: "behavior.page",
        groupTitle: "学习与反思",
        section: "behavior",
        sectionTitle: "行为模仿",
        field: "behavior_learned_habits",
        label: "已学习的群聊行为习惯管理与启用开关",
        help: "查看、筛选并逐条启用或停用角色从群聊中习得的互动习惯。",
        aliases: ["行为模仿", "群聊习惯", "学到的群聊互动", "行为学习"],
        location: { next: "manage", tab: "learning", subtab: "behavior", root: "#behaviorLearningWorkspace", selector: "[data-behavior-filter], [data-behavior-toggle]" },
      },
      /* 4i. QQ 空间工作区重点分区（能力开关 / 频控与主题策略） */
      {
        group: "qzone.section",
        groupTitle: "行动",
        section: "switches",
        sectionTitle: "QQ 空间 · 能力开关",
        field: "qzone_capability_switches",
        label: "QQ 空间能力开关（刷空间 / 点赞 / 评论 / 发说说）",
        help: "集中控制 QQ 空间总闸以及刷空间、点赞、评论回复与发说说的放行开关。",
        aliases: ["能力开关", "QQ 空间能力开关", "空间能力开关", "空间总闸", "空间开关"],
        location: { next: "manage", tab: "action", root: "#qzoneConfigWorkspace", selector: '[data-wb-field="enabled"], #qzoneConfigWorkspace' },
      },
      {
        group: "qzone.section",
        groupTitle: "行动",
        section: "policy",
        sectionTitle: "QQ 空间 · 频控与主题策略",
        field: "qzone_rate_topic_policy",
        label: "QQ 空间频控与主题策略（间隔、每日上限与允许主题）",
        help: "配置 QQ 空间公开动作最短间隔、单轮与每日上限，以及允许发说说的主题与场景策略。",
        aliases: ["频控与主题策略", "空间频控", "主题策略", "发帖频控", "空间主题策略", "每日说说上限"],
        location: { next: "manage", tab: "action", root: "#qzoneConfigWorkspace", selector: '[data-wb-field="action_min_interval_minutes"], #qzoneConfigWorkspace' },
      },
      /* 4j. 感知专题单项面板完整直达（确保全部 16 个 perception-detail-* 单项面板 100% 可搜） */
      {
        group: "perception.panel",
        groupTitle: "感知",
        section: "environment",
        sectionTitle: "时空与环境",
        field: "perception_important_days",
        label: "重要日子与饭点提醒设置",
        help: "配置角色的纪念日、生日与每日三餐饭点时间参考。",
        aliases: ["重要日子", "重要日子与饭点", "饭点", "纪念日", "生日提醒"],
        location: { next: "manage", tab: "perception", perceptionTab: "config-environment:perception-detail-important-days", root: "#perceptionDatesWorkspace" },
      },
      {
        group: "perception.panel",
        groupTitle: "感知",
        section: "models",
        sectionTitle: "模型能力",
        field: "perception_model_route",
        label: "感知 · 模型能力与任务路由入口",
        help: "在感知页直接查看并调整当前角色的模型能力与任务路由。",
        aliases: ["感知模型路由", "模型能力与路由", "感知模型能力"],
        location: { next: "manage", tab: "perception", perceptionTab: "config-models:perception-detail-model-route", root: "#modelWorkspace" },
      },
      {
        group: "perception.panel",
        groupTitle: "感知",
        section: "models",
        sectionTitle: "模型能力",
        field: "perception_context_injection",
        label: "本轮上下文材料预览",
        help: "实时查看本轮对话将被注入的感知上下文材料清单。",
        aliases: ["本轮上下文材料", "上下文材料", "上下文注入预览", "感知材料"],
        location: { next: "manage", tab: "perception", perceptionTab: "config-models:perception-detail-injection", root: "#perceptionInjectionWorkspace" },
      },
      {
        group: "perception.panel",
        groupTitle: "感知",
        section: "reality",
        sectionTitle: "现实触及 · 授权与隐私",
        field: "perception_screen_access",
        label: "屏幕读取权限授权与最近主动识屏",
        help: "管理屏幕截图读取授权开关、有效范围与最近主动识屏记录。",
        aliases: ["屏幕读取权限", "截屏权限", "看屏授权", "主动识屏"],
        location: { next: "manage", tab: "perception", perceptionTab: "config-screen:perception-detail-device-access", root: "#perception-detail-device-access", selector: "[data-screen-access], #perception-detail-device-access" },
      },
      {
        group: "perception.panel",
        groupTitle: "感知",
        section: "reality",
        sectionTitle: "现实触及 · 授权与隐私",
        field: "perception_reality_access",
        label: "手机读取与摄像头授权",
        help: "管理手机前置感知数据与摄像头画面的隐私访问授权。",
        aliases: ["手机读取与摄像头授权", "摄像头授权", "手机读取授权", "现实权限"],
        location: { next: "manage", tab: "perception", perceptionTab: "config-screen:perception-detail-reality-access", root: "#perception-detail-reality-access", selector: "[data-reality-access], #perception-detail-reality-access" },
      },
      {
        group: "perception.panel",
        groupTitle: "感知",
        section: "reality",
        sectionTitle: "现实触及 · 设备与终端",
        field: "perception_device_providers",
        label: "摄像头、音响与手机终端接入状态",
        help: "查看已接入的现实触及设备与外部终端提供方状态。",
        aliases: ["设备与终端", "摄像头、音响与手机终端", "外置摄像头", "智能音响", "终端接入"],
        location: { next: "manage", tab: "perception", perceptionTab: "config-screen:perception-detail-providers", root: "#perceptionProviderWorkspace" },
      },
      {
        group: "perception.panel",
        groupTitle: "感知",
        section: "reality",
        sectionTitle: "现实触及 · 米家与家居",
        field: "perception_mihome_status",
        label: "米家设备控制与管理",
        help: "按房间查看和调节家电，编辑别名、设备类别及控制权限。",
        aliases: ["米家设备状态", "米家与家居", "智能家居状态", "家居设备", "米家控制", "批量授权", "设备别名"],
        location: { next: "manage", tab: "perception", perceptionTab: "config-screen:perception-detail-mihome", root: "#mihomeStatusWorkspace" },
      },
      {
        group: "perception.panel",
        groupTitle: "感知",
        section: "external",
        sectionTitle: "外部与记录 · 余额联系条件",
        field: "perception_balance_conditions",
        label: "余额联系条件与低余额提醒触发",
        help: "设置余额低于阈值时是否允许主动提醒与联系条件。",
        aliases: ["余额联系条件", "低余额提醒条件", "余额提醒触发", "欠费提醒条件"],
        location: { next: "manage", tab: "perception", perceptionTab: "config-balance:perception-detail-balance", root: "#perceptionBalanceConfigWorkspace" },
      },
      /* 4k. 自我 · 相处资料：互动情绪与关系弧光（#1142 实装字段） */
      {
        group: "relationship.affect",
        groupTitle: "自我 · 相处资料",
        section: "affect",
        sectionTitle: "互动情绪与关系弧光",
        field: "affect_enabled",
        label: "开启互动情绪温度",
        help: "随近期对话温和起伏，道歉哄劝会渐进软化；仅作本轮语气底色，不影响聊天前缀缓存。",
        aliases: ["互动情绪温度", "开启互动情绪温度", "互动情绪", "回复温度", "关系弧光", "affect_dynamics", "reply_temperature"],
        location: { next: "manage", tab: "governance", subtab: "relationship", root: "#relationshipProfileConfigWorkspace", fieldAttr: "data-self-affect-field", targetField: "enabled", selector: '[data-self-affect-field="enabled"], .self-affect-settings', scopeRequirement: "private", scopeHint: "相处资料为私聊专属设置；请切换到私聊窗口后编辑。" },
      },
      {
        group: "relationship.affect",
        groupTitle: "自我 · 相处资料",
        section: "affect",
        sectionTitle: "互动情绪与关系弧光",
        field: "show_milestone",
        label: "展示关系里程碑徽章",
        help: "记录 9 阶熟稔过程并展示当前关系阶段提示，不设任何功能权限门槛。",
        aliases: ["关系里程碑", "展示关系里程碑", "关系里程碑徽章", "关系阶段", "show_milestone"],
        location: { next: "manage", tab: "governance", subtab: "relationship", root: "#relationshipProfileConfigWorkspace", fieldAttr: "data-self-affect-field", targetField: "show_milestone", selector: '[data-self-affect-field="show_milestone"], .self-affect-settings', scopeRequirement: "private", scopeHint: "相处资料为私聊专属设置；请切换到私聊窗口后编辑。" },
      },
      {
        group: "relationship.affect",
        groupTitle: "自我 · 相处资料",
        section: "affect",
        sectionTitle: "互动情绪与关系弧光",
        field: "emotional_spill_enabled",
        label: "轻柔情绪外溢",
        help: "默认关闭；受委屈时可在说说或主动消息中含蓄流露小心情。",
        aliases: ["情绪外溢", "轻柔情绪外溢", "委屈外溢", "emotional_spill_enabled"],
        location: { next: "manage", tab: "governance", subtab: "relationship", root: "#relationshipProfileConfigWorkspace", fieldAttr: "data-self-affect-field", targetField: "emotional_spill_enabled", selector: '[data-self-affect-field="emotional_spill_enabled"], .self-affect-settings', scopeRequirement: "private", scopeHint: "相处资料为私聊专属设置；请切换到私聊窗口后编辑。" },
      },
      {
        group: "relationship.affect",
        groupTitle: "自我 · 相处资料",
        section: "affect",
        sectionTitle: "互动情绪与关系弧光",
        field: "relationship_slow_burn_enabled",
        label: "慢热攻略模式（需手动确认）",
        help: "默认关闭；开启后初期保持克制礼貌与自然试探，随真实互动逐步建立信任与熟稔。",
        aliases: ["慢热攻略", "慢热攻略模式", "慢热模式", "关系慢热", "slow_burn", "relationship_slow_burn_enabled", "relationship.affect.relationship_slow_burn_enabled"],
        location: { next: "manage", tab: "governance", subtab: "relationship", root: "#relationshipProfileConfigWorkspace", fieldAttr: "data-self-affect-field", targetField: "relationship_slow_burn_enabled", selector: '[data-self-affect-field="relationship_slow_burn_enabled"], .self-affect-settings', scopeRequirement: "private", scopeHint: "相处资料为私聊专属设置；请切换到私聊窗口后编辑。" },
      },
      {
        group: "relationship.affect",
        groupTitle: "自我 · 相处资料",
        section: "affect",
        sectionTitle: "互动情绪与关系弧光",
        field: "positive_half_life_minutes",
        label: "情绪自然回落节奏",
        help: "一段时间不聊后，互动情绪慢慢回到平稳状态的自然半衰时长。",
        aliases: ["情绪回落", "情绪自然回落节奏", "情绪半衰期", "positive_half_life_minutes"],
        location: { next: "manage", tab: "governance", subtab: "relationship", root: "#relationshipProfileConfigWorkspace", fieldAttr: "data-self-affect-field", targetField: "positive_half_life_minutes", selector: '[data-self-affect-field="positive_half_life_minutes"], .self-affect-settings', scopeRequirement: "private", scopeHint: "相处资料为私聊专属设置；请切换到私聊窗口后编辑。" },
      },
      /* 4l. 手机端连接 · 手机扫码配对与已连接设备（移动网关 V2） */
      {
        group: "mobile.connection",
        groupTitle: "手机端连接",
        section: "qr_pairing",
        sectionTitle: "手机扫码配对",
        field: "mobile_qr_pairing",
        label: "手机扫码配对与配对二维码",
        help: "生成 120 秒一次性配对二维码，支持 Tailscale 与局域网直连一键切换及 30 天刷新令牌自动续签。",
        aliases: ["二维码", "扫码", "扫一扫", "扫码配对", "二维码配对", "配对二维码", "手机配对", "连接手机", "手机扫码", "Tailscale", "局域网直连", "companion://pair"],
        location: { next: "manage", tab: "mobile", root: "#mobileConnectionWorkspace", selector: "[data-mobile-qr-section], #mobilePairingTitle" },
      },
      {
        group: "mobile.connection",
        groupTitle: "手机端连接",
        section: "paired_devices",
        sectionTitle: "已连接设备管理",
        field: "mobile_paired_devices",
        label: "已配对设备与 30 天刷新令牌管理",
        help: "查看已配对 Android 手机在线状态、30 天刷新令牌有效期，并支持单设备安全吊销。",
        aliases: ["已配对设备", "已连接设备", "吊销设备", "断开手机", "踢掉设备", "30天刷新令牌", "刷新令牌", "持久会话", "重启掉配对"],
        location: { next: "manage", tab: "mobile", root: "#mobileConnectionWorkspace", selector: "[data-mobile-devices-section], #mobileGatewayTitle" },
      },
      /* 4m. 关系与权限 · 成员熟人卡持续学习（member-editor.js） */
      {
        group: "person.learning",
        groupTitle: "关系与权限 · 成员档案",
        section: "person_learning",
        sectionTitle: "熟人卡学习",
        field: "acquaintance_learning_enabled",
        label: "持续更新熟人卡（单用户熟人卡学习开关）",
        help: "仅对当前选中的用户生效，控制是否在日常互动中持续提炼并更新该用户的熟人卡印象。",
        aliases: ["持续更新熟人卡", "熟人卡学习", "单用户熟人卡学习", "acquaintance_learning_enabled", "person.acquaintance_learning_enabled", "person.learning.acquaintance_learning_enabled"],
        location: {
          next: "manage", tab: "identity-people",
          workspaceFocus: { workspace: "identity", selector: '[data-search-key="person.learning.acquaintance_learning_enabled"]' },
        },
      },
      ...[
        ["group_public_profile", "群内可公开的关系和称呼", "给当前成员填写允许在群内使用的关系、称呼和相处方式。"],
        ["group_recall_notes", "群内按需回忆的私聊摘要", "填写本人明确询问时可以在获准群聊公开的主题和简短摘要。"],
      ].map(([field, label, help]) => ({
        group: "person.learning", groupTitle: "关系与权限 · 成员档案",
        section: "person_learning", sectionTitle: "熟人卡学习",
        field, label, help, aliases: [field, `person.learning.${field}`],
        location: {
          next: "manage", tab: "identity-people",
          workspaceFocus: { workspace: "identity", selector: `[data-search-key="person.learning.${field}"]` },
        },
      })),
      /* 4m-1. 表达学习 · 角色级私聊采集与应用范围（规范路径 expression.learning.role.* 兜底别名） */
      ...([
        ["private_source_mode", "角色私聊表达采集范围", ["私聊表达采集范围", "expression_private_source_mode"]],
        ["private_source_subject_ids", "角色私聊表达采集对象名单", ["私聊表达采集对象", "expression_private_source_subject_ids"]],
        ["private_application_mode", "角色私聊表达应用范围", ["私聊表达应用范围", "expression_private_application_mode"]],
        ["private_application_subject_ids", "角色私聊表达应用对象名单", ["私聊表达应用对象", "expression_private_application_subject_ids"]],
      ].map(([field, label, extra]) => ({
        group: "expression.learning.role",
        groupTitle: "学习与反思 · 表达学习",
        section: "role_scope",
        sectionTitle: "角色私聊范围",
        field,
        path: `expression.learning.role.${field}`,
        label,
        help: "按角色控制私聊表达习惯的采集来源与应用对象范围。",
        aliases: [field, `expression.learning.role.${field}`, ...extra],
        location: { next: "manage", tab: "learning", subtab: "policy", root: "#expressionLearningConfigWorkspace", selector: `[data-wb-field="${field}"], #expressionLearningConfigWorkspace` },
      }))),
      /* 4m-2. 主动联系 · 重要纪念日列表（自动读取自人物与关系档案，定位至生日与纪念日设置） */
      {
        group: "proactive.contact",
        groupTitle: "主动联系偏好",
        section: "dates",
        sectionTitle: "生日与纪念日",
        field: "important_dates",
        label: "重要日期列表（生日与纪念日自动读取）",
        help: "常规生日与纪念日已自动读取自人物设定、关系资料与每日反思（也可通过「陪伴 日期列表」查看）；点击直达生日与纪念日问候设置。",
        aliases: ["重要纪念日", "重要日期", "纪念日列表", "生日列表", "important_dates", "proactive.contact.important_dates"],
        location: {
          next: "manage", tab: "contact", contactView: "dial", contactFocus: true,
          contactField: "date_checkin_enabled", contactSection: "dates",
          root: "#contactWorkspace",
          scopeRequirement: "private", scopeHint: "主动联系为私聊专属设置；请切换到私聊窗口后编辑。",
        },
      },
      /* 4n. 产出 · 本地后处理与 AI 超分（output-page.js #outputLocalWorkspace） */
      {
        group: "output.postprocess",
        groupTitle: "产出 · 能力与后处理",
        section: "postprocess",
        sectionTitle: "可选本地放大（AI 超分）",
        field: "mode",
        label: "本地放大方式（关闭 / Lanczos / Real-ESRGAN AI 超分）",
        help: "控制文生图出图后的本地清晰度放大方式；默认关闭，失败或超时自动保留原图。",
        aliases: ["本地超分", "AI 超分", "本地放大", "Real-ESRGAN", "Lanczos", "ncnn", "postprocess.mode", "output.postprocess.mode"],
        location: {
          next: "manage", tab: "output", outputTab: "capabilities",
          root: "#outputLocalWorkspace",
          fieldAttr: "data-output-native-field",
          targetField: "postprocess.mode",
          selector: '[data-output-native-field="postprocess.mode"], #outputLocalWorkspace',
        },
      },
      {
        group: "output.postprocess",
        groupTitle: "产出 · 能力与后处理",
        section: "postprocess",
        sectionTitle: "可选本地放大（AI 超分）",
        field: "model",
        label: "本地超分 AI 模型（Real-ESRGAN x4plus / anime）",
        help: "选择 Real-ESRGAN ncnn 超分所使用的模型权重（通用写实或二次元插画）。",
        aliases: ["超分模型", "Real-ESRGAN 模型", "realesrgan-x4plus", "realesrgan-x4plus-anime", "postprocess.model", "output.postprocess.model"],
        location: {
          next: "manage", tab: "output", outputTab: "capabilities",
          root: "#outputLocalWorkspace",
          fieldAttr: "data-output-native-field",
          targetField: "postprocess.model",
          selector: '[data-output-native-field="postprocess.model"], #outputLocalWorkspace',
        },
      },
      {
        group: "output.postprocess",
        groupTitle: "产出 · 能力与后处理",
        section: "postprocess",
        sectionTitle: "可选本地放大（AI 超分）",
        field: "target_long_edge",
        label: "本地放大目标长边像素（最大 4096）",
        help: "指定文生图放大后的目标长边像素（默认 2048，最大 4096；只放大、不缩小原图）。",
        aliases: ["放大分辨率", "超分目标长边", "target_long_edge", "postprocess.target_long_edge", "output.postprocess.target_long_edge"],
        location: {
          next: "manage", tab: "output", outputTab: "capabilities",
          root: "#outputLocalWorkspace",
          fieldAttr: "data-output-native-field",
          targetField: "postprocess.target_long_edge",
          selector: '[data-output-native-field="postprocess.target_long_edge"], #outputLocalWorkspace',
        },
      },
      {
        group: "output.postprocess",
        groupTitle: "产出 · 能力与后处理",
        section: "postprocess",
        sectionTitle: "可选本地放大（AI 超分）",
        field: "timeout_seconds",
        label: "本地 AI 超分等待超时（秒）",
        help: "本地 Real-ESRGAN 超分进程的最长等待秒数（1–300 秒），超时后自动保留原图。",
        aliases: ["超分超时", "AI 放大等待秒数", "postprocess.timeout_seconds", "output.postprocess.timeout_seconds"],
        location: {
          next: "manage", tab: "output", outputTab: "capabilities",
          root: "#outputLocalWorkspace",
          fieldAttr: "data-output-native-field",
          targetField: "postprocess.timeout_seconds",
          selector: '[data-output-native-field="postprocess.timeout_seconds"], #outputLocalWorkspace',
        },
      },
      {
        group: "output.postprocess",
        groupTitle: "产出 · 能力与后处理",
        section: "postprocess",
        sectionTitle: "可选本地放大（AI 超分）",
        field: "executable",
        label: "Real-ESRGAN CLI 可执行文件绝对路径",
        help: "填写手动安装的 realesrgan-ncnn-vulkan 可执行文件完整绝对路径。",
        aliases: ["超分 CLI 路径", "realesrgan 路径", "ncnn 可执行文件", "postprocess.executable", "output.postprocess.executable"],
        location: {
          next: "manage", tab: "output", outputTab: "capabilities",
          root: "#outputLocalWorkspace",
          fieldAttr: "data-output-native-field",
          targetField: "postprocess.executable",
          selector: '[data-output-native-field="postprocess.executable"], #outputLocalWorkspace',
        },
      },
      {
        group: "output.postprocess",
        groupTitle: "产出 · 能力与后处理",
        section: "postprocess",
        sectionTitle: "可选本地放大（AI 超分）",
        field: "models_dir",
        label: "Real-ESRGAN 模型目录绝对路径",
        help: "填写存放 Real-ESRGAN ncnn 模型权重文件的本地目录完整绝对路径。",
        aliases: ["超分模型目录", "realesrgan models_dir", "postprocess.models_dir", "output.postprocess.models_dir"],
        location: {
          next: "manage", tab: "output", outputTab: "capabilities",
          root: "#outputLocalWorkspace",
          fieldAttr: "data-output-native-field",
          targetField: "postprocess.models_dir",
          selector: '[data-output-native-field="postprocess.models_dir"], #outputLocalWorkspace',
        },
      },
      /* 4o. 模型与连接 / 相册保留 / 外观导航（冷启动零延迟镜像，与页面注册源按 group|section|field 自动去重） */
      {
        group: "models.surface",
        groupTitle: "模型与连接 · 功能模型",
        section: "streaming",
        sectionTitle: "后台任务流式策略",
        field: "background_streaming_policy",
        label: "后台任务流式传输策略（跟随任务默认 / 关闭后台流式 / 开启后台流式）",
        help: "统一控制记忆整理、日程规划、状态维护等非交互后台任务的流式开关，兼容要求 SSE 流式或易断流的中转站。",
        aliases: [
          "后台流式", "后台任务流式", "后台流式策略", "后台流式传输", "非交互流式",
          "model.background_streaming_policy", "background_streaming_policy",
          "跟随任务默认", "关闭后台流式", "开启后台流式",
        ],
        location: {
          next: "manage", tab: "models", modelsTab: "fn", modelsSub: "cfg",
          root: "#modelWorkspace",
          selector: '[data-global-default-field="background_streaming_policy"], [data-streaming-policy-card]',
        },
      },
      {
        group: "models.surface",
        groupTitle: "模型与连接 · 功能模型",
        section: "streaming",
        sectionTitle: "按任务流式策略",
        field: "streaming_policies",
        label: "按任务流式策略覆盖（model.streaming_policies）",
        help: "高级分任务流式覆盖映射，配合后台任务流式传输策略为特定任务单独开启或关闭流式。",
        aliases: ["按任务流式", "分任务流式", "任务流式策略", "streaming_policies", "model.streaming_policies"],
        location: {
          next: "manage", tab: "models", modelsTab: "fn", modelsSub: "cfg",
          root: "#modelWorkspace",
          selector: '[data-streaming-policy-card], [data-global-default-field="background_streaming_policy"]',
        },
      },
      {
        group: "models.surface",
        groupTitle: "模型与连接 · 功能模型",
        section: "temperature",
        sectionTitle: "模型温度",
        field: "conversation_temperature",
        label: "对话温度（conversation_temperature）",
        help: "控制日常对话回复的模型随机度（0–2）；开关关闭并留空时完全沿用 Provider 默认温度。",
        aliases: ["对话温度", "回复温度", "模型温度", "temperature", "conversation_temperature", "model.conversation_temperature"],
        location: {
          next: "manage", tab: "models", modelsTab: "fn", modelsSub: "cfg",
          root: "#modelWorkspace",
          selector: '[data-global-default-field="conversation_temperature"], .model-temp-card',
        },
      },
      {
        group: "models.surface",
        groupTitle: "模型与连接 · 功能模型",
        section: "temperature",
        sectionTitle: "模型温度",
        field: "background_temperature_locked",
        label: "后台任务温度锁 0（background_temperature_locked）",
        help: "开启后，记忆总结、日程规划与 JSON 抽取等任务固定使用 temperature=0。日记、主动消息和角色状态等创作任务沿用模型默认温度。",
        aliases: ["后台温度锁0", "后台任务温度锁 0", "后台温度锁定", "temperature=0", "background_temperature_locked", "model.background_temperature_locked"],
        location: {
          next: "manage", tab: "models", modelsTab: "fn", modelsSub: "cfg",
          root: "#modelWorkspace",
          selector: '[data-global-default-field="background_temperature_locked"], .model-temp-card',
        },
      },
      {
        group: "models.surface",
        groupTitle: "模型与连接 · 生图模型",
        section: "image_network",
        sectionTitle: "生图网络与代理选项",
        field: "network.download_proxy",
        label: "图片下载代理（生图结果拉取代理地址）",
        help: "配置拉取在线生图结果图片时使用的 HTTP / SOCKS 代理地址；留空保留已保存代理。",
        aliases: ["生图下载代理", "图片下载代理", "生图代理", "download_proxy", "network.download_proxy"],
        location: {
          next: "manage", tab: "models", modelsTab: "image",
          root: "#modelWorkspace",
          selector: '[data-img-config-field="network.download_proxy"], [data-collapsible-id="models.image-advanced"]',
        },
      },
      {
        group: "models.surface",
        groupTitle: "模型与连接 · 生图模型",
        section: "image_network",
        sectionTitle: "生图网络与代理选项",
        field: "network.use_environment_proxy",
        label: "生图继承系统环境代理（HTTP_PROXY / HTTPS_PROXY）",
        help: "允许生图请求与图片下载自动继承宿主进程的环境变量代理设置。",
        aliases: ["继承环境代理", "生图环境代理", "系统代理生图", "use_environment_proxy", "network.use_environment_proxy"],
        location: {
          next: "manage", tab: "models", modelsTab: "image",
          root: "#modelWorkspace",
          selector: '[data-img-config-field="network.use_environment_proxy"], [data-collapsible-id="models.image-advanced"]',
        },
      },
      {
        group: "models.surface",
        groupTitle: "模型与连接 · 生图模型",
        section: "image_network",
        sectionTitle: "生图网络与代理选项",
        field: "network.proxy_api_requests",
        label: "生图 API 提交也使用图片代理",
        help: "开启后提交生图接口请求与下载生成图片均通过已配置的图片代理转发。",
        aliases: ["生图提交代理", "生图API代理", "生图提交也使用图片代理", "proxy_api_requests", "network.proxy_api_requests"],
        location: {
          next: "manage", tab: "models", modelsTab: "image",
          root: "#modelWorkspace",
          selector: '[data-img-config-field="network.proxy_api_requests"], [data-collapsible-id="models.image-advanced"]',
        },
      },
      {
        group: "models.surface",
        groupTitle: "模型与连接 · 生图模型",
        section: "image_routing",
        sectionTitle: "生图容灾与审核回退",
        field: "content_policy_fallback",
        label: "内容审核退回时自动切换异构备用路线",
        help: "开启后，当主路线触发上游内容审核误杀时，自动跳过同型号中转并尝试其他模型家族或 NAI 备用路线，默认关闭。",
        aliases: [
          "内容审核退回", "内容审核退回时自动切换异构备用路线", "审核误杀回退",
          "内容审核自动切换", "异构备用路线", "生图审核回退", "安全审核切换备用",
          "content_policy_fallback", "native_v2.output.content_policy_fallback",
        ],
        location: {
          next: "manage", tab: "models", modelsTab: "image",
          root: "#modelWorkspace",
          selector: '[data-img-config-field="content_policy_fallback"], [data-img-policy-card]',
        },
      },
      {
        group: "models.surface",
        groupTitle: "模型与连接 · 生图模型",
        section: "image_routing",
        sectionTitle: "生图容灾与审核回退",
        field: "timeout_failover",
        label: "超时自动切换备用线路",
        help: "极少数上游超时可能已扣费，默认关闭；开启后将冷却超时端点并自动切下一条不同备用线路。",
        aliases: [
          "超时自动切换", "超时自动切换备用线路", "生图超时切源", "超时容灾",
          "timeout_failover", "native_v2.output.timeout_failover",
        ],
        location: {
          next: "manage", tab: "models", modelsTab: "image",
          root: "#modelWorkspace",
          selector: '[data-img-config-field="timeout_failover"], [data-img-timeout-failover-card]',
        },
      },
      {
        group: "album.retention",
        groupTitle: "产出 · 相册保留与存储清理",
        section: "retention",
        sectionTitle: "相册保留策略",
        field: "enabled",
        label: "启用相册自动保留策略（AlbumRetentionPolicy）",
        help: "开启后按最多保留天数与最多保留张数自动清理历史生图文件；默认关闭并保留全部图片。",
        aliases: ["相册保留", "相册保留策略", "自动清理相册", "清理旧图", "AlbumRetentionPolicy", "album.retention.enabled"],
        location: { next: "manage", tab: "output", outputTab: "materials", root: "#imageMaterialsWorkspace", selector: '[data-im-retention-field="enabled"], [data-im-section="retention"]' },
      },
      {
        group: "album.retention",
        groupTitle: "产出 · 相册保留与存储清理",
        section: "retention",
        sectionTitle: "相册保留策略",
        field: "max_age_days",
        label: "相册最多保留天数（max_age_days）",
        help: "超出该天数的历史产出图将被自动淘汰（0 表示不按天数限制，最大 3650 天）。",
        aliases: ["相册保留天数", "相册天数上限", "max_age_days", "album.retention.max_age_days", "AlbumRetentionPolicy.max_age_days"],
        location: { next: "manage", tab: "output", outputTab: "materials", root: "#imageMaterialsWorkspace", selector: '[data-im-retention-field="max_age_days"], [data-im-section="retention"]' },
      },
      {
        group: "album.retention",
        groupTitle: "产出 · 相册保留与存储清理",
        section: "retention",
        sectionTitle: "相册保留策略",
        field: "max_images",
        label: "相册最多保留张数（max_images）",
        help: "超出该张数上限时优先淘汰最早生成的相册图片（0 表示不按张数限制，最大 50000 张）。",
        aliases: ["相册保留张数", "相册张数上限", "max_images", "album.retention.max_images", "AlbumRetentionPolicy.max_images"],
        location: { next: "manage", tab: "output", outputTab: "materials", root: "#imageMaterialsWorkspace", selector: '[data-im-retention-field="max_images"], [data-im-section="retention"]' },
      },
      {
        group: "album.retention",
        groupTitle: "产出 · 相册保留与存储清理",
        section: "retention",
        sectionTitle: "相册孤儿文件清理",
        field: "orphans",
        label: "扫描与清理相册孤儿图片（存储审计）",
        help: "扫描未被数据库引用的残留图片文件并生成确认令牌安全清理，释放磁盘空间。",
        aliases: ["孤儿图片", "孤儿文件清理", "相册存储审计", "清理残留图片", "album.retention.orphans"],
        location: { next: "manage", tab: "output", outputTab: "materials", root: "#imageMaterialsWorkspace", selector: '[data-im-orphans-preview], [data-im-section="retention"]' },
      },
      {
        group: "appearance.surface",
        groupTitle: "外观与设置 · 提示与引导",
        section: "hints",
        sectionTitle: "新手交互导览",
        field: "appearance_onboarding_tour",
        label: "重新观看新手交互导览",
        help: "30 秒交互式高光引导，快速熟悉陪伴小屋、全局搜索与三层配置范围。",
        aliases: ["新手导览", "新手引导", "交互导览", "重看导览", "onboarding"],
        location: { next: "manage", tab: "appearance", root: "#appearanceWorkspace", selector: "[data-ap-start-tour], .ap-guidance-panel" },
      },
      {
        group: "appearance.surface",
        groupTitle: "外观与设置 · 左栏导航",
        section: "rail",
        sectionTitle: "自定义左侧导航栏",
        field: "appearance_rail_layout",
        label: "自定义左侧导航栏（隐藏条目与调整顺序）",
        help: "按账号自定义左侧导航栏的显示/隐藏与分组排序；被隐藏的页面仍可通过全局搜索直达。",
        aliases: ["左栏导航", "自定义导航栏", "隐藏导航项", "调整导航顺序", "railHidden", "railOrder"],
        location: { next: "manage", tab: "appearance", root: "#appearanceWorkspace", selector: ".ap-rail-panel, [data-ap-rail-reset]" },
      },
    ];
    return entries;
  }

  // Canonical field keys from the configuration registry. The page's editor
  // names predate those groups and remain accepted as search aliases.
  const registryGroups = Object.freeze({
    quota: "conversation.media_quota", image_review: "conversation.image_review",
    "image.output": "conversation.image_output", busy_gate: "conversation.busy_gate",
    reaction: "expression.reaction", budget: "model.budget", recall: "conversation.recall",
    web_understanding: "conversation.web", relay: "conversation.relay",
    life: "role.life", role_profile: "role.profile", relationship_profile: "relationship.profile",
    group_participation: "conversation.group_participation",
  });
  const MODEL_FIELDS = Object.freeze({
    provider: "主模型提供方", fallback: "备用模型提供方", prompt: "附加提示词",
    max_output_tokens: "输出上限", timeout_seconds: "请求超时", replacement_rules: "替换规则",
    fallback_on_refusal: "拒答替代", refusal_terms: "拒答匹配词", replacement_scope: "替换作用范围",
  });

  const layaConnectionFields = [
    ["astrbot_provider_id", "AstrBot 判断提供商", "AstrBot 判断提供商"],
    ["local_model_path", "本地检查点目录", "本地 Python 包"],
    ["request_format", "接口格式", "远程 HTTP 服务"],
    ["endpoint", "服务地址", "远程服务", ["网关地址", "SystemOne 服务地址", "Workers AI 地址", "Gemini Decision 服务地址"]],
    ["remote_model", "判断模型名", "远程服务"],
    ["api_key", "服务密钥", "远程服务", ["API Key"]],
    ["proxy", "代理地址", "远程服务"],
    ["timeout_seconds", "调用超时（秒）"],
  ];
  function dedicatedEditorEntries() {
    const decisionFields = [["turn_state", "判断是否说完"], ["action", "判断对话行为"], ["reply_intent", "判断回复意图"], ["reply_style", "判断表达风格"], ["reply_form", "判断回复形式"], ["segment_mode", "判断分段倾向"], ["tool_need", "判断能力需求"]];
    const displayDimensions = window.CompanionAppearancePage?.displayDimensions || [
      ["density","显示密度",[]], ["radius","圆角",[]], ["typeScale","字号",[]], ["motion","动效",[]],
    ];
    return [
    ...displayDimensions.map(([key,label,options,help]) => ({
      group:"appearance.page", groupTitle:"外观与设置", section:"layout", sectionTitle:"显示维度",
      field:"appearance_" + key, path:"appearance." + key, label, help,
      aliases:[key, ...options.map(([,name]) => name), ...(key === "motion" ? ["减少动效","减少动态效果"] : [])],
      location:{next:"manage",tab:"appearance",root:"#appearanceWorkspace",
        selector:`[data-ap-dim="${key}"][aria-pressed="true"]`},
    })),
    ...layaConnectionFields.map(([field, title, requirement, extra=[]]) => ({
      group:"models.laya", groupTitle:"模型与连接", section:"laya", sectionTitle:"决策模型",
      field, path:"laya."+field, label:"Laya "+title, aliases:[title,field,...extra],
      location:{next:"manage",tab:"models",modelsTab:"laya",root:"#modelWorkspace",
        selector:`[data-laya-field="${field}"]:enabled, [data-laya-field="mode"]:enabled`,
        readySelector:'[data-laya-field="mode"]:enabled',targetField:field,
        conditionalParentHint:requirement?`${title}仅在选择「${requirement}」时可用，本次跳转保留当前接入方式。`:""},
    })),
    ...decisionFields.map(([key,title,help]) => ({
      group:"decision.laya", groupTitle:"决策 · Laya 控制中心", section:"laya", sectionTitle:"核心 7 维分类开关",
      field:"decision_fields."+key, path:"laya.decision_fields."+key, label:`Laya 核心分类维度 · ${title}`, help:help||"选择此分类是否参与判断。", aliases:[title,key,`decision_fields.${key}`,"decision_fields","核心分类维度","Laya 分类开关","laya","jev","决策模型"],
      location:{next:"manage",tab:"decision",subtab:"laya",decisionView:"laya",root:"#layaControlCenter",
        selector:`[data-search-key="decision_fields.${key}"], [data-laya-adv-field="decision_fields.${key}"], [data-laya-collapsible="advanced_thresholds"], #layaControlCenter`},
    })),
    ];
  }

  const TASK_POLICY_LABELS = Object.freeze({
    reasoning_policies: "思考强度",
    streaming_policies: "流式传输",
  });
  function taskPolicyLocation(field, kind = "") {
    const parent = `model.${field}`;
    const path = kind ? `${parent}.${kind}` : parent;
    return {
      next: "manage", tab: "models", modelsTab: "fn", modelsSub: "cfg", root: "#modelWorkspace",
      selector: kind
        ? `[data-task-policy="${field}"][data-policy-task="${kind}"], [data-search-key="${parent}"]`
        : `[data-search-key="${path}"]`,
      targetField: path, conditionalParentHint: kind ? "此任务当前不可用，请核对本次运行的任务目录。" : "",
    };
  }

  function canonicalSettingPath(entry) {
    const group = entry?.group, field = entry?.field;
    if (!group || !field) return "";
    if (entry.path) return entry.path;
    if (group.startsWith("plugin_config.")) return field;
    if (group === "group_tool_budget") return `runtime.${field}`;
    if (group === "forward_intake") return `runtime.forward_${field}`;
    if (group === "private_access_installation" && field.startsWith("stranger_")) return `private_access.${field}`;
    if (group === "huawei.health" && ["health_enabled", "health_proactive_enabled"].includes(field)) {
      return `conversation.perception.${field}`;
    }
    if (field.includes(".") && group !== "proactive.contact") return field;
    return `${registryGroups[group] || group}.${field}`;
  }

  function cottageFieldLocation(item) {
    const { section, path, field } = item;
    if (section === "performance") {
      const profile = field === "profile";
      return { next: "manage", tab: "data", subtab: "tuning", root: "#tuningWorkspace",
        selector: profile ? "[data-tuning-profile][aria-checked=true], [data-tuning-profile]" : "[data-tuning-advanced-toggle]" };
    }
    if (section === "native_v2" && path === "native_v2.output.comfyui.idle_unload_seconds") {
      return { next: "manage", tab: "output", outputTab: "capabilities", root: "#outputLocalWorkspace",
        targetField: "comfyui.idle_unload_seconds", fieldAttr: "data-output-native-field",
        conditionalParentHint: "此项用于 ComfyUI 生图后端。请先核对当前后端。" };
    }
    if (["staging", "target", "multi_host"].includes(section)) {
      const legacy = section !== "multi_host";
      const key = item.template || path;
      const selector = key.endsWith(".personas") ? "#topology-roles"
        : key.endsWith(".group_targets") ? "#group-target-panel"
        : key.endsWith(".targets") ? "#topology-sessions"
        : field === "enabled" ? "#runtime-state" : "#profile";
      return { next: "manage", tab: "host", workspaceFocus: { workspace: "host", selector },
        bindingPath: path, legacy, template: item.template || "" };
    }
    if (section === "voice_reply" && field === "drift_bridge_mode") {
      return { next: "manage", tab: "expression", expressionModule: "expression-voice",
        root: "#voiceReplyPolicyWorkspace", selector: '[data-search-key="voice_reply.drift_bridge_mode"]' };
    }
    return pluginConfigLocation(item);
  }

  function catalogLocation(item) {
    const owned = item.config_view === "陪伴小屋";
    const location = owned ? cottageFieldLocation(item) : pluginConfigLocation(item);
    if (owned || !location) return location;
    if (location.cottageControl) return location;
    const hasDirectControl = Boolean(location.workspaceFocus || location.targetField || location.tuningField);
    const nativeOnly = item.template
      || (item.ui_surface === "host_config_only" && !hasDirectControl)
      || (!!location.hostConfigHint && !location.workspaceFocus && !location.targetField)
      || (item.section === "voice_reply" && !HOST_OPTION_VOICE_FIELDS.has(item.field) && !location.targetField)
      || (item.section === "model" && !hasDirectControl);
    return nativeOnly ? { ...location, template: item.template, nativeConfig: { plugin: "astrbot_plugin_private_companion", path: item.path } }
      : location;
  }

  function catalogEntries(catalog) {
    if (!catalog || typeof catalog !== "object") return [];
    const entries = [];

    /* 1. Backend-registered model tasks (merges with & extends static builtin tasks) */
    if (Array.isArray(catalog.model_tasks)) {
      for (const task of catalog.model_tasks) {
        if (!task?.kind) continue;
        const label = task.label || task.kind;
        entries.push({
          group: "models.task",
          groupTitle: "模型与连接",
          section: "fn",
          sectionTitle: task.group ? `功能模型 · ${task.group}` : "功能模型",
          field: task.kind,
          label: `${label}（模型路由）`,
          help: task.description || "V2 模型任务路由配置",
          aliases: [label, task.kind, `${label}模型`, `${label}备用模型`, ...(Array.isArray(task.aliases) ? task.aliases : [])],
          location: { next: "manage", tab: "models", modelsTab: "fn", modelsTask: task.kind, root: "#modelWorkspace" },
        });
      }
    }

    if (Array.isArray(catalog.system_prompts)) {
      for (const prompt of catalog.system_prompts) {
        const key = prompt?.key;
        if (typeof key !== "string" || !/^[a-z][a-z0-9_]*$/.test(key) || !prompt.label) continue;
        entries.push({
          group: "system.prompts",
          groupTitle: "系统提示词",
          section: prompt.group || "系统提示词",
          sectionTitle: prompt.group || "系统提示词",
          field: key,
          label: prompt.label,
          help: prompt.description || "",
          aliases: [key, `system.prompts.${key}`, `系统提示词 ${prompt.label}`,
            ...(Array.isArray(prompt.aliases) ? prompt.aliases : [])],
          location: {
            next: "manage", tab: "maintenance", subtab: "system-prompts", root: "#maintenanceWorkspace",
            selector: `[data-maint-view="system-prompts"]:not([hidden]) .maint-prompt-task[data-system-prompt="${key}"]`,
            systemPromptKey: key,
          },
        });
      }
    }

    /* 2. _conf_schema.json visible global plugin settings (all visible keys;
     *    model.provider_id & model.fallback_provider_id are already registered
     *    under host.workspace with identical field keys to avoid duplicate top rows). */
    const PLUGIN_CONFIG_EXTRA_ALIASES = {
      "trim_historical_reasoning": ["清理历史思考", "思考过程剥离", "reasoning", "reasoning_content", "省 Token"],
      "model.background_reasoning_policy": [
        "思考强度", "后台思考", "后台任务思考强度", "后台思考强度", "推理强度",
        "reasoning", "reasoning_policy", "background_reasoning_policy",
        "跟随模型提供商", "智能省流", "低思考省流", "关闭思考",
      ],
      "model.background_thinking_max_output_tokens": [
        "思考模型输出上限", "后台思考输出上限", "输出上限覆盖", "思考截断", "空回复",
        "thinking_output_cap", "background_thinking_max_output_tokens", "max_output_tokens",
      ],
      "model.fallback_provider_ids": ["多备选模型链", "备选模型列表", "全局多备用模型", "fallback_provider_ids"],
      "voice_reply.fallback_provider_ids": ["多TTS故障转移", "TTS故障转移", "语音备用链", "语音失败备用", "TTS容灾", "备用语音切换"],
      "voice_reply.zh_fallback_provider_ids": ["中文TTS故障转移", "中文语音备用链", "中文多TTS容灾", "中文语音失败备用"],
      "voice_reply.ja_fallback_provider_ids": ["日语TTS故障转移", "日语语音备用链", "日语多TTS容灾", "日语语音失败备用"],
      "voice_reply.en_fallback_provider_ids": ["英语TTS故障转移", "英语语音备用链", "英语多TTS容灾", "英语语音失败备用", "英文语音备用链"],
      "dsh_tasks.enabled": ["DSH 桥接", "DSH 任务桥接", "DSH 开关"],
      "dsh_tasks.endpoint_path": ["DSH endpoint.json", "DSH 桥接地址"],
      "dsh_tasks.summary_provider_id": ["DSH 摘要模型", "DSH 前置摘要模型"],
      "dsh_tasks.poll_seconds": ["DSH 轮询间隔", "DSH 检查间隔"],
      "service_balance.url": ["NewAPI 地址", "余额接口地址", "余额服务地址", "NewAPI"],
      "service_balance.api_key": ["余额令牌", "余额管理令牌", "NewAPI 令牌", "NewAPI API Key"],
      "service_balance.advanced_enabled": ["高级余额模式", "余额高级模式", "自定义余额脚本模式"],
      "service_balance.advanced_script": ["余额脚本", "高级余额脚本", "余额提取脚本", "高级脚本", "自定义余额脚本"],
      "storage.retention_days": ["备份保留天数", "保留天数", "备份天数"],
      "storage.retention_count": ["备份保留份数", "保留份数", "备份数量"],
      "weather.credential": ["和风天气 API Key", "天气 API Key", "天气密钥"],
      "weather.jwt_private_key": ["和风天气私钥", "和风 JWT 私钥", "天气私钥"],
      "qq_emoji_react.max_per_turn": ["贴表情", "表情上限", "单轮表情上限", "每轮贴表情", "无限贴表情", "不限制贴表情", "贴满表情", "qq_emoji_react"],
      "qq_emoji_react.max_per_message": ["贴表情", "表情上限", "单条消息表情上限", "单消息表情数", "65001", "20个表情", "qq_emoji_react"],
      "qq_emoji_react.max_messages_per_turn": ["贴表情", "跨消息贴表情", "批量贴表情", "近期消息贴表情", "qq_emoji_react"],
      "qq_emoji_react.group_rate_limit_per_min": ["贴表情", "表情限频", "贴表情限频", "每分钟表情上限", "贴表情防风控", "关闭限频", "qq_emoji_react"],
      "qq_emoji_react.pacing_min_ms": ["贴表情", "连贴间隔", "连贴最小间隔", "贴表情节奏", "点击间隔", "贴表情抖动", "qq_emoji_react"],
      "qq_emoji_react.pacing_max_ms": ["贴表情", "连贴间隔", "连贴最大间隔", "贴表情节奏", "点击间隔", "贴表情抖动", "qq_emoji_react"],
      "qq_emoji_react.allow_private": ["贴表情", "私聊贴表情", "私聊气泡表情", "私聊表情开关", "ActionFailed", "qq_emoji_react"],
      "qq_pre_reply_reaction.picker_mode": [
        "QQ 消息气泡贴回应", "QQ 贴表情", "回复前贴表情", "动态选表情", "混合选表情",
        "向量选表情", "hybrid", "embedding", "laya_only", "laya", "jev", "决策模型",
      ],
      "qq_pre_reply_reaction.semantics_mode": [
        "QQ 贴回应语义模式", "处理中提示", "情感保留", "processing_ack", "emotional_keep",
        "laya", "jev", "决策模型",
      ],
      "qq_pre_reply_reaction.turn_note_enabled": [
        "贴表情回传提示", "主模型表情感知", "turn_note_enabled", "laya", "jev",
      ],
      "runtime.group_max_tool_steps": ["群聊工具步数上限", "群聊单轮工具步数", "群聊步数上限", "工具步数限制", "群聊工具上限", "group_max_tool_steps"],
      "runtime.post_reply_sticker_enabled": ["回复后表情", "回复后表情补片", "群聊回复后表情", "零额外轮次表情", "表情补片", "post_reply_sticker_enabled"],
      "runtime.tool_result_compaction_preset": ["保守无损", "conservative_lossless", "工具结果折叠预设", "无损折叠", "tool_result_compaction_preset"],
      "runtime.group_tool_discovery_enabled": ["按需加载工具", "延迟工具发现", "延迟工具检索", "group_tool_discovery_enabled"],
    };
    const configuration = [catalog.plugin_config, catalog.cottage_config].filter(Array.isArray).flat();
    if (configuration.length) {
      for (const item of configuration) {
        if (!item?.path) continue;
        if (item.path === "model.provider_id" || item.path === "model.fallback_provider_id") continue;
        const extraAliases = PLUGIN_CONFIG_EXTRA_ALIASES[item.path] || [];
        const catalogAliases = Array.isArray(item.aliases) ? item.aliases : [];
        const aliases = [...new Set([item.path, item.field, item.description, ...extraAliases, ...catalogAliases].filter(Boolean))];
        entries.push({
          group: `plugin_config.${item.section || "global"}`,
          groupTitle: "插件全局配置",
          section: item.section || "global",
          sectionTitle: item.section_title || item.section || "全局设置",
          field: item.path,
          label: item.label || item.description || item.path,
          help: item.hint || item.section_hint || "插件全局配置项（AstrBot 插件配置 / 陪伴小屋联动）",
          aliases,
          ...(item.type === "bool" && typeof item.current_value === "boolean" ? { currentValue: item.current_value } : {}),
          location: pluginConfigLocation(item),
        });
      }
    }

    /* 2b. Backend performance_tuning catalog (single source of truth when connected). */
    if (Array.isArray(catalog.performance_tuning)) {
      for (const item of catalog.performance_tuning) {
        if (!item?.key) continue;
        const isStorage = item.target === "storage";
        const isProfile = item.key === "performance_tuning_profile";
        const aliases = [
          ...(Array.isArray(item.aliases) ? item.aliases : []),
          ...(isProfile ? ["极简", "极简网页模式", "极简模式"] : []),
          item.key,
        ].filter(Boolean);
        entries.push({
          group: isStorage ? "storage.page" : "tuning.page",
          groupTitle: isStorage ? "资料与维护" : "性能调优",
          section: isStorage ? "storage" : "tuning",
          sectionTitle: isStorage ? "数据库体检与瘦身" : (isProfile ? "性能调优" : "性能高级微调"),
          field: item.key,
          label: item.label || item.key,
          help: item.hint || "",
          aliases,
          location: isStorage
            ? { next: "manage", tab: "data", subtab: "storage", root: "#storageWorkspace", selector: "[data-db-health-card]" }
            : isProfile
              ? { next: "manage", tab: "data", subtab: "tuning", root: "#tuningWorkspace", selector: "[data-tuning-profiles]" }
              : { next: "manage", tab: "data", subtab: "tuning", root: "#tuningWorkspace", tuningField: item.key, selector: `[data-tuning-field="${item.key}"]` },
        });
      }
    }

    /* 3. Native extension schemas (live / reality / together) */
    const NATIVE_EXT_EXTRA_ALIASES = {
      "reality.mobile.public_base_url": ["局域网直连", "手机访问地址", "手机连不上", "手机外部访问地址", "固定外部地址", "Tailscale"],
      "reality.mobile.pairing_token": ["配对令牌", "手动配对令牌", "轮换配对令牌", "扫码配对", "手机配对"],
      "reality.mobile.host": ["移动端网关监听地址", "手机连不上", "局域网监听"],
      "reality.mobile.screen_upload_enabled": ["手机画面上报", "移动端画面", "屏幕上报"],
      "reality.mobile.activity_enabled": ["前台应用摘要", "手机活动状态"],
      "together.speech.stt_mode": ["语音转文字", "听写", "识别我说话", "STT 模式"],
      "together.speech.stt_provider_id": ["语音转文字服务", "语音识别服务", "听写引擎", "STT 提供方", "AstrBot STT Provider"],
      "together.speech.realtime_duplex_enabled": ["全双工", "随时打断", "边听边说"],
      "together.speech.duck_video_volume": ["说话时压低电影声音", "避让降音"],
      "live.obs_enabled": ["推流开播", "OBS 联动", "直播推流"],
      "live.soullink_enabled": ["皮套", "虚拟形象", "嘴型对口型", "SoulLink"],
      "live.bili_live_enabled": ["B站直播", "醒目留言", "打赏感谢", "弹幕互动"],
    };
    if (Array.isArray(catalog.native_extensions)) {
      for (const ext of catalog.native_extensions) {
        if (!ext?.id || !Array.isArray(ext.items)) continue;
        const extName = ext.name || ext.id;
        for (const item of ext.items) {
          if (!item?.path) continue;
          const isRealityMobile = ext.id === "reality" && String(item.path).startsWith("mobile.");
          const location = isRealityMobile
            ? {
                next: "manage",
                tab: "mobile",
                nativeExtension: { id: "reality", field: item.path, inline: true },
              }
            : {
                next: "manage",
                tab: "all",
                nativeExtension: { id: ext.id, field: item.path, inline: false },
              };
          const extExtraAliases = NATIVE_EXT_EXTRA_ALIASES[`${ext.id}.${item.path}`] || [];
          const catalogAliases = Array.isArray(item.aliases) ? item.aliases : [];
          entries.push({
            group: `native_ext.${ext.id}`,
            groupTitle: `原生扩展 · ${extName}`,
            section: item.group || "general",
            sectionTitle: item.group_title || extName,
            field: item.path,
            label: item.label || item.path,
            help: item.hint || `${extName}扩展设置项`,
            aliases: [...new Set([extName, ext.id, `${ext.id}.${item.path}`, item.group_title, ...catalogAliases, ...extExtraAliases].filter(Boolean))],
            location,
          });
        }
      }
    }

    /* 4. Built-in Agent Skills discovered from skills/<name>/SKILL.md */
    if (Array.isArray(catalog.builtin_skills)) {
      for (const skill of catalog.builtin_skills) {
        if (!skill?.id) continue;
        entries.push({
          group: "setup.guide",
          groupTitle: "开始使用",
          section: "builtin_skill",
          sectionTitle: "内置部署技能（Skill）",
          field: `builtin_skill.${skill.id}`,
          label: skill.label || `内置部署技能（${skill.id}）`,
          help: skill.description || "插件内置 Agent Skill 部署与配置指南。",
          aliases: [
            "skill", "skills", "技能", "内置技能", "agent skill", "companion-deployment",
            ...(Array.isArray(skill.aliases) ? skill.aliases : []),
            skill.relative_path,
          ].filter(Boolean),
          location: { next: "manage", tab: "setup", root: "#setupGuideHost" },
        });
      }
    }

    /* 5. Backend Laya Control Center catalog (covers switches & thresholds when standalone) */
    if (Array.isArray(catalog.laya_controls)) {
      const SUBSCENE_CTX_KEYS = new Set([
        "laya.decision_debounce_context_messages",
        "laya.decision_proactive_context_messages",
        "laya.decision_background_context_messages",
      ]);
      for (const item of catalog.laya_controls) {
        if (!item?.key || !item?.group) continue;
        if (item.group === "conversation.presentation" && typeof window !== "undefined" && window.CompanionReplyPage) {
          continue;
        }
        const key = String(item.key);
        if (item.group === "models.tab") {
          const engineField = key.startsWith("laya_") ? key : `laya_${key}`;
          entries.push({
            group: "models.tab",
            groupTitle: "模型与连接",
            section: item.section || "laya",
            sectionTitle: "Laya 判断（引擎机房）",
            field: engineField,
            path: `laya.${key}`,
            label: item.label || key,
            help: item.hint || "",
            aliases: Array.isArray(item.aliases) ? [...item.aliases] : [],
            location: {
              next: "manage",
              tab: "models",
              modelsTab: "laya",
              root: "#modelWorkspace",
              selector: `[data-laya-field="${key}"], #modelWorkspace`,
            },
          });
          continue;
        }
        const location = item.group === "conversation.presentation"
          ? { next: "manage", tab: "decision", decisionView: "tempo", root: "#decisionReplyWorkspace", targetField: key }
          : item.group === "decision.harassment"
            ? {
                next: "manage",
                tab: "decision",
                subtab: "guard",
                decisionView: "guard",
                root: "#decisionWorkspace",
                guardTab: item.section || "detect",
                targetField: key,
                scopeRequirement: "private",
                scopeHint: "防骚扰设置由所有私聊共用，请切换到私聊窗口后编辑。",
              }
            : typeof item.selector === "string" && item.selector.trim()
              ? { next: "manage", tab: "decision", subtab: "laya", decisionView: "laya", root: "#layaControlCenter", selector: item.selector.trim() }
              : key === "judge_enabled"
                ? { next: "manage", tab: "decision", subtab: "laya", decisionView: "laya", root: "#layaControlCenter", selector: '[data-search-key="judge_enabled"], [data-laya-hub-row="judge_enabled"], #layaControlCenter' }
                : key === "harassment.judge_threshold"
                  ? { next: "manage", tab: "decision", subtab: "laya", decisionView: "laya", root: "#layaControlCenter", selector: '[data-search-key="harassment.judge_threshold"], [data-laya-adv-field="harassment.judge_threshold"], [data-laya-collapsible="advanced_thresholds"], #layaControlCenter' }
                  : SUBSCENE_CTX_KEYS.has(key)
                    ? { next: "manage", tab: "decision", subtab: "laya", decisionView: "laya", root: "#layaControlCenter", selector: `[data-search-key="${key}"], [data-laya-adv-field="${key}"], [data-laya-collapsible="subscene_context"], [data-laya-collapsible="advanced_thresholds"], #layaControlCenter` }
                    : { next: "manage", tab: "decision", subtab: "laya", decisionView: "laya", root: "#layaControlCenter", selector: `[data-search-key="${key}"], [data-laya-hub-row="${key}"], [data-laya-adv-field="${key}"], [data-laya-collapsible="advanced_thresholds"], #layaControlCenter` };
        const canonicalPath = key.startsWith("laya.")
          ? key
          : key === "followup_confidence_threshold"
            ? "laya.followup_confidence_threshold"
            : key.startsWith("decision_fields.")
              ? `laya.${key}`
              : undefined;
        entries.push({
          group: item.group,
          groupTitle: item.group === "decision.harassment" ? "决策 · 防骚扰" : "决策 · Laya 控制中心",
          section: item.section || "laya",
          sectionTitle: item.group === "decision.harassment" ? "防骚扰边界语义分诊" : "Laya 决策控制中心",
          field: key,
          ...(canonicalPath ? { path: canonicalPath } : {}),
          label: item.label || key,
          help: item.hint || "",
          aliases: Array.isArray(item.aliases) ? [...item.aliases] : [],
          location,
        });
      }
    }

    return entries;
  }

  function setCatalog(catalog, source = "live") {
    backendCatalog = catalog && typeof catalog === "object" ? catalog : null;
    catalogSource = backendCatalog ? (source === "static" ? "static" : "live") : "none";
    notifyRegistryChange();
  }

  function collectSettings() {
    const out = [];
    const seen = new Set();
    const pushDedup = list => {
      for (const item of list) {
        if (!item || typeof item !== "object") continue;
        const key = `${item.group || ""}|${item.section || ""}|${item.field || ""}`;
        if (seen.has(key)) continue;
        seen.add(key);
        out.push(item);
      }
    };
    for (const [, fn] of registrySources) {
      try {
        const items = fn();
        if (Array.isArray(items)) pushDedup(items);
      } catch (_) {
        /* isolate individual source failures */
      }
    }
    if (backendCatalog) {
      pushDedup(catalogEntries(backendCatalog));
    }
    return out;
  }

  /* Register built-in surfaces immediately so offline/pre-fetch search still covers all 7 surfaces. */
  registerSource("builtin.surfaces", builtinSurfaceEntries);

  const CompanionSearchEngine = {
    normalize,
    tokenize,
    cjkNgrams,
    toPinyin,
    matchPinyinMeta,
    SYNONYM_GROUPS,
    expandAliases,
    editDistanceAtMostOne,
    fuzzyWindowMatch,
    orderedSubsequenceScore,
    prepare,
    parseQuery,
    scoreEntry,
    search,
    highlight,
    escapeHTML,
    escapePattern,
  };

  const CompanionSearchRegistry = {
    register: registerSource,
    unregister: unregisterSource,
    listSources: () => [...registrySources.keys()],
    onChange: onRegistryChange,
    setCatalog,
    getCatalog: () => backendCatalog,
    getCatalogSource: () => catalogSource,
    collectSettings,
    canonicalSettingPath,
    pluginConfigLocation,
    pluginConfigCanonicalOwner,
    BUILTIN_MODEL_TASKS,
  };

  window.CompanionSearchEngine = CompanionSearchEngine;
  window.CompanionSearchRegistry = CompanionSearchRegistry;
})();
