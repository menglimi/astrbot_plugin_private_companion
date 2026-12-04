# Breeze TTS 表演指令支持：事实、依据与边界

本文只记录可复核的事实、实现取舍与已知风险。改动全部发生在插件仓库内：AstrBot 内核文件不改，
Breeze 适配器由插件在运行时按需注册（宿主已有同名类型时跳过）。

## 1. 已确证事实

### 1.1 宿主侧 Breeze Provider：官方主线没有，本 PR 自带一个受控适配器

* 官方 AstrBot 主线（master，2026-12-04 核对 GitHub 上的 Provider 源码目录：54 个 source，无 Breeze）里没有该适配器，
  类型字符串 `breezeblue_tts_api` 不在官方 Provider 类型表中。因此「用户已经装了 Breeze Provider」
  **不能当作前提**：只按类型判定注入，对绝大多数用户是空转。
* 本 PR 因此在插件侧提供一个最小适配器 `astrbot_host/breeze_provider.py`：
  * 类型名沿用 `breezeblue_tts_api`，配置键名沿用同一套（与社区/自建适配器保持互操作）；
  * 仅在宿主尚未注册同名类型时注册——官方注册接口对重复类型直接抛 `ValueError`，所以注册前先查类型表；
    注册失败只记一条日志，不影响插件加载；
  * 同时把模板注入「模型与语音服务 → 新建连接」的类型下拉与创建校验，否则插件自己的创建接口会以
    `unsupported TTS provider type` 拒绝；
  * 宿主已由第三方适配器提供同名类型时**不覆盖**，此时行为与「只做 instructions 注入」完全一致。

适配器实现的协议（据 Breeze 官方 API 文档与公开适配器行为整理，本仓库实现按此编写）：

| 事实 | 值 |
|---|---|
| 合成端点 | `POST {api_base}/text-to-speech/{voice_id}?output_format={format}` |
| 鉴权 | 请求头 `xi-api-key: {api_key}` |
| 请求体字段 | `text`、`model_id`、`language_code`、`instructions`（为空则**不发**该键）、`voice_settings`（仅在用户显式配置过云端控制参数时出现） |
| 响应 | 200 + 裸音频字节，落盘成一次性临时音频文件返回路径；非 200 视为失败 |
| 一次性音频文件 | 优先写在宿主临时目录，文件名前缀 `breeze_tts_`，已纳入 `voice._read_audio` 的一次性文件清理白名单（宿主读完即删），进程内另挂 60 秒兜底删除；只有取不到宿主目录时才退回系统临时目录 |
| 默认 `api_base` | `https://api.breeze.blue/v1`，仅去掉尾部斜杠；**留空属于配置错误**（会拼出缺主机的 URL） |
| 自检端点 | `GET {api_base}/models` |
| 模型默认值 | `breeze-tts-2` |
| 输出格式 | 限定 `wav`（默认）、`mp3`、`ogg`、`flac` 四种；其余格式不承诺可用。音频格式由 `output_format` 决定并由适配器原样落盘，不做 PCM 假设 |
| 线上 / 本地 | 云端与本地 MLX 封装共用同一 JSON 端点与字段（只有 `api_base` 不同）；本地官方开源仓库实现走 multipart，见 §9 |

> 上表的合成端点与 JSON 请求体是**云端契约**（也是mlx 社区版本地服务的契约）。
> 本地引擎另有官方开源仓库实现，路由/传输/响应都不同：适配器对本地地址做一次能力探测后
> 自动分流，用户仍然只选「Breeze TTS(Local)」一个模板，不需要手选实现（见 §9）。

三套实现的**采样参数并不通用**（本地两个入口：官方开源仓库 `POST /v1/audio/speech` multipart、mlx 社区版 `POST /v1/text-to-speech/{id}` JSON；均无鉴权，后者忽略 `voice_id`/`model`/`language_code`）：

| 参数 | 云端 API | 官方开源仓库 | mlx 社区版 |
|---|---|---|---|
| `seed` | ✗（API 无该字段） | ✅ Form 默认 42 | ✅ 缺省按文本派生 |
| `temperature` | ✗ | ✗ | ✅ 默认 0.9 |
| 引导强度 | ✅ `voice_settings.guidance_scale`（1–10，默认 1.0） | ✅ `cfg_scale`（默认 1.0，1.0=关 CFG，只校验 >0，内部转 guidance_scale） | ✅ `cfg_scale`（显式给原样用；缺省且带 instruction 时兜底 2.0） |
| `speed` | ✅ `voice_settings.speed`（0.5–2） | ✗（忽略） | ✗（本地模板已移除） |
| `volume`、`use_speaker_boost` | ✅ 仅 `voice_settings` | ✗ | ✗ |
| `temperature` / `top_p` / `top_k` / `max_tokens` | ✗ | ✗（不读） | ✅（默认 0.9 / 1.0 / 50） |
| `ref_audio` + `ref_text` | ✗ | ✅ 文件上传，必须成对 | ✅ 路径字符串 |

