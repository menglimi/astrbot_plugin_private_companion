/* B站 配置页：照 astrbot_plugin_bili_scroll 的 pages/config 搬过来的交互。
 *
 * 原版是独立插件页（全局 document.getElementById + 自带的 741 行 config.css）。
 * 这里嵌在小屋的 B站 页签里，所以要做三件适配：
 *
 * 1. 作用域：所有查询走传入的 root，不碰全局 ID（小屋自己也有 #search / #save）；
 * 2. 取数：原版两个 GET（config/schema + config）在 pc 侧是一个 extensions，
 *    保存从 POST config 换成 POST extensions/configure（要带 revision）；
 * 3. 分组：原版按 description 的【…】前缀分，pc 侧 67 个键没有前缀，
 *    改按 key 归组（口径同 native-extension-panel.js 的 biliGroup）。
 *
 * 交互侧原样保留：分组折叠、搜索、未保存计数、Ctrl+S 保存、撤销改动。
 *
 * ── 为什么这里比原版（astrbot_plugin_bili_scroll，305 项）少 ──────────────
 * 这个页面管的是「B站 能力自己怎么刷、刷完说什么」。原版还有 237 项不在这里，
 * 是逐块判断过的，不是漏了：
 *
 *   日程 / 固定计划 / 行为调度（24 项）  由陪伴核心的日程模块接管，这里重复会漂移
 *   好感度 / 心情 / 性格演化（16 项）    核心的「关系与情感」「自我」页管
 *   记忆隔离 / 联动（10 项）             核心的「事实与经历」管
 *   兼容（已停用，11 项）                历史遗留，原版自己标了「不再使用」
 *   门禁 / 日周总结（15 项）             不做：门禁没有第二个能被拦住的对象；
 *                                        日周总结与「不像机器人」冲突
 *   番剧 / 本地视频（8 项）              已做，见 B站-本地视频与番剧-实现说明.md
 *   模型与能力（48 项）                  视觉模型在「模型与连接 → 刷 B站」；
 *                                        其余是原版的高级提示词，属核心模型编排
 *
 * 加配置的判断标准：它是不是「B站 能力自己的事」。是才加在这，否则归核心。
 */
