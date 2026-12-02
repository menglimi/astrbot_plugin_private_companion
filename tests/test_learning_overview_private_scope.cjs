"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const HOST = "astrbot_plugin_private_companion";
const PREFIX = `/${HOST}/`;
const PAGE_DIR = path.join(__dirname, "..", "pages", "陪伴小屋");
const overviewSource = fs.readFileSync(path.join(PAGE_DIR, "learning-overview.js"), "utf8");
const appSource = fs.readFileSync(path.join(PAGE_DIR, "app.js"), "utf8");

function expressionPayload(learning = {state: "already_attempted", rules_per_turn: 2}) {
  return {settings: {private_learning_enabled: true}, learning};
}

function makeHarness(bridge, options = {}) {
  let currentBridge = bridge;
  const listeners = new Map();
  const attributes = {};
  const root = {
    isConnected: true,
    innerHTML: "",
    addEventListener: (name, cb) => listeners.set(name, cb),
    removeEventListener: name => listeners.delete(name),
    setAttribute: (name, value) => { attributes[name] = value; },
  };
  const window = {
    CompanionProduct: {
      bridgeNow: () => currentBridge,
      unwrap: value => value?.data ?? value,
    },
    lucide: {createIcons() {}},
  };
  const context = vm.createContext({
    window, setTimeout, clearTimeout, Date, Math, Number, Object, Array, String, Set, Map,
  });
  vm.runInContext(overviewSource, context);
  const page = context.window.CompanionLearningOverviewPage;
  const flush = () => new Promise(resolve => setTimeout(resolve, 0));

  return {
    page,
    root,
    attributes,
    setBridge(next) { currentBridge = next; },
    mount(extra = {}) {
      page.mount(root, {semantic: {global: true}, ...options, ...extra});
    },
    async settle() {
      for (let attempt = 0; attempt < 200; attempt += 1) {
        if (page.state?.loading === false) return;
        await flush();
      }
      assert.fail("learning overview did not settle");
    },
    click(selector) {
      listeners.get("click")?.({
        target: {closest: probe => (probe === selector ? {dataset: {}} : null)},
      });
    },
    visibleText() {
      return root.innerHTML.replace(/<[^>]+>/g, " ").replace(/\s+/g, " ").trim();
    },
  };
}

test("learningReviewSources({includeGroups:true}) 标记私聊/群聊作用域且不为群来源挂私聊成长路由", () => {
  const role = id => ({
    role_id: id,
    reply_api: `${PREFIX}targets/placeholder/roles/${id}/reply`,
    growth_api: `${PREFIX}targets/placeholder/roles/${id}/growth`,
  });
  const targets = [
    {bot_id: "bot-a", target_id: "group-first", scope_kind: "group", roles: [role("role-a")]},
    {bot_id: "bot-a", target_id: "private-second", scope_kind: "private", roles: [role("role-a")]},
  ];
  const selected = {bot_id: "bot-a", role_id: "role-a", target_id: null};
  const product = {
    targets: () => targets,
    role: () => role("role-a"),
    roleTarget: () => targets[0],
    selection: () => selected,
    roleSelection: () => ({...selected, target_id: targets[0].target_id}),
    targetLabel: target => target.target_id,
    roleLabel: item => item.role_id,
    choose: () => true,
    clearWindow: () => true,
  };
  const context = vm.createContext({
    product,
    window: {CompanionProduct: product, addEventListener() {}},
  });
  vm.runInContext(
    appSource.slice(appSource.indexOf("function learningRoleApi("), appSource.indexOf("function renderLearningPage(")),
    context,
  );
  const sources = context.learningReviewSources({includeGroups: true});
  assert.equal(sources.length, 2);
  assert.equal(sources[0].target.target_id, "group-first");
  assert.equal(sources[0].scope_kind, "group");
  assert.equal(sources[0].isPrivate, false);
  assert.equal(sources[0].growthApi, "");
  assert.equal(sources[0].api, "");
  assert.ok(sources[0].replyApi);

  assert.equal(sources[1].target.target_id, "private-second");
  assert.equal(sources[1].scope_kind, "private");
  assert.equal(sources[1].isPrivate, true);
  assert.ok(sources[1].growthApi);
});