发送策略：**只发用户显式配置过的键**（等于模板默认空值就不发），并按 `api_base` 判定形态（回环/私网=本地，其余=云端），两套参数互不串台。云端控制参数**整包嵌进 `voice_settings`**，平铺到请求体顶层会被服务端 422 拒绝（`additionalProperties:false`）；一个都没配置时请求体里没有 `voice_settings` 键。本地实现（无论官方开源仓库还是 MLX 封装）对未知键**静默忽略**，所以「没报错」不构成支持证据，只能按形态过滤。本地形态不强制 API Key 与音色 ID；云端形态仍强制。

结论：**云端与本地 MLX 封装共用同一 JSON 端点，但参数集合不同；本地官方开源仓库走 multipart 另一套字段（见 §9）。**
`instructions`（逐轮 `<pc_instr>` 的唯一来源）与文本内联标签两条通路都由适配器原样发出，适配器不做标签过滤。

云端 `POST /v1/text-to-speech/{voice_id}` 的请求体受 `additionalProperties:false` 约束，只允许 `text`、`model_id`、`language_code`、`instructions`、`voice_settings`：

```json
{
  "text": "……",
  "model_id": "breeze-tts-2",
  "language_code": "zh",
  "instructions": "……",
  "voice_settings": {
    "guidance_scale": 3,
    "speed": 1.0,
    "volume": 1.0,
    "use_speaker_boost": true
  }
}
```

`instructions` 仅在有逐轮 `<pc_instr>` 时出现；`voice_settings` 仅在用户显式配置过云端控制参数时出现，里面只放配置过的键。

### 1.2 Breeze 的标签与表演指令语义（官方文档）

| 事实 | 来源 |
|---|---|
| `instructions` 回答「整段怎么演」：情境、意图、情绪强度、节奏与重音、身体与嗓音状态；建议 1000 字符内 | https://docs.breezeblue.ai/guides/voice-instruction-prompting.md |
| 声音标签回答「某个位置发生什么非语言事件」，内联写在 `text` 里，不是独立字段 | https://docs.breezeblue.ai/guides/audio-tags.md |
| 英文用圆括号 `(sighs)`；其余语言一律方括号 `[叹气]`；必须逐字照抄，不要自行翻译或混用两种写法 | https://docs.breezeblue.ai/guides/audio-tags.md 、https://breezeblue.ai/zh/blog/pair-voice-direction-with-audio-tags |
| 同 34 个共享声音事件跨 51 种语言（逐语言对照表见官方文档） | https://docs.breezeblue.ai/guides/audio-tags.md |
| 标签本身不决定情绪，「整段都该耳语/紧张」这类整体表演应写进 `instructions`，标签只标局部事件（**旁证**：中文博客，正文抓取被截断，只作写法倾向参考） | https://breezeblue.ai/zh/blog/pair-voice-direction-with-audio-tags |
| 标签过多会让表演显得机械（同上，旁证） | 同上 |
| `guidance_scale`（云端）与 `instructions` 是不同旋钮；`use_speaker_boost` 在 `instructions` 非空且 `guidance_scale > 1` 时被忽略。本地官方开源仓库实现另有 `cfg_scale`（默认 1.0=关 CFG），语义见 §1.1、§9 | https://docs.breezeblue.ai/guides/text-to-speech.md |

官方声明这 34 个事件在 51 种语言间共享，并给出逐语言对照表（本轮只逐字核对了简体中文表）：

| 类别 | 简体中文写法 |
|---|---|
| 笑 | `[笑]` `[轻笑]` `[咯咯笑]` |
| 哭与痛 | `[哭声]` `[抽泣]` `[呜咽]` `[呻吟]` `[哀号]` |
| 呼吸 | `[叹气]` `[惊呼]` `[吸气]` `[呼气]` `[喘息]` |
| 发声方式 | `[耳语]` `[喊叫]` `[惨叫]` `[唱歌]` `[哼歌]` `[结巴]` `[停顿]` |
| 喉音与鼻音 | `[清嗓]` `[咳嗽]` `[吸鼻子]` |
| 口部声 | `[咂嘴]` `[啧嘴]` |
| 身体反射 | `[打哈欠]` `[打喷嚏]` `[打嗝]` `[打饱嗝]` `[吞咽]` `[干呕]` |
| 反应声 | `[闷哼]` `[冷笑]` `[哼鼻子]` |

本实现授权**全部 34 个**：模板按官方 8 类分组写出简体中文写法（约 180 字，长度可控），
避免模型只能用一小撮标签、遇到其它真实事件时自造词。不自造词、不改动词里的字、不跨语种混用
（写错或自造的词会被当作普通正文念出来）；日常对话建议优先用笑、呼吸、耳语、停顿这类轻标签，
惨叫/喊叫/干呕这类强标签只在事件真的发生时用。

## 2. 实现设计

