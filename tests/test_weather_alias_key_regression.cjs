"use strict";
/* P3-07 regression: PLUGIN_CONFIG_EXTRA_ALIASES in search-engine.js must key the
 * weather credential field by its real schema leaf "weather.credential"
 * (_conf_schema.json weather.items.credential), never by the non-existent
 * "weather.api_key" (which could never match catalog.plugin_config[].path). */
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");

const ROOT_DIR = path.join(__dirname, "..");
const PAGE_DIR = path.join(ROOT_DIR, "pages", "\u966a\u4f34\u5c0f\u5c4b");
const ENGINE_PATH = path.join(PAGE_DIR, "search-engine.js");

test("P3-07 weather credential extra aliases are keyed by weather.credential, not weather.api_key", () => {
  const source = fs.readFileSync(ENGINE_PATH, "utf8");
  assert.ok(source.includes('"weather.credential"'), "search-engine.js must contain the \"weather.credential\" alias key");
  assert.ok(!source.includes('"weather.api_key"'), "search-engine.js must not contain the dead \"weather.api_key\" alias key");
  assert.ok(source.includes('"和风天气 API Key"'), "weather credential aliases must keep the user-facing label 和风天气 API Key");
});

test("P3-07 weather.credential is a real _conf_schema.json leaf and the alias key matches catalog.plugin_config paths", () => {
  const schema = JSON.parse(fs.readFileSync(path.join(ROOT_DIR, "_conf_schema.json"), "utf8"));
  const weatherItems = schema && schema.weather && schema.weather.items;
  assert.ok(weatherItems && Object.prototype.hasOwnProperty.call(weatherItems, "credential"), "schema.weather.items.credential must exist");
  assert.ok(!Object.prototype.hasOwnProperty.call(weatherItems, "api_key"), "schema.weather.items.api_key must not exist");

  const catalogSource = fs.readFileSync(path.join(PAGE_DIR, "search-catalog.generated.js"), "utf8");
  const catalog = JSON.parse(catalogSource.slice(catalogSource.indexOf("=") + 1).replace(/;\s*$/, ""));
  const catalogPaths = new Set((catalog.plugin_config || []).map(item => item.path));
  assert.ok(catalogPaths.has("weather.credential"), "generated catalog must expose weather.credential as a plugin_config path");
  assert.ok(!catalogPaths.has("weather.api_key"), "generated catalog must not expose weather.api_key");
});
