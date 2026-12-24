"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");

const PAGE_DIR = path.resolve(__dirname, "..", "pages", "陪伴小屋");
const VOXEL_DIR = path.join(PAGE_DIR, "assets", "voxel-source", "panels");
const read = (...parts) => fs.readFileSync(path.join(...parts), "utf8");

test("Phase 1 shader invariants: no sync infoLog stall, invariant clipping/shadow state, GLSL textureLod, glass single-pass", () => {
  const room3d = read(VOXEL_DIR, "home-room-3d.source.js");
  const lens = read(VOXEL_DIR, "home-room-lens.source.js");
  const water = read(VOXEL_DIR, "home-room-water.source.js");
  const entrance = read(PAGE_DIR, "entrance.js");

  assert.match(room3d, /renderer\.debug\.checkShaderErrors\s*=\s*Boolean\(options\.debug\)/,
    "production renderer must disable checkShaderErrors to avoid blocking getProgramInfoLog stalls");
  assert.match(room3d, /renderer\.clippingPlanes\s*=\s*constructionPlanes/,
    "construction clipping plane must stay attached throughout entrance");
  assert.doesNotMatch(room3d, /renderer\.shadowMap\.enabled\s*=\s*false/,
    "setConstructionProgress must never toggle shadowMap.enabled off mid-entrance");
  assert.match(room3d, /constructionPlane\.constant\s*=\s*1e6/,
    "completed build must move constant clipping plane to 1e6 instead of changing plane count");
  assert.match(room3d, /forceSinglePass\s*:\s*true/,
    "flat double-sided glass planes must use forceSinglePass: true");
  assert.match(room3d, /aoMaterialBack[\s\S]{0,160}fog:\s*false/,
    "indoor AO planes must disable fog to share MeshBasicMaterial shader");
  assert.match(room3d, /async function warmup\(\)/,
    "controller must expose async warmup() for shader precompilation and shadow pre-bake");

  assert.match(lens, /textureLod\(frameDepth,\s*uv,\s*0\.0\)/,
    "RoomLens depth sampling must use textureLod(..., 0.0) to avoid D3D11 warning X3595");
  assert.match(lens, /textureLod\(frameColor,\s*vUv \+ offset,\s*0\.0\)/,
    "RoomLens softFocus sampling must use textureLod(..., 0.0)");
  assert.match(lens, /async compileAsync\(scene\)/,
    "RoomLens must expose compileAsync(scene) using offscreen render target state");

  assert.match(water, /capture\(renderer,\s*camera,\s*strength\s*=\s*1,\s*building\s*=\s*false\)/,
    "water reflection capture must accept explicit building flag");
  assert.doesNotMatch(water, /renderer\.clippingPlanes\.length/,
    "water reflection must not rely on clippingPlanes.length now that clipping plane stays attached");

  assert.match(entrance, /controller\.warmup\(\)/,
    "entrance.js must await controller.warmup() before lifting data-room-ready");
});