| 点 | 做法 | 位置 |
|---|---|---|
| 能力判定 | `is_breeze(provider_type)` 只认 `breezeblue_tts_api`；线上/本地不区分（1.1 已确证同一类型）。Breeze 没有 FishAudio `drama-3` 那样的模型前置条件，因此不按 model 收窄 | `astrbot_host/breeze_audio.py:15-18` |
| 方向模板 | `BREEZE_DIRECTION` 静态文本，按「硬格式→位置→分段→写法→禁止→正例」分条，硬格式放在块首：每轮必须先写一行 `<pc_instr>…</pc_instr>`，再照本轮语音规则与分段设置写 `<pc_tts>…</pc_tts>`（可多块，每块成对闭合；数量与分段方式不在此额外限制）；`<pc_instr>` 写在所有 `<pc_tts>` 之前、标签外单独一行（换行后接第一段 `<pc_tts>台词…</pc_tts>`，不能写在 `<pc_tts>` 内、整轮只写一条）；说明与台词同语言、最多两三句、总长 20~80 字，开头一小句锚定声线、中间从情境/意图/情绪与强度/节奏与重音/身体与发声状态里挑两三类，禁止复述风格说明、罗列分点、编造台词、承诺精确时间、自相矛盾、改身份音色、写音高升降方向；整轮只写一次，系统广播到每个分段，空体不算说明。之后授权官方 34 个简体中文标签全集（8 类分组：笑/哭与痛/呼吸/发声方式/喉音与鼻音/口部声/身体反射/反应声；位置、逐字照抄、不自造词、不改字、禁 `<笑>` 与 `（笑）` 写法、非简体中文不加标签、行为事件才写、轻标签优先、每段可没有/可多个/可连用） | `companion_v2/system_prompts/catalog.py` 的 `BREEZE_DIRECTION` |
| 逐轮 instructions 注入 | 朗读原文里的 `<pc_instr>…</pc_instr>` 在 render 内提取并从文本剥离，再由 `_provider_with_overrides` 写进候选 provider 的 `breezeblue-tts-instructions`（该键的**唯一内容**：先 strip、再截到 1000 字符，不与任何静态值拼接；旧配置里残留的同名键被当 legacy 忽略）；只在 `is_breeze` 时注入，非 Breeze 连副本都不造；空体剥掉但不产生说明，未闭合的开标签从开标签吞到文本末尾；当轮指令从整轮文本提取一次并广播到每个分段 | `astrbot_host/voice.py`（`_provider_with_overrides`、`_replay_note_for_payload`）、`astrbot_host/core_reply_voice.py`（`observe_core_voice_response`、`_remember_turn_instructions`、`_turn_instructions`、`_render_chunk`） |
| 可覆盖条目 | `voice_breeze` 注册为「语音规则」组的可覆盖系统提示条目，管理页可编辑，但该条目 `can_disable=False`（只能改，不能停用）。运行时**尚未接线 overrides**：`astrbot_host/multi_session.py:1679` 与 `:1637-1638` 调用 `provider_direction` 时未传 `overrides`，管理页里的编辑值暂时不会进入注入文本（与 FishAudio 现状一致） | `companion_v2/system_prompts/catalog.py` 的 `voice_breeze` 条目 |
| 派发 | 复用既有 `_direction_for` 形态新增 `breeze` 分支：强制档只在 Breeze 引擎开口，`auto` 档在 fish→index 之后追加 Breeze 判定，异常仍由既有的 `provider_direction` 整段吞掉 | `astrbot_host/fish_audio.py:99-124` |
| 路由诊断 | `tts_route` 在既有 `drama_3_directions` 旁新增 `breeze_directions` 布尔（判定 `is_breeze(provider_type)`，Breeze 无模型前置条件）；未解析到 Provider 时两者都为 `false`，既有 `drama_3_directions` 的键与语义不变 | `astrbot_host/core_reply_perception.py:774-781` |
| 配置档位 | `direction_mode` 枚举增加 `breeze`，默认仍是 `auto` | `_conf_schema.json:600-612` |
| 策略白名单 | `VoiceReplyPolicy.__post_init__` 同步放行 `breeze`，否则配置读不出来 | `companion_v2/conversation/voice_reply.py` 的 `direction_mode` 白名单 |
| 前端下拉 | `voice_direction_mode` 增加 `breeze: "Breeze"` | `pages/陪伴小屋/reply-page.js:41` |
| 提示词预览/清点 | 预览场景与提示词清点表登记新条目，避免管理页预览缺块 | `companion_v2/system_prompts/preview.py:274`、`tools/build_prompt_inventory.py:131-133` |
| 朗读侧不剥标签 | `<pc_tts>` 内的 34 个官方中文标签必须**原样送到引擎**：官方语义下标签被删就没有对应非语言声音（见 §1.2）。因此朗读文本路径**不做**方括号标签过滤，只把整块 `<pc_instr>` 剥掉；`voice_markup.strip_breeze_cues` 保留为最小剥除原语，只供正文侧与单测使用 | `astrbot_host/voice.py:733-770` |
| 可见正文清洗门控 | 本轮真实 Provider 由 `provider_is_breeze()` 判定（与 `provider_direction` 同源解析：显式 provider_id 优先，否则会话当前 TTS，`get_using_tts_provider_async`），结果随 prepared 传给外发阶段；只有为真时，才对最终外发 chain 的 Plain 文本用 `BREEZE_BODY_CUES` 清方括号标签（`strip_breeze_body_cues`，代码段保持原样）。其它引擎 / 无语音：整段逻辑不执行，字节级不变 | `astrbot_host/fish_audio.py:151-176`、`astrbot_host/multi_session.py:1680-1683`、`astrbot_host/core_reply_segmentation.py:194-201,259-266` |