"use strict";
window.CompanionBiliConfigPage = (() => {
  const EXTENSION = "bili";

  const state = {
    root: null,
    schema: {},
    values: {},
    draft: {},
    dirty: new Set(),
    rows: [],
    groups: [],
    query: "",
    revision: "",
    busy: false,
    /* 扫码登录：二维码 data URI、备用登录链接、轮询计数与定时器。 */
    biliQr: "",
    biliUrl: "",
    biliReads: 0,
    biliExpired: false,
    biliPollTimer: 0,
    detached: false,
  };

  /* 分组口径：与 native-extension-panel.js 的 biliGroup 保持一致。
     顺序也照它——账号在前（首次配置先填凭据），写操作最后（改坏代价最高）。 */
  const GROUP_ORDER = ["account", "vision", "reply", "proactive", "private", "security"];
  const GROUP_TITLES = {
    account: "基础与账号",
    vision: "模型与能力",
    reply: "回复与互动",
    proactive: "主动与日常",
    private: "私信与分享",
    security: "安全与写操作",
  };

  function groupOf(key) {
    if (/^(enabled|sessdata|bili_jct|refresh_token|dede_user_id|auto_install_tools)$/.test(key)) return "account";
    if (/^(enable_visual$|video_vision_provider_id$)/.test(key)) return "vision";
    if (/^(enabled_write_actions|write_limit_|write_risk_)/.test(key)) return "security";
    if (/^(private_|watch_shared_links$|shared_link_daily_limit$|watch_in_groups$|group_shared_link_daily_limit$|group_local_file_daily_limit$)/.test(key)) return "private";
    if (/^(reply_|auto_interact_|recommend_owner_|auto_comment_|watch_prefilter_)/.test(key)) return "reply";
    return "proactive";
  }

  /* 组内再分一层小框。项数少的组（模型与能力 6 / 安全 4）不再分——
     多一层框只是多一层视觉噪音。规则按 key 前缀匹配，顺序即展示顺序；
     没命中任何一条的落到该组的兜底框里，不会漏项。 */
  const SUBGROUPS = {
    account: [
      ["credential", "登录凭据", /^(sessdata|bili_jct|refresh_token|dede_user_id)$/],
      ["switch", "能力开关", /^(enabled|auto_install_tools)$/],
    ],
    reply: [
      ["comments", "回评论与 @", /^reply_comments_/],
      ["context", "回之前的准备", /^(reply_context_enabled|reply_similarity_threshold|reply_history_enabled)$/],
      ["interact", "看完顺手做点什么", /^auto_interact_/],
      ["prefilter", "看之前先问一句", /^watch_prefilter_/],
      ["recommend", "推荐给主人", /^recommend_owner_/],
      ["comment", "自己在评论区说一句", /^auto_comment_/],
    ],
    proactive: [
      ["source", "从哪找视频", /^(proactive_|watch_keyword$|dedupe_similar_titles$|search_query_dedup_enabled$|watch_batch_count$)/],
      ["dynamic", "自己发动态", /^auto_dynamic_/],
      ["peripheral", "番剧与直播", /^(bangumi_|live_danmaku_room_id$|dynamics_max_items$)/],
    ],
    private: [
      ["messages", "回私信", /^private_messages_/],
      ["share", "她发来的链接", /^(watch_shared_links$|shared_link_daily_limit$)/],
      /* 群聊是私聊之外的第二处旁听场景，额度和私聊分开算——单独一框，
         免得「每天最多看几条」在群里被理解成还是那一个数。 */
      ["group", "群聊里也看", /^(watch_in_groups$|group_shared_link_daily_limit$|group_local_file_daily_limit$)/],
      ["lookup", "提到视频就先查一眼", /^private_bili_lookup_/],
    ],
  };

  function subTitleOf(groupId, key) {
    const sub = subgroupOf(groupId, key);
    return sub ? sub.title : "";
  }
  function subgroupOf(groupId, key) {
    const rules = SUBGROUPS[groupId];
    if (!rules) return null;
    for (const [id, title, pattern] of rules) {
      if (pattern.test(key)) return { id, title };
    }
    return { id: "other", title: "其它" };
  }
  const NUMERIC = new Set(["int", "float"]);
  const typeOf = field => String(field.type || "string").toLowerCase();
  const labelOf = (key, field) => String(field.description || "").trim() || key;
  const hintOf = field => String(field.hint || "").trim();

  function currentValue(key) {
    if (Object.prototype.hasOwnProperty.call(state.draft, key)) return state.draft[key];
    return state.values[key];
  }

  /* 条件显示：schema 里没出现过的依赖键跳过，免得把字段永久藏起来。 */
  function isVisible(key, field) {
    const cond = field.condition;
    if (!cond || typeof cond !== "object") return true;
    for (const [dep, expected] of Object.entries(cond)) {
      if (!Object.prototype.hasOwnProperty.call(state.schema, dep)) continue;
      if (currentValue(dep) !== expected) return false;
    }
    return true;
  }

  function setDraft(key, value) {
    const same = JSON.stringify(state.values[key]) === JSON.stringify(value);
    state.draft[key] = value;
    if (same) state.dirty.delete(key);
    else state.dirty.add(key);
    refresh();
  }

  function node(tag, className, text) {
    const element = document.createElement(tag);
    if (className) element.className = className;
    if (text !== undefined && text !== null) element.textContent = String(text);
    return element;
  }

  function buildControl(key, field) {
    const type = typeOf(field);
    const value = currentValue(key);

    if (type === "bool") {
      /* 用 pc 通用的 .native-extension-switch（36×22），不再自造第三套开关。
         形状与能力面板里的开关一致，用户不用在两个页面之间重新认一遍。 */
      const wrap = node("label", "native-extension-switch");
      const input = node("input");
      input.type = "checkbox";
      input.checked = value === true;
      input.addEventListener("change", () => setDraft(key, input.checked));
      wrap.append(input, node("span", "native-extension-switch-track"));
      return wrap;
    }

    if (Array.isArray(field.options) && field.options.length) {
      const select = node("select");
      select.setAttribute("aria-label", labelOf(key, field));
      for (const option of field.options) {
        const item = node("option", null, option);
        item.value = String(option);
        if (String(value) === String(option)) item.selected = true;
        select.appendChild(item);
      }
      select.addEventListener("change", () => setDraft(key, select.value));
      return select;
    }

    if (NUMERIC.has(type)) {
      const input = node("input", "bilicfg-num");
      input.type = "number";
      input.step = type === "float" ? "0.01" : "1";
      if (field.minimum !== undefined) input.min = String(field.minimum);
      if (field.maximum !== undefined) input.max = String(field.maximum);
      input.value = value === null || value === undefined ? "" : String(value);
      /* 数字框里删空或只留减号时不写 draft：否则会让 schema 校验拿到 NaN。 */
      input.addEventListener("input", () => {
        if (input.value === "" || input.value === "-") return;
        const parsed = type === "float" ? Number.parseFloat(input.value) : Number.parseInt(input.value, 10);
        if (!Number.isNaN(parsed)) setDraft(key, parsed);
      });
      return input;
    }

    if (type === "list") {
      const sample = Array.isArray(value) ? value : (Array.isArray(field.default) ? field.default : []);
      const area = node("textarea");
      area.rows = Math.min(8, Math.max(3, sample.length + 1));
      area.value = sample.map(item => (typeof item === "object" ? JSON.stringify(item) : String(item))).join("\n");
      area.placeholder = "每行一项";
      const numeric = sample.length > 0 && sample.every(item => typeof item === "number");
      area.addEventListener("input", () => {
        const lines = area.value.split(/\r?\n/).map(line => line.trim()).filter(Boolean);
        setDraft(key, numeric ? lines.map(line => Number(line)).filter(n => !Number.isNaN(n)) : lines);
      });
      return area;
    }

    const text = value === null || value === undefined ? "" : String(value);
    if (type === "text" || text.includes("\n") || text.length > 90) {
      const area = node("textarea");
      area.rows = type === "text" ? 5 : 3;
      area.value = text;
      area.addEventListener("input", () => setDraft(key, area.value));
      return area;
    }

    const input = node("input");
    input.type = "text";
    /* 凭据类字段用密码框：SESSDATA / bili_jct / API key 不该明文躺在设置页上。 */
    if (/key|token|sessdata|jct|secret|password/i.test(key)) input.type = "password";
    input.value = text;
    input.addEventListener("input", () => setDraft(key, input.value));
    return input;
  }

  function buildRow(key, field) {
    const row = node("div", "bilicfg-row");
    row.dataset.key = key;

    const head = node("div", "bilicfg-row-head");
    head.append(node("span", "bilicfg-label", labelOf(key, field)), node("code", "bilicfg-key", key));
    const mark = node("span", "bilicfg-mark");
    mark.title = "未保存";
    head.append(mark);

    const control = node("div", "bilicfg-row-control");
    control.append(buildControl(key, field));
    row.append(head, control);

    const hint = hintOf(field);
    if (hint) row.append(node("p", "bilicfg-row-hint", hint));

    state.rows.push({ key, field, row, mark });
    return row;
  }

  function buildList() {
    const list = state.root && state.root.querySelector("[data-bilicfg-list]");
    if (!list) return;
    list.textContent = "";
    state.rows = [];
    state.groups = [];

    const buckets = new Map();
    for (const [key, field] of Object.entries(state.schema)) {
      if (state.excludeKeys && state.excludeKeys.includes(key)) continue;
      const id = groupOf(key);
      if (!buckets.has(id)) buckets.set(id, []);
      buckets.get(id).push(key);
    }

    const visible = id => (state.onlyGroups ? state.onlyGroups.includes(id) : true)
      && (state.excludeGroups ? !state.excludeGroups.includes(id) : true);
    state.groupOrder = [...buckets.keys()].filter(visible).sort((a, b) => {
      const ai = GROUP_ORDER.indexOf(a), bi = GROUP_ORDER.indexOf(b);
      return (ai < 0 ? GROUP_ORDER.length : ai) - (bi < 0 ? GROUP_ORDER.length : bi);
    });

    let index = 0;
    for (const id of state.groupOrder) {
      const keys = buckets.get(id);
      const title = GROUP_TITLES[id] || "其它";

      const section = node("details", "bilicfg-group");
      section.dataset.group = id;
      section.style.animationDelay = `${Math.min(index, 8) * 24}ms`;
      section.open = index === 0;
      index += 1;

      const summary = node("summary", "bilicfg-group-head");
      const count = node("span", "bilicfg-group-count");
      summary.append(node("span", "bilicfg-group-name", title), count);
      section.append(summary);

      const body = node("div", "bilicfg-group-body");
      /* 组内小框：按 SUBGROUPS 再切一层。切不出两个及以上就不分，
         否则一个框套一个框反而更难扫。 */
      const inner = new Map();
      for (const key of keys) {
        const sub = subgroupOf(id, key);
        const slot = sub || { id: "all", title: "" };
        if (!inner.has(slot.id)) inner.set(slot.id, { title: slot.title, keys: [] });
        inner.get(slot.id).keys.push(key);
      }
      if (inner.size > 1) {
        for (const [, slot] of inner) {
          const box = node("section", "bilicfg-sub");
          box.append(node("h4", "bilicfg-sub-head", slot.title));
          const rows = node("div", "bilicfg-sub-body");
          for (const key of slot.keys) rows.append(buildRow(key, state.schema[key]));
          box.append(rows);
          body.append(box);
        }
      } else {
        for (const key of keys) body.append(buildRow(key, state.schema[key]));
      }
      section.append(body);

      list.append(section);
      state.groups.push({ id, title, section, count, keys });
    }

    if (!state.groups.length) list.append(node("p", "bilicfg-empty", "这个能力没有可编辑的配置项。"));
    refresh();
  }

  const matchesQuery = (key, field) => {
    if (!state.query) return true;
    return `${key} ${labelOf(key, field)} ${hintOf(field)}`.toLowerCase().includes(state.query);
  };

  function updateVisibility() {
    const visible = new Map();
    for (const entry of state.rows) {
      const ok = isVisible(entry.key, entry.field) && matchesQuery(entry.key, entry.field);
      visible.set(entry.key, ok);
      entry.row.hidden = !ok;
      entry.mark.classList.toggle("is-on", state.dirty.has(entry.key));
    }
    for (const group of state.groups) {
      let shown = 0;
      for (const key of group.keys) if (visible.get(key)) shown += 1;
      group.section.hidden = shown === 0;
      group.count.textContent = String(shown);
      if (state.query && shown > 0) group.section.open = true;
      /* 搜索时组内小框也要跟着收：框里一行都不剩就整块藏起来，
         否则会留下一串只有标题的空框。 */
      for (const box of group.section.querySelectorAll(".bilicfg-sub")) {
        const rows = box.querySelectorAll(".bilicfg-row");
        let alive = 0;
        for (const row of rows) if (!row.hidden) alive += 1;
        box.hidden = rows.length > 0 && alive === 0;
      }
    }
  }

  function refresh() {
    if (!state.root) return;
    updateVisibility();
    const count = state.dirty.size;
    const save = state.root.querySelector("[data-bilicfg-save]");
    const dirty = state.root.querySelector("[data-bilicfg-dirty]");
    const revert = state.root.querySelector("[data-bilicfg-revert]");
    const meta = state.root.querySelector("[data-bilicfg-meta]");
    if (save) {
      save.disabled = count === 0 || state.busy;
      save.textContent = state.busy ? "保存中…" : count ? `保存 (${count})` : "保存";
    }
    if (dirty) {
      dirty.hidden = count === 0;
      if (count) dirty.textContent = `${count} 处未保存`;
    }
    if (revert) revert.hidden = count === 0;
    if (meta) {
      /* 只渲染一部分组时（模型页那个框、或 bili 页让出模型组），
         报全量 68 会让人以为界面漏了东西——报实际渲染的条数。 */
      const all = Object.keys(state.schema).length;
      const total = (state.onlyGroups || state.excludeGroups || state.excludeKeys)
        ? state.rows.length
        : all;
      /* 条件藏起来的项要能看出来：只报总数会让人以为界面漏了东西。 */
      const shownNow = state.rows.filter(entry => !entry.row.hidden).length;
      const parts = [shownNow < total ? `${shownNow} / ${total} 项` : `${total} 项`, `${state.groups.length} 组`];
      if (state.query) parts.push(`匹配 ${state.rows.filter(entry => !entry.row.hidden).length} 项`);
      meta.textContent = parts.join(" · ");
    }
  }

  async function save() {
    if (!state.dirty.size || state.busy || !state.root) return;
    const updates = {};
    for (const key of state.dirty) updates[key] = state.draft[key];
    state.busy = true;
    refresh();
    try {
      const result = await window.CompanionProduct.request("POST", "extensions/configure", {
        extension_id: EXTENSION, updates, revision: state.revision,
      });
      /* 服务端会回新的 revision；不回就保持旧的，免得下次保存拿错版本。 */
      const next = result && typeof result.revision === "string" ? result.revision : "";
      if (next) state.revision = next;
      Object.assign(state.values, updates);
      state.dirty.clear();
      state.draft = {};
      flash(`已保存 ${Object.keys(updates).length} 项`);
      /* 设置变了可能影响装配态（比如 enabled），顺手同步一次集成快照。 */
      await window.CompanionProduct.refreshIntegrations?.();
    } catch (error) {
      flash(errorLabel(error), true);
    } finally {
      state.busy = false;
      refresh();
    }
  }

  function revert() {
    state.dirty.clear();
    state.draft = {};
    buildList();
    flash("已撤销改动");
  }

  /* 错误码翻译跟着小屋的口径走；不认识的码给一句能行动的说明。 */
  function errorLabel(error) {
    const code = error && error.code;
    const known = {
      native_settings_revision_conflict: "设置已在别处更新，请刷新后重试。",
      native_settings_conflict: "设置已在别处更新，请刷新后重试。",
      native_settings_apply_failed: "设置已保存，但功能重启失败，请重新读取运行状态。",
      native_settings_unavailable: "此模块尚未加载，请确认 V2 已启用后重新读取。",
      bridge_unavailable: "请从 AstrBot 管理界面打开陪伴小屋。",
      dashboard_identity_required: "请从已登录的 AstrBot 管理界面打开。",
    };
    if (code && known[code]) return known[code];
    if (code) return window.CompanionProduct?.errorLabel?.(code) || `保存没有完成（${code}）。`;
    return error && error.message ? error.message : "保存失败";
  }

  let flashTimer = 0;
  function flash(message, isError) {
    if (!state.root) return;
    const node_ = state.root.querySelector("[data-bilicfg-toast]");
    if (!node_) return;
    node_.textContent = message;
    node_.classList.toggle("is-error", Boolean(isError));
    node_.classList.add("is-on");
    window.clearTimeout(flashTimer);
    flashTimer = window.setTimeout(() => node_?.classList.remove("is-on"), 2600);
  }

  const MARKUP = `
    <div class="bilicfg">
      <header class="bilicfg-bar">
        <div class="bilicfg-copy">
          <span class="bilicfg-eyebrow">BILIBOT / CONFIG</span>
          <h3>插件配置</h3>
          <p class="bilicfg-meta" data-bilicfg-meta>正在读取配置…</p>
        </div>
        <div class="bilicfg-tools">
          <label class="bilicfg-search">
            <input type="search" placeholder="搜索配置项、键名或说明" autocomplete="off" aria-label="搜索配置" data-bilicfg-search>
          </label>
          <button type="button" class="button small" data-bilicfg-expand>展开全部</button>
          <button type="button" class="button small" data-bilicfg-collapse>收起全部</button>
          <span class="bilicfg-dirty" data-bilicfg-dirty hidden></span>
          <button type="button" class="button small" data-bilicfg-revert hidden>撤销改动</button>
          <button type="button" class="button small primary" data-bilicfg-save disabled>保存</button>
        </div>
      </header>
      <div class="bilicfg-status" data-bilicfg-status role="region" aria-label="B站 能力状态" aria-live="polite">
        <section class="bilicfg-card"><div class="bilicfg-card-row">
          <span class="bilicfg-dot is-off"></span>
          <div class="bilicfg-card-copy"><strong>B站 能力</strong><span>正在读取状态…</span></div>
        </div></section>
      </div>
      <main class="bilicfg-list" data-bilicfg-list>
        <div class="bilicfg-skeleton"></div>
        <div class="bilicfg-skeleton"></div>
        <div class="bilicfg-skeleton"></div>
      </main>
      <div class="bilicfg-toast" data-bilicfg-toast role="status" aria-live="polite"></div>
    </div>`;

  function bind() {
    const root = state.root;
    root.querySelector("[data-bilicfg-search]")?.addEventListener("input", event => {
      state.query = String(event.target.value || "").trim().toLowerCase();
      updateVisibility();
      refresh();
    });
    root.querySelector("[data-bilicfg-expand]")?.addEventListener("click", () => {
      for (const group of state.groups) if (!group.section.hidden) group.section.open = true;
    });
    root.querySelector("[data-bilicfg-collapse]")?.addEventListener("click", () => {
      for (const group of state.groups) group.section.open = false;
    });
    root.querySelector("[data-bilicfg-save]")?.addEventListener("click", () => void save());
    root.querySelector("[data-bilicfg-revert]")?.addEventListener("click", revert);
    /* Ctrl+S 保存：只在这张页签可见时接管，别抢小屋其他地方的快捷键。 */
    state.onKeydown = event => {
      if (!(event.ctrlKey || event.metaKey) || event.key.toLowerCase() !== "s") return;
      if (!state.root || state.root.offsetParent === null) return;
      event.preventDefault();
      void save();
    };
    document.addEventListener("keydown", state.onKeydown);
  }

  /* ── 顶部状态卡 ────────────────────────────────────────────────────
     三段：模块启停（lifecycle）、B站账号（扫码）、外部工具（检测）。
     形状照 game 那张引擎卡：徽标 + 一句后果 + 按钮，而不是只报「检测失败」。 */

  const TOOL_COPY = {
    "yt-dlp": "下载视频与字幕；缺了就没法把视频取下来分析",
    "ffmpeg": "合并音视频、切片、截帧；缺了画面分析会退回只读字幕",
    "ffprobe": "读取真实时长、决定切几段；和 ffmpeg 同源",
  };

  function statusMarkup(ext, tools, management) {
    const assembled = ext && ext.assembled === true && ext.desired_state !== "discarded";
    const paused = ext && ext.desired_state === "paused";
    const running = ext && ext.owner === "companion_v2" && assembled && !paused;
    const stateText = !ext ? "未读取到状态"
      : running ? "运行中"
      : paused ? "已暂停"
      : assembled ? "已装配 · 待启动"
      : "未启用";
    const tone = running ? "is-on" : paused ? "is-warn" : "is-off";

    const lifecycle = [];
    if (ext && ext.owner === "companion_v2") {
      if (!assembled) lifecycle.push(["assemble", "启用模块"]);
      else if (paused) lifecycle.push(["resume", "启用模块"]);
      else lifecycle.push(["pause", "暂停模块"]);
      if (ext.update_available) lifecycle.push(["update", "应用内置更新"]);
    }

    const loggedIn = Boolean(management && management.logged_in);
    const account = [];
    /* 「刷新状态」对两个卡片都有用：扫码后要确认、启停后要确认。
       单独给一个动作，不必靠重新进页面。 */
    if (running) {
      account.push(["bili_login_start", loggedIn ? "重新扫码" : "扫码登录"]);
      if (management && management.pending) account.push(["bili_login_poll", "检查登录"]);
    }

    const missing = (tools && tools.missing) || [];
    const commandRows = ["yt-dlp", "ffmpeg", "ffprobe"].map(name => {
      const ready = tools && tools.commands ? tools.commands[name] === true : null;
      return `<div class="bilicfg-tool ${ready === true ? "is-ready" : ready === false ? "is-missing" : "is-idle"}">
        <span class="bilicfg-tool-dot" role="img" aria-label="${ready === true ? "已就绪" : ready === false ? "未就绪" : "未检测"}"></span>
        <div class="bilicfg-tool-copy"><strong>${name}</strong><span>${TOOL_COPY[name] || ""}</span></div>
        <span class="bilicfg-tool-state">${ready === true ? "已就绪" : ready === false ? "未就绪" : "未检测"}</span>
        ${ready === false && name === "yt-dlp" ? '<button type="button" class="button small" data-bilicfg-install="yt-dlp">安装</button>' : ""}
      </div>`;
    }).join("");

    /* 两个动作组各给各的属性：曾经图省事在同一个按钮上同时挂 lifecycle 和 account
       两个 data 属性，结果启停按钮被登录处理二次绑定，点「暂停模块」会去发起扫码。 */
    const lifecycleButtons = lifecycle.map(([action, label]) =>
      `<button type="button" class="button small${action === "assemble" || action === "resume" ? " primary" : ""}" data-bilicfg-lifecycle="${action}">${label}</button>`
    ).join("");
    const accountButtons = account.map(([action, label]) =>
      `<button type="button" class="button small" data-bilicfg-account="${action}">${label}</button>`
    ).join("") + `<button type="button" class="button small" data-bilicfg-refresh>刷新</button>`;

    return `
      <section class="bilicfg-card">
        <div class="bilicfg-card-row">
          <span class="bilicfg-dot ${tone}" role="img" aria-label="${stateText}"></span>
          <div class="bilicfg-card-copy">
            <strong>B站 能力</strong>
            <span>${stateText}${running ? "" : "；未启用时她不会发起任何 B 站请求"}</span>
          </div>
          <div class="bilicfg-card-actions">${lifecycleButtons}</div>
        </div>
      </section>
      <section class="bilicfg-card">
        <div class="bilicfg-card-row">
          <span class="bilicfg-dot ${loggedIn ? "is-on" : "is-off"}" role="img" aria-label="${loggedIn ? "已登录" : "未登录"}"></span>
          <div class="bilicfg-card-copy">
            <strong>B站 账号</strong>
            <span>${loggedIn ? "已登录" + (management.self_mid ? `（UID ${escapeText(management.self_mid)}）` : "")
              : running ? "尚未登录；扫码后才会看视频、回评论" : "模块未启用，登录入口不可用"}</span>
          </div>
          <div class="bilicfg-card-actions">${accountButtons}</div>
        </div>
        ${state.biliExpired && !loggedIn ? `<p class="bilicfg-card-hint">上次的二维码已过期，点上面的「重新扫码」生成新的。</p>` : ""}
        ${!loggedIn && state.biliQr ? `<div class="bilicfg-qr">
          <img src="${state.biliQr}" alt="B站 登录二维码" width="180" height="180">
          <p>用手机 B站 扫码，扫完这里会自动确认。</p>
        </div>` : !loggedIn && state.biliUrl ? `<p class="bilicfg-card-hint">二维码没能显示，可以直接打开这个链接登录：${escapeText(state.biliUrl)}</p>` : ""}
      </section>
      <section class="bilicfg-card">
        <div class="bilicfg-card-head">
          <strong>外部工具</strong>
          <span class="bilicfg-tool-total">${tools ? `${3 - missing.length}/3` : "未检测"}</span>
          <button type="button" class="button small" data-bilicfg-probe>重新检测</button>
        </div>
        ${commandRows}
        <p class="bilicfg-card-hint">ffmpeg 与 ffprobe 是系统级依赖，要用包管理器装进 PATH，插件不代装；yt-dlp 是纯 Python 包，缺了可以点上面的「安装」补。</p>
      </section>`;
  }

  const escapeText = value => String(value ?? "").replace(/[&<>"']/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));

  async function loadStatus() {
    const host = state.root && state.root.querySelector("[data-bilicfg-status]");
    if (!host) return;
    try {
      const [snapshot, tools] = await Promise.all([
        window.CompanionProduct.request("GET", "extensions"),
        window.CompanionProduct.request("GET", "bili/tools").catch(() => null),
      ]);
      const record = snapshot && snapshot.extensions ? snapshot.extensions[EXTENSION] : null;
      const ext = window.CompanionProduct.extension ? window.CompanionProduct.extension(EXTENSION) : null;
      host.innerHTML = statusMarkup(ext, tools, record && record.management);
      bindStatus(host, ext);
    } catch (error) {
      host.innerHTML = `<section class="bilicfg-card"><div class="bilicfg-card-row">
        <span class="bilicfg-dot is-off"></span>
        <div class="bilicfg-card-copy"><strong>B站 能力</strong><span>状态读取失败：${escapeText(errorLabel(error))}</span></div>
        <div class="bilicfg-card-actions"><button type="button" class="button small" data-bilicfg-probe>重新读取</button></div>
      </div></section>`;
      host.querySelector("[data-bilicfg-probe]")?.addEventListener("click", () => void loadStatus());
    }
  }

  function bindStatus(host, ext) {
    host.querySelector("[data-bilicfg-probe]")?.addEventListener("click", () => void loadStatus());
    for (const button of host.querySelectorAll("[data-bilicfg-refresh]")) {
      button.addEventListener("click", async () => {
        button.disabled = true;
        try {
          await window.CompanionProduct.refreshIntegrations?.();
          await loadStatus();
        } finally {
          button.disabled = false;
        }
      });
    }
    for (const button of host.querySelectorAll("[data-bilicfg-install]")) {
      button.addEventListener("click", async () => {
        const tool = button.dataset.bilicfgInstall;
        const original = button.textContent;
        button.disabled = true;
        button.textContent = "安装中…";
        flash("正在安装 " + tool + "，可能要几十秒");
        try {
          const result = await window.CompanionProduct.request("POST", "extensions/action", {
            extension_id: EXTENSION, action: "environment_install", payload: { tool },
          });
          const ready = Boolean(result && result.ready);
          await loadStatus();
          flash(ready ? tool + " 已就绪" : "安装跑完了但 " + tool + " 仍不可用，请检查网络或换 pip 源", !ready);
        } catch (error) {
          flash(errorLabel(error), true);
          button.disabled = false;
          button.textContent = original;
        }
      });
    }
    for (const button of host.querySelectorAll("[data-bilicfg-lifecycle]")) {
      button.addEventListener("click", async () => {
        const action = button.dataset.bilicfgLifecycle;
        const revision = Number.isInteger(ext && ext.installed_revision) ? ext.installed_revision : 0;
        const signature = `${action}:${revision}`;
        if (!lifecycleKeys.has(signature)) lifecycleKeys.set(signature, newOperationKey());
        button.disabled = true;
        try {
          await window.CompanionProduct.manageExtension(EXTENSION, action, revision, lifecycleKeys.get(signature));
          lifecycleKeys.delete(signature);
          /* 装配/暂停会改集成状态，不刷新的话上面那张卡的运行态还是旧的。 */
          await window.CompanionProduct.refreshIntegrations?.();
          await loadStatus();
          flash(action === "pause" ? "已暂停 B站 模块" : "已启用 B站 模块");
        } catch (error) {
          /* 版本冲突说明本地 revision 过期了：作废 key，下次重试用新的。 */
          if (error && error.code === "capability_revision_conflict") lifecycleKeys.delete(signature);
          flash(errorLabel(error), true);
        } finally {
          button.disabled = false;
        }
      });
    }
    for (const button of host.querySelectorAll("[data-bilicfg-account]")) {
      button.addEventListener("click", async () => {
        const action = button.dataset.bilicfgAccount;
        button.disabled = true;
        try {
          const result = await window.CompanionProduct.request("POST", "extensions/action", {
            extension_id: EXTENSION, action, payload: {},
          });
          if (action === "bili_login_start") {
            /* 二维码在 action 的返回里（native-extension-management.js:661 取的就是
               result.qr）；取不到就退回显示登录链接，别让人对着白框猜。 */
            const payload = (result && result.result) || result || {};
            state.biliQr = String(payload.qr || "");
            state.biliUrl = state.biliQr ? "" : String(payload.url || "");
            state.biliReads = 0;
            state.biliExpired = false;
            await loadStatus();
            startBiliPoll();
            flash(state.biliQr ? "请用手机 B站 扫码" : state.biliUrl ? "二维码没能显示，请用链接登录" : "已发起登录，请稍候");
          } else {
            await loadStatus();
            flash("已检查登录状态");
          }
        } catch (error) {
          flash(errorLabel(error), true);
        } finally {
          button.disabled = false;
        }
      });
    }
  }

  /* 扫码轮询：2s 一次、最多 75 次，照 native-extension-management.js:594 的节奏。
     成功/过期/出错都要停表并清二维码，否则会一直对着一个失效的码转。 */
  function startBiliPoll() {
    stopBiliPoll();
    state.biliPollTimer = window.setInterval(async () => {
      state.biliReads += 1;
      if (state.biliReads > 75) {
        stopBiliPoll();
        state.biliQr = "";
        state.biliUrl = "";
        await loadStatus();
        flash("等待超时，请重新扫码", true);
        return;
      }
      try {
        const result = await window.CompanionProduct.request("POST", "extensions/action", {
          extension_id: EXTENSION, action: "bili_login_poll", payload: {},
        });
        const payload = (result && result.result) || result || {};
        const code = Number(payload.status ?? payload.code ?? -1);
        const logged = Boolean((result && result.management && result.management.logged_in)
          || payload.logged_in);
        if (logged || code === 0) {
          stopBiliPoll();
          state.biliQr = "";
          state.biliUrl = "";
          await loadStatus();
          flash("登录成功");
        } else if (code === 86038) {
          stopBiliPoll();
          state.biliQr = "";
          state.biliUrl = "";
          state.biliExpired = true;
          await loadStatus();
          flash("二维码已过期，请重新生成", true);
        }
      } catch (error) {
        stopBiliPoll();
        state.biliQr = "";
        state.biliUrl = "";
        flash(errorLabel(error), true);
      }
    }, 2000);
  }

  function stopBiliPoll() {
    if (state.biliPollTimer) {
      window.clearInterval(state.biliPollTimer);
      state.biliPollTimer = 0;
    }
  }

  /* 生命周期动作的幂等键：同一 (动作, revision) 复用同一个 key，
     双击不会产生两次装配。照 native-extension-panel.js:766 的做法。 */
  const lifecycleKeys = new Map();
  const newOperationKey = () => (window.crypto && window.crypto.randomUUID
    ? window.crypto.randomUUID()
    : `bili-${Date.now()}-${Math.random().toString(16).slice(2)}`);
  /* ── 深链 / 搜索定位一个字段 ─────────────────────────────────────────
     字段可能正被 condition 藏着（比如「回评论每天几条」在总开关关着时不显示）。
     这时不能干滚到一个不存在的元素上，要沿依赖链找到那个父开关、滚过去、把话说清楚。
     这和 native-extension-panel.js:334 的 resolveConditionalParent 是同一个解法。 */

  function resolveConditionalParent(key) {
    const field = state.schema[key];
    if (!field || !field.condition) return null;
    for (const [dep, expected] of Object.entries(field.condition)) {
      if (!Object.prototype.hasOwnProperty.call(state.schema, dep)) continue;
      if (currentValue(dep) !== expected) {
        const depField = state.schema[dep];
        return {
          key: dep,
          label: labelOf(dep, depField),
          want: expected === true ? "打开" : expected === false ? "关闭" : `设为 ${String(expected)}`,
          targetLabel: labelOf(key, field),
        };
      }
    }
    return null;
  }

  function focusField(key) {
    const list = state.root && state.root.querySelector("[data-bilicfg-list]");
    if (!list || !key) return false;
    const row = list.querySelector(`[data-key="${key}"]`);
    if (row && !row.hidden) {
      row.scrollIntoView({ block: "center", behavior: "smooth" });
      row.classList.add("is-highlight");
      window.setTimeout(() => row.classList.remove("is-highlight"), 1600);
      return true;
    }
    /* 被藏着：回溯到父开关，滚过去并解释。 */
    const parent = resolveConditionalParent(key);
    if (!parent) return false;
    const parentRow = list.querySelector(`[data-key="${parent.key}"]`);
    if (parentRow) {
      const group = parentRow.closest("details");
      if (group) group.open = true;
      parentRow.scrollIntoView({ block: "center", behavior: "smooth" });
      parentRow.classList.add("is-highlight");
      window.setTimeout(() => parentRow.classList.remove("is-highlight"), 1600);
    }
    flash(`「${parent.targetLabel}」要先${parent.want}「${parent.label}」才会出现`);
    return true;
  }
  async function boot() {
    const root = state.root;
    if (!root || typeof window.CompanionProduct?.request !== "function") {
      fail("请从 AstrBot 管理界面打开陪伴小屋。");
      return;
    }
    try {
      const result = await window.CompanionProduct.request("GET", "extensions");
      if (state.detached || !state.root) return;
      const record = result && result.extensions ? result.extensions[EXTENSION] : null;
      if (!record || typeof record.schema !== "object" || !record.schema) throw new Error("没有读到 B站 的配置项。");
      state.schema = record.schema;
      state.values = record.settings && typeof record.settings === "object" ? record.settings : {};
      state.revision = typeof record.revision === "string" ? record.revision : String(record.revision ?? "");
      /* 给全局搜索用：它需要 schema 才能索引到具体字段，而 schema 只有这里
         读过之后才有。顺手把分组与子框的标题函数一起挂上去。 */
      window.__biliSchemaCache = { schema: state.schema, groupOf, subTitleOf };
      buildList();
      void loadStatus();
    } catch (error) {
      if (!state.detached) fail(errorLabel(error));
    }
  }

  function fail(message) {
    const list = state.root && state.root.querySelector("[data-bilicfg-list]");
    if (!list) return;
    list.textContent = "";
    const box = node("div", "bilicfg-fail");
    box.append(node("strong", null, "配置读取失败"), node("span", null, message));
    list.append(box);
  }

  /* onlyGroups：只渲染这几组（模型页要的「画面分析」）。
     excludeGroups：渲染除这几组之外的（bili 配置页把模型组让给模型页）。 */
  function mount(host, options) {
    if (!host) return;
    if (state.root === host) return;
    unmount();
    state.root = host;
    state.onlyGroups = Array.isArray(options && options.onlyGroups) ? options.onlyGroups : null;
    state.excludeGroups = Array.isArray(options && options.excludeGroups) ? options.excludeGroups : null;
    state.excludeKeys = Array.isArray(options && options.excludeKeys) ? options.excludeKeys : null;
    state.detached = false;
    state.schema = {}; state.values = {}; state.draft = {}; state.dirty = new Set();
    state.rows = []; state.groups = []; state.query = ""; state.revision = ""; state.busy = false;
    host.innerHTML = MARKUP;
    /* 只渲染部分组时（塞进模型页那种），外面已经有自己的标题了，
       这里收掉「BILIBOT / CONFIG · 插件配置」那一块，只留搜索与保存。 */
    const shell = host.querySelector(".bilicfg");
    if (shell && (state.onlyGroups || state.excludeGroups)) shell.classList.add("is-scoped");
    bind();
    void boot();
  }

  function unmount() {
    state.detached = true;
    stopBiliPoll();
    if (state.onKeydown) document.removeEventListener("keydown", state.onKeydown);
    state.onKeydown = null;
    state.root = null;
  }

  return { mount, unmount, focusField };
})();
