"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const source = fs.readFileSync(path.join(__dirname, "..", "pages", "陪伴小屋", "room-animation.js"), "utf8");
const actor = {id:"a", name:"小禾", enabled:true, ysm:{format:"cottage.ysm.v1", atlas:"data:image/png;base64,AA=="}};

function roomHarness(request) {
  let scope = "room1", studio, resident;
  const document = {
    body:{append() {}}, querySelectorAll:() => [], querySelector() {}, getElementById() {}, addEventListener() {},
    createElement(tag) {
      assert.equal(tag, "dialog");
      return {setAttribute() {}, addEventListener() {}, showModal() {}, close() {}, remove() {}};
    }
  };
  const window = {CompanionYsmStudio:{open(dialog, api) { studio = api; }}};
  const product = {
    roomLayoutScope:() => scope, relative:path => path, role:() => ({image_material_api:"images"}), request
  };
  const voxelController = {setActive() {}, setResident(value) { resident = value; }};
  vm.runInNewContext(source, {window, document, product, voxelController, route:"home", litePerformanceMode:false, toast() {}});
  return {
    api:window.CompanionRoomAnimation,
    get studio() { return studio; },
    get resident() { return resident; },
    switchRoom() { scope = "room2"; return this.api.sync(); }
  };
}

test("opening the built-in studio reads only the YSM view and hiding it never restores a legacy resident", async () => {
  const calls = [];
  const room = roomHarness(async (method, path, params) => {
    calls.push([method, path, params.view]);
    if (method === "GET") return {value:actor, version:"v1"};
    assert.equal(params.version, "v1");
    assert.equal(params.value.enabled, false);
    assert.equal(params.value.ysm, actor.ysm);
    return {version:"v2"};
  });
  await room.api.open();
  assert.equal(room.resident.presentation.mode, "ysm");
  assert.equal(room.studio.room.actor.value.name, actor.name);
  await room.studio.save({...actor, enabled:false});
  assert.equal(room.api.opened, false);
  assert.equal(room.resident, null);
  assert.deepEqual(calls, [["GET", "page/room-animation", "ysm"], ["POST", "page/room-animation", "ysm"]]);
});

test("the gallery handles malformed inventories and filters archived or missing images", async () => {
  const inventories = [null, {}, {references:null}, {references:"disabled"}, {references:[
    null, {state:"active"}, {asset_id:"1", state:"archived"}, {asset_id:"2", state:"active"}
  ]}];
  const room = roomHarness(async (_, path) => path === "images" ? inventories.shift() : {version:"", value:null});
  await room.api.open();
  const refs = () => room.studio.process({action:"references"});
  for (let i = 0; i < 4; i++) assert.equal((await refs()).length, 0);
  assert.deepEqual(JSON.parse(JSON.stringify(await refs())), [{asset_id:"2", label:"参考图"}]);
});

test("a conflict refreshes the room while a stale preview cannot overwrite it", async () => {
  let writes = 0;
  const room = roomHarness(async (method, path, params) => {
    if (method === "GET") return {version:String(writes), value:writes ? {...actor, id:"other"} : actor};
    writes++;
    assert.equal(params.version, "0");
    throw Object.assign(Error("conflict"), {code:"room_animation_conflict"});
  });
  await room.api.open();
  await assert.rejects(room.studio.save(actor), /重新打开/);
  assert.equal(room.resident.presentation.id, "other");
  await assert.rejects(room.studio.save(actor), /重新打开/);
  assert.equal(writes, 1);
});

test("switching rooms closes the old preview, discards its draft and ignores a late write", async () => {
  let finish;
  const room = roomHarness(async method => method === "GET" ? {value:null, version:""} :
    new Promise(resolve => { finish = resolve; }));
  await room.api.open();
  const previous = room.studio;
  previous.room.draft.sheet = "sheet";
  const saving = previous.save(actor);
  await room.switchRoom();
  await room.api.open();
  finish({version:"v1"});
  await saving;
  assert.equal(previous.current(), false);
  assert.equal(room.studio.room.draft.sheet, undefined);
  assert.equal(room.api.opened, true);
  assert.equal(room.resident, null);
  await assert.rejects(previous.build({action:"handoff"}), /重新选择/);
});