### 2.1 逐轮 `instructions` 的注入通路

结论：**逐轮表演说明已接线，载体是模型写在整轮最前面、所有 `<pc_tts>` 之外的 `<pc_instr>…</pc_instr>`，由插件在合成前提取成 `instructions`。**
与 FishAudio 的差别只是载体：FishAudio 把表演标记直接写在朗读文本里（`<soft>`/`<whisper>` 等），
Breeze 的标记语言里没有这些整段参数，所以用一对只给引擎看、不朗读也不显示的 `<pc_instr>` 标签承载，
靠标签名与 34 个非语言标签（`[笑]`、`[叹气]`…）区分，不依赖方括号前缀。

* **产出物**：见 §2 表「方向模板」行与 `companion_v2/system_prompts/catalog.py` 的 `BREEZE_DIRECTION`；本条只记通路。
* **可见/朗读两侧剥离**：`voice_markup` 把 `<pc_instr>` 当控制标记——
  `extract_pc_instructions()` 按出现顺序取说明（空白折叠、跳过空体、整组累计截到 1000 字符）；
  真实模型常把说明写成块内第一项，紧贴 `<pc_tts>` 开标签、中间只隔空白的写法也当整轮说明收
  （块内中段/尾部仍只剥不取），
  `strip_pc_instructions()` 先删配对标记，再删未闭合的开标签（从开标签吞到文本末尾，不把说明漏成正文）；
  说明体允许折行；ASCII、全角、HTML 实体三种标签写法用同一套正则；它已并入 `visible_speech()`、
  `strip_performance_controls()`、`strip_breeze_cues()` 与 `slice_speech()`（切片时零宽），
  所以聊天正文与朗读文本都不显示、不念出，长句切块也不会把标签切进朗读片段。
  34 个标签与 `[pause]` 等旧方括号清洗不受影响：`[笑]`、`第[一]章` 等原样保留。
  这条剥离在共享的正文/朗读清洗路径里，因此**任何** Provider 的文本只要出现 `<pc_instr>` 都会被当控制标记；
  非 Breeze 方向档不要求模型写它，普通文本逐字节不变。
* **历史侧也已堵住**：上一轮 assistant 原文（包括把说明写进 `<pc_tts>` 的坏写法）会作为下一轮的 few-shot，
  `astrbot_host/core_reply_history_guard.py` 在请求前把 assistant 文本里的 `<pc_instr>` 归一化：
  可识别的说明提到 `<pc_tts>` 之前单独一行（保留成正例，不把示范删空）、块内中段/尾部与未闭合的丢弃，
  `<pc_tts>` 保留，代码块与 user/tool 消息不动；`BREEZE_DIRECTION` 的正例同时改成真实两行
  （说明一行、<pc_tts> 下一行），不再有单行占位写法诱导模型照抄。
* **注入点**：朗读原文在 `NativeVoiceReply.render()` 里经 `_replay_note_for_payload()` 提取指令并从文本剥离，
  再交给已有的 `_provider_with_overrides()`（唯一调用点，可选 `instructions` 参数）。该函数只在
  `is_breeze(provider_config["type"])` 时把本轮说明 strip 后截到 1000 字符、写成候选 Provider
  `breezeblue-tts-instructions` 的**唯一内容**（不与任何用户静态值拼接；旧配置里残留的同名键
  被当 legacy 忽略）；非 Breeze Provider 不注入任何字段，也不额外构造副本。没有说明时该键为空、
  适配器不发。不改内核、不改 `get_audio` 签名。若本轮没有说明且 Provider 的高级参数打开了
  「兜底表演指令」开关（默认关），适配器用内置 `BREEZE_FALLBACK_INSTRUCTION` 补一条；模型写了以模型为准。
* **清洗与提取的顺序（关键）**：`observe_core_voice_response()`（LLM 响应钩子）会先原地把
  `response.result_chain.chain` 换成剥掉 `<pc_tts>` / `<pc_instr>` 的可见文本，而
  `_turn_instructions()` 在其之后才读同一条链。因此 observe 在清洗前把原始文本里的说明抓下来
  缓存到回复上下文（`TURN_INSTRUCTIONS_KEY` = `_voice_turn_instructions`，整轮第一条），
  `_turn_instructions()` 优先读缓存、缓存缺失才回退旧路径；否则新语法同样会被清洗吞掉。测试按真实顺序覆盖。