test("(a) includeGroups 下群来源排在私聊来源之前时，优先取活跃私聊权限而不误报权限尚未开启", async () => {
  for (const groupReason of ["scope_not_private", "group_action_unavailable", "private_task_required"]) {
    const groupSource = {
      key: "group-1",
      label: "群聊 · 示例群 · 角色 A",
      target: {target_id: "group-1", scope_kind: "group"},
      growthApi: `${PREFIX}targets/group-1/roles/role-a/growth`,
      replyApi: `${PREFIX}targets/group-1/roles/role-a/reply`,
    };
    const privateSource = {
      key: "private-1",
      label: "用户 · 私聊对象 · 角色 A",
      target: {target_id: "private-1", scope_kind: "private"},
      growthApi: `${PREFIX}targets/private-1/roles/role-a/growth`,
      replyApi: `${PREFIX}targets/private-1/roles/role-a/reply`,
    };
    const h = makeHarness({
      apiGet: async route => {
        if (route === "semantic") return {status: "ok", data: {settings: {learning_interval_seconds: 21600}}};
        if (route.endsWith("/expression")) return {status: "ok", data: expressionPayload()};
        if (route.endsWith("/style") || route.endsWith("/progress")) return {status: "ok", data: {items: []}};
        if (route.endsWith("/self-review")) {
          const isGroup = route.includes("group-1");
          return {
            status: "ok",
            data: {
              items: [],
              status: isGroup
                ? {state: "blocked", code: "source_scope_mismatch"}
                : {state: "succeeded", last_run_at: "2026-11-23T01:12:00+08:00"},
            },
          };
        }
        if (route.includes("group-1")) {
          return {
            status: "ok",
            data: {
              items: [],
              access: {
                settings: {read_enabled: false, proposals_enabled: false},
                effective: {
                  read_enabled: {allowed: false, reason: groupReason},
                  proposals_enabled: {allowed: false, reason: groupReason},
                },
              },
            },
          };
        }
        return {
          status: "ok",
          data: {
            items: [],
            access: {
              settings: {read_enabled: true, proposals_enabled: true},
              effective: {
                read_enabled: {allowed: true, reason: null},
                proposals_enabled: {allowed: true, reason: null},
              },
            },
          },
        };
      },
    });
    h.mount({sources: [groupSource, privateSource]});
    await h.settle();

    assert.equal(h.page.state.onlyGroupSources, false);
    assert.equal(h.page.state.access?.effective?.proposals_enabled?.allowed, true);
    assert.equal(h.page.state.review?.state, "succeeded");
    const visible = h.visibleText();
    assert.doesNotMatch(visible, /权限尚未开启/);
    assert.doesNotMatch(visible, /成长提案权限不可用/);
    assert.doesNotMatch(visible, /尚未开启成长提案权限/);
    assert.doesNotMatch(visible, /仅支持私聊/);
    assert.match(visible, /每日复盘：最近一次已产出/);
    h.page.unmount();
  }
});

