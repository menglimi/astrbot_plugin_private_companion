"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const PAGE = path.join(__dirname, "..", "pages", "陪伴小屋");
const SOURCE = fs.readFileSync(path.join(PAGE, "assets", "voxel-source", "panels", "home-room-resident-3d.source.js"), "utf8");
const VOXEL_SCENE = fs.readFileSync(path.join(PAGE, "assets", "voxel-source", "panels", "home-room-3d.source.js"), "utf8");
const ROOM_SOURCE = fs.readFileSync(path.join(PAGE, "room-animation.js"), "utf8");
const OPTIONAL_MODULES = fs.readFileSync(path.join(PAGE, "optional-modules.js"), "utf8");
const INDEX = fs.readFileSync(path.join(PAGE, "index.html"), "utf8");
const APP = fs.readFileSync(path.join(PAGE, "app.js"), "utf8");

function residentHarness(actions) {
  let residentRoot;
  const vector = () => ({ set(x = 0, y = 0, z = 0) { Object.assign(this, {x, y, z}); } });
  class Group {
    constructor() {
      this.position = vector();
      this.rotation = vector();
      this.scale = {setScalar(value) { this.x = this.y = this.z = value; }, set(x, y, z) { Object.assign(this, {x, y, z}); }};
      this.children = [];
      this.visible = true;
    }
    add(item) { this.children.push(item); }
    removeFromParent() {}
  }
  const source = SOURCE.split(String.fromCharCode(10)).filter(line => !line.startsWith("import "))
    .join(String.fromCharCode(10))
    .replace("export function createRoomResident", "function createRoomResident");
  const context = {
    THREE: {
      Group,
      MathUtils: {
        clamp(value, min, max) { return Math.max(min, Math.min(max, value)); },
        damp(value, target, rate, dt) { return target + (value - target) * Math.exp(-rate * dt); },
      },
    },
    createResidentRig() {
      return {meshes: [], pose(_dt, pose) { poses.push(pose); return false; }, dispose() {}};
    },
    createPaperRig() {
      return {
        meshes: [],
        canGreet(sitting = false) { return Boolean(actions[sitting ? "wave_seated" : "wave"]); },
        pose(_dt, pose) { poses.push(pose); return false; },
        dispose() {},
      };
    },
    isRoomPointFree: () => true,
    nearestRoomPoint: point => point,
    roomRoute: (_from, target) => [target],
    roomSegmentFree: () => true,
  };
  const poses = [];
  vm.runInNewContext(source + String.fromCharCode(10) + "this.createResident = createRoomResident;", context);
  const scene = new Group();
  const resident = context.createResident(scene, () => ({desk: null}));
  resident.setContext({
    appearance: {height: 1},
    presentation: {mode: "paper", id: "sample", module: {actions}},
  });
  residentRoot = scene.children[0];
  return {resident, residentRoot, poses};
}

test("the cottage opens the role hub before entering generation", () => {
  assert.ok(ROOM_SOURCE.includes("function showRoleHub(room)"));
  const roleHubStart = ROOM_SOURCE.indexOf("function showRoleHub(room)");
  const studioStart = ROOM_SOURCE.indexOf("async function openStudio", roleHubStart);
  assert.ok(ROOM_SOURCE.slice(roleHubStart, studioStart).includes("voxelController?.setActive?.(false)"));
  assert.ok(ROOM_SOURCE.includes("暂未选择模板"));
  assert.ok(ROOM_SOURCE.includes("当前模板"));
  assert.ok(ROOM_SOURCE.includes("模板管理"));
  assert.doesNotMatch(ROOM_SOURCE, /已有角色/);
  assert.ok(ROOM_SOURCE.includes("新建角色形象"));
  assert.ok(ROOM_SOURCE.includes("添加服装形象"));
  assert.ok(ROOM_SOURCE.includes("buildStudioDocument(generationType)"));
  assert.ok(ROOM_SOURCE.includes('focusId:"role-animation-studio"'));
  assert.ok(OPTIONAL_MODULES.includes('id: "role-animation-studio"'));
  assert.ok(APP.includes("CompanionRoomAnimation?.open"));
  assert.ok(APP.includes("onResidentSelect:()=>window.CompanionRoomAnimation?.open?.()"));
  assert.ok(JSON.parse(fs.readFileSync(path.join(PAGE, "css-sources.json"), "utf8")).includes("room-animation.css"));
  assert.match(INDEX, /src="room-animation\.js\?v=[0-9a-f]{12}"/);
  assert.match(INDEX, /src="optional-modules\.js\?v=[0-9a-f]{12}"/);
  assert.ok(VOXEL_SCENE.includes("setTimeout(() => startResidentPickup(press), 440)"));
  assert.ok(VOXEL_SCENE.includes("resident.moveHeld(point)"));
  assert.ok(VOXEL_SCENE.includes("resident.putDown(camera.position)"));
});