* **为什么这个产物是必要的**：`provider_direction` 只返回固定方向模板，插件原本没有任何
  「逐轮表演文本」；`<pc_instr>` 内联说明让它只多一条只给引擎看的短标记，不新增用户配置项，
  也不改 FishAudio / IndexTTS2 的文本格式。方向档为 `off` 或命中其它引擎时模型不会被要求写它，
  没有该标记的文本行为逐字节不变。

### 2.2 分段与流式下的行为

* **文字分段**：`<pc_tts>…</pc_tts>` 整对已注册进 `text_processing._LITERALS`（含全角与 HTML 转义写法），
  分段器与流式增量边界不会从标签内部切断，`<pc_instr>` 也按 `text_processing` 的原子字面量登记，因此内联在最前面的说明随整块保持原子。
* **语音分段范围 `segment_mode`**：**逐轮指令按轮提取、广播到该轮每一个分段/分块**。合成分段前
  插件先读回复上下文里的整轮说明（由 `observe_core_voice_response` 在清洗前抓取；缺失时从
  `event.get_result().chain` 的完整回复与当前段文本兜底提取），`_render_chunk()` 给每次合成传同一个
  `instructions=`；`render()` 里显式整轮值优先于段内值。因此 `whole`（含超长切分）、`each`、
  `first`、`last` 的各段都拿到同一份表演说明，带标记的那段不再独享；`singing` / MiMo / 非 Breeze
  路径不传该参数，行为不变。
* **流式传输**：语音可用且本轮命中语音门控时，流式被 `generation.py:648-651` 短路，回复收齐后按
  `segment_mode` 合成，开流式不会让 instructions 更碎。
* **边界与残留风险**：未闭合开标签吞尾、空体 `<pc_instr></pc_instr>`、写在块内中段/尾部只剥不取（块内第一项按块外写法收）、单轮累计上限 1000 字符，统一见 §5 风险表。

## 3. 未确证 / 未实现项（不猜，如实标注）

1. **只授权简体中文方括号标签**：官方已给出 51 语言的完整对照表（英文用圆括号，如 `(sighs)`），
   但英文圆括号写法会绕过只处理方括号的可见正文清洗（`_BODY_CUES`），本轮不授权，
   模板把标签限定在「只在 <pc_tts> 内、朗读语种为简体中文时」，非简体中文不加内联标签。
2. **逐轮 `<pc_instr>` 的模型遵守率未实测**：模板要求两三句话、总长 20~80 字（开头锚定声线；实现侧硬上限 1000 字符），但没有可用 Breeze 凭据做端到端样本统计，无法断言模型每次都写、写得够好；实现侧只保证「写了就原样送到、不泄漏到正文、非 Breeze 不注入」。
3. **标签是否占用音频时长、是否影响韵律**：官方文档未说明，本实现不做任何时长/拼接假设。
4. **本地服务与云端在标签上的差异未实测**：两者同一 Provider 类型，但本地部署是否 100% 复现官方标签行为
   取决于本地权重与 serving 实现，本仓库无法验证；模板只发官方写法，属最保守选择。
5. **真实合成质量未在本机验证**：本次没有可用的 Breeze 凭据/本地服务，未做端到端合成试听；
   验证范围仅到「方向文本被正确选中并进入系统提示词」「标签原样进入朗读文本」「可见正文被清洗」。
6. **分段/流式路径只做了纯函数与分段器实测**：`literal_ranges`、`_CONTROL_TAG_SPECS` 与
   `SegmentationPolicy.parts/rule_boundaries` 有单测覆盖，但未跑端到端发送与真实 Breeze 合成。
7. **自带适配器未在真实引擎上做过一次成功请求**：本次没有可用凭据/本地服务，端点、请求体字段与 `output_format`
   取值均按官方文档与公开适配器整理；首次真机使用时若返回 4xx，先核对字段名与 `api_base` 是否多/少一层 `/v1`。
8. **官方主线若日后内置 Breeze 适配器**：注册会走「宿主已注册」分支跳过，注入仍然生效；若官方字段名与本插件不同，
   需要按官方键名对齐（尚未发生，未做兼容层）。
9. **三种引导强度语义不同**：云端 `guidance_scale`（1–10，默认 1.0）、官方开源版 `cfg_scale`（默认 1.0=关 CFG，只校验 >0，内部转 `guidance_scale`）、mlx 社区版 `cfg_scale`（显式值原样用；缺省且带 instruction 时兜底 2.0）三处各自填各自的键，插件不做自动换算。模板写的是**推荐范围 2–5**（不是默认值）：云端留空=服务端默认 1.0，官方开源版留空=1.0，mlx 社区版留空=引擎默认（带指令时 2.0）。`speed` 仅云端支持（`voice_settings.speed`，0.5–2）；本地模板已移除该参数。
## 4. 兼容性

* `direction_mode` 默认仍是 `auto`；只有选中 Breeze Provider 时 `auto` 才会新增开口，其它引擎走原分支，
  FishAudio / IndexTTS2 的返回文本与优先级不变（测试 `test_existing_fish_direction_is_unchanged`）。