test("(a-ext) 多个私聊来源并存时，优先取已生效的私聊成长权限（即使未授权私聊或群聊排在前面）", async () => {
  const sources = [
    {
      key: "group-1",
      label: "群聊 · 示例群 · 角色 A",
      target: {target_id: "group-1", scope_kind: "group"},
      replyApi: `${PREFIX}targets/group-1/roles/role-a/reply`,
    },
    {
      key: "private-off",
      label: "用户 · 私聊一 · 角色 A",
      target: {target_id: "private-off", scope_kind: "private"},
      growthApi: `${PREFIX}targets/private-off/roles/role-a/growth`,
      replyApi: `${PREFIX}targets/private-off/roles/role-a/reply`,
    },
    {
      key: "private-on",
      label: "用户 · 私聊二 · 角色 A",
      target: {target_id: "private-on", scope_kind: "private"},
      growthApi: `${PREFIX}targets/private-on/roles/role-a/growth`,
      replyApi: `${PREFIX}targets/private-on/roles/role-a/reply`,
    },
  ];
  const h = makeHarness({
    apiGet: async route => {
      if (route === "semantic") return {status: "ok", data: {settings: {learning_interval_seconds: 21600}}};
      if (route.endsWith("/expression")) return {status: "ok", data: expressionPayload()};
      if (route.endsWith("/style") || route.endsWith("/progress")) return {status: "ok", data: {items: []}};
      if (route.endsWith("/self-review")) return {status: "ok", data: {items: [], status: {state: "succeeded"}}};
      if (route.includes("private-off")) {
        return {
          status: "ok",
          data: {
            items: [],
            access: {
              settings: {read_enabled: false, proposals_enabled: false},
              effective: {
                read_enabled: {allowed: false, reason: "authorization_missing"},
                proposals_enabled: {allowed: false, reason: "authorization_missing"},
              },
            },
          },
        };
      }
      return {
        status: "ok",
        data: {
          items: [],
          access: {
            settings: {read_enabled: true, proposals_enabled: true},
            effective: {
              read_enabled: {allowed: true, reason: null},
              proposals_enabled: {allowed: true, reason: null},
            },
          },
        },
      };
    },
  });
  h.mount({sources});
  await h.settle();

  assert.equal(h.page.state.access?.effective?.proposals_enabled?.allowed, true);
  assert.doesNotMatch(h.visibleText(), /权限尚未开启|成长提案权限不可用|仅支持私聊/);
  h.page.unmount();
});

test("(b) 仅存在群聊来源时，明确提示仅支持私聊（当前未选私聊来源），绝不误报权限尚未开启", async () => {
  const cases = [
    {
      name: "群来源返回 scope_not_private",
      source: {
        key: "group-1",
        label: "群聊 · 示例群 · 角色 A",
        target: {target_id: "group-1", scope_kind: "group"},
        growthApi: `${PREFIX}targets/group-1/roles/role-a/growth`,
        replyApi: `${PREFIX}targets/group-1/roles/role-a/reply`,
      },
      reason: "scope_not_private",
    },
    {
      name: "群来源返回 group_action_unavailable",
      source: {
        key: "group-2",
        label: "群聊 · 示例群二 · 角色 A",
        target: {target_id: "group-2", scope_kind: "group"},
        growthApi: `${PREFIX}targets/group-2/roles/role-a/growth`,
        replyApi: `${PREFIX}targets/group-2/roles/role-a/reply`,
      },
      reason: "group_action_unavailable",
    },
    {
      name: "群来源无 growthApi（真实 GroupTarget 结构）",
      source: {
        key: "group-3",
        label: "群聊 · 示例群三 · 角色 A",
        target: {target_id: "group-3", scope_kind: "group"},
        growthApi: "",
        replyApi: `${PREFIX}targets/group-3/roles/role-a/reply`,
      },
      reason: null,
    },
  ];

  for (const scenario of cases) {
    const h = makeHarness({
      apiGet: async route => {
        if (route === "semantic") return {status: "ok", data: {settings: {learning_interval_seconds: 21600}}};
        if (route.endsWith("/expression")) return {status: "ok", data: expressionPayload()};
        if (route.endsWith("/style") || route.endsWith("/progress") || route.endsWith("/self-review")) {
          return {status: "ok", data: {items: []}};
        }
        return {
          status: "ok",
          data: {
            items: [],
            access: scenario.reason ? {
              settings: {read_enabled: false, proposals_enabled: false},
              effective: {
                read_enabled: {allowed: false, reason: scenario.reason},
                proposals_enabled: {allowed: false, reason: scenario.reason},
              },
            } : null,
          },
        };
      },
    });
    h.mount({sources: [scenario.source]});
    await h.settle();

    assert.equal(h.page.state.onlyGroupSources, true, scenario.name);
    const html = h.root.innerHTML;
    const visible = h.visibleText();
    assert.match(visible, /仅支持私聊（当前未选私聊来源）/, scenario.name);
    assert.match(html, /<p class="lh-inline-status is-neutral"[^>]*>[\s\S]*?仅支持私聊（当前未选私聊来源）/, scenario.name);
    assert.doesNotMatch(visible, /权限尚未开启/, scenario.name);
    assert.doesNotMatch(visible, /成长提案权限不可用/, scenario.name);
    assert.doesNotMatch(visible, /尚未开启成长提案权限/, scenario.name);
    assert.doesNotMatch(visible, /scope_not_private|group_action_unavailable|private_task_required/, scenario.name);
    h.page.unmount();
  }
});

