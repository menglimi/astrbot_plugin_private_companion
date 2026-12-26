/* Node CJS verification suite for Delivery Audit Ledger UI panel. */
"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");

const ROOT = path.resolve(__dirname, "..");
const COTTAGE = path.join(ROOT, "pages", "陪伴小屋");

function makeFakeElement() {
  const listeners = new Map();
  return {
    innerHTML: "",
    isConnected: true,
    addEventListener(type, fn) {
      if (!listeners.has(type)) listeners.set(type, []);
      listeners.get(type).push(fn);
    },
    removeEventListener(type, fn) {
      const list = listeners.get(type) || [];
      listeners.set(type, list.filter(f => f !== fn));
    },
    dispatch(type, event) {
      for (const fn of listeners.get(type) || []) fn(event);
    },
  };
}

async function flush(times = 4) {
  for (let i = 0; i < times; i++) {
    await new Promise(resolve => setImmediate(resolve));
  }
}

async function testChineseLocalizationNoRawJargon() {
  const panel = require(path.join(COTTAGE, "delivery-audit-panel.js"));

  const html = panel.renderLedgerMarkup({
    summary: {total: 4, sent: 1, skipped: 1, failed: 1, queued: 1, avg_latency_ms: 250, p95_latency_ms: 800},
    items: [
      {timestamp: "2026-12-06T12:00:00Z", kind: "proactive", status: "sent", scope_kind: "private", scope_key: "qq:private:u1", reason_code: "delivered", latency_ms: 250, owner: "proactive.contact"},
      {timestamp: "2026-12-06T11:59:00Z", kind: "inbound", status: "skipped", scope_kind: "group", scope_key: "qq:group:g1", reason_code: "group_llm_blocked", latency_ms: 0, owner: "inbound.intake"},
      {timestamp: "2026-12-06T11:58:00Z", kind: "background", status: "failed", scope_kind: "private", scope_key: "qq:private:u1", reason_code: "native_endpoint_rejected", latency_ms: 120, owner: "image.generate"},
      {timestamp: "2026-12-06T11:57:00Z", kind: "background", status: "failed", scope_kind: "private", scope_key: "qq:private:u1", reason_code: "native_endpoints_rejected", latency_ms: 150, owner: "image.generate"},
      {timestamp: "2026-12-06T11:56:00Z", kind: "background", status: "failed", scope_kind: "private", scope_key: "qq:private:u1", reason_code: "backend_request_invalid", latency_ms: 90, owner: "image.edit"},
      {timestamp: "2026-12-06T11:55:00Z", kind: "background", status: "unknown", scope_kind: "private", scope_key: "qq:private:u1", reason_code: "backend_result_unconfirmed", latency_ms: 6000, owner: "image.generate"},
      {timestamp: "2026-12-06T11:54:00Z", kind: "background", status: "failed", scope_kind: "private", scope_key: "qq:private:u1", reason_code: "comfyui_rejected", latency_ms: 80, owner: "image.generate"},
      {timestamp: "2026-12-06T11:53:00Z", kind: "background", status: "failed", scope_kind: "private", scope_key: "qq:private:u1", reason_code: "sd_webui_rejected", latency_ms: 80, owner: "image.generate"},
      {timestamp: "2026-12-06T11:52:00Z", kind: "background", status: "failed", scope_kind: "private", scope_key: "qq:private:u1", reason_code: "backend_rate_limited", latency_ms: 60, owner: "image.generate"},
      {timestamp: "2026-12-06T11:51:00Z", kind: "background", status: "failed", scope_kind: "private", scope_key: "qq:private:u1", reason_code: "custom_upstream_rejected", latency_ms: 60, owner: "image.generate"},
    ],
  });

  assert.match(html, /已送达/);
  assert.match(html, /已跳过/);
  assert.match(html, /投递失败/);
  assert.match(html, /等待回执/);
  assert.match(html, /待核实/);
  assert.match(html, /已成功投递/);
  assert.match(html, /本群陪伴回复已暂停/);
  assert.match(html, /生图端点拒绝了本次请求/);
  assert.match(html, /所有已配置生图端点均拒绝了请求/);
  assert.match(html, /生图请求参数或参考图不被该后端接受/);
  assert.match(html, /生图结果尚未收到上游确认回执/);
  assert.match(html, /ComfyUI 拒绝了本次工作流请求/);
  assert.match(html, /SD WebUI 拒绝了本次生图请求/);
  assert.match(html, /生图服务触发限流/);
  assert.match(html, /上游服务拒绝了本次请求/);
  assert.match(html, /主动联系/);
  assert.match(html, /入站准入过滤/);
  // Must NOT show raw English status parentheses, raw image error codes in visible text, or developer table names!
  assert.doesNotMatch(html, /\(sent\)|\(skipped\)|\(failed\)|\(queued\)/);
  assert.doesNotMatch(html, /<span class="audit-reason">(?:native_endpoint_rejected|native_endpoints_rejected|backend_request_invalid|backend_result_unconfirmed|comfyui_rejected|sd_webui_rejected)<\/span>/);
  assert.doesNotMatch(html, /Delivery Audit/);
  assert.doesNotMatch(html, /conversation_native_turns/);
}