* `off` 档对所有引擎保持沉默（测试 `test_off_silences_every_engine`）。
* 新增系统提示条目默认启用，但只在 Breeze 方向命中时进入提示词；未命中时 `provider_direction` 返回空串，
  系统提示词与 `sys_hash` 行为不变。
* 34 个官方中文标签只在**本轮 Provider 是 Breeze 时的可见正文**上参与清洗（`voice_provider_is_breeze` 门控）：模型把标签写到 `<pc_tts>` 外时不会被用户看到，而 `<pc_tts>` 内的同名标签照旧送引擎发声。Drama 3 / IndexTTS2 的
  可见正文剥离规则与改动前一致，不会因为 Breeze 的词表多删正文；`[笑死]`、`[哭笑不得]`、
  `数组[0]`、`(sighs)` 等普通正文不动（测试 `test_prose_that_only_looks_like_a_cue_is_kept`）。
* 旧配置里残留的 `breezeblue-tts-instructions`（Provider 静态「表演指令」）不再展示、不再参与合成；逐轮 `<pc_instr>` 是唯一写入方，没有该标记时该字段为空、适配器不发。

## 5. 风险

| 风险 | 影响 | 缓解 |
|---|---|---|
| 模型不遵守「只能用这 34 个词」 | 写出自造词，可能被念出来 | 模板逐字列出官方 34 词并禁止改字；朗读侧只剥确证词，未确证词不猜（宁可见正文保留，也不误删正文） |
| 标签过量 | 官方称会显得机械 | 模板不设数量上限（每段可没有/可多个/可连用），只要求事件真的发生、日常说话优先轻标签 |
| 切段从中间开始时的 cue 重复 | 同一标签可能落在多个片段 | 既有行为（对 `[轻声]` 等所有方括号 cue 一致），本次未改切段逻辑，仅登记 |
| 旧配置残留 `breezeblue-tts-instructions` | 用户以为旧的静态表演指令仍在生效 | 该键已从新建模板与编辑区移除，运行时被当 legacy 忽略；逐轮 `<pc_instr>` 是唯一来源 |
| `<pc_instr>` 写进 `<pc_tts>` 内或拆成多条 | 模板禁止这两种写法；紧贴 `<pc_tts>` 开标签的块内第一项按块外写法收集（真实环境常见写法），块内中段/尾部的说明只剥不取（不会成为整轮说明、也不泄漏），拆成多条时只取第一条，累计受 1000 字符上限约束 | 模板要求写在整轮最前面、所有 `<pc_tts>` 之外单独一行且整轮一次；剥除按标签配对处理、未闭合从开标签吞到文本末尾（测试 `test_inside_note_is_stripped_but_never_extracted`、`test_pc_instr_is_extracted_and_stripped_from_display_and_speech`、`test_unclosed_pc_instr_swallows_its_tail`） |
| 切段时说明被重复下发 | 整轮说明按轮提取一次后广播到每个分段，不会因为切段而重复或丢失 | 指令是整段风格描述，各段拿到同一份；`<pc_instr>` 作为原子字面量不会被切段切断（测试 `test_turn_note_is_lifted_once_and_reused_by_later_segments`） |
| 指令超过 1000 字符 | 引擎字段上限，超出部分会被截掉 | 提取时即截到 1000（`MAX_PC_INSTRUCTION_CHARS`），模板要求两三句话、总长 20~80 字 |

## 6. 如何配置

1. 在插件「模型与语音服务 → 新建连接」里新增 TTS Provider，类型选 **Breeze TTS(API)**（该适配器随插件提供）：
   * 线上：`api_base` 填 `https://api.breeze.blue/v1`；**不能留空**——空串会被拼成 `/text-to-speech/{voice_id}` 这种缺主机的错误 URL。填 API Key 与音色 ID。
   * 本地：`api_base` 填本地服务地址（例如 `http://<本地服务地址>/v1`），Key 按本地服务要求填写。
     Windows 推荐 Breeze 官方开源仓库（`breezeblue-ai/breeze-tts`）；macOS（Apple Silicon）推荐 mlx 社区仓库的 MLX 版。
     Windows 推荐 Breeze 官方开源仓库（`breezeblue-ai/breeze-tts`）；macOS（Apple Silicon）推荐 mlx 社区仓库的 MLX 版。
   * 若宿主里已装第三方 Breeze 适配器，插件不会覆盖它；配置键名相同，注入与合成行为一致。
   * 参数分两套，**默认全部留空=不发**，只在需要时填：
     * 云端（`api_base` 是官方域名）：`guidance_scale`（1–10）、`speed`（0.5–2）、`volume`、`use_speaker_boost`；只发显式配置项，且整包放进请求体的 `voice_settings`，一个都没配则不发该键。
     * 本地（`api_base` 是回环/私网地址）：`breezeblue-tts-cfg-scale`、`breezeblue-tts-temperature`、`breezeblue-tts-top-p`、`breezeblue-tts-top-k`、`breezeblue-tts-max-tokens`、`breezeblue-tts-seed`、`breezeblue-tts-ref-audio`、`breezeblue-tts-ref-text`；采样温度/top_p/top_k/max_tokens 仅 mlx 社区版读取，seed 两版都支持。
   * 本地形态可以不填 API Key 与音色 ID；云端形态必填。
