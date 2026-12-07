"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const webDir = path.join(__dirname, "../astrbot_host/native_extensions/game/web");
const nativeHtml = fs.readFileSync(path.join(webDir, "native.html"), "utf8");
const nativeCss = fs.readFileSync(path.join(webDir, "native.css"), "utf8");
const nativeSource = fs.readFileSync(path.join(webDir, "native.js"), "utf8");
const gomokuSource = fs.readFileSync(path.join(webDir, "native-gomoku.js"), "utf8");
const inputSource = fs.readFileSync(path.join(webDir, "native-gomoku-input.js"), "utf8");
const legacyHtml = fs.readFileSync(path.join(webDir, "index.html"), "utf8");
const legacyCss = fs.readFileSync(path.join(webDir, "app.css"), "utf8");

class Element {
  constructor(tag = "div") {
    this.tag = tag;
    this.children = [];
    this.dataset = {};
    this.attributes = {};
    this.listeners = {};
    this.className = "";
    this.text = "";
    this.hidden = false;
    this.disabled = false;
    this.style = {setProperty() {}};
    this.classList = {
      add: (...values) => {
        this.className = [...new Set([...this.className.split(/\s+/).filter(Boolean), ...values])].join(" ");
      },
      toggle: (name, enabled) => {
        this.className = this.className.split(/\s+/).filter((value) => value !== name).join(" ");
        if (enabled) this.classList.add(name);
      },
    };
  }
  set textContent(value) { this.text = String(value); this.children = []; }
  get textContent() { return this.text + this.children.map((child) => child.textContent).join(" "); }
  set innerHTML(value) {
    this._innerHTML = String(value);
    this._rawInnerHtmlAssigned = true;
    this.children = [];
    this.text = this._innerHTML.replace(/<[^>]*>/g, "");
  }
  get innerHTML() { return this._innerHTML || ""; }
  append(...children) { this.children.push(...children); children.forEach((child) => { child.parent = this; }); }
  appendChild(child) { this.append(child); child.parent = this; return child; }
  replaceChildren(...children) { this.text = ""; this.children = children; children.forEach((child) => { child.parent = this; }); }
  setAttribute(name, value) { this.attributes[name] = String(value); }
  getAttribute(name) { return this.attributes[name] ?? null; }
  addEventListener(name, callback) { this.listeners[name] = callback; }
  querySelector(selector) {
    return descendants(this).slice(1).find((child) => selector.startsWith(".")
      ? child.className.split(/\s+/).includes(selector.slice(1))
      : child.tag === selector) || null;
  }
  getBoundingClientRect() { return {left: 0, top: 0, width: 600, height: 600}; }
  remove() { if (this.parent) this.parent.children = this.parent.children.filter((child) => child !== this); }
  focus() {}
  getContext(kind) {
    if (this.tag !== "canvas" || kind !== "2d") return null;
    return {
      clearRect() {}, fillRect() {}, beginPath() {}, moveTo() {}, lineTo() {}, stroke() {},
    };
  }
  toDataURL() {
    return "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+aFxoAAAAASUVORK5CYII=";
  }
}

function descendants(element) {
  return [element, ...element.children.flatMap(descendants)];
}

const flush = () => new Promise((resolve) => setImmediate(resolve));