async function testRapidFilterSwitchNotDroppedAndUnmountSafe() {
  const panel = require(path.join(COTTAGE, "delivery-audit-panel.js"));
  const pending = [];

  global.CompanionProduct = {
    async request(method, reqPath, query) {
      assert.equal(reqPath.startsWith("/"), false, "bridge path must not have leading '/': " + reqPath);
      assert.equal(reqPath, "delivery-audit");
      return new Promise((resolve, reject) => {
        pending.push({query, resolve, reject});
      });
    },
  };

  const host = makeFakeElement();
  panel.mount(host);
  await flush();
  assert.equal(pending.length, 1);
  assert.equal(pending[0].query.status, "all");

  // While initial load is STILL loading, user switches filter to "failed" -> MUST NOT be dropped!
  host.dispatch("change", {target: {matches: sel => sel === "[data-audit-status]", value: "failed"}});
  await flush();
  assert.equal(pending.length, 2, "filter switch while loading must fire fresh request instead of returning early");
  assert.equal(pending[1].query.status, "failed");

  // Resolve newer request (#2) first
  pending[1].resolve({
    summary: {total: 1, sent: 0, skipped: 0, failed: 1, queued: 0, avg_latency_ms: 500, p95_latency_ms: 500},
    scopes: ["qq:private:u1"],
    items: [{timestamp: "2026-12-06T12:00:00Z", kind: "outbound", status: "failed", scope_kind: "private", scope_key: "qq:private:u1", reason_code: "native_generation_failed", latency_ms: 500, owner: "conversation.reply"}],
  });
  await flush();
  assert.match(host.innerHTML, /回复生成异常中断/);

  // Older request (#1) arrives late -> MUST be discarded!
  pending[0].resolve({
    summary: {total: 9, sent: 9, skipped: 0, failed: 0, queued: 0, avg_latency_ms: 100, p95_latency_ms: 100},
    scopes: [],
    items: [{timestamp: "2026-12-06T11:00:00Z", kind: "outbound", status: "sent", scope_kind: "private", scope_key: "qq:private:stale", reason_code: "native_reply_sent", latency_ms: 100, owner: "conversation.reply"}],
  });
  await flush();
  assert.match(host.innerHTML, /回复生成异常中断/);
  assert.doesNotMatch(host.innerHTML, /qq:private:stale/);

  // IME composition Enter (isComposing=true or keyCode=229) must NOT trigger premature load
  let imePrevented = 0;
  host.dispatch("keydown", {
    key: "Enter",
    isComposing: true,
    keyCode: 13,
    preventDefault() { imePrevented++; },
    target: {matches: sel => sel === "[data-audit-q]"},
  });
  host.dispatch("keydown", {
    key: "Enter",
    isComposing: false,
    keyCode: 229,
    preventDefault() { imePrevented++; },
    target: {matches: sel => sel === "[data-audit-q]"},
  });
  await flush();
  assert.equal(pending.length, 2, "IME composition Enter must not fire audit request");
  assert.equal(imePrevented, 0, "IME composition Enter must not call preventDefault");

  // Normal Enter key in search input triggers load
  let normalPrevented = 0;
  host.dispatch("keydown", {
    key: "Enter",
    isComposing: false,
    keyCode: 13,
    preventDefault() { normalPrevented++; },
    target: {matches: sel => sel === "[data-audit-q]"},
  });
  await flush();
  assert.equal(normalPrevented, 1);
  assert.equal(pending.length, 3);

  // Unmount mid-flight -> late resolve must not throw!
  panel.unmount();
  pending[2].resolve({summary: {total: 0}, scopes: [], items: []});
  await flush();
}

function testStaticContracts() {
  const js = fs.readFileSync(path.join(COTTAGE, "delivery-audit-panel.js"), "utf8");
  const css = fs.readFileSync(path.join(COTTAGE, "delivery-audit-panel.css"), "utf8");
  const indexHtml = fs.readFileSync(path.join(COTTAGE, "index.html"), "utf8");
  const productJs = fs.readFileSync(path.join(COTTAGE, "product-page.js"), "utf8");

  assert.doesNotMatch(js, /\(sent\)|\(skipped\)|\(failed\)|\(queued\)/);
  assert.doesNotMatch(js, /Delivery Audit/);
  assert.doesNotMatch(js, /\bv7\b/i);
  assert.match(css, /min-width:\s*620px/);
  assert.match(css, /overflow-x:\s*auto/);
  assert.match(indexHtml, /delivery-audit-panel\.js\?v=[0-9a-f]{12}/);
  assert.match(productJs, /delivery_audit_request_invalid:/);
  assert.match(productJs, /delivery_audit_unavailable:/);
}

async function main() {
  await testChineseLocalizationNoRawJargon();
  await testRapidFilterSwitchNotDroppedAndUnmountSafe();
  testStaticContracts();
  console.log("ALL Delivery Audit Ledger UI CJS tests passed!");
}

main().catch(err => {
  console.error(err);
  process.exit(1);
});