2. 整段表演说明**不需要用户配置**：它由模型本轮写在整轮最前面、所有 `<pc_tts>` 之外单独一行的 `<pc_instr>…</pc_instr>` 提供（建议 20~80 字，语言与朗读语种一致）。Provider 表单里已没有 `breezeblue-tts-instructions` 输入项；旧配置里残留的该键会被当 legacy 忽略，也不会与逐轮说明拼接。
3. 若模型偶尔不写 `<pc_instr>`，可在 Provider 的**高级参数**里打开「兜底表演指令」开关（`breezeblue-tts-fallback-instruction`，**推荐开启、默认关**）：开关打开且本轮没有说明时，插件补一条内置表演指令（自然口语 + 声线锚定 + 音色锁，见 `BREEZE_FALLBACK_INSTRUCTION`）；模型写了就以模型为准，不被兜底覆盖。云端与本地模板都有该开关。
4. 陪伴小屋 → 回复表达与投递 → 朗读方式 → 「表演指令 / 风格强化」选 **自动识别**（推荐）或 **Breeze**。
5. 想让模型用非语言标签时，保留语音标签相关开关（`generation_mode=model_tag` 或 adaptive/partial 触发），
   因为方向文本只对模型自己写的 `<pc_tts>` 生效。

## 7. 如何复核

```bash
python3 -X utf8 -m pytest -q tests/test_breeze_audit_fixes.py tests/test_breeze_config_sync.py tests/test_breeze_direction.py tests/test_breeze_provider.py tests/test_breeze_turn_instructions.py tests/test_breeze_voice_markup.py tests/test_core_reply_history_guard.py
python3 -X utf8 tools/sync_framework_page.py --check
python3 -X utf8 -m compileall -q astrbot_host companion_v2 tools/build_prompt_inventory.py
```

新增用例覆盖：云端无配置时请求体不带 `voice_settings`、只把显式配置项放进 `voice_settings`、`voice_settings` 只含显式配置键、本地模板不再带 `speed`、已移除的 mlx 专属参数不再出现在模板与参数契约里、两个模板的说明互不串台、旧配置 `breezeblue-tts-instructions` 被识别为 legacy 且不渲染、静态风格被忽略后逐轮说明是唯一写入方、`output_format` 选项归一为对象数组（`tests/test_breeze_provider.py`）；`<pc_instr>` 的提取/剥离/空体/未闭合吞并/流式无残片/整轮广播/兜底开关/先清洗后提取的真实顺序/方向文案/切片零宽（`tests/test_breeze_turn_instructions.py`）。

## 8. 新建连接的两个模板（云端 / 本地）

同一 Provider 类型 `breezeblue_tts_api` 在「模型与语音服务 → 新建连接」里提供两个模板，
避免用户面对一个合并了云端 + 本地参数、要靠猜哪些该填的模板：

- **Breeze TTS(API)**：默认 api_base=`https://api.breeze.blue/v1`；字段为云端官方参数（api_key 必填、音色 ID 必填、guidance_scale、speed、volume、use_speaker_boost、model、output_format、language_code、兜底表演指令）。说明文字不涉及本地部署。
- **Breeze TTS(Local)**：默认 api_base=`http://127.0.0.1:8000/v1`；字段为本地引擎原生参数（cfg_scale、temperature、top_p、top_k、max_tokens、seed、ref_audio、ref_text、model、output_format、language_code、兜底表演指令），不要求 api_key / 音色 ID。语速（speed）与 mlx 专属的分段/静音/音高类参数已从本地模板移除。平台建议：Windows 用官方开源仓库（`breezeblue-ai/breeze-tts`），macOS（Apple Silicon）用 mlx 社区仓库的 MLX 版；两种实现由适配器自动识别。两个模板都不含 `breezeblue-tts-instructions`；兜底表演指令默认关闭、推荐开启。

合成超时**不属于 Provider 参数**：由陪伴小屋「合成超时与保存 → 合成超时（秒）」
（`voice_reply.timeout_seconds`）在调用侧用 `asyncio.wait_for` 统一接管，适配器不设请求级超时；
「测试连接」的连通性自检另有 15 秒内部常量，与合成超时无关。

实现方式：

- 宿主注册的 `default_config_tmpl` 仍只有一份合并模板（注册/兼容旧配置用；新建走两个模板，编辑区按 api_base 选字段）；
- 两个模板是同一类型的不同创建入口，创建时只写入所选模板的字段与默认值（api_base 已预填）；
  创建后编辑区按 api_base 只展示对应那一套字段（旧配置里被赋值过的另一套参数仍会显示，不藏数据）；
- 运行时不变：`_engine_kind(api_base)` 判定云端/本地，`_request_params` 只发对应那一套参数；
  旧合并配置无需迁移，字段缺省不报错。