async function mountNative(game, {
  search = "",
  partner = null,
  storage = {},
  onRematch = null,
  fetchState = null,
  darkMedia = false,
  sandboxStorageThrows = false,
} = {}) {
  const elements = new Map();
  const $ = (id) => {
    if (!elements.has(id)) elements.set(id, new Element(id === "themeToggle" ? "button" : "div"));
    return elements.get(id);
  };
  $("connectionBadge").append(new Element("span"));
  $("companionPresence").append($("companionAvatar"), $("companionStatusText"), $("companionThinkingDots"));
  const rootEl = new Element("html");
  const metaTheme = new Element("meta");
  metaTheme.setAttribute("name", "theme-color");

  const requests = [];
  const parentMessages = [];
  const bridgeFinished = [];
  const bridgeRematches = [];
  const historyCalls = [];
  const store = {...storage};
  const docListeners = new Map();
  const winListeners = new Map();
  let pollFn = null;
  let nextIntervalId = 1;
  const intervalStats = {activeId: null, sets: 0, clears: 0};

  const document = {
    documentElement: rootEl,
    visibilityState: "visible",
    getElementById: $,
    activeElement: null,
    createElement: (tag) => new Element(tag),
    createElementNS: (_, tag) => new Element(tag),
    querySelector: (selector) => {
      if (selector === 'meta[name="theme-color"]') return metaTheme;
      return null;
    },
    addEventListener(name, callback) {
      if (!docListeners.has(name)) docListeners.set(name, new Set());
      docListeners.get(name).add(callback);
    },
    removeEventListener(name, callback) {
      docListeners.get(name)?.delete(callback);
    },
  };

  const parentObj = {
    postMessage(payload, targetOrigin) {
      parentMessages.push({payload, targetOrigin});
    },
  };

  const win = {
    location: {pathname: "/native/fixture-ticket-12345678901234567890", search},
    parent: parentObj,
    history: {
      replaceState(_state, _title, url) {
        historyCalls.push(url);
      },
    },
    localStorage: {
      getItem: (key) => (key in store ? store[key] : null),
      setItem: (key, value) => { store[key] = String(value); },
    },
    matchMedia: (query) => {
      if (query === "(prefers-color-scheme: dark)") return {matches: darkMedia};
      if (query === "(prefers-color-scheme: light)") return {matches: !darkMedia};
      return {matches: false};
    },
    CompanionBridge: {
      onGameFinished(winner, summary) {
        bridgeFinished.push({winner, summary});
      },
      onGameRematch(gameId, roomUrl) {
        bridgeRematches.push({gameId, roomUrl});
      },
    },
    setInterval(cb) {
      pollFn = cb;
      intervalStats.sets += 1;
      intervalStats.activeId = nextIntervalId++;
      return intervalStats.activeId;
    },
    clearInterval(id) {
      intervalStats.clears += 1;
      if (id === intervalStats.activeId) intervalStats.activeId = null;
    },
    addEventListener(name, callback) {
      if (!winListeners.has(name)) winListeners.set(name, new Set());
      winListeners.get(name).add(callback);
    },
    removeEventListener(name, callback) {
      winListeners.get(name)?.delete(callback);
    },
  };
  if (sandboxStorageThrows) {
    Object.defineProperty(win, "localStorage", {
      configurable: true,
      get() { throw new Error("SecurityError: blocked by sandbox iframe"); },
    });
    Object.defineProperty(win, "sessionStorage", {
      configurable: true,
      get() { throw new Error("SecurityError: blocked by sandbox iframe"); },
    });
  }

  const context = vm.createContext({
    document,
    window: win,
    URLSearchParams,
    fetch: async (url, options = {}) => {
      requests.push({url, options});
      if (url.endsWith("/rematch") && options.method === "POST") {
        const value = await (onRematch ? onRematch() : {
          rematched: true,
          previous_game_id: game.game_id || "game-old",
          ticket: "rematch-ticket-12345678901234567890",
          room_url: "/native/rematch-ticket-12345678901234567890",
          game: {...game, game_id: "game-rematch-2", status: "active", outcome: null, result: null},
          partner: partner || {name: "", avatar_url: ""},
        });
        return {ok: true, json: async () => ({status: "ok", data: value})};
      }
      const value = await (fetchState ? fetchState() : {
        game,
        result: game.result || null,
        partner: partner || {name: "", avatar_url: ""},
      });
      return {ok: true, json: async () => ({status: "ok", data: value})};
    },
  });

  vm.runInContext(inputSource, context);
  vm.runInContext(gomokuSource, context);
  vm.runInContext(nativeSource, context);
  await flush();
  return {
    $, rootEl, metaTheme, requests, parentMessages, bridgeFinished, bridgeRematches,
    historyCalls, store, poll: pollFn, elements, document, docListeners, winListeners, intervalStats,
  };
}