test("a paper resident can be lifted and safely put down", () => {
  const {resident, residentRoot} = residentHarness({wave: true, wave_seated: true});
  assert.equal(resident.canPickUp(), true);
  assert.equal(resident.pickUp(), true);
  resident.tick(.2);
  assert.equal(resident.getState().phase, "held");
  assert.ok(residentRoot.position.y > 0);
  assert.equal(resident.moveHeld({x: 1.25, z: 2.5}), true);
  assert.deepEqual({...resident.getState().position}, {x: 1.25, z: 2.5});
  assert.equal(resident.putDown({x: 1, y: 2, z: 3}), true);
  assert.equal(resident.getState().phase, "idle");
  for (let i = 0; i < 18; i++) resident.tick(.05);
  assert.ok(residentRoot.position.y < .1);
});

test("paper residents only auto-interact with an available greeting action", () => {
  const withoutWave = residentHarness({idle: {}, wave_seated: {}});
  withoutWave.resident.pickUp();
  withoutWave.resident.putDown();
  for (let i = 0; i < 18; i++) withoutWave.resident.tick(.05);
  assert.ok(withoutWave.poses.every(pose => pose.attention === 0));

  const withWave = residentHarness({idle: {}, wave: {}, wave_seated: {}});
  withWave.resident.pickUp();
  withWave.resident.putDown();
  for (let i = 0; i < 15; i++) withWave.resident.tick(.05);
  assert.ok(withWave.poses.some(pose => pose.attention > 0));
});

test("uninstalled studio checks only the Dashboard cache and leaves the hub open", async () => {
  const calls = [];
  const context = {
    window: {addEventListener() {}},
    product: {async request(method, path, body) { calls.push([method, path, body.id]); return {}; }},
  };
  vm.runInNewContext(OPTIONAL_MODULES, context);
  assert.equal(await context.window.CompanionOptionalModules.buildStudioDocument("outfit"), null);
  assert.deepEqual(calls, [["GET", "page/optional-modules/content", "role-animation-studio"]]);
});

test("studio retries the module API after reload and keeps identity errors distinct", async () => {
  const urls = [];
  let code = "route_not_found";
  const context = {
    window: {addEventListener() {}},
    document: {baseURI: "https://example.test/page/index.html"},
    URL, AbortSignal,
    fetch: async url => { urls.push(url.pathname); return {ok: false}; },
    product: {async request() {
      if (code) throw Object.assign(Error("请登录管理界面"), {code});
      return {};
    }},
  };
  vm.runInNewContext(OPTIONAL_MODULES, context);
  const build = context.window.CompanionOptionalModules.buildStudioDocument;
  await assert.rejects(build("outfit"), /重载/);
  code = "dashboard_identity_required";
  await assert.rejects(build("outfit"), /请登录管理界面/);
  code = "";
  assert.equal(await build("outfit"), null);
  assert.deepEqual(urls, ["/page/assets/animation-studio/studio.html"]);
});
