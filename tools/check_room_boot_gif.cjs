/* Verify both animated WebPs while the voxel scene is still loading.
 * NODE_PATH and PLAYWRIGHT_EXECUTABLE_PATH may point to the local runtime.
 */
"use strict";
const assert = require("node:assert/strict");
const fsSync = require("node:fs");
const fs = require("node:fs/promises");
const http = require("node:http");
const path = require("node:path");
const {chromium} = require("playwright");

const ROOT = path.resolve(__dirname, "../pages/陪伴小屋");
const TYPES = {
  ".css": "text/css; charset=utf-8",
  ".webp": "image/webp",
  ".html": "text/html; charset=utf-8",
  ".jpg": "image/jpeg",
  ".js": "text/javascript; charset=utf-8",
  ".png": "image/png",
  ".woff2": "font/woff2",
};

function createServer() {
  return http.createServer((request, response) => {
    const pathname = decodeURIComponent(new URL(request.url, "http://127.0.0.1").pathname);
    const relative = pathname.replace(/^\/+/, "") || "index.html";
    const file = path.resolve(ROOT, relative);
    if (file !== ROOT && !file.startsWith(ROOT + path.sep)) {
      response.writeHead(403).end();
      return;
    }
    const send = () => {
      const stream = fsSync.createReadStream(file);
      stream.on("error", () => {
        if (!response.headersSent) response.writeHead(404);
        response.end();
      });
      response.setHeader("content-type", TYPES[path.extname(file)] || "application/octet-stream");
      stream.pipe(response);
    };
    // Leave room for one complete 3960 ms animation before the scene arrives.
    if (relative === "assets/voxel-room.js") setTimeout(send, 5600);
    else send();
  });
}

async function inspectBoot(page, url) {
  await page.goto(url, {waitUntil: "commit"});
  await page.waitForFunction(() => {
    const image = document.querySelector("#roomBootGif");
    const boot = document.querySelector(".room-boot");
    return image && boot && !image.hidden && image.complete && image.naturalWidth === 300
      && getComputedStyle(boot).visibility === "visible" && Number(getComputedStyle(image).opacity) > 0;
  });
  return page.evaluate(() => {
    const root = document.documentElement;
    const boot = document.querySelector(".room-boot");
    const image = document.querySelector("#roomBootGif");
    const style = getComputedStyle(boot);
    return {
      source: root.dataset.roomBootGif || "",
      ready: root.hasAttribute("data-room-ready"),
      visibility: style.visibility,
      opacity: Number(style.opacity),
      hidden: image.hidden,
      width: image.naturalWidth,
      height: image.naturalHeight,
      imageSrc: image.currentSrc || image.src || "",
      preload: document.querySelector('link[rel="preload"][as="image"]')?.href || "",
    };
  });
}

(async () => {
  const server = createServer();
  await new Promise((resolve, reject) => {
    server.once("error", reject);
    server.listen(0, "127.0.0.1", resolve);
  });
  const url = `http://127.0.0.1:${server.address().port}/index.html`;
  const browser = await chromium.launch({
    headless: true,
    executablePath: process.env.PLAYWRIGHT_EXECUTABLE_PATH || undefined,
  });
  try {
    const page = await browser.newPage({viewport: {width: 390, height: 844}});
    const animationRequests = [];
    const workspaceRequests = [];
    page.on("request", request => {
      if (/room-loading-(tea-coffee|mug)\.webp/.test(request.url())) animationRequests.push(request.url());
      if (/workspace-bundle\.js|workspace-bundles\//.test(request.url())) workspaceRequests.push(request.url());
    });
    const visible = await inspectBoot(page, url);
    assert.match(visible.source, /room-loading-(tea-coffee|mug)\.webp/);
    const expectedSource = new URL(visible.source, url).href;
    assert.equal(visible.preload, expectedSource);
    assert.equal(visible.imageSrc, expectedSource);
    assert.equal(visible.ready, false);
    assert.equal(visible.visibility, "visible");
    assert.ok(visible.opacity > 0);
    assert.equal(visible.hidden, false);
    assert.equal(visible.width, 300);
    assert.equal(visible.height, 300);
    assert.deepEqual(animationRequests, [expectedSource]);
    await page.waitForFunction((source) => {
      const image = document.querySelector("#roomBootGif");
      return image && image.currentSrc !== source && image.naturalWidth === 300;
    }, expectedSource, {timeout: 6000});
    assert.equal(animationRequests.length, 2);
    assert(animationRequests.some(source => source.includes("room-loading-tea-coffee.webp")));
    assert(animationRequests.some(source => source.includes("room-loading-mug.webp")));
    assert.deepEqual(workspaceRequests, [], "workspace scripts are not fetched during cottage startup");

    const output = process.argv[2];
    if (output) {
      await fs.mkdir(path.dirname(path.resolve(output)), {recursive: true});
      await page.screenshot({path: path.resolve(output)});
    }
    await page.waitForSelector(".room-boot", {state: "detached", timeout: 4000});
    assert.equal(await page.locator("#roomBootPreload").count(), 0);
    await page.close();

    const reduced = await browser.newPage({
      viewport: {width: 390, height: 844},
      reducedMotion: "reduce",
    });
    const reducedRequests = [];
    reduced.on("request", request => {
      if (/room-loading-(tea-coffee|mug)\.webp/.test(request.url())) reducedRequests.push(request.url());
    });
    await reduced.goto(url, {waitUntil: "commit"});
    await reduced.waitForSelector(".room-boot");
    const reducedState = await reduced.evaluate(() => ({
      selected: document.documentElement.dataset.roomBootGif || "",
      hidden: document.querySelector("#roomBootGif").hidden,
      preload: !!document.querySelector('link[rel="preload"][as="image"]'),
    }));
    assert.deepEqual(reducedState, {selected: "", hidden: true, preload: false});
    assert.deepEqual(reducedRequests, []);
    console.log(JSON.stringify({visible, animationRequests, workspaceRequests, reduced: reducedState, reducedRequests}, null, 2));
    await reduced.close();
  } finally {
    await browser.close();
    await new Promise(resolve => server.close(resolve));
  }
})().catch(error => {
  console.error(error);
  process.exitCode = 1;
});