function sampleFinishedGame(kind, outcome = "player") {
  const winner = {player: "user", bot: "companion", draw: "draw"}[outcome];
  const base = {
    game_id: `game-${kind}-${outcome}`,
    game_type: kind,
    status: "finished",
    outcome,
    result: {
      type: "companion_game_finished",
      game_id: `game-${kind}-${outcome}`,
      room_id: `game-${kind}-${outcome}`,
      game_type: kind,
      winner,
      outcome,
      summary: `${kind} finished`,
      finished_at: 1733100000,
    },
    moves: [],
    events: [],
  };
  if (kind === "gomoku") {
    const board = Array.from({length: 15}, () => Array(15).fill(0));
    board[7][7] = 1;
    base.moves = [[7, 7, 1]];
    base.state = {board, human_color: 1, bot_color: 2, turn: 2, move_count: 1, winner: outcome === "player" ? 1 : 2};
  } else if (kind === "tictactoe") {
    const board = [[1, 1, 1], [2, 2, 0], [0, 0, 0]];
    base.moves = [[0, 0, 1], [1, 0, 2]];
    base.state = {board, human_mark: 1, bot_mark: 2, turn: 2, move_count: 5, pieces: []};
  } else if (kind === "xiangqi") {
    const board = Array.from({length: 10}, () => Array(9).fill("."));
    base.state = {board, human_side: "red", turn: "black", move_count: 20, legal_moves: []};
  } else if (kind === "pig_dice") {
    base.state = {human_score: 52, bot_score: 38, turn_total: 0, target_score: 50, turn: "human", last_roll: 5};
  } else if (kind === "blackjack") {
    base.state = {
      phase: "finished", dealer_hidden: false, dealer_total: 18,
      dealer_cards: [{rank: "K", suit: "spades"}, {rank: "8", suit: "hearts"}],
      hands: {"1": {value: 20, cards: [{rank: "Q", suit: "diamonds"}, {rank: "10", suit: "clubs"}]}},
    };
  } else if (kind === "turtle_soup") {
    base.state = {
      puzzle: {title: "雨夜铃声", surface: "电话响三声挂断。", solution: "报平安暗号。"},
      question_count: 3, discovered_fact_count: 3, key_fact_count: 3, hints_used: 0, hint_limit: 3, entries: [],
    };
  } else if (kind === "draw_guess") {
    base.state = {
      viewer_role: "drawer", answer: "向日葵", solved: outcome === "player", timed_out: false,
      guess_count: 1, max_guesses: 5, remaining_seconds: 60, revision: 1, strokes: [], guesses: [],
    };
  }
  return base;
}