test("(c) 私聊来源确实未开启权限时，仍正确报告权限尚未开启或对应未开启原因", async () => {
  const groupSource = {
    key: "group-1",
    label: "群聊 · 示例群 · 角色 A",
    target: {target_id: "group-1", scope_kind: "group"},
    growthApi: `${PREFIX}targets/group-1/roles/role-a/growth`,
    replyApi: `${PREFIX}targets/group-1/roles/role-a/reply`,
  };
  const privateSource = {
    key: "private-1",
    label: "用户 · 私聊对象 · 角色 A",
    target: {target_id: "private-1", scope_kind: "private"},
    growthApi: `${PREFIX}targets/private-1/roles/role-a/growth`,
    replyApi: `${PREFIX}targets/private-1/roles/role-a/reply`,
  };

  // c1: 群来源排前面返回 scope_not_private，但私聊来源本身处于未开启状态（如未映射内部拒绝码 authorization_revoked）
  // 必须选中私聊来源并报告「权限尚未开启」，而不是误报「仅支持私聊」。
  const disabledMixed = makeHarness({
    apiGet: async route => {
      if (route === "semantic") return {status: "ok", data: {settings: {learning_interval_seconds: 21600}}};
      if (route.endsWith("/expression")) return {status: "ok", data: expressionPayload()};
      if (route.endsWith("/style") || route.endsWith("/progress") || route.endsWith("/self-review")) {
        return {status: "ok", data: {items: []}};
      }
      if (route.includes("group-1")) {
        return {
          status: "ok",
          data: {
            items: [],
            access: {
              settings: {read_enabled: false, proposals_enabled: false},
              effective: {
                read_enabled: {allowed: false, reason: "scope_not_private"},
                proposals_enabled: {allowed: false, reason: "scope_not_private"},
              },
            },
          },
        };
      }
      return {
        status: "ok",
        data: {
          items: [],
          access: {
            settings: {read_enabled: false, proposals_enabled: false},
            effective: {
              read_enabled: {allowed: false, reason: "authorization_revoked"},
              proposals_enabled: {allowed: false, reason: "authorization_revoked"},
            },
          },
        },
      };
    },
  });
  disabledMixed.mount({sources: [groupSource, privateSource]});
  await disabledMixed.settle();

  assert.equal(disabledMixed.page.state.onlyGroupSources, false);
  assert.match(disabledMixed.root.innerHTML, /lh-inline-status is-warn/);
  assert.match(disabledMixed.visibleText(), /成长提案权限不可用（权限尚未开启）/);
  assert.doesNotMatch(disabledMixed.visibleText(), /仅支持私聊/);
  assert.doesNotMatch(disabledMixed.visibleText(), /authorization_revoked|scope_not_private/);
  disabledMixed.page.unmount();

  // c2: 仅私聊来源且 proposals_enabled 关闭、无显式 reason -> 仍提示「尚未开启成长提案权限」
  const disabledNoReason = makeHarness({
    apiGet: async route => {
      if (route === "semantic") return {status: "ok", data: {settings: {learning_interval_seconds: 21600}}};
      if (route.endsWith("/expression")) return {status: "ok", data: expressionPayload()};
      if (route.endsWith("/style") || route.endsWith("/progress") || route.endsWith("/self-review")) {
        return {status: "ok", data: {items: []}};
      }
      return {
        status: "ok",
        data: {
          items: [],
          access: {
            settings: {read_enabled: false, proposals_enabled: false},
            effective: {
              read_enabled: {allowed: false, reason: null},
              proposals_enabled: {allowed: false, reason: null},
            },
          },
        },
      };
    },
  });
  disabledNoReason.mount({sources: [privateSource]});
  await disabledNoReason.settle();

  assert.match(disabledNoReason.root.innerHTML, /lh-inline-status is-warn/);
  assert.match(disabledNoReason.visibleText(), /尚未开启成长提案权限/);
  assert.doesNotMatch(disabledNoReason.visibleText(), /仅支持私聊/);
  disabledNoReason.page.unmount();
});