test("Phase 2 micro-architecture invariants: ImageData ground textures, lazy cream/ink, merged structure/contact/bulbs/halos/furniture", () => {
  const room3d = read(VOXEL_DIR, "home-room-3d.source.js");
  const courtyard = read(VOXEL_DIR, "home-room-courtyard.source.js");

  assert.match(courtyard, /ctx\.createImageData\(size,\s*size\)/,
    "groundPainters must write directly into ImageData Uint32Array");
  assert.match(courtyard, /ctx\.putImageData\(img,\s*0,\s*0\)/,
    "groundPainters must flush with a single putImageData call");
  assert.doesNotMatch(courtyard, /ctx\.fillRect\(/,
    "groundPainters must no longer issue tens of thousands of Canvas2D fillRect calls");

  assert.match(room3d, /function makeLegacyStyle\(id,\s*style\)/,
    "cream/ink furniture variants must be lazily constructed on demand");
  assert.match(room3d, /function buildStaticArchitecture\(\)/,
    "static room structure batches must merge into one staticArchMesh");
  assert.match(room3d, /bulbMesh\.castShadow\s*=\s*false/,
    "self-luminous string-light bulbs must not cast shadows");
  assert.match(room3d, /const contactMesh = new THREE\.InstancedMesh\(contactGeometry,\s*contactMaterial/,
    "floor furniture contact shadows must be instanced in one contactMesh");
  assert.match(room3d, /function buildIndoorHalos\(\)/,
    "indoor light halos must merge into a single Points batch");
  assert.match(room3d, /function syncViewBatch\(\)/,
    "view-mode static furniture must batch while preserving instanceStations raycasting");
  assert.match(room3d, /function stationOfHit\(intersection\)/,
    "raycaster hits must resolve per-instance station ids");
});

test("Entrance orchestration invariants: deferred search warm, home modules-ready skip, boot hint cache, sync stage space, API dedup", () => {
  const app = read(PAGE_DIR, "app.js");
  const brand = read(PAGE_DIR, "brand-icon.js");
  const product = read(PAGE_DIR, "product-page.js");
  const entranceCss = read(PAGE_DIR, "entrance.css");

  assert.match(app, /ROOM_BOOT_HINT_KEY\s*=\s*'companion-v2-room-boot-hint\.v1'/,
    "app.js must persist lightweight per-scope {houseStyle, scene, weather} hints");
  assert.match(app, /function scheduleSearchCatalogWarm\(\)/,
    "search catalog warmup must defer until entrance finishes");
  assert.match(app, /window\.addEventListener\("companion:modules-ready"[\s\S]{0,260}if\s*\(onHome\)/,
    "companion:modules-ready must skip redundant full render() on Home");
  assert.match(app, /syncStageSpace\(true\)/,
    "mountStage must compute stage chrome height synchronously before WebGL buffer allocation");
  assert.match(app, /void window\.CompanionBrandIcon\?\.load\?\.\(\);/,
    "probeHost must not force-bypass brand-icon single-flight load");
  assert.match(brand, /if\s*\(loadedFromServer\s*&&\s*!force\)\s*return snapshot\(\)/,
    "brand-icon.js must deduplicate post-connect loads once hydrated from server");
  assert.match(product, /browserPreferenceMatches\(browserPreferenceValues,\s*"selection",\s*nextSelection\)/,
    "chooseDefault must skip redundant POST+GET page/browser-preferences when selection already matches");
  assert.match(entranceCss, /\.is-entrance:not\(\.entrance-reveal\)[\s\S]{0,240}backdrop-filter:none/,
    "hidden entrance UI must disable backdrop-filter during entrance");
});

test("Scene-theme switch invariants: pre-build target houseStyle and clamp nadir to foundation height 0.06 (zero black-void flash)", () => {
  const room3d = read(VOXEL_DIR, "home-room-3d.source.js");
  const built = read(PAGE_DIR, "assets", "voxel-room.js");

  const startFn = room3d.slice(room3d.indexOf("function startHouseTransition"), room3d.indexOf("function updateThemeTransition"));
  assert.match(startFn, /if\s*\(next\s*!==\s*"classic"\s*&&\s*!houseGroups\[next\]\)\s*makeHouseStyle\(next\)/,
    "startHouseTransition must pre-build next houseStyle before transitioning");
  const progressFn = room3d.slice(room3d.indexOf("function setConstructionProgress"), room3d.indexOf("function setEntranceProgress"));
  assert.doesNotMatch(progressFn, /-1\.05/,
    "setConstructionProgress must never slice below terrain to -1.05");
  assert.match(progressFn, /THREE\.MathUtils\.lerp\(\.06,\s*5\.05/,
    "themeTransition nadir must clamp at foundation height 0.06");
  assert.doesNotMatch(built, /lerp\(-1\.05,18\.5/,
    "rebuilt voxel-room.js must not contain legacy -1.05 themeTransition nadir");
  assert.match(built, /lerp\(\.06,5\.05/,
    "rebuilt voxel-room.js must clamp nadir to foundation height 0.06");
});
