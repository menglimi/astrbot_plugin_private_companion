"use strict";

// Regression: the member editor's private-chat reply pane must expose the 15
// voice_prosody_* fields added in 7.6.11 (labels, choices and group membership),
// aligned with the cottage reply page, so a member override actually renders.

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const ROOT = path.resolve(__dirname, "..");
const EDITOR_PATH = path.join(ROOT, "pages", "关系与权限", "member-editor.js");
const REPLY_PAGE_PATH = path.join(ROOT, "pages", "陪伴小屋", "reply-page.js");
const IDENTITY_BUNDLE_PATH = path.join(ROOT, "pages", "陪伴小屋", "workspace-bundles", "identity.js");

const editorSource = fs.readFileSync(EDITOR_PATH, "utf8");
const replyPageSource = fs.readFileSync(REPLY_PAGE_PATH, "utf8");

const PROSODY_FIELDS = [
  "voice_prosody_enabled", "voice_prosody_rhythm", "voice_prosody_tidy",
  "voice_prosody_shape_enabled", "voice_prosody_emotion_shape", "voice_prosody_extension_id",
  "voice_prosody_zh_pitch", "voice_prosody_zh_tempo", "voice_prosody_zh_eq",
  "voice_prosody_ja_pitch", "voice_prosody_ja_tempo", "voice_prosody_ja_eq",
  "voice_prosody_en_pitch", "voice_prosody_en_tempo", "voice_prosody_en_eq",
];
const EQ_FIELDS = ["voice_prosody_zh_eq", "voice_prosody_ja_eq", "voice_prosody_en_eq"];

function extractBlock(startMarker, endMarker) {
  const start = editorSource.indexOf(startMarker);
  assert.ok(start >= 0, `missing marker: ${startMarker}`);
  const end = editorSource.indexOf(endMarker, start);
  assert.ok(end > start, `missing end marker: ${endMarker}`);
  return editorSource.slice(start, end);
}

function loadMemberStructures() {
  const context = vm.createContext({});
  const first = extractBlock("const replyLabels = {", "const normalizeReplyField");
  const groups = extractBlock("const replyGroups = [", "const tierLabels");
  vm.runInContext(
    first + "\n" + groups + "\nthis.__member = { replyLabels, replyChoices, replyHelps, replyGroups };",
    context,
    { filename: "member-editor.slice.js" },
  );
  return context.__member;
}

test("member-editor replyLabels cover all 15 voice_prosody_* fields with cottage-page labels", () => {
  const { replyLabels } = loadMemberStructures();
  for (const field of PROSODY_FIELDS) {
    assert.equal(typeof replyLabels[field], "string", `replyLabels missing ${field}`);
    assert.ok(replyLabels[field].trim().length > 0, `replyLabels[${field}] is empty`);
    const match = replyPageSource.match(new RegExp(field + ':\\s*"([^"]+)"'));
    assert.ok(match, `reply-page.js missing label for ${field}`);
    assert.equal(replyLabels[field], match[1], `label for ${field} must match reply-page.js`);
  }
});

test("member-editor replyGroups 语音回复 group lists all 15 voice_prosody_* fields", () => {
  const { replyGroups } = loadMemberStructures();
  const voiceGroup = replyGroups.find(group => group.title === "语音回复");
  assert.ok(voiceGroup, "member-editor replyGroups must keep the 语音回复 group");
  const missing = PROSODY_FIELDS.filter(field => !voiceGroup.fields.includes(field));
  assert.deepEqual(missing, [], "语音回复 group missing prosody fields");
  // No duplicates inside the group.
  assert.equal(new Set(voiceGroup.fields).size, voiceGroup.fields.length);
  // Every reply group field must also have a label so nothing falls back to raw keys.
  const { replyLabels } = loadMemberStructures();
  for (const group of replyGroups) {
    for (const field of group.fields) {
      if (field.startsWith("voice_prosody_")) assert.ok(replyLabels[field], `${field} missing label`);
    }
  }
});

test("member-editor replyChoices define off/warm for the three language EQ fields", () => {
  const { replyChoices } = loadMemberStructures();
  for (const field of EQ_FIELDS) {
    assert.deepEqual({ ...replyChoices[field] }, { off: "关闭", warm: "暖声均衡（+1 dB）" }, `choices mismatch for ${field}`);
  }
});

test("identity workspace bundle is regenerated with the prosody labels", () => {
  const bundle = fs.readFileSync(IDENTITY_BUNDLE_PATH, "utf8");
  for (const field of PROSODY_FIELDS) {
    assert.ok(bundle.includes(field), `identity bundle missing ${field}`);
  }
  assert.ok(bundle.includes("启用口语节奏与声学微调"));
  assert.ok(bundle.includes("暖声均衡（+1 dB）"));
});

test("member editor exposes the stream idle timeout next to the synthesis timeout", () => {
  const {replyGroups, replyLabels, replyHelps} = loadMemberStructures();
  const voice = replyGroups.find(group => group.title === "语音回复");
  const field = "voice_stream_read_idle_timeout_seconds";
  assert.ok(voice.fields.includes(field));
  assert.equal(replyLabels[field], "语音流读取空闲超时（秒）");
  assert.match(replyHelps[field], /0 关闭空闲计时/);
});