test("存在私聊来源但私聊未返回 access 时，不借用群聊的 scope_not_private 冒充私聊权限；动态刷新新增私聊来源后状态自动清除", async () => {
  const groupSource = {
    key: "group-1",
    label: "群聊 · 示例群 · 角色 A",
    target: {target_id: "group-1", scope_kind: "group"},
    growthApi: `${PREFIX}targets/group-1/roles/role-a/growth`,
    replyApi: `${PREFIX}targets/group-1/roles/role-a/reply`,
  };
  const privateSourceNoAccess = {
    key: "private-no-access",
    label: "用户 · 私聊对象 · 角色 A",
    target: {target_id: "private-no-access", scope_kind: "private"},
    growthApi: `${PREFIX}targets/private-no-access/roles/role-a/growth`,
    replyApi: `${PREFIX}targets/private-no-access/roles/role-a/reply`,
  };
  const privateSourceActive = {
    key: "private-active",
    label: "用户 · 活跃私聊 · 角色 A",
    target: {target_id: "private-active", scope_kind: "private"},
    growthApi: `${PREFIX}targets/private-active/roles/role-a/growth`,
    replyApi: `${PREFIX}targets/private-active/roles/role-a/reply`,
  };

  let currentSources = [groupSource, privateSourceNoAccess];
  const h = makeHarness({
    apiGet: async route => {
      if (route === "semantic") return {status: "ok", data: {settings: {learning_interval_seconds: 21600}}};
      if (route.endsWith("/expression")) return {status: "ok", data: expressionPayload()};
      if (route.endsWith("/style") || route.endsWith("/progress") || route.endsWith("/self-review")) {
        return {status: "ok", data: {items: []}};
      }
      if (route.includes("group-1")) {
        return {
          status: "ok",
          data: {
            items: [],
            access: {
              settings: {read_enabled: false, proposals_enabled: false},
              effective: {
                read_enabled: {allowed: false, reason: "scope_not_private"},
                proposals_enabled: {allowed: false, reason: "scope_not_private"},
              },
            },
          },
        };
      }
      if (route.includes("private-active")) {
        return {
          status: "ok",
          data: {
            items: [],
            access: {
              settings: {read_enabled: true, proposals_enabled: true},
              effective: {
                read_enabled: {allowed: true, reason: null},
                proposals_enabled: {allowed: true, reason: null},
              },
            },
          },
        };
      }
      return {status: "ok", data: {items: []}};
    },
  });

  h.mount({sources: currentSources.slice(), getSources: () => currentSources.slice()});
  await h.settle();
  assert.equal(h.page.state.access, null);
  assert.equal(h.page.state.onlyGroupSources, false);
  assert.doesNotMatch(h.visibleText(), /权限尚未开启|仅支持私聊/);

  // 切换为仅群聊来源并刷新 -> 显示私聊限定说明
  currentSources = [groupSource];
  h.click("[data-lh-refresh]");
  await h.settle();
  assert.equal(h.page.state.onlyGroupSources, true);
  assert.match(h.visibleText(), /仅支持私聊（当前未选私聊来源）/);

  // 再加入活跃私聊来源并刷新 -> 立即恢复为正常生效态
  currentSources = [groupSource, privateSourceActive];
  h.click("[data-lh-refresh]");
  await h.settle();
  assert.equal(h.page.state.onlyGroupSources, false);
  assert.equal(h.page.state.access?.effective?.proposals_enabled?.allowed, true);
  assert.doesNotMatch(h.visibleText(), /权限尚未开启|仅支持私聊|成长提案权限不可用/);
  h.page.unmount();
});
