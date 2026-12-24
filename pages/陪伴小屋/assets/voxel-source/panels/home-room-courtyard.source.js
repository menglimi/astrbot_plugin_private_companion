import * as THREE from "../vendor/three.module.min.js";
import { buildCity, streetLevel } from "./home-room-city.source.js";
import { createWater, streamDepth, pondDepth, coast, lighthouse, seaStacks } from "./home-room-water.source.js";

// Deterministic world scenery per houseStyle:
// - classic:  林间花园庭院 (layered meadow, stepped stone path, pergola arbor, flowerbeds, glowing lanterns, fireflies)
// - cabin:    幽林秘境森林 (dense spruce & birch pines, mossy boulders, woodland brook with wooden footbridge, mushroom rings, floating forest motes)
// - coastal:  临海白屋岬角 (terraced deck, waves, sand & tidepool rocks, white-red lighthouse, sailboats)
// - french:   山巅云海观景台 (alpine stone terrace, layered distant snow-capped peaks, drifting cloud sea, cypress & mountain pines, observatory balustrade)
// - loft:     城市天台暮景 (rooftop garden, water tank, relay tower and layered city blocks)
// - washitsu: 竹林枯山水庭院 (raked zen gravel waves, stepping stones, bamboo grove, red torii/wood bridge over koi pond, stone tsukubai lantern)
export function createCourtyard(scene, lightBloom) {
  const root = new THREE.Group();
  root.name = "preview-courtyard";
  scene.add(root);

  const unitBox = new THREE.BoxGeometry(1, 1, 1);
  const groundY = -0.735;
  const water = createWater(root, groundY + .048);
  const noise = (x, z, salt = 0) => {
    const n = Math.sin(x * 127.1 + z * 311.7 + salt * 73.9) * 43758.5453;
    return n - Math.floor(n);
  };
  const inHouse = (x, z, pad = 0) => x > -6.12 - pad && x < 6.12 + pad && z > -4.72 - pad && z < 5.92 + pad;
  const path = [[7.25, 1.25], [8.6, 1.25], [9.15, 3.6], [8.6, 6.4], [9.8, 9.2], [13.2, 12.6], [18.5, 15.2]];
  function pathDistance(x, z) {
    let distance = Infinity;
    for (let i = 1; i < path.length; i++) {
      const [ax, az] = path[i - 1], [bx, bz] = path[i];
      const dx = bx - ax, dz = bz - az;
      const t = Math.max(0, Math.min(1, ((x - ax) * dx + (z - az) * dz) / (dx * dx + dz * dz)));
      distance = Math.min(distance, Math.hypot(x - ax - dx * t, z - az - dz * t));
    }
    return distance;
  }

  // Procedural ground textures so every world has an organic, rich floor surface.
  // Write directly into a single ImageData Uint32Array + 1 putImageData() instead of
  // 16,384-32,768 Canvas2D fillRect() calls with per-cell hex strings.
  const IS_LITTLE_ENDIAN = new Uint8Array(new Uint32Array([0x11223344]).buffer)[0] === 0x44;
  function packRGBA(r, g, b) {
    return IS_LITTLE_ENDIAN
      ? (0xff000000 | (b << 16) | (g << 8) | r) >>> 0
      : ((r << 24) | (g << 16) | (b << 8) | 0xff) >>> 0;
  }
  function makeColorRamp(hexA, hexB) {
    const a = new THREE.Color(hexA), b = new THREE.Color(hexB), c = new THREE.Color();
    const lut = new Uint32Array(256);
    for (let i = 0; i < 256; i++) {
      const hex = c.copy(a).lerp(b, i / 255).getHex();
      lut[i] = packRGBA((hex >> 16) & 255, (hex >> 8) & 255, hex & 255);
    }
    return lut;
  }
  function fillPixelBlock(buf, S, px, pz, w, h, rgba) {
    for (let dz = 0; dz < h; dz++) {
      const row = (pz + dz) * S + px;
      for (let dx = 0; dx < w; dx++) buf[row + dx] = rgba;
    }
  }
  function makeCanvasTexture(size, painterFn, repeat = 3) {
    const c = document.createElement("canvas");
    c.width = c.height = size;
    const ctx = c.getContext("2d");
    const img = ctx.createImageData(size, size);
    painterFn(new Uint32Array(img.data.buffer), size);
    ctx.putImageData(img, 0, 0);
    const tex = new THREE.CanvasTexture(c);
    tex.colorSpace = THREE.SRGBColorSpace;
    tex.wrapS = tex.wrapT = THREE.RepeatWrapping;
    tex.repeat.set(repeat, repeat);
    return tex;
  }

  const textures = {};
  const groundPainters = {
    meadow: () => makeCanvasTexture(512, (buf, S) => {
      const ramp = makeColorRamp("#285d4d", "#83a854");
      for (let px = 0; px < S; px += 4) for (let pz = 0; pz < S; pz += 4) {
        const x = px / S * 54, z = pz / S * 54;
        const v = .43 + Math.sin(x * .47 + z * .16) * .18 + Math.cos(z * .37 - x * .29) * .13 + noise(x, z) * .14;
        const t = v <= 0 ? 0 : v >= 1 ? 255 : (v * 255 + 0.5) | 0;
        fillPixelBlock(buf, S, px, pz, 4, 4, ramp[t]);
      }
    }, 6),
    forest: () => makeCanvasTexture(512, (buf, S) => {
      const ramp = makeColorRamp("#3b5239", "#677d50");
      for (let px = 0; px < S; px += 4) for (let pz = 0; pz < S; pz += 4) {
        const x = px / S * 64, z = pz / S * 64;
        const v = 0.42 + Math.sin(x * 0.31 + z * 0.25) * 0.22 + Math.cos(x * 0.18 - z * 0.27) * 0.16 + noise(x, z, 2) * 0.14;
        const t = v <= 0 ? 0 : v >= 1 ? 255 : (v * 255 + 0.5) | 0;
        fillPixelBlock(buf, S, px, pz, 4, 4, ramp[t]);
      }
    }, 3),
    alpine: () => makeCanvasTexture(512, (buf, S) => {
      const ramp = makeColorRamp("#b4c4d0", "#e8eff4");
      for (let px = 0; px < S; px += 4) for (let pz = 0; pz < S; pz += 4) {
        const x = px / S * 30, z = pz / S * 30;
        const swirl = 0.5 + Math.sin(x * 0.28 + z * 0.19) * 0.28 + Math.cos(z * 0.31 - x * 0.14) * 0.18;
        const v = swirl + noise(x, z, 7) * 0.08;
        const t = v <= 0 ? 0 : v >= 1 ? 255 : (v * 255 + 0.5) | 0;
        fillPixelBlock(buf, S, px, pz, 4, 4, ramp[t]);
      }
    }, 2),
    city: () => makeCanvasTexture(256, (buf, S) => {
      const ramp = makeColorRamp("#3b414a", "#525a66");
      for (let px = 0; px < S; px += 4) for (let pz = 0; pz < S; pz += 4) {
        const grid = (px % 32 === 0 || pz % 32 === 0) ? 0.18 : 0;
        const v = 0.35 + noise(px, pz, 5) * 0.35 + grid;
        const t = v <= 0 ? 0 : v >= 1 ? 255 : (v * 255 + 0.5) | 0;
        fillPixelBlock(buf, S, px, pz, 4, 4, ramp[t]);
      }
    }, 6),
    zen: () => makeCanvasTexture(512, (buf, S) => {
      const ramp = makeColorRamp("#cfc9b7", "#e3decb");
      for (let px = 0; px < S; px += 2) for (let pz = 0; pz < S; pz += 4) {
        const rake = Math.sin((pz / S) * Math.PI * 36 + Math.sin((px / S) * Math.PI * 4) * 1.4) * 0.5 + 0.5;
        const v = rake * 0.72 + noise(px, pz, 9) * 0.22;
        const t = v <= 0 ? 0 : v >= 1 ? 255 : (v * 255 + 0.5) | 0;
        fillPixelBlock(buf, S, px, pz, 2, 4, ramp[t]);
      }
    }, 4),
    snow: () => makeCanvasTexture(256, (buf, S) => {
      const ramp = makeColorRamp("#d8e3e8", "#f6f9f7");
      for (let x = 0; x < S; x += 4) for (let z = 0; z < S; z += 4) {
        const v = 0.4 + noise(x, z) * 0.6;
        const t = v <= 0 ? 0 : v >= 1 ? 255 : (v * 255 + 0.5) | 0;
        fillPixelBlock(buf, S, x, z, 4, 4, ramp[t]);
      }
    }, 3),
  };

  const lawnGeometry = new THREE.PlaneGeometry(210, 210);
  const lawnMaterial = new THREE.MeshStandardMaterial({ roughness: 0.96 });
  const lawn = new THREE.Mesh(lawnGeometry, lawnMaterial);
  lawn.rotation.x = -Math.PI / 2;
  lawn.position.y = groundY;
  lawn.receiveShadow = true;
  root.add(lawn);

  const disposableGeos = [unitBox, lawnGeometry];
  const disposableMats = [lawnMaterial];
  const disposableMeshes = [];
  const themeGroups = {};

  // Helper builder that compiles a themed voxel world into batched InstancedMeshes.
  function createWorldBuilder(id) {
    const g = new THREE.Group();
    g.name = `world-${id}`;
    g.visible = false;
    root.add(g);
    const solid = [], lanterns = [];
    const glow = [];
    const animated = []; // { mesh, update(t, light) }
    const box = (x, y, z, w, h, d, tint, angle = 0, snowCap = false) => solid.push({ x, y, z, w, h, d, tint, angle, snowCap });
    const glowBox = (x, y, z, w, h, d, tint = "#ffe0a1", daylight) => glow.push({ x, y, z, w, h, d, tint, daylight });

    // Shared architectural motifs used across worlds
    function foundationBorder(stoneA, stoneB) {
      for (let x = -6.3; x <= 6.35; x += 0.5) for (const z of [-4.88, 6.06])
        box(x, groundY + 0.028, z, 0.48, 0.095, 0.44, noise(x, z) > 0.5 ? stoneA : stoneB);
      for (let z = -4.4; z <= 5.8; z += 0.5) for (const x of [-6.32, 6.32]) {
        if (x > 0 && z > -0.3 && z < 2.75) continue;
        box(x, groundY + 0.028, z, 0.44, 0.095, 0.48, stoneA);
      }
      box(7.32, -0.632, 1.25, 0.64, 0.19, 2.6, stoneB, 0, true);
    }

    function windowBox(x, z, boxWood = "#8f7252", darkWood = "#6f563d", leafA = "#779267", leafB = "#8aa376", flowerA = "#ddb2b0", flowerB = "#e7c7a0") {
      box(x, 1.42, z, 2.46, 0.21, 0.36, boxWood, 0, true);
      box(x, 1.54, z, 2.38, 0.04, 0.29, darkWood, 0, true);
      for (const dx of [-0.88, 0.88]) box(x + dx, 1.2, z + 0.02, 0.11, 0.44, 0.11, darkWood, 0, true);
      for (let i = 0; i < 9; i++) {
        const px = x - 1.04 + i * 0.26, pz = z + (noise(i, 71) - 0.5) * 0.18;
        const h = 0.22 + noise(i, 72) * 0.24;
        box(px, 1.58 + h / 2, pz, 0.055, h, 0.055, i % 2 ? leafA : leafB, 0, true);
        box(px, 1.62 + h, pz, 0.16, 0.13, 0.16, i % 3 ? flowerA : flowerB, 0, true);
        box(px - 0.07, 1.56 + h * 0.45, pz + 0.02, 0.1, 0.075, 0.085, i % 2 ? leafB : leafA, 0, true);
      }
      box(x + 0.56, 1.56, z + 0.21, 0.24, 0.04, 0.22, darkWood, 0, true);
      box(x + 0.56, 1.65, z + 0.28, 0.13, 0.15, 0.13, darkWood, 0, true);
      glowBox(x + 0.56, 1.76, z + 0.28, 0.1, 0.13, 0.1, "#ffdfa0");
      box(x + 0.56, 1.84, z + 0.28, 0.19, 0.048, 0.19, darkWood, 0, true);
    }

    function stoneLantern(x, z, s = 1, stone = "#9d9a84", cap = "#5f4a35", glowColor = "#ffe0a1") {
      const y = groundY;
      box(x, y + .10 * s, z, .49 * s, .2 * s, .49 * s, stone, 0, true);
      box(x, y + .4 * s, z, .22 * s, .50 * s, .22 * s, cap);
      for (const h of [.62, 1.08]) box(x, y + h * s, z, .5 * s, .09 * s, .5 * s, cap, 0, true);
      for (const dx of [-.18, .18]) for (const dz of [-.18, .18]) {
        box(x + dx * s, y + .85 * s, z + dz * s, .055 * s, .42 * s, .055 * s, cap);
      }
      glowBox(x, y + .85 * s, z, .33 * s, .39 * s, .33 * s, glowColor);
      lanterns.push([x, y + .85 * s, z]);
      box(x, y + 1.17 * s, z, .36 * s, .115 * s, .36 * s, stone, 0, true);
      box(x, y + 1.27 * s, z, .14 * s, .11 * s, .14 * s, cap, 0, true);
    }

    // Build foliage in overlapping stepped masses. The lit tips and shaded
    // undersides follow the shape of each crown instead of random checkerboards.
    const leaves = ["#214f41", "#326946", "#4a8654", "#79a448", "#a5bc5d"];
    function crown(x, y, z, r, seed, palette) {
      const tip = palette.length - 1;
      for (let k = 0; k < 3; k++) {
        const half = [ .73, .92, .63 ][k] * r;
        const cx = x + (noise(seed, k) - .5) * r * .34;
        const cz = z + (noise(k, seed) - .5) * r * .26;
        const cy = y + k * .39 * r;
        const tint = palette[Math.min(tip, k + (seed % 3 === 0 ? 1 : 0))];
        box(cx, cy, cz, half * 2, r * .49, half * 1.27, tint, 0, true);
        box(cx, cy + .014, cz, half * 1.32, r * .47, half * 2, tint, 0, true);
        for (let i = 0; i < 6; i++) {
          const a = i * Math.PI / 3 + seed + k;
          const px = cx + Math.cos(a) * half, pz = cz + Math.sin(a) * half;
          const size = (.29 + noise(seed + i, k) * .33) * r;
          const tone = Math.min(tip, k + Math.floor(noise(seed, i, k) * 2.8));
          box(px, cy + r * (noise(i, k, seed) - .35) * .3, pz, size, size * .85, size, palette[tone], 0, true);
        }
      }
      box(x, y + r * 1.05, z, .86 * r, .24 * r, .92 * r, palette[tip - 1], 0, true);
    }
    function broadleafTree(x, z, s, seed, palette = leaves, trunk = "#714733") {
      box(x, groundY + 1.47 * s, z, .39 * s, 2.94 * s, .39 * s, trunk);
      box(x, groundY + .37 * s, z, .53 * s, .74 * s, .53 * s, trunk);
      for (let branch = 0; branch < 4; branch++) {
        const angle = branch * Math.PI / 2 + seed;
        const dx = Math.cos(angle) * s, dz = Math.sin(angle) * s;
        const start = groundY + (1.23 + branch * .26) * s;
        for (let k = 0; k < 3; k++) {
          box(x + dx * (.15 + k * .28), start + k * .29 * s, z + dz * (.15 + k * .28),
            .39 * s, .42 * s, .39 * s, trunk);
        }
        crown(x + dx * .92, start + s * .87, z + dz * .92, s * (.68 + noise(seed, branch) * .42), seed + branch, palette);
      }
      crown(x, groundY + 3.02 * s, z, 1.14 * s, seed + 7, palette);
    }

    function pineTree(x, z, s, seed, palette = ["#2d4e3e", "#386049", "#477255", "#244033", "#568160"], trunk = "#5d4736") {
      box(x, groundY + 1.5 * s, z, 0.26 * s, 3.0 * s, 0.26 * s, trunk);
      // Solid green cores connect the skirts even when seen from below.
      for (let tier = 0; tier < 7; tier++) {
        const r = (1.88 - tier * .244) * s;
        const y = groundY + (1.22 + tier * .64) * s;
        const tint = palette[tier % 3];
        box(x, y, z, 1.8 * r, .82 * s, 1.18 * r, tint, 0, true);
        box(x, y + .048, z, 1.2 * r, .78 * s, 1.85 * r, tint, 0, true);
        for (let i = 0; i < 10; i++) {
          const angle = i * Math.PI / 5 + seed + tier;
          const px = x + Math.cos(angle) * r * .81, pz = z + Math.sin(angle) * r * .81;
          const width = r * (.32 + .3 * noise(i, seed, tier));
          box(px, y - noise(seed, tier, i) * .24, pz, width, .49 * s, width, palette[(i + tier) % palette.length], 0, true);
        }
      }
      box(x, groundY + 5.65 * s, z, .32 * s, .65 * s, .32 * s, palette[2], 0, true);
    }

    function flowerCluster(x, z, s = 1, seed = 0, petals = ["#fff1c7", "#ff9c84", "#ffc342"], base = groundY) {
      for (let i = 0; i < 3; i++) {
        const px = x + (noise(i, seed, 2) - .5) * .58 * s, pz = z + (noise(i, 3, seed) - .5) * .48 * s;
        const h = (.25 + noise(i, seed, 4) * .27) * s, y = base + h;
        box(px, base + h / 2, pz, .043 * s, h, .043 * s, "#578446");
        box(px - .058 * s, base + h * .44, pz, .17 * s, .08 * s, .103 * s, "#90b349", seed + i);
        const tint = petals[(i + Math.floor(seed)) % petals.length];
        box(px, y, pz, .23 * s, .1 * s, .1 * s, tint, 0, true);
        box(px, y + .009, pz, .1 * s, .104 * s, .23 * s, tint, 0, true);
        box(px, y + .068 * s, pz, .09 * s, .058 * s, .09 * s, "#f8ad2e");
      }
    }

    function shrub(x, z, size, seed, base = groundY, palette = leaves) {
      const y = base + .11 * size;
      box(x, y, z, size, .32 * size, .85 * size, palette[0], 0, true);
      for (let i = 0; i < 7; i++) {
        const a = i * 2.4 + seed, r = i * size * .082;
        const w = (.28 + noise(seed, i) * .28) * size;
        const h = (1.18 - i * .105) * w;
        box(x + Math.sin(a) * r, y + h * .55, z + Math.cos(a) * r, w, h, .89 * w,
          palette[1 + Math.floor(noise(i, seed) * (palette.length - 1))], 0, true);
      }
    }
    function finalize(meta) {
      if (lanterns.length) lightBloom?.(g, lanterns, id === "loft" ? 4.25 : 5.6);
      const mat = new THREE.MeshStandardMaterial({ roughness: meta.roughness ?? 0.96, metalness: meta.metalness ?? 0.02 });
      disposableMats.push(mat);
      const mesh = new THREE.InstancedMesh(unitBox, mat, Math.max(1, solid.length));
      const matrix = new THREE.Matrix4(), p = new THREE.Vector3(), q = new THREE.Quaternion(), sc = new THREE.Vector3(), tint = new THREE.Color();
      solid.forEach((b, i) => {
        p.set(b.x, b.y, b.z);
        sc.set(b.w, b.h, b.d);
        q.setFromAxisAngle(THREE.Object3D.DEFAULT_UP, b.angle);
        mesh.setMatrixAt(i, matrix.compose(p, q, sc));
        mesh.setColorAt(i, tint.set(b.tint));
      });
      mesh.count = solid.length;
      mesh.castShadow = true;
      mesh.receiveShadow = true;
      mesh.computeBoundingSphere();
      g.add(mesh);
      disposableMeshes.push(mesh);

      let glowMesh = null, glowMat = null, setWindows = null;
      if (glow.length) {
        glowMat = new THREE.MeshBasicMaterial({ color: "#ffffff", toneMapped: false });
        disposableMats.push(glowMat);
        glowMesh = new THREE.InstancedMesh(unitBox, glowMat, glow.length);
        glow.forEach((b, i) => {
          p.set(b.x, b.y, b.z);
          sc.set(b.w, b.h, b.d);
          q.identity();
          glowMesh.setMatrixAt(i, matrix.compose(p, q, sc));
          glowMesh.setColorAt(i, tint.set(b.tint));
        });
        glowMesh.computeBoundingSphere();
        g.add(glowMesh);
        disposableMeshes.push(glowMesh);
        if (id === "loft") {
          const colors = glowMesh.instanceColor;
          const lit = colors.array.slice();
          glow.forEach((b, i) => {
            if (b.daylight) glowMesh.setColorAt(i, tint.set(b.daylight));
          });
          const day = colors.array.slice();
          let previous;
          setWindows = light => {
            if (previous === light) return;
            previous = light;
            const power = { day: 0, dawn: .28, dusk: .73, night: 1 }[light];
            for (let i = 0; i < day.length; i++) colors.array[i] = THREE.MathUtils.lerp(day[i], lit[i], power);
            colors.needsUpdate = true;
          };
        }
      }

      // Per-world snow caps on exposed upward faces (share instanceColor shader with theme.mesh)
      const exposed = new Map();
      solid.filter(b => b.snowCap).forEach(b => {
        const key = `${b.x.toFixed(1)}:${b.z.toFixed(1)}`;
        if (!exposed.has(key) || exposed.get(key).y < b.y) exposed.set(key, b);
      });
      const snowMat = new THREE.MeshStandardMaterial({ color: "#ffffff", roughness: 0.96 });
      disposableMats.push(snowMat);
      const snowTint = new THREE.Color("#edf4f6");
      const snowCaps = new THREE.InstancedMesh(unitBox, snowMat, Math.max(1, exposed.size));
      if (exposed.size === 0) snowCaps.setColorAt(0, snowTint);
      [...exposed.values()].forEach((b, i) => {
        p.set(b.x, b.y + b.h / 2 + 0.026, b.z);
        sc.set(b.w * 1.01, 0.064, b.d * 1.01);
        q.identity();
        snowCaps.setMatrixAt(i, matrix.compose(p, q, sc));
        snowCaps.setColorAt(i, snowTint);
      });
      snowCaps.count = exposed.size;
      snowCaps.receiveShadow = true;
      snowCaps.computeBoundingSphere();
      snowCaps.visible = false;
      g.add(snowCaps);
      disposableMeshes.push(snowCaps);

      themeGroups[id] = {
        group: g,
        mesh,
        material: mat,
        glowMesh,
        glowMat,
        setWindows,
        lanterns,
        snowCaps,
        animated,
        textureKey: meta.textureKey,
        roughness: meta.roughness ?? 0.96,
        lawnTint: meta.lawnTint || "#ffffff",
        ambientParticleColor: meta.ambientParticleColor || "#ffe4a2",
        ambientAlwaysOn: Boolean(meta.ambientAlwaysOn),
      };
    }

    return { group: g, box, glowBox, lanterns, animated, foundationBorder, windowBox, stoneLantern, broadleafTree, pineTree, flowerCluster, shrub, finalize };
  }

  // =========================================================================
  // 1. CLASSIC — 林间暖阳花园庭院 (Refined lush garden courtyard with arbor)
  // =========================================================================
  function buildClassic() {
    const w = createWorldBuilder("classic");
    w.foundationBorder("#a09579", "#8a836d");
    const stoneTints = ["#d3b998", "#e5cda8", "#b3aaa0", "#d9c8ac"];
    for (let x = 7.2; x < 19.5; x += .54) for (let z = -.2; z < 17; z += .49) {
      const distance = pathDistance(x, z);
      if (distance > 1.24 || inHouse(x, z, .1)) continue;
      const edge = distance > .96;
      const size = edge ? .15 + noise(x, z) * .21 : .48 + noise(x, z) * .05;
      const tint = stoneTints[Math.floor(noise(x, z, 1) * stoneTints.length)];
      w.box(x, groundY + .028, z, size, .076, size * .91, tint, (noise(x, z, 23) - .5) * .18, true);
    }
    // Timber pergola archway framing the stone path entrance
    for (const dx of [-1.25, 1.25]) {
      w.box(9.2 + dx, groundY + 1.35, 3.3, 0.18, 2.7, 0.18, "#7e5e40", 0, true);
      w.box(9.2 + dx, groundY + 1.35, 4.4, 0.18, 2.7, 0.18, "#7e5e40", 0, true);
      w.box(9.2 + dx, groundY + 2.72, 3.85, 0.18, 0.18, 1.5, "#8f6c49", 0, true);
    }
    for (let i = 0; i < 5; i++) w.box(9.2, groundY + 2.86, 3.15 + i * 0.35, 3.1, 0.12, 0.14, "#9d7954", 0, true);
    for (let i = 0; i < 27; i++) {
      const x = 7.84 + (i % 9) * .34, z = 3.24 + Math.floor(i / 9) * .54;
      const s = .33 + noise(i, 78) * .29;
      w.box(x, groundY + 2.94, z, s, .21 + s * .23, s, i % 3 ? "#598342" : "#87ae4b", 0, true);
      if (i % 3 !== 0) w.box(x, groundY + 3.16, z, .21, .16, .21, i % 2 ? "#db6883" : "#ffa19e", 0, true);
      if (i < 17) continue;
      for (let j = 0; j < 2 + noise(i, 2) * 4; j++) {
        w.box(x + Math.sin(j) * .056, groundY + 2.92 - j * .17, z + .22, .17, .21, .16,
          j % 3 ? "#538044" : "#d77796");
      }
    }
    // Hanging warm lantern under the pergola
    w.box(9.2, groundY + 2.54, 3.85, 0.05, 0.32, 0.05, "#4b3b2d");
    w.glowBox(9.2, groundY + 2.34, 3.85, .21, .27, .21, "#ffe2a2");
    w.lanterns.push([9.2, groundY + 2.34, 3.85]);
    w.box(9.2, groundY + 2.46, 3.85, 0.24, 0.05, 0.24, "#5d4834");

    // Two loose banks of woodland give the yard a horizon in either orbit direction.
    const cherry = ["#914852", "#c55e77", "#e78389", "#f7aba1", "#ffd1b2"];
    const golden = ["#765a2f", "#b5722b", "#e9a735", "#ffca49", "#ffda72"];
    const pine = ["#174144", "#235852", "#286957", "#438567", "#60965e"];
    for (let i = 0; i < 16; i++) {
      const d = -20 + (i % 8) * 4.75, r = -15 - noise(i, 91) * 6;
      w.broadleafTree(i < 8 ? d : r, i < 8 ? r : d, 1.35 + noise(i, 73) * .82, i + 14, pine);
    }
    for (const [x, z, s, seed, palette] of [
      [-9.7, -4.8, 1.22, 1], [-5.7, -10.8, 1.32, 2], [-9.1, -9.2, 1.55, 11, pine],
      [.3, -10.4, 1.26, 8], [5.7, -10.5, 1.36, 3, pine], [8.9, -5.5, 1.56, 4],
      [-10.7, 1.5, 1.62, 6, cherry], [-13.1, 6.2, 1.24, 5], [13.1, -.4, 1.58, 9],
      [-8.8, 4.6, .91, 10], [7.8, -6.4, 1.05, 41, golden], [-8.6, -1.1, 1.06, 42],
    ]) w.broadleafTree(x, z, s, seed, palette);
    for (let i = 0; i < 72; i++) {
      const along = -10 + (i % 24) * .91;
      const across = 7.72 + noise(i, 44) * 3.5;
      const x = i < 24 ? along : i < 48 ? -across : across;
      const z = i < 24 ? -across : along;
      if (pathDistance(x, z) < 1.5 || (x < -6 && z > 5)) continue;
      w.shrub(x, z, 1.1 + noise(i, 61) * 1.75, i, groundY, i % 3 ? undefined : pine);
    }
    // A scalloped bed hugs the plinth, with low openings between taller clusters.
    for (let i = 0; i < 55; i++) {
      const front = i < 28;
      const x = front ? -6.38 + i * .47 : i < 42 ? -6.72 : 6.73;
      const z = front ? 6.59 : -4.71 + (i < 42 ? i - 28 : i - 42) * .8;
      if (!front && x > 0 && z > -.9 && z < 3.23) continue;
      const s = .54 + noise(i, 37) * .79;
      const dx = x + (noise(i, 6) - .5) * .36, dz = z + (noise(i, 2) - .5) * .29;
      w.shrub(dx, dz, s, i);
      w.flowerCluster(dx, dz, .84 + noise(i, 53) * .35, i, i % 4 ? undefined : ["#8f79d9", "#e3c8ff", "#b38bde"], groundY + .28 * s);
      if (front && i % 3 === 0) w.shrub(x, z + .6, .54 + noise(i, 52) * .6, i + 30, groundY, pine);
    }
    // Irregular foreground patches frame the open edge without obscuring furniture.
    for (const [x, z, s] of [[-4.2, 9.4, 1.38], [.4, 11.1, 1.25], [5.3, 8.68, .8], [11.56, 6.4, 1.48]]) {
      for (let k = 0; k < 12; k++) {
        const px = x + (noise(k, 73) - .5) * 3.7, pz = z + (noise(k, 74) - .5) * 2.3;
        w.shrub(px, pz, s * (.6 + noise(k, 47)), k, groundY, k % 2 ? pine : undefined);
        w.flowerCluster(px, pz, 1.15, k, undefined, groundY + s * .33);
      }
    }
    for (let i = 0; i < 320; i++) {
      const x = noise(i, 1) * 26 - 12, z = noise(i, 2) * 22 - 9;
      if (inHouse(x, z, .62) || pathDistance(x, z) < 1.25) continue;
      if (i % 4 === 0) w.flowerCluster(x, z, .61, i);
      for (let k = 0; k < 3; k++) {
        const h = .08 + noise(x, z, k) * .15;
        w.box(x + k * .1, groundY + h / 2, z + (k % 2) * .09, .075, h, .088, k % 2 ? "#92ad58" : "#577f48");
      }
    }
    // Slatted garden bench with a cushion, on its own stone pad.
    const bx = -7.63, bz = 6.94;
    w.box(bx, groundY + .025, bz, 2.45, .055, 1.42, "#aaa58f", 0, true);
    for (let i = 0; i < 3; i++) w.box(bx, groundY + .5, bz + (i - 1) * .31, 2.11, .095, .29, i % 2 ? "#ad7550" : "#cb9463", 0, true);
    for (const dx of [-.91, .91]) {
      w.box(bx + dx, groundY + .65, bz - .41, .13, 1.3, .13, "#674132");
      w.box(bx + dx, groundY + .39, bz + .38, .13, .74, .13, "#674132");
      w.box(bx + dx, groundY + .79, bz, .18, .09, .98, "#bd8453", 0, true);
    }
    for (let i = 0; i < 3; i++) w.box(bx, groundY + .86 + i * .18, bz - .42, 2.12, .136, .11, "#c58b5b", 0, true);
    w.box(bx + .45, groundY + .63, bz, .58, .16, .61, "#cc6c4a", 0, true);
    w.stoneLantern(-5.64, 7.24, 1.24);
    w.stoneLantern(.05, 7.16, 1.04);
    w.stoneLantern(5.68, 6.55, 1.08);
    w.stoneLantern(7.24, -1.1, 1.2);
    w.stoneLantern(-7.1, 3.6, 1.3);
    w.stoneLantern(-10.55, 4.05, 1.0);
    w.stoneLantern(8.55, 2.1, 0.92);
    w.stoneLantern(11.95, 11.45, 0.88);
    w.stoneLantern(-4.55, -5.35, 0.82);
    w.windowBox(-3.6, -4.78);

    // Climbing ivy around the exterior window
    for (const side of [-1, 1]) {
      const x = side < 0 ? -5.1 : -2.05;
      for (let i = 0; i < 8; i++) {
        const y = 1.75 + i * 0.3, z = -4.65 + (noise(i, side + 80) - 0.5) * 0.05;
        w.box(x + side * 0.03, y, z, 0.15, 0.11, 0.07, i % 2 ? "#6f8b60" : "#7e9a69", 0, true);
        if (i % 3 === 1) w.box(x + side * 0.02, y + 0.06, z + 0.02, 0.11, 0.08, 0.06, "#d9b47e", 0, true);
      }
    }
    // Low white-timber picket fence in background
    for (let i = 0; i < 13; i++) {
      const x = -10.5 + i * 1.48;
      w.box(x, groundY + 0.54, -7.1, 0.11, 1.08, 0.11, "#c2bfa6");
      if (i < 12) for (const h of [0.36, 0.77]) w.box(x + 0.74, groundY + h, -7.1, 1.47, 0.095, 0.085, "#d2ceb5", 0, h > 0.5);
    }
    w.finalize({ textureKey: "meadow", roughness: 0.96, ambientParticleColor: "#ffe4a2" });
  }

  // =========================================================================
  // 2. CABIN — 幽林秘境森林 (Deep Pine Forest, Woodland Brook, Moss & Lanterns)
  // =========================================================================
  function buildCabin() {
    const w = createWorldBuilder("cabin");
    // Mossy log foundation rim
    w.foundationBorder("#73795e", "#5b624b");
    // Mossy banks, stepping stones and small riffles around the bridge.
    for (let i = -40; i <= 40; i++) for (let j = -35; j <= 35; j++) {
      const x = i * .41, z = j * .41;
      const depth = streamDepth(x, z);
      if (depth < -.36 || depth > .21 || (x > 6 && Math.abs(z - 1.25) < 1.2)) continue;
      const seed = noise(i, j, 12);
      if (seed < .18) continue;
      const h = .12 + seed * .32, tint = seed > .75 ? "#747d6c" : "#515f55";
      w.box(x, groundY + h / 2, z, .435, h, .435, tint, 0, true);
      if (depth <= 0 && seed > .57) {
        w.box(x, groundY + h, z, .407, .085, .414, "#779a41", 0, true);
        if (seed > .78) w.shrub(x, z, .46, i, groundY + h);
      }
    }
    for (const [x, z] of [[-5.68, 8.33], [-3.91, 9.54], [-1.9, 8.26], [.45, 9], [9.15, 4.47], [9.22, -.75]]) {
      for (let i = 0; i < 3; i++) {
        const size = .51 - i * .109;
        w.box(x + i * .28, groundY + .07, z - i * .18, size, size * .63, size, i ? "#586460" : "#8d968b", 0, true);
        w.box(x + i * .28, groundY + .054, z - i * .18 + size * .49, size * 1.1, .024, .065, "#c8f5e6");
      }
    }
    // The rails follow the same arch as the planks. Keep a clear gap to the water.
    for (let i = 0; i < 15; i++) {
      const x = 7.09 + i * .337;
      const y = groundY + .18 + Math.sin((i / 14) * Math.PI) * .41;
      w.box(x, y, 1.25, .324, .15, 1.93, i % 3 ? "#aa6a3e" : "#bb8551", 0, true);
      for (const z of [.35, 2.15]) {
        if (i % 2 === 0) {
          w.box(x, y + .236, z, .111, .829, .116, "#633c2a");
          w.box(x, y + .67, z, .163, .088, .171, "#cc8944", 0, true);
        }
        w.box(x, y + .52, z, .349, .114, .128, "#864a2c", 0, true);
      }
    }

    // Dense tiered alpine pines + silver birch trunks surrounding the cabin
    for (const [x, z, s, seed] of [
      [-9.5, -5.2, 1.35, 1], [-6.2, -9.6, 1.5, 2], [-3.2, -10.8, 1.3, 3], [0.8, -9.8, 1.45, 4],
      [5.2, -9.2, 1.55, 5], [9.8, -8.5, 1.4, 6], [-12.5, -1.8, 1.45, 7], [-11.2, 3.8, 1.25, 8],
      [-14.8, 8.2, 1.35, 9], [14.8, -3.5, 1.45, 10], [16.2, 2.8, 1.55, 11], [14.5, 8.5, 1.35, 12],
      [-16.5, -11.5, 2.0, 13], [-8.5, -16.5, 2.1, 14], [2.5, -17.5, 2.2, 15], [13.5, -14.5, 2.0, 16],
      [-19.5, 1.5, 1.85, 17], [19.8, -7.2, 1.9, 18],
    ]) w.pineTree(x, z, s, seed);
    // Warm autumn/birch accents near window vista
    w.broadleafTree(-7.6, -7.8, 1.05, 21, ["#658852", "#88a45c", "#c8a45a", "#527345", "#a99953"], "#d7d0be");
    w.broadleafTree(7.8, -6.2, 0.95, 22, ["#587d4b", "#779759", "#bd9852", "#47693f"], "#d7d0be");

    // Forest floor: staggered moss banks, bright mushrooms and a pile of split logs.
    const moss = ["#203d35", "#2e5b40", "#4a743f", "#6d8e45", "#8ba44d"];
    for (let i = 0; i < 38; i++) {
      const x = -7.5 + i * .41, z = 6.25 + noise(i, 7) * .68;
      w.shrub(x, z, .6 + noise(i, 93) * .49, i, groundY, moss);
      if (i % 3 === 0) w.flowerCluster(x, z, .76, i, ["#ecc16b", "#d7ddac", "#ffa57b"], groundY + .25);
    }
    for (let i = 0; i < 32; i++) {
      const x = i % 2 ? -7.8 : 7.83, z = i * .46 - 8;
      if ((x > 0 && z > -.6 && z < 2.97) || streamDepth(x, z) > -.33) continue;
      w.shrub(x, z, (x > 0 ? .67 : 1.24) + noise(i, 117) * .72, i, groundY, moss);
    }
    for (const [x, z] of [[-7.2, 3.2], [-6.8, 3.6], [-4.4, 6.61], [2.4, 6.97], [7.4, 4.4], [-7.4, -3.2]]) {
      for (let j = 0; j < 3; j++) {
        const px = x + j * .31, pz = z + (j % 2) * .29, h = .47 + noise(j, z) * .43;
        w.box(px, groundY + h / 2, pz, .112, h, .12, "#e6dec8");
        w.box(px, groundY + h, pz, .38, .16, .38, "#d33e28", 0, true);
        w.box(px, groundY + h + .116, pz, .256, .112, .256, "#ef6941", 0, true);
        w.box(px + .054, groundY + h + .18, pz + .048, .082, .045, .071, "#fff3d8");
      }
    }
    for (let row = 0; row < 3; row++) for (let j = 0; j < 5 - row; j++) {
      const x = -7.69 + (j + row * .5) * .32, y = groundY + .17 + row * .32;
      w.box(x, y, 5.1, .315, .31, 1.41, "#774332", 0, true);
      w.box(x, y, 5.817, .25, .25, .035, "#c19961");
      w.box(x, y, 5.849, .108, .12, .033, "#965933");
    }
    w.stoneLantern(-3.1, 6.81, 1.23, "#64513a", "#322824", "#ffb147");
    w.stoneLantern(4.7, 6.89, 1.3, "#64513a", "#322824", "#ffb147");
    // Woodland lanterns
    w.stoneLantern(-7.4, 6.2, 0.95, "#7d8274", "#4f4030", "#ffd98a");
    w.stoneLantern(7.7, -0.4, 0.9, "#7d8274", "#4f4030", "#ffd98a");
    w.stoneLantern(12.6, 2.7, 0.9, "#7d8274", "#4f4030", "#ffd98a");
    w.stoneLantern(-4.4, -5.6, 0.85, "#7d8274", "#4f4030", "#ffd98a");
    w.windowBox(-3.6, -4.78, "#6f5036", "#4c3624", "#4c7548", "#6f925b", "#e8c488", "#d78b72");

    // Forest ferns & undergrowth
    for (let i = 0; i < 160; i++) {
      const x = noise(i, 41) * 30 - 15, z = noise(i, 42) * 28 - 13;
      if (inHouse(x, z, 0.7) || streamDepth(x, z) > -.18) continue;
      const h = 0.2 + noise(i, 43) * 0.28;
      w.box(x, groundY + h / 2, z, 0.22, h, 0.22, i % 3 ? "#4b6f47" : "#648653", noise(i, 44), true);
      if (i % 9 === 0) w.flowerCluster(x, z, 0.65, i, ["#f0dca8", "#e5c19c", "#d8e5b8"]);
    }
    w.finalize({ textureKey: "forest", roughness: 0.98, ambientParticleColor: "#c8f09c", ambientAlwaysOn: true });
  }

  // =========================================================================
  // 3. COASTAL — 临海白屋岬角 (Cliffside Terrace, Turquoise Ocean, Lighthouse & Sailboats)
  // =========================================================================
  function buildCoastal() {
    const w = createWorldBuilder("coastal");
    // Pale limestone coastal headland island under the white house
    for (let i = -19; i <= 19; i++) for (let j = -16; j <= 16; j++) {
      const x = i * .49, z = j * .49;
      const edge = coast(x, z);
      const deck = inHouse(x, z, .32) || (x < -5 && x > -8.16 && z > 4.18 && z < 6.77);
      if (edge > .18 && !deck) continue;
      const h = deck || edge < -.95 ? .42 : edge < -.24 ? .235 : .133;
      const sand = edge < -.24 ? "#ebd19e" : "#d3ac79";
      w.box(x, groundY + h / 2, z, .49, h, .49, h < .4 ? sand : (noise(x, z) > .5 ? "#e6e3d3" : "#d6d4c3"), 0, true);
    }
    w.foundationBorder("#dcdad0", "#c9cfc7");

    // Wooden pier extending from the front door out over the sea
    for (let i = 0; i < 14; i++) {
      const px = 7.1 + i * 0.62;
      w.box(px, groundY + 0.44, 1.25, 0.52, 0.1, 2.35, i % 2 ? "#cbb28c" : "#bfa37a", 0, true);
      if (i % 3 === 0) for (const dz of [-1.05, 1.05]) {
        w.box(px, groundY + 0.46, 1.25 + dz, 0.16, 1.12, 0.16, "#856a4c", 0, true);
        w.box(px, groundY + 1.04, 1.25 + dz, 0.2, 0.08, 0.2, "#f4f2e8", 0, true);
      }
    }
    // Rope railings along pier
    for (const dz of [-1.05, 1.05]) w.box(11.1, groundY + 0.86, 1.25 + dz, 8.2, 0.05, 0.05, "#dfd3b8");

    // White & blue Mediterranean low terrace balustrade on the cliff edge
    for (let x = -4.35; x <= 4.4; x += 1.45) {
      w.box(x, groundY + 0.78, -6.2, 0.24, 0.76, 0.24, "#f4f3ea", 0, true);
      if (x < 4.2) w.box(x + 0.72, groundY + 1.12, -6.2, 1.46, 0.12, 0.22, "#4e869c", 0, true);
    }

    // Keep the striped beacon and its sea stack in the left bay of the overview.
    const [lx, lz] = lighthouse;
    for (let ix = -2; ix <= 2; ix++) for (let iz = -2; iz <= 2; iz++) {
      const r = Math.hypot(ix, iz);
      if (r > 2.35) continue;
      const h = .3 + (2.5 - r) * .34;
      w.box(lx + ix * .73, groundY + h / 2, lz + iz * .73, .747, h, .747, (ix + iz) % 2 ? "#7f8689" : "#6c757a", 0, true);
    }
    for (let tier = 0; tier < 7; tier++) {
      const size = 1.3 - tier * .074;
      w.box(lx, groundY + 1.04 + tier * .526, lz, size, .53, size, tier % 2 ? "#ca3935" : "#fff2d5");
      if (tier === 2 || tier === 4) w.box(lx, groundY + 1.04 + tier * .526, lz + size / 2, .22, .3, .04, "#344e5c");
    }
    w.box(lx, groundY + 4.49, lz, 1.46, .143, 1.46, "#34536a", 0, true);
    w.glowBox(lx, groundY + 4.89, lz, .75, .64, .75, "#ffe898");
    w.lanterns.push([lx, groundY + 4.89, lz]);
    for (const side of [-1, 1]) for (const dz of [-.39, .39]) {
      w.box(lx + side * .39, groundY + 4.89, lz + dz, .068, .68, .068, "#22455a");
    }
    w.box(lx, groundY + 5.31, lz, 1.21, .23, 1.21, "#bd3b35", 0, true);
    w.box(lx, groundY + 5.53, lz, .74, .26, .74, "#d94d3b", 0, true);
    w.box(lx, groundY + 5.81, lz, .19, .36, .19, "#34536a", 0, true);
    // Coastal sea stacks & rocky outcrops
    for (const [rx, rz, rs] of seaStacks) {
      w.box(rx, groundY + 0.65 * rs, rz, 2.2 * rs, 1.3 * rs, 1.8 * rs, "#818a8e", 0.3, true);
      w.box(rx + 0.4 * rs, groundY + 1.2 * rs, rz - 0.3 * rs, 1.2 * rs, 0.9 * rs, 1.2 * rs, "#949ca0", 0.2, true);
    }

    // Coastal pine / olive trees & bougainvillea shrubs on the terrace
    for (const [x, z, s, seed] of [[-6.76, -3.62, 0.95, 31], [-7.5, 4.8, 0.9, 32], [6.6, -4.24, 1.0, 33]]) {
      w.broadleafTree(x, z, s, seed, ["#58856d", "#6e9a81", "#85ab92", "#476e5c"], "#9c8d74");
    }
    const coastalHedge = ["#21535c", "#328478", "#54a17d", "#76b092"];
    for (let i = 0; i < 23; i++) {
      const px = i * .49 - 5.27, pz = 6.57 - .018 * px * px;
      w.box(px, groundY + .192, pz, .49, .384, .61, "#dab988", 0, true);
      w.shrub(px, pz, .56 + .32 * noise(i, 74), i, groundY + .426, coastalHedge);
      w.flowerCluster(px, pz, .86, i + 70, ["#ee4973", "#fff0dd", "#ee778e"], groundY + .58);
    }
    for (const px of [-3.67, 3.92, 6.8]) {
      const z = px > 5 ? -1.42 : 6.37 - .018 * px * px;
      w.stoneLantern(px, z, 1.34, "#f3ebda", "#28566a", "#ffe5a2");
    }
    // Sun deck lounger & beach umbrella
    w.box(-7.1, groundY + 0.55, 6.2, 1.9, 0.12, 0.9, "#f3eee2", -0.22, true);
    w.box(-7.8, groundY + 0.78, 6.05, 0.5, 0.42, 0.88, "#568fa4", -0.22, true);
    w.box(-6.6, groundY + 1.45, 6.36, 0.1, 2.3, 0.1, "#c7ab82");
    for (let i = -3; i <= 3; i++) for (let j = -3; j <= 3; j++) {
      if (Math.hypot(i, j) > 3.3) continue;
      const drop = Math.hypot(i, j) * 0.08;
      w.box(-6.6 + i * 0.34, groundY + 2.65 - drop, 6.36 + j * 0.34, 0.34, 0.1, 0.34, (Math.abs(i) + Math.abs(j)) % 2 ? "#f6f2e8" : "#4b8ea4", 0, true);
    }

    w.stoneLantern(7.8, -0.35, 0.9, "#ebe8dc", "#4a7f94", "#ffe7a8");
    w.stoneLantern(14.5, 2.4, 0.85, "#ebe8dc", "#4a7f94", "#ffe7a8");
    w.windowBox(-3.6, -4.78, "#5e8d9b", "#3d6f84", "#5c8c72", "#7aa68d", "#e37c8b", "#f6f2e8");

    // Animated bobbing sailboats on the sea (separate small groups)
    function addSailboat(x, z, scale, phase, hullColor = "#e7e2d5", sailColor = "#ffffff") {
      const boat = new THREE.Group();
      boat.position.set(x, groundY + 0.12, z);
      const bMat = new THREE.MeshStandardMaterial({ roughness: 0.7 });
      disposableMats.push(bMat);
      const parts = [
        [0, .12, 0, 1.76, .35, .71, hullColor],
        [0, .28, 0, 1.99, .2, .74, "#a44332"],
        [0, .42, 0, 1.63, .1, .68, "#efd3a0"],
        [.035, 1.5, 0, .074, 2.25, .074, "#8b6d4c"],
        [.24, 2.54, 0, .39, .139, .08, "#e6502c"],
      ];
      for (let i = 0; i < 8; i++) {
        const width = .89 - i * .107;
        parts.push([.119 + width / 2, .643 + i * .239, 0, width, .24, .088, sailColor]);
        if (i < 6) parts.push([-.06 - width * .44, .642 + i * .239, 0, width * .88, .24, .088, i === 1 ? "#297d98" : "#f3cc87"]);
      }
      const m = new THREE.InstancedMesh(unitBox, bMat, parts.length);
      const mat4 = new THREE.Matrix4(), p = new THREE.Vector3(), q = new THREE.Quaternion(), sc = new THREE.Vector3(), c = new THREE.Color();
      parts.forEach((pt, idx) => {
        p.set(pt[0] * scale, pt[1] * scale, pt[2] * scale);
        sc.set(pt[3] * scale, pt[4] * scale, pt[5] * scale);
        m.setMatrixAt(idx, mat4.compose(p, q, sc));
        m.setColorAt(idx, c.set(pt[6]));
      });
      m.castShadow = true;
      boat.add(m);
      w.group.add(boat);
      disposableMeshes.push(m);
      w.animated.push({
        update(t) {
          boat.position.y = groundY + .034 + Math.sin(t * 1.4 + phase) * .043;
          boat.rotation.z = Math.sin(t * 1.1 + phase) * 0.06;
          boat.rotation.y = Math.sin(t * 0.25 + phase) * .15 + .27;
        },
      });
    }
    addSailboat(-18.7, -9.35, .97, .4);
    addSailboat(5.46, -15.71, 1.18, 2.2, "#c86c5a", "#faf5ea");
    addSailboat(9.5, 13.8, 0.92, 4.1);

    w.finalize({ roughness: 0.72, ambientParticleColor: "#e8fbff", ambientAlwaysOn: true });
  }

  // =========================================================================
  // 4. FRENCH — 山巅云海观景台 (Alpine Summit Terrace, Snow Peaks, Sea of Clouds)
  // =========================================================================
  function buildFrench() {
    const w = createWorldBuilder("french");
    // Stepped stone summit cliff plateau beneath the house
    for (let x = -8.2; x <= 9.2; x += 0.92) for (let z = -7.0; z <= 8.2; z += 0.92) {
      const edge = Math.hypot((x - 0.4) / 8.8, (z - 0.5) / 7.8) + (noise(x, z, 25) - 0.5) * 0.14;
      if (edge > 1.03) continue;
      const h = edge > 0.84 ? 0.28 : 0.48;
      const tint = edge > 0.88 ? "#8e96a1" : (noise(x, z) > 0.5 ? "#d8d1c2" : "#cbc4b4");
      w.box(x, groundY + h / 2, z, 0.94, h, 0.94, tint, 0, true);
    }
    w.foundationBorder("#d9d2c3", "#c8c0b0");

    // Dwarf blue spruces and a narrow balustrade above the sea of clouds.
    const alpine = ["#243858", "#2e515b", "#447075", "#6c9895"];
    for (const x of [-4.8, -3.51, -.35, .94, 2.23, 3.52, 4.81]) {
      const z = 6.57 - x * x * .017;
      w.box(x, groundY + .67, z, .18, .77, .23, "#ded4ba", 0, true);
      w.box(x, groundY + 1.086, z, .289, .107, .31, "#b19568", 0, true);
      w.shrub(x + .164, z + .171, .82, x, groundY + .33, alpine);
      w.flowerCluster(x, z + .174, .867, x + 8, ["#ffeaec", "#cf80a3", "#9898ff"], groundY + .56);
      if (x === -3.51 || x === 4.81) continue;
      w.box(x + .645, groundY + .963, z - .022 * x, 1.31, .112, .169, "#eae0c8", .034 * x, true);
    }
    for (const x of [-2.72, 3.43]) w.stoneLantern(x, 6.94, 1.52, "#e6dfd0", "#7f684d", "#ffe390");
    // Classical alpine stone balustrade & brass telescope on the terrace
    for (let x = -7.2; x <= 7.4; x += 1.2) {
      w.box(x, groundY + 0.82, -5.9, 0.22, 0.84, 0.22, "#eee7d8", 0, true);
      if (x < 7.0) w.box(x + 0.6, groundY + 1.24, -5.9, 1.22, 0.12, 0.26, "#f4ede0", 0, true);
    }
    for (let z = -5.4; z <= 6.2; z += 1.25) {
      w.box(-7.2, groundY + 0.82, z, 0.22, 0.84, 0.22, "#eee7d8", 0, true);
      if (z < 5.6) w.box(-7.2, groundY + 1.24, z + 0.62, 0.26, 0.12, 1.26, "#f4ede0", 0, true);
    }
    // Summit viewing deck leading from front door
    for (let i = 0; i < 6; i++) w.box(7.2 + i * 0.55, groundY + 0.46, 1.25, 0.5, 0.14, 2.5, i % 2 ? "#ded7c7" : "#d0c8b8", 0, true);
    // Brass observatory telescope on the front-right overlook
    w.box(9.6, groundY + 0.92, 0.45, 0.12, 0.95, 0.12, "#5c4b3c");
    w.box(9.6, groundY + 1.46, 0.45, 0.18, 0.18, 0.95, "#cfa75f", -0.45);
    w.box(9.6, groundY + 1.48, 0.9, 0.24, 0.24, 0.2, "#a98142", -0.45);

    // Majestic terraced voxel mountain range & snow-capped peaks around the horizon
    function mountainPeak(cx, cz, baseR, height, seed) {
      const step = 1.65;
      const levels = Math.floor(height / 1.15);
      for (let lv = 0; lv < levels; lv++) {
        const ratio = 1 - lv / levels;
        const r = baseR * ratio;
        const y = groundY + 0.55 + lv * 1.12;
        const snowLine = lv > levels * 0.58;
        for (let dx = -r; dx <= r; dx += step) for (let dz = -r; dz <= r; dz += step) {
          const dist = Math.hypot(dx, dz);
          if (dist > r * (0.85 + noise(dx + seed, dz, lv) * 0.28)) continue;
          const tint = snowLine
            ? (noise(dx, dz, lv) > 0.35 ? "#edf3f7" : "#dbe6ee")
            : lv > levels * 0.32
              ? (noise(dx, dz, lv) > 0.5 ? "#7b8796" : "#6a7788")
              : (noise(dx, dz, lv) > 0.5 ? "#5b7167" : "#4d635b");
          w.box(cx + dx, y, cz + dz, step * 1.04, 1.18, step * 1.04, tint, 0, snowLine);
        }
      }
    }
    mountainPeak(-16.5, -18.5, 8.2, 7.5, 1);
    mountainPeak(-3.2, -23.5, 9.8, 10.4, 2);
    mountainPeak(12.8, -19.5, 8.8, 12.5, 3);
    mountainPeak(-19.6, -3.25, 7.2, 7.32, 4);
    mountainPeak(15.7, -7.2, 7.6, 9.47, 5);

    // Alpine pines & cypress on the cliff corners
    for (const [x, z, s, seed] of [[-7.2, -4.8, 1.05, 51], [-7.5, 4.6, 0.95, 52], [7.2, -5.2, 1.1, 53], [-5.2, -8.2, 0.85, 54]]) {
      w.pineTree(x, z, s, seed, ["#3a5a52", "#4c6d63", "#608174", "#2f4a44"], "#675748");
    }
    w.stoneLantern(-6.8, 6.2, 0.95, "#e6dfd0", "#9c876a", "#ffe6b0");
    w.stoneLantern(8.6, 2.4, 0.9, "#e6dfd0", "#9c876a", "#ffe6b0");
    w.stoneLantern(-4.2, -5.6, 0.85, "#e6dfd0", "#9c876a", "#ffe6b0");
    w.windowBox(-3.6, -4.78, "#d9c7a9", "#b59b77", "#678572", "#84a08b", "#f3e8d8", "#d7a6ab");

    // Drifting sea-of-clouds layer below & around the summit plateau
    const cloudMat = new THREE.MeshStandardMaterial({ color: "#f5f8fb", roughness: 1, transparent: true, opacity: 0.78, depthWrite: false });
    disposableMats.push(cloudMat);
    const cloudSeeds = [];
    for (let i = 0; i < 42; i++) {
      const ang = (i / 42) * Math.PI * 2;
      const dist = 10.8 + noise(i, 101) * 14;
      cloudSeeds.push({
        x: Math.cos(ang) * dist,
        y: groundY + .08 + (noise(i, 102) - .37) * (Math.sin(ang) > 0 ? .94 : 2.2),
        z: Math.sin(ang) * dist,
        sx: 3.4 + noise(i, 103) * 3.8,
        sy: 0.7 + noise(i, 104) * 0.8,
        sz: 2.2 + noise(i, 105) * 2.6,
        speed: 0.2 + noise(i, 106) * 0.35,
        phase: noise(i, 107) * 6.28,
      });
    }
    const seaClouds = new THREE.InstancedMesh(unitBox, cloudMat, cloudSeeds.length);
    w.group.add(seaClouds);
    disposableMeshes.push(seaClouds);
    const cM = new THREE.Matrix4(), cP = new THREE.Vector3(), cQ = new THREE.Quaternion(), cS = new THREE.Vector3();
    w.animated.push({
      update(t, light) {
        cloudMat.color.set(light === "night" ? "#5a7290" : light === "dusk" ? "#f4c8b6" : light === "dawn" ? "#f5e3d6" : "#f5f8fb");
        cloudSeeds.forEach((s, i) => {
          cP.set(s.x + Math.sin(t * s.speed + s.phase) * 1.4, s.y + Math.cos(t * 0.3 + s.phase) * 0.18, s.z);
          cS.set(s.sx, s.sy, s.sz);
          seaClouds.setMatrixAt(i, cM.compose(cP, cQ, cS));
        });
        seaClouds.instanceMatrix.needsUpdate = true;
      },
    });

    w.finalize({ textureKey: "alpine", roughness: 0.92, ambientParticleColor: "#fff2d2", ambientAlwaysOn: true });
  }

  // =========================================================================
  // 5. LOFT — Build the large city batch only on the first visit to the roof.
  // =========================================================================
  function buildLoft() {
    const w = createWorldBuilder("loft");
    buildCity(w, noise, lightBloom);
    w.finalize({ textureKey: "city", roughness: 0.88, metalness: 0.06, ambientParticleColor: "#ffd892", ambientAlwaysOn: true });
  }

  // =========================================================================
  // 6. WASHITSU — 竹林枯山水庭院 (Zen Raked Gravel, Bamboo Grove, Koi Pond & Red Bridge)
  // =========================================================================
  function buildWashitsu() {
    const w = createWorldBuilder("washitsu");
    w.foundationBorder("#9c9884", "#8c8875");
    // Stepping stones from the entrance door
    for (let i = 0; i < 11; i++) {
      const sx = 7.4 + i * 0.72, sz = 1.25 + Math.sin(i * 0.55) * 0.9;
      w.box(sx, groundY + 0.04, sz, 0.58, 0.09, 0.48, i % 2 ? "#8b8d83" : "#7c7f76", i * 0.2, true);
    }
    // Raked gravel gives way to a dark rim of stone at the two pools.
    for (let i = -22; i <= 26; i++) for (let j = 10; j <= 27; j++) {
      const x = i * .405, z = j * .405, depth = pondDepth(x, z);
      if (depth < -.42 || depth > .142 || inHouse(x, z, .3) || (x > .79 && x < 2.89)) continue;
      const seed = noise(i, j, 31);
      const rh = .12 + seed * .29;
      w.box(x, groundY + rh / 2, z, .401, rh, .399, seed < .48 ? "#757e76" : "#565e59", 0, true);
      if (depth < -.13 && seed > .56) w.shrub(x, z, .67, i, groundY + rh);
    }
    for (const [x, z, s] of [[-6.36, 8.4, .97], [-5.79, 8.07, .65], [-2.98, 7.61, 1.06], [-2.36, 7.37, .62],
      [-1.05, 9.25, .92], [3.8, 8.4, .84], [7.85, 6.96, 1.24], [8.51, 6.51, .85], [6.67, 8.72, 1]]) {
      for (let j = -1; j <= 1; j++) {
        const wPad = (j ? .37 : .57) * s;
        w.box(x, groundY + .063, z + j * .175 * s, wPad, .024, .182 * s, "#619747");
      }
      if (s < .9) continue;
      for (const side of [-1, 1]) {
        w.box(x + side * .087, groundY + .135, z, .129, .11, .13, "#f57d91");
        w.box(x, groundY + .152, z + side * .09, .129, .122, .109, "#ffc0bb");
      }
      w.box(x, groundY + .19, z, .1, .082, .096, "#ffcf5c");
    }

    // The bridge crosses the narrow neck between the two pools.
    for (let i = 0; i <= 16; i++) {
      const t = i / 16, z = 6.31 + t * 4.76;
      const y = groundY + .237 + 2.03 * t * (1 - t);
      if (i === 0 || i === 16) w.box(1.82, groundY + .098, z, 1.84, .196, .61, "#767569", 0, true);
      w.box(1.82, y, z, 1.61, .159, .287, i % 3 ? "#ac3723" : "#c64628", 0, true);
      for (const x of [1.06, 2.58]) {
        if (i % 4 === 0) {
          w.box(x, y + .255, z, .113, .817, .118, "#982f25");
          w.box(x, y + .688, z, .164, .126, .164, "#332e30", 0, true);
          w.box(x, y + .776, z, .078, .077, .078, "#e7b451");
        }
        w.box(x, y + .475, z, .127, .142, .324, "#d8502a", 0, true);
      }
    }
    for (let i = 0; i < 30; i++) {
      const x = -10.2 + (i % 15) * 1.35;
      const z = i < 15 ? -7.21 : -10.5;
      w.shrub(x, z, 2.37, i);
    }
    for (let i = 0; i < 17; i++) {
      const x = i * .701 - 6.9;
      if (x < .5 || x > 3.14) w.shrub(x, 6.14, .56 + .44 * noise(i, 29), i);
    }
    // Tall bamboo grove framing the back window & left wall
    function bamboo(x, z, h, seed) {
      const segs = Math.floor(h / 0.65);
      for (let i = 0; i < segs; i++) {
        w.box(x, groundY + 0.32 + i * 0.65, z, 0.14, 0.61, 0.14, i % 2 ? "#698a52" : "#77995e");
        w.box(x, groundY + 0.62 + i * 0.65, z, 0.17, 0.05, 0.17, "#93ad76");
        if (i > segs - 5) {
          for (let k = 0; k < 4; k++) {
            const a = seed + k * Math.PI / 2 + i;
            for (const r of [.24, .52, .81]) {
              w.box(x + Math.cos(a) * r, groundY + .52 + i * .65 - r * .32, z + Math.sin(a) * r,
                .437, .137, r < .8 ? .315 : .197, k % 2 ? "#588044" : "#96ae50", -a, true);
            }
          }
        }
      }
    }
    for (let i = 0; i < 42; i++) {
      const side = i % 3;
      let bx, bz;
      if (side === 0) { bx = -10.5 + noise(i, 61) * 20; bz = -7.2 - noise(i, 62) * 5.2; }
      else if (side === 1) { bx = -8.2 - noise(i, 63) * 4.6; bz = -6.0 + noise(i, 64) * 13.5; }
      else { bx = 8.4 + noise(i, 65) * 4.5; bz = -6.5 + noise(i, 66) * 5.2; }
      bamboo(bx, bz, 3.8 + noise(i, 67) * 3.4, i);
    }
    // Red-maple (Momiji) accent tree visible beyond the shoji window
    w.broadleafTree(-10.7, 1.23, 1.34, 77, ["#b84f3f", "#cc664b", "#d98256", "#9a3f34", "#e3a26b"], "#5c4738");
    w.broadleafTree(8.2, -5.56, 1.38, 78, ["#b84f3f", "#cc664b", "#d98256", "#9a3f34"], "#5c4738");

    // Zen mossy rocks & stone lanterns
    for (const [x, z, s] of [[-3.34, 6.25, .64], [-7.1, 7.02, .9], [-8.2, 7.2, 1.15]]) {
      w.box(x, groundY + 0.36 * s, z, 1.1 * s, 0.72 * s, 0.85 * s, "#777b74", 0.3, true);
      w.box(x, groundY + 0.74 * s, z, 0.8 * s, 0.1 * s, 0.62 * s, "#658454", 0.3, true);
    }
    w.stoneLantern(-4.19, 6.35, 1.17, "#969688", "#55564d", "#ffdaa0");
    w.stoneLantern(3.35, 6.71, 1.3, "#969688", "#55564d", "#ffdaa0");
    w.stoneLantern(8.5, 4.6, 0.95, "#a8a596", "#7a796e", "#ffdfa2");
    w.stoneLantern(-7.4, 5.4, 1.0, "#a8a596", "#7a796e", "#ffdfa2");
    w.stoneLantern(-4.5, -5.6, 0.88, "#a8a596", "#7a796e", "#ffdfa2");
    w.windowBox(-3.6, -4.78, "#997b4c", "#635b3e", "#5d7d4b", "#789862", "#d96b52", "#f0e2c6");
    w.finalize({ textureKey: "zen", roughness: 0.97, ambientParticleColor: "#ffdca0" });
  }

  // =========================================================================
  // Shared Atmospheric Layers (Fireflies / Motes, Puddles, Far Clouds, Weather Particles)
  // =========================================================================
  const flyCanvas = document.createElement("canvas");
  flyCanvas.width = flyCanvas.height = 32;
  const flyPainter = flyCanvas.getContext("2d");
  const flyGlow = flyPainter.createRadialGradient(16, 16, 1, 16, 16, 15);
  flyGlow.addColorStop(0, "rgba(255,255,230,1)");
  flyGlow.addColorStop(0.35, "rgba(255,232,165,0.85)");
  flyGlow.addColorStop(1, "rgba(255,210,120,0)");
  flyPainter.fillStyle = flyGlow;
  flyPainter.fillRect(0, 0, 32, 32);
  const flyTexture = new THREE.CanvasTexture(flyCanvas);

  const flyCount = 42, flyBase = [], flyPhase = [], flyPositions = new Float32Array(flyCount * 3);
  for (let i = 0; i < flyCount; i++) {
    let x, z, guard = 0;
    do {
      if (i < 18) { x = -7 + noise(i, 61) * 16; z = 6.8 + noise(i, 62) * 6.5; }
      else if (i < 30) { x = -14 + noise(i, 63) * 8; z = -5 + noise(i, 64) * 14; }
      else { x = 6.8 + noise(i, 65) * 8; z = -4 + noise(i, 66) * 14; }
    } while (inHouse(x, z, 0.5) && ++guard < 12);
    const y = groundY + 0.55 + noise(i, 67) * 2.1;
    flyBase.push(x, y, z);
    flyPhase.push(noise(i, 68) * Math.PI * 2);
    flyPositions[i * 3] = x;
    flyPositions[i * 3 + 1] = y;
    flyPositions[i * 3 + 2] = z;
  }
  const flyGeometry = new THREE.BufferGeometry();
  flyGeometry.setAttribute("position", new THREE.BufferAttribute(flyPositions, 3).setUsage(THREE.DynamicDrawUsage));
  const flyMaterial = new THREE.PointsMaterial({
    map: flyTexture, color: "#ffe4a2", size: 4.8, sizeAttenuation: false,
    transparent: true, opacity: 0.85, depthWrite: false, blending: THREE.AdditiveBlending,
  });
  const fireflies = new THREE.Points(flyGeometry, flyMaterial);
  fireflies.frustumCulled = false;
  fireflies.visible = false;
  root.add(fireflies);
  disposableGeos.push(flyGeometry);
  disposableMats.push(flyMaterial);

  function poseFireflies(time) {
    const pos = flyGeometry.attributes.position;
    for (let i = 0; i < flyCount; i++) {
      const ph = flyPhase[i];
      pos.array[i * 3] = flyBase[i * 3] + Math.sin(time * 0.45 + ph) * 0.42;
      pos.array[i * 3 + 1] = flyBase[i * 3 + 1] + Math.sin(time * 0.62 + ph * 1.7) * 0.24;
      pos.array[i * 3 + 2] = flyBase[i * 3 + 2] + Math.cos(time * 0.38 + ph * 2.1) * 0.36;
    }
    pos.needsUpdate = true;
    flyMaterial.opacity = 0.55 + 0.3 * Math.sin(time * 0.9);
  }

  // Wet puddles for rainy weather
  const wetMaterial = new THREE.MeshStandardMaterial({ color: "#9fbcc3", roughness: 0.18, metalness: 0.12, transparent: true, opacity: 0.58 });
  disposableMats.push(wetMaterial);
  const wetPlaces = [[8.7, 6.5, 0.8], [10.9, 10.6, 1.1], [7.7, 3.2, 0.7], [-8.2, 6.9, 1.2], [3.8, 8.8, 0.7], [-4.5, 9.8, 0.9], [11.8, -0.7, 1.1], [-8.7, -0.9, 0.8], [13, 7.6, 0.9], [5.2, -6.2, 0.8]];
  const puddles = new THREE.InstancedMesh(unitBox, wetMaterial, wetPlaces.length * 3);
  const tmpM = new THREE.Matrix4(), tmpP = new THREE.Vector3(), tmpQ = new THREE.Quaternion(), tmpS = new THREE.Vector3();
  wetPlaces.forEach(([x, z, s], i) => {
    for (let j = 0; j < 3; j++) {
      tmpP.set(x + (j - 1) * 0.23 * s, groundY + (pathDistance(x, z) < 1.1 ? 0.064 : 0.015), z + (j % 2) * 0.17);
      tmpS.set((j === 1 ? 1.25 : 0.75) * s, 0.01, 0.42 * s);
      puddles.setMatrixAt(i * 3 + j, tmpM.compose(tmpP, tmpQ, tmpS));
    }
  });
  puddles.computeBoundingSphere();
  root.add(puddles);
  disposableMeshes.push(puddles);

  // Far high-altitude cloud banks
  const cloudMaterial = new THREE.MeshStandardMaterial({ color: "#edf3ef", roughness: 1, transparent: true, opacity: 0.66, depthWrite: false });
  disposableMats.push(cloudMaterial);
  const cloudBanks = new THREE.InstancedMesh(unitBox, cloudMaterial, 15);
  [[-19, 9.5, -27], [-3, 12.5, -32], [19, 11.2, -25]].forEach(([x, y, z], i) => {
    for (let j = 0; j < 5; j++) {
      tmpP.set(x + (j - 2) * 1.7, y + (j % 2) * 0.55, z + (j % 3) * 0.35);
      tmpS.set(3.0, 0.58 + noise(i, j) * 0.55, 1.6);
      cloudBanks.setMatrixAt(i * 5 + j, tmpM.compose(tmpP, tmpQ, tmpS));
    }
  });
  cloudBanks.computeBoundingSphere();
  root.add(cloudBanks);
  disposableMeshes.push(cloudBanks);

  // Weather precipitation particles (rain / storm / snow)
  const particleMaterial = new THREE.MeshBasicMaterial({ color: "#d6e7f1", transparent: true, opacity: 0.6, depthWrite: false });
  disposableMats.push(particleMaterial);
  const particles = new THREE.InstancedMesh(unitBox, particleMaterial, 640);
  particles.instanceMatrix.setUsage(THREE.DynamicDrawUsage);
  particles.frustumCulled = false;
  root.add(particles);
  disposableMeshes.push(particles);

  const rainAxis = new THREE.Vector3(0, 0, 1);
  const seeds = Array.from({ length: 640 }, (_, i) => {
    let x, z, attempt = 0;
    do { x = noise(i, 11, attempt) * 40 - 19; z = noise(i, 12, attempt++) * 40 - 17; } while (inHouse(x, z, 0.8));
    return { x, z, phase: noise(i, 13), size: 0.72 + noise(i, 14) * 0.55 };
  });

  const builders = {
    classic: buildClassic, cabin: buildCabin, coastal: buildCoastal,
    french: buildFrench, loft: buildLoft, washitsu: buildWashitsu,
  };
  let condition = "clear", light = "day", worldStyle = "", elapsed = 0, particleCount = 0;

  function poseParticles(time) {
    const snowing = condition === "snow", speed = snowing ? 0.072 : condition === "storm" ? 0.94 : 0.66;
    for (let i = 0; i < particleCount; i++) {
      const seed = seeds[i], fall = (seed.phase + time * speed) % 1;
      tmpP.set(seed.x + (snowing ? Math.sin(time * 0.8 + i) * 0.18 : 0), groundY + 0.06 + (1 - fall) * 10.5, seed.z);
      if (snowing) {
        tmpS.setScalar(0.066 * seed.size);
        tmpQ.setFromAxisAngle(THREE.Object3D.DEFAULT_UP, time * 0.22 + i);
      } else {
        tmpS.set(0.017, (condition === "storm" ? 0.52 : 0.35) * seed.size, 0.017);
        tmpQ.setFromAxisAngle(rainAxis, -0.12);
      }
      particles.setMatrixAt(i, tmpM.compose(tmpP, tmpQ, tmpS));
    }
    particles.instanceMatrix.needsUpdate = true;
  }

  function applyWorldVisuals() {
    const activeTheme = themeGroups[worldStyle] || themeGroups.classic;
    for (const [id, item] of Object.entries(themeGroups)) {
      item.group.visible = id === worldStyle;
    }
    const snowing = condition === "snow", wet = ["rain", "storm"].includes(condition), night = light === "night";
    const cloudy = ["cloudy", "rain", "storm", "snow", "mist"].includes(condition);
    const isOcean = worldStyle === "coastal", isCity = worldStyle === "loft";
    lawn.position.y = isCity ? streetLevel : groundY;

    water.setWorld(worldStyle, activeTheme, light, condition, elapsed);
    lawn.visible = !isOcean;
    const textureKey = snowing ? "snow" : activeTheme.textureKey;
    if (lawn.visible && groundPainters[textureKey]) {
      textures[textureKey] ??= groundPainters[textureKey]();
      if (!lawnMaterial.map) lawnMaterial.needsUpdate = true;
      lawnMaterial.map = textures[textureKey];
    }
    const baseLawnTint = snowing ? "#ffffff"
      : wet ? "#a2b9bc"
      : condition === "mist" ? "#d7e2db"
      : night && worldStyle === "french" ? "#6c7f99"
      : night && isCity ? "#4e5663"
      : activeTheme.lawnTint;
    lawnMaterial.color.set(baseLawnTint);
    lawnMaterial.roughness = wet ? 0.62 : 0.96;

    activeTheme.material.color.set(wet ? "#b5c5ca" : "#ffffff");
    activeTheme.material.roughness = wet ? Math.max(0.55, activeTheme.roughness - 0.25) : activeTheme.roughness;
    activeTheme.snowCaps.visible = snowing;
    if (activeTheme.glowMesh) {
      activeTheme.glowMesh.visible = true;
      activeTheme.glowMat.color.set(night || isCity ? "#ffffff" : light === "dusk" ? "#fff2d8" : "#d8d0be");
      activeTheme.setWindows?.(light);
    }

    puddles.visible = wet && !isOcean;
    puddles.position.y = isCity ? streetLevel - groundY : 0;
    cloudBanks.visible = cloudy || worldStyle === "french";
    cloudMaterial.color.set(night ? "#748799" : condition === "storm" ? "#8c9da7" : condition === "rain" ? "#becdd2" : light === "dusk" ? "#f2cfc0" : "#e9f0f0");
    cloudMaterial.opacity = condition === "mist" ? 0.35 : 0.68;

    particleCount = snowing ? 240 : condition === "storm" ? 640 : wet ? 430 : 0;
    particles.visible = particleCount > 0;
    particles.count = particleCount;
    particleMaterial.color.set(snowing ? "#ffffff" : night ? "#b1c5df" : "#d6e7f1");
    particleMaterial.opacity = snowing ? 0.9 : condition === "storm" ? 0.63 : 0.5;

    flyMaterial.color.set(activeTheme.ambientParticleColor);
    const calm = !["rain", "storm", "snow"].includes(condition);
    fireflies.visible = calm && (light === "night" || light === "dusk" || activeTheme.ambientAlwaysOn);
    activeTheme.animated.forEach(a => a.update(elapsed, light));
    poseParticles(elapsed);
  }

  // Build just the selected landscape. Revisiting it reuses its batches and ground map.
  function setEnvironment(style, nextCondition, nextLight) {
    const next = Object.hasOwn(builders, style) ? style : "classic";
    if (worldStyle === next && condition === nextCondition && light === nextLight) return;
    if (!themeGroups[next]) builders[next]();
    worldStyle = next;
    condition = nextCondition;
    light = nextLight;
    applyWorldVisuals();
  }

  return {
    setEnvironment,
    captureWater: water.capture,
    tick(time) {
      const activeTheme = themeGroups[worldStyle] || themeGroups.classic;
      const hasAnimated = activeTheme.animated.length > 0;
      const rippling = water.tick(time);
      if (!particleCount && !fireflies.visible && !hasAnimated && !rippling) return false;
      elapsed = time;
      if (particleCount) poseParticles(time);
      if (fireflies.visible) poseFireflies(time);
      if (hasAnimated) activeTheme.animated.forEach(a => a.update(time, light));
      return true;
    },
    getState() {
      const activeTheme = themeGroups[worldStyle] || themeGroups.classic;
      return {
        worldStyle,
        condition,
        light,
        particles: particleCount,
        elapsed,
        snowCover: activeTheme.snowCaps.visible,
        wetGround: puddles.visible,
        clouds: cloudBanks.visible,
        fireflies: fireflies.visible,
      };
    },
    dispose() {
      root.removeFromParent();
      water.dispose();
      disposableMeshes.forEach(m => m.dispose());
      disposableGeos.forEach(g => g.dispose());
      disposableMats.forEach(m => m.dispose());
      Object.values(textures).forEach(t => t.dispose());
      flyTexture.dispose();
    },
  };
}