test("CSS 静态令牌审计：native.css 与 app.css 同时提供浅色暖纸与深翠暗夜令牌及 embed 隐藏规则", () => {
  assert.match(nativeHtml, /data-native-theme-ready="1"/);
  assert.match(nativeHtml, /data-companion-theme-native="1"/);
  assert.match(nativeHtml, /id="themeToggle"/);
  assert.match(nativeHtml, /id="resultBanner"/);
  assert.match(nativeHtml, /id="companionPresence"/);

  assert.match(nativeCss, /:root\[data-theme="light"\]/);
  assert.match(nativeCss, /--bg:\s*#F6F8F5/i);
  assert.match(nativeCss, /--surface:\s*#FFFFFF/i);
  assert.match(nativeCss, /--line:\s*#DDE6DF/i);
  assert.match(nativeCss, /--ink:\s*#1B2821/i);
  assert.match(nativeCss, /--accent:\s*#2D6A4F/i);
  assert.match(nativeCss, /--ttt-cell-bg:\s*#EEF3EE/i);
  assert.doesNotMatch(nativeCss, /#A3E635|#1E2922/i);

  assert.match(nativeCss, /:root\[data-theme="dark"\]/);
  assert.match(nativeCss, /--bg:\s*#111D18/i);
  assert.match(nativeCss, /--surface:\s*#182A23/i);
  assert.match(nativeCss, /--line:\s*#28463B/i);
  assert.match(nativeCss, /--accent:\s*#63C796/i);
  assert.match(nativeCss, /:root\[data-embed="1"\]\s+\.game-topbar\s*\{\s*display:\s*none;\s*\}/);
  assert.match(nativeCss, /:root\[data-embed="1"\]\s+\.playfield-title-group\s*\{\s*display:\s*none;\s*\}/);

  assert.match(legacyHtml, /data-native-theme-ready="1"/);
  assert.match(legacyHtml, /data-companion-theme-native="1"/);
  assert.match(legacyHtml, /id="roomThemeToggle"/);
  assert.match(legacyHtml, /id="roomResultBanner"/);
  assert.match(legacyCss, /:root\[data-theme="light"\]/);
  assert.match(legacyCss, /:root\[data-theme="dark"\]/);
  assert.match(legacyCss, /:root\[data-embed="1"\]\s+\.topbar\s*\{\s*display:\s*none;\s*\}/);
});

test("主题参数 ?theme=light|dark、?embed=1 与页内主题切换开关及持久化正常工作", async () => {
  const lightGame = sampleFinishedGame("tictactoe", "player");
  lightGame.status = "active";
  lightGame.outcome = null;
  lightGame.result = null;

  const darkView = await mountNative(lightGame, {search: "?theme=dark&embed=1&partner=%E9%9D%92%E7%A6%BE"});
  assert.equal(darkView.rootEl.getAttribute("data-theme"), "dark");
  assert.equal(darkView.rootEl.getAttribute("data-companion-theme"), "dark");
  assert.equal(darkView.rootEl.getAttribute("data-native-theme-ready"), "1");
  assert.equal(darkView.rootEl.getAttribute("data-companion-theme-native"), "1");
  assert.equal(darkView.rootEl.getAttribute("data-embed"), "1");
  assert.equal(darkView.metaTheme.getAttribute("content"), "#111D18");

  // 点击页内主题切换按钮可切回浅色暖纸并保存到 localStorage
  darkView.$("themeToggle").listeners.click();
  assert.equal(darkView.rootEl.getAttribute("data-theme"), "light");
  assert.equal(darkView.metaTheme.getAttribute("content"), "#F6F8F5");
  assert.equal(darkView.store["companion-game-theme"], "light");

  // 未指定 ?theme= 时默认使用浅色暖纸，且在系统暗色偏好下跟随暗色
  const defaultLight = await mountNative(lightGame);
  assert.equal(defaultLight.rootEl.getAttribute("data-theme"), "light");
  assert.equal(defaultLight.rootEl.getAttribute("data-embed"), null);

  const systemDark = await mountNative(lightGame, {darkMedia: true});
  assert.equal(systemDark.rootEl.getAttribute("data-theme"), "dark");
});

test("伙伴名称与头像同步、XSS 防护及零冷漠“陪伴者”文案覆盖全部 7 款游戏", async () => {
  // 1. 服务端同步伙伴名与合法头像
  const activeDraw = {
    game_id: "draw-partner-1", game_type: "draw_guess", status: "active", outcome: null, moves: [],
    state: {
      viewer_role: "drawer", answer: "向日葵", guess_count: 0, max_guesses: 5,
      remaining_seconds: 120, revision: 0, strokes: [], guesses: [],
    },
  };
  const synced = await mountNative(activeDraw, {
    partner: {name: "青禾", avatar_url: "/api/native/tok/avatar"},
  });
  assert.match(synced.$("gameBoard").textContent, /青禾的猜测/);
  assert.match(synced.$("actionControls").textContent, /让青禾猜/);
  assert.match(synced.$("companionPresence").textContent, /青禾/);
  const avatarImg = descendants(synced.$("companionAvatar")).find((el) => el.tag === "img");
  assert.ok(avatarImg);
  assert.equal(avatarImg.getAttribute("src"), "/api/native/tok/avatar");
  assert.doesNotMatch(synced.$("gameBoard").textContent, /陪伴者/);

  // 2. 恶意 ?partner= XSS 载荷绝不进入 innerHTML，仅作纯文本转义并限制长度展示，且拒绝 javascript: 头像
  const xssPayload = '<img src=x onerror="alert(1)">';
  const xssView = await mountNative(activeDraw, {
    search: `?partner=${encodeURIComponent(xssPayload)}`,
    partner: {name: "安全名", avatar_url: "javascript:alert(1)"},
  });
  const allNodes = [...xssView.elements.values()].flatMap(descendants);
  assert.equal(allNodes.some((el) => el._rawInnerHtmlAssigned), false);
  assert.equal(allNodes.some((el) => el.tag === "img"), false);
  assert.match(xssView.$("actionControls").textContent, /让<img src=x onerror="aler猜/);
  assert.equal(xssView.$("actionControls").textContent.includes("alert(1)"), false);

  // 3. 全部 7 款游戏终局渲染均零“陪伴者”，并使用真实伙伴名与赛后互动语
  for (const kind of ["gomoku", "xiangqi", "tictactoe", "draw_guess", "turtle_soup", "blackjack", "pig_dice"]) {
    const view = await mountNative(sampleFinishedGame(kind, "bot"), {
      search: "?partner=%E6%99%B4%E5%B2%9A",
    });
    const combinedText = [
      view.$("gameSummary").textContent,
      view.$("resultBanner").textContent,
      view.$("gameBoard").textContent,
      view.$("gameHistory").textContent,
      view.$("companionPresence").textContent,
    ].join(" ");
    assert.doesNotMatch(combinedText, /陪伴者/, `${kind} should never show 陪伴者`);
    assert.match(view.$("resultBanner").textContent, /晴岚/, `${kind} result banner should include partner name`);
  }
});

test("全部 7 款游戏终局展示显著「🔄 再来一局」按钮，点击后调用 /rematch 并平滑切入新一局", async () => {
  for (const kind of ["gomoku", "xiangqi", "tictactoe", "draw_guess", "turtle_soup", "blackjack", "pig_dice"]) {
    const finished = sampleFinishedGame(kind, "player");
    const nextActive = {
      ...finished,
      game_id: `game-${kind}-round-2`,
      status: "active",
      outcome: null,
      result: null,
    };
    const view = await mountNative(finished, {
      search: "?theme=light&embed=1&partner=%E9%9D%92%E7%A6%BE",
      onRematch: async () => ({
        rematched: true,
        previous_game_id: finished.game_id,
        ticket: `rematch-${kind}-ticket-1234567890123456`,
        room_url: `/native/rematch-${kind}-ticket-1234567890123456`,
        game: nextActive,
        result: null,
        partner: {name: "青禾", avatar_url: ""},
      }),
    });
    assert.equal(view.$("resultBanner").hidden, false, `${kind} should show resultBanner`);
    const rematchBtn = descendants(view.$("resultBanner")).find((el) => el.dataset.action === "rematch");
    assert.ok(rematchBtn, `${kind} should render rematch button`);
    assert.match(rematchBtn.textContent, /再来一局/);
    assert.equal(rematchBtn.disabled, false);

    rematchBtn.listeners.click();
    await flush();

    const rematchPost = view.requests.find((req) => req.url.endsWith("/rematch") && req.options.method === "POST");
    assert.ok(rematchPost, `${kind} should POST /rematch`);
    assert.equal(view.$("resultBanner").hidden, true, `${kind} should hide banner once rematched`);
    assert.equal(
      view.historyCalls[0],
      `/native/rematch-${kind}-ticket-1234567890123456?theme=light&embed=1&partner=%E9%9D%92%E7%A6%BE`,
    );
    assert.equal(view.bridgeRematches.length, 1);
    assert.equal(view.bridgeRematches[0].gameId, nextActive.game_id);
    assert.equal(view.parentMessages.some((m) => m.payload.type === "companion_game_rematch"), true);
  }
});

test("自动结构化战绩事件 companion_game_finished 精准覆盖胜/负/平、去重且再来一局后可再次触发", async () => {
  for (const [outcome, expectedWinner] of [["player", "user"], ["bot", "companion"], ["draw", "draw"]]) {
    const finished = sampleFinishedGame("gomoku", outcome);
    let currentGame = finished;
    const view = await mountNative(finished, {
      search: "?partner=%E9%9D%92%E7%A6%BE",
      fetchState: async () => ({game: currentGame, result: currentGame.result, partner: {name: "青禾", avatar_url: ""}}),
      onRematch: async () => {
        currentGame = {...finished, game_id: `game-round-2-${outcome}`, status: "active", outcome: null, result: null};
        return {
          rematched: true,
          previous_game_id: finished.game_id,
          ticket: "ticket-round-2-12345678901234567890",
          room_url: "/native/ticket-round-2-12345678901234567890",
          game: currentGame,
          result: null,
          partner: {name: "青禾", avatar_url: ""},
        };
      },
    });

    const finishedPosts = view.parentMessages.filter((m) => m.payload.type === "companion_game_finished");
    assert.equal(finishedPosts.length, 1);
    assert.equal(finishedPosts[0].payload.winner, expectedWinner);
    assert.equal(finishedPosts[0].payload.game_id, finished.game_id);
    assert.equal(finishedPosts[0].payload.room_id, finished.game_id);
    assert.equal(finishedPosts[0].payload.finished_at, 1733100000);
    assert.equal(view.bridgeFinished.length, 1);
    assert.equal(view.bridgeFinished[0].winner, expectedWinner);

    // 轮询同一终局不会重复上报
    await view.poll();
    await view.poll();
    assert.equal(view.parentMessages.filter((m) => m.payload.type === "companion_game_finished").length, 1);
    assert.equal(view.bridgeFinished.length, 1);

    // 点击再来一局并完成第二局后，重新精准上报一次
    const rematchBtn = descendants(view.$("resultBanner")).find((el) => el.dataset.action === "rematch");
    rematchBtn.listeners.click();
    await flush();
    currentGame = {
      ...finished,
      game_id: `game-round-2-${outcome}`,
      status: "finished",
      outcome,
      result: {...finished.result, game_id: `game-round-2-${outcome}`, room_id: `game-round-2-${outcome}`},
    };
    await view.poll();
    assert.equal(view.parentMessages.filter((m) => m.payload.type === "companion_game_finished").length, 2);
    assert.equal(view.bridgeFinished.length, 2);
  }
});

test("传统 /room/ 页面 app.js 在 sandbox iframe（localStorage 抛错）下零崩溃、零 Bot 冷漠文案且 XSS 安全", async () => {
  const appSource = fs.readFileSync(path.join(webDir, "app.js"), "utf8");
  const elements = new Map();
  const makeCanvasCtx = () => ({
    clearRect() {}, fillRect() {}, beginPath() {}, moveTo() {}, lineTo() {}, stroke() {},
    arc() {}, fill() {}, save() {}, restore() {}, translate() {}, scale() {},
    fillText() {}, strokeRect() {}, roundRect() {},
  });
  const $ = (id) => {
    if (!elements.has(id)) {
      const el = new Element(id === "board" || id === "drawCanvas" ? "canvas" : "div");
      el.width = 760;
      el.height = 760;
      el.style = {};
      el.value = "";
      el.checked = false;
      el.scrollHeight = 40;
      el.scrollTop = 0;
      el.clientHeight = 40;
      el.offsetWidth = 100;
      el.getContext = makeCanvasCtx;
      el.querySelector = () => new Element("span");
      el.focus = () => {};
      elements.set(id, el);
    }
    return elements.get(id);
  };
  const rootEl = new Element("html");
  const metaTheme = new Element("meta");
  const sideButtons = [new Element("button"), new Element("button"), new Element("button")];
  const progressLabels = [new Element("dt"), new Element("dt"), new Element("dt"), new Element("dt")];
  const sampleRoom = {
    room_id: "room-sandbox-1",
    game_type: "turtle_soup",
    turtle_soup_mode: "player_host",
    difficulty: "normal",
    status: "rematch_pending",
    is_player: true,
    player_confirmed: true,
    visitor_number: 1,
    visitor_display_name: "玩家A",
    partner: {name: "青禾", avatar_url: ""},
    score: {human: 1, bot: 0, draws: 0, games: 1},
    result: {type: "companion_game_finished", game_id: "room-sandbox-1", room_id: "room-sandbox-1", game_type: "turtle_soup", winner: "user", finished_at: 1733100000},
    visitors: [{number: 1, display_name: "玩家A", online: true, is_player: true}],
    messages: [{id: 1, role: "bot", content: "再来一局吧"}],
    game: {mode: "player_host", finished: true, bot_solved: false, entries: [{kind: "reverse", player_number: 1, prompt: "线索", response: "推理", pending: false}]},
  };
  const document = {
    documentElement: rootEl,
    title: "",
    getElementById: $,
    createElement: (tag) => new Element(tag),
    querySelector: (sel) => {
      if (sel === 'meta[name="theme-color"]') return metaTheme;
      return new Element("div");
    },
    querySelectorAll: (sel) => {
      if (sel === "[data-side]") return sideButtons;
      if (sel === ".soup-progress dt") return progressLabels;
      return [];
    },
  };
  const win = {
    location: {
      href: "https://games.example/room/sandbox-room-token-1234567890123456?theme=light&embed=1&partner=%3Cimg%20onerror%3D1%3E",
      pathname: "/room/sandbox-room-token-1234567890123456",
      search: "?theme=light&embed=1&partner=%3Cimg%20onerror%3D1%3E",
    },
    parent: {postMessage() {}},
    URL,
    URLSearchParams,
    AbortController: function AbortController() { this.signal = {}; this.abort = () => {}; },
    fetch: async () => ({ok: true, json: async () => ({status: "ok", data: {visitor_token: "v-tok", room: sampleRoom}})}),
    setTimeout: () => 1,
    clearTimeout() {},
    addEventListener() {},
  };
  // Verify even throwing property getters on window.localStorage/sessionStorage (true sandboxed iframe) never crash
  Object.defineProperty(win, "localStorage", {
    configurable: true,
    get() { throw new Error("SecurityError: sandbox opaque origin"); },
  });
  Object.defineProperty(win, "sessionStorage", {
    configurable: true,
    get() { throw new Error("SecurityError: sandbox opaque origin"); },
  });
  const context = vm.createContext({document, window: win, URL, URLSearchParams});
  vm.runInContext(appSource, context);
  await flush();

  assert.equal(rootEl.getAttribute("data-theme"), "light");
  assert.equal(rootEl.getAttribute("data-embed"), "1");
  assert.equal(rootEl.getAttribute("data-native-theme-ready"), "1");
  assert.equal(rootEl.getAttribute("data-companion-theme-native"), "1");
  // Toggling theme when localStorage getter throws must not crash
  $("roomThemeToggle").listeners.click();
  assert.equal(rootEl.getAttribute("data-theme"), "dark");
  $("roomThemeToggle").listeners.click();
  assert.equal(rootEl.getAttribute("data-theme"), "light");
  // 所有动态名称均走 textContent（无 <img> 注入），且无冷漠“Bot”文案
  const renderedNodes = [...elements.values()].flatMap(descendants);
  assert.equal(renderedNodes.some((el) => el._rawInnerHtmlAssigned), false);
  assert.equal(renderedNodes.some((el) => el.tag === "img"), false);
  assert.match($("seatAction").textContent, /等待<img onerror=1>回应/);
  assert.doesNotMatch($("roomStatus").textContent, /\bBot\b/);
  assert.doesNotMatch($("seatAction").textContent, /\bBot\b/);
  assert.doesNotMatch($("soupTitle").textContent, /\bBot\b/);
});

test("安全存储封装与 prefers-reduced-motion 静态门禁 + 原生页沙箱 SecurityError 免疫", async () => {
  const appSource = fs.readFileSync(path.join(webDir, "app.js"), "utf8");
  for (const [label, css] of [["native.css", nativeCss], ["app.css", legacyCss]]) {
    assert.match(css, /@media\s*\(prefers-reduced-motion:\s*reduce\)/, `${label} missing prefers-reduced-motion`);
    assert.match(css, /animation-delay:\s*0ms\s*!important/, `${label} missing animation-delay reset`);
    assert.match(css, /transition-delay:\s*0ms\s*!important/, `${label} missing transition-delay reset`);
  }
  for (const [label, src] of [["native.js", nativeSource], ["app.js", appSource]]) {
    assert.match(src, /function\s+safeStorageGet\s*\(/, `${label} missing safeStorageGet`);
    assert.match(src, /function\s+safeStorageSet\s*\(/, `${label} missing safeStorageSet`);
    const stripped = src
      .replace(/function\s+safeStorageGet\s*\([^)]*\)\s*\{[\s\S]*?\n  \}/g, "")
      .replace(/function\s+safeStorageSet\s*\([^)]*\)\s*\{[\s\S]*?\n  \}/g, "");
    assert.doesNotMatch(stripped, /\b(?:localStorage|sessionStorage)\b/, `${label} has unguarded storage access`);
  }
  const nativeView = await mountNative(sampleFinishedGame("tictactoe", "player"), {
    partner: {name: "青禾", avatar_url: ""},
    search: "?embed=1",
    sandboxStorageThrows: true,
  });
  assert.equal(nativeView.rootEl.getAttribute("data-theme"), "light");
  nativeView.$("themeToggle").listeners.click();
  assert.equal(nativeView.rootEl.getAttribute("data-theme"), "dark");
  nativeView.$("themeToggle").listeners.click();
  assert.equal(nativeView.rootEl.getAttribute("data-theme"), "light");
});

test("五子棋放大镜使用双主题语义令牌（零刺眼硬编码）且后台标签页暂停 1.8s 轮询", async () => {
  const lensRules = nativeCss.match(/\.gomoku-lens[^{]*\{[^}]*\}/g) || [];
  assert.ok(lensRules.length >= 4, "应包含 .gomoku-lens 相关样式规则");
  for (const rule of lensRules) {
    assert.doesNotMatch(rule, /#[0-9a-fA-F]{3,8}\b/, `五子棋放大镜规则不得含硬编码 hex: ${rule}`);
  }
  const lensBlock = lensRules.join("\n");
  assert.match(lensBlock, /background:\s*var\(--surface-raised\)/);
  assert.match(lensBlock, /color:\s*var\(--ink\)/);
  assert.match(lensBlock, /border:\s*1px solid var\(--line-strong\)/);
  assert.match(lensBlock, /background:\s*var\(--surface-sunken\)/);
  assert.match(lensBlock, /border:\s*1\.5px solid var\(--coral\)/);
  assert.match(lensBlock, /border-color:\s*var\(--coral-ink\)/);

  const activeGame = sampleFinishedGame("gomoku", "player");
  activeGame.status = "active";
  activeGame.outcome = null;
  activeGame.result = null;
  const view = await mountNative(activeGame, {partner: {name: "青禾", avatar_url: ""}});
  const initialRequests = view.requests.length;
  assert.equal(view.intervalStats.sets, 1);
  assert.notEqual(view.intervalStats.activeId, null);
  const visHandlers = [...(view.docListeners.get("visibilitychange") || [])];
  assert.equal(visHandlers.length, 1, "应绑定 document.visibilitychange 监听");

  // 切至后台隐藏标签 -> 立即暂停轮询且不发请求
  view.document.visibilityState = "hidden";
  visHandlers.forEach((fn) => fn());
  await flush();
  assert.equal(view.intervalStats.clears, 1);
  assert.equal(view.intervalStats.activeId, null);
  assert.equal(view.requests.length, initialRequests);

  // 切回可见 -> 立即同步一次状态并恢复唯一轮询定时器
  view.document.visibilityState = "visible";
  visHandlers.forEach((fn) => fn());
  await flush();
  assert.equal(view.requests.length, initialRequests + 1, "切回可见时应立即拉取一次最新对局状态");
  assert.equal(view.intervalStats.sets, 2);
  assert.notEqual(view.intervalStats.activeId, null);

  // 可见态重复触发 visibilitychange 不得泄漏第二个定时器
  visHandlers.forEach((fn) => fn());
  await flush();
  assert.equal(view.intervalStats.sets, 2);

  // pagehide 清理定时器与 visibilitychange 监听器
  const pagehideHandlers = [...(view.winListeners.get("pagehide") || [])];
  pagehideHandlers.forEach((fn) => fn());
  assert.equal(view.intervalStats.activeId, null);
  assert.equal((view.docListeners.get("visibilitychange") || new Set()).size, 0);

  const requestsBeforeRestore = view.requests.length;
  const pageshowHandlers = [...(view.winListeners.get("pageshow") || [])];
  pageshowHandlers.forEach((fn) => fn({persisted: true}));
  await flush();
  assert.equal(view.requests.length, requestsBeforeRestore + 1);
  assert.notEqual(view.intervalStats.activeId, null);
  assert.equal(view.docListeners.get("visibilitychange")?.size, 1);
});

test("游戏房 /room/ 聊天框回车严格拦截中文 IME 组合态（isComposing 与 keyCode=229）", async () => {
  const appSource = fs.readFileSync(path.join(webDir, "app.js"), "utf8");
  const elements = new Map();
  let submitCount = 0;
  const $ = (id) => {
    if (!elements.has(id)) {
      const el = new Element(id === "board" || id === "drawCanvas" ? "canvas" : "div");
      el.width = 760; el.height = 760; el.style = {}; el.value = ""; el.checked = false;
      el.scrollHeight = 40; el.scrollTop = 0; el.clientHeight = 40; el.offsetWidth = 100;
      el.getContext = () => ({
        clearRect() {}, fillRect() {}, beginPath() {}, moveTo() {}, lineTo() {}, stroke() {},
        arc() {}, fill() {}, save() {}, restore() {}, translate() {}, scale() {},
        fillText() {}, strokeRect() {}, roundRect() {},
      });
      el.querySelector = () => new Element("span");
      el.focus = () => {};
      if (id === "chatComposer") el.requestSubmit = () => { submitCount += 1; };
      elements.set(id, el);
    }
    return elements.get(id);
  };
  const rootEl = new Element("html");
  const document = {
    documentElement: rootEl,
    title: "",
    getElementById: $,
    createElement: (tag) => new Element(tag),
    querySelector: () => new Element("div"),
    querySelectorAll: () => [],
  };
  const win = {
    location: {href: "https://games.example/room/ime-room-token-1234567890123456", pathname: "/room/ime-room-token-1234567890123456", search: ""},
    parent: {postMessage() {}},
    localStorage: {getItem: () => null, setItem() {}},
    sessionStorage: {getItem: () => null, setItem() {}},
    URL, URLSearchParams,
    AbortController: function AbortController() { this.signal = {}; this.abort = () => {}; },
    fetch: async () => ({ok: false, json: async () => ({status: "error"})}),
    setTimeout: () => 1,
    clearTimeout() {},
    addEventListener() {},
  };
  vm.runInContext(appSource, vm.createContext({document, window: win, URL, URLSearchParams}));
  await flush();

  const onKeydown = $("chatInput").listeners.keydown;
  assert.equal(typeof onKeydown, "function");

  let prevented = 0;
  onKeydown({key: "Enter", shiftKey: false, isComposing: true, keyCode: 13, preventDefault() { prevented += 1; }});
  onKeydown({key: "Enter", shiftKey: false, isComposing: false, keyCode: 229, preventDefault() { prevented += 1; }});
  onKeydown({key: "Enter", shiftKey: true, isComposing: false, keyCode: 13, preventDefault() { prevented += 1; }});
  assert.equal(submitCount, 0, "IME 组合态与 Shift+Enter 均不得误发聊天消息");
  assert.equal(prevented, 0);

  onKeydown({key: "Enter", shiftKey: false, isComposing: false, keyCode: 13, preventDefault() { prevented += 1; }});
  assert.equal(prevented, 1);
  assert.equal(submitCount, 1, "普通 Enter 应正常提交聊天消息");
});