## 9. 本地引擎的两种实现（自动适配，不需要手选）

`Breeze TTS(Local)` 模板的 `api_base` 可能指向两种互不兼容的本地服务：
官方开源仓库 [breezeblue-ai/breeze-tts](https://github.com/breezeblue-ai/breeze-tts)
（FastAPI 服务），以及 mlx 社区仓库的 MLX 版（Apple Silicon，仓库外）。
两者的路由、传输方式与响应格式都不同：旧实现按 MLX 契约写死，发给官方仓库会 404。
适配器现在对 `local` 地址做一次惰性能力探测后自动分流，**用户仍然只选一个「Breeze TTS(Local)」模板**；
云端（官方域名）路径完全不变，也不探测。

探测规则：`GET {api_base}/model` 返回 200、响应体是 JSON dict 且含 `frame_rate` 或
`model_digest` ⇒ `official`；404、非 JSON、其它 200 JSON、超时或网络错 ⇒ `mlx`
（按旧行为兜底，不告警、只记一条 debug 日志）。每个 Provider 实例只探一次，复用懒创建的
aiohttp 会话，5 秒短超时。探测只负责判实现，**不缓存采样率**：`/model` 的 `frame_rate`
是 codec 帧率（每秒 token 数，官方 12.5），不是音频采样率。

采样率以合成响应头 `X-Sample-Rate` 为准（`GET /health` 的 `sample_rate` 同源），
缺失或非法时回落 24000；裸 PCM 补 wav 头时用这个值。

官方服务端是**全局单并发**（内部一把请求锁，忙时返回
`409 An inference request is already running`），而插件对分段回复最多同时合成 3 路
（`MAX_CONCURRENT_TTS = 3`）。适配器用一把模块级、按事件循环懒创建的 `asyncio.Lock`
把 `official` 请求串行化；`mlx` 与云端路径不加锁。真的收到 409 时直接抛带响应体的
可诊断错误，不静默重试。

| 项 | 官方开源仓库（official） | MLX 封装（mlx） |
|---|---|---|
| 探测路由 | `GET /v1/model`（200 + JSON dict，含 `frame_rate` 或 `model_digest`） | 无（404） |
| 合成路由 | `POST /v1/audio/speech` | `POST /v1/text-to-speech/{voice_id}` |
| 传输 | `multipart/form-data`（`ref_audio` 为**文件上传**） | `application/json`（`ref_audio` 为路径字符串） |
| 文本字段 | `text`、`instruction`（单数）+ 用户显式配置的全部本地参数（官方自己只读取 `cfg_scale`/`seed` 等声明过的字段，未声明字段静默忽略）；`ref_text` 与 `ref_audio` 成对，`ref_audio` 走文件上传 | `text`、`model_id`、`language_code`、`instructions`（复数）+ 引擎原生参数（含 `speed`） |
| 音频响应 | mono 16-bit s16le 裸 PCM（无 wav 头），采样率取响应头 `X-Sample-Rate`（缺失回落 24000） | wav/mp3 容器 |
| 输出格式 | 固定 wav（适配器补 44 字节 RIFF 头；`output_format` 对官方实现无效） | 由 `output_format`（query）决定 |
| 鉴权 | 无（服务默认不校验；配了 `api_key` 仍会带 `xi-api-key`） | 无 |
| 并发 | 服务端单请求串行，适配器用锁把 official 合成串行化 | 无此限制，不加锁 |
| 「测试连接」 | `GET /model`（探测命中即通过） | `GET /models` |

模板字段里**只有 mlx 社区版会实际生效**的键：`temperature`、`top_p`、`top_k`、`max_tokens`。这些键在 `official` 路径下**照样作为 multipart 文本字段发出**——官方开源实现是 FastAPI，只读取自己声明过的表单字段，未声明字段被静默忽略，多发不改变其行为。若按官方字段名过滤，用户刚配好的本地采样参数会在探测判为 official 后全部失效。`ref_audio` 两边都支持但类型不同（官方收到的是文件，本地收到的是路径字符串），且官方要求 `ref_audio` 与 `ref_text` **成对**出现（只给一个会被 400）：只配置其一时适配器两个都不发，只记一条 debug 日志，不阻断合成。`official` 路径下实际会发出用户显式配置过的全部本地参数（`cfg_scale`、`seed`、`temperature`、`top_p`、`top_k`、`max_tokens`，以及 `instruction`）；未配置时取服务端默认（`cfg_scale` 1.0=关 CFG，`seed` 42）。模型/音色/语种/输出格式这些云端字段官方实现不读取，也不发。
本地实现自动适配的测试见 `tests/test_breeze_provider.py`：探测命中 official 的 multipart 字段、
wav 采样率取 `X-Sample-Rate`（不是 `frame_rate`，缺失/非法回落 24000）、探测 404 或 200 但
JSON 无判据键时回落 mlx 路径、ref_audio/ref_text 成对校验、两路并发 official 合成被锁串行化
（mlx/云端不串行）、409 保留响应体且不重试、云端 `api_base` 不触发探测。
