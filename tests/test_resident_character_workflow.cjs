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

function residentHarness() {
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
    createYsmRig() {
      return {meshes: [], pose(_dt, pose) { poses.push(pose); return false; }, dispose() {}};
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
    presentation: {mode: "ysm", id: "sample", module: {}},
  });
  residentRoot = scene.children[0];
  return {resident, residentRoot, poses};
}

test("the room and its resident open the built-in YSM workspace directly", () => {
  assert.ok(ROOM_SOURCE.includes("CompanionYsmStudio.open("));
  assert.doesNotMatch(ROOM_SOURCE + OPTIONAL_MODULES, /role-animation-studio|buildStudioDocument|showRoleHub/);
  assert.match(INDEX, /src="room-ysm\.js\?v=[0-9a-f]{12}"/);
  assert.ok(INDEX.includes('data-room-animation title="YSM 角色与试住"'));
  assert.ok(APP.includes("onResidentSelect:()=>window.CompanionRoomAnimation?.open?.()"));
  assert.ok(JSON.parse(fs.readFileSync(path.join(PAGE, "css-sources.json"), "utf8")).includes("room-animation.css"));
  assert.match(INDEX, /src="room-animation\.js\?v=[0-9a-f]{12}"/);
  assert.match(INDEX, /src="optional-modules\.js\?v=[0-9a-f]{12}"/);
  assert.ok(VOXEL_SCENE.includes("setTimeout(() => startResidentPickup(press), 440)"));
  assert.ok(VOXEL_SCENE.includes("resident.moveHeld(point)"));
  assert.ok(VOXEL_SCENE.includes("resident.putDown(camera.position)"));
});

test("a YSM resident can be lifted and safely put down", () => {
  const {resident, residentRoot} = residentHarness();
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

test("YSM greets after being put down and clears the rig when hidden", () => {
  const {resident, poses} = residentHarness();
  resident.pickUp();
  resident.putDown();
  for (let i = 0; i < 15; i++) resident.tick(.05);
  assert.ok(poses.some(pose => pose.attention > 0));
  resident.setContext(null);
  assert.equal(resident.canPickUp(), false);
  assert.equal(resident.getState().visible, false);
  assert.equal(resident.getState().presentation, null);
  resident.setContext({appearance: {height: 1}, presentation: {mode: "paper", module: {}}});
  assert.equal(resident.getState().visible, false);
});
