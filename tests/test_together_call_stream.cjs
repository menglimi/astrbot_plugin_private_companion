const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const source = fs.readFileSync(
  path.join(__dirname, "../astrbot_host/native_extensions/together/web/app.js"), "utf8",
);

function roomPage() {
  const contents = [];
  const document = {
    querySelector(selector) {
      if (selector === "#callTranscript") return contents[0];
      if (selector === "#watchTranscript") return contents[1];
      if (selector === "#workTranscript") return contents[2];
      if (selector === "#novelTranscript") return contents[3];
    },
    createElement() {
      return {
        children: [],
        appendChild(child) {
          child.parentElement = this;
          this.children.push(child);
        },
      };
    },
  };
  for (let index = 0; index < 4; index += 1) contents.push(document.createElement("div"));
  const window = { clearTimeout() {} };
  const startup = source.lastIndexOf("  bindEvents();");
  assert.ok(startup > 0);
  vm.runInNewContext(source.slice(0, startup) + `
    window.room = { state, handleServerMessage, revealSpeechMessage };
  })();`, { document, window });
  return { ...window.room, transcript: contents[0] };
}

test("the final translation can arrive before any audio starts", () => {
  const { handleServerMessage, revealSpeechMessage, transcript } = roomPage();
  handleServerMessage({
    type: "bot_text",
    replace_stream_bubble: true,
    stream_turn_id: "turn-1",
    text: "今天一起去散步吧。",
  });
  revealSpeechMessage({stream_turn_id: "turn-1", text: "今日は一緒に"});
  revealSpeechMessage({stream_turn_id: "turn-1", text: "散歩しよう。"});
  assert.equal(transcript.children.length, 1);
  assert.equal(transcript.children[0].children[0].textContent, "今天一起去散步吧。");
});

test("a late hangup is attached to the matching turn instead of unrelated audio", () => {
  const { state, handleServerMessage } = roomPage();
  const outgoing = { stream_turn_id: "turn-1" };
  const next = { stream_turn_id: "turn-2" };
  state.currentAudio = {};
  state.currentAudioItem = outgoing;
  state.audioQueue.push(next);
  handleServerMessage({ type: "after_playback_action", action: "hangup", stream_turn_id: "turn-1" });
  assert.equal(outgoing.after_playback_action, "hangup");
  assert.equal(next.after_playback_action, undefined);
});
