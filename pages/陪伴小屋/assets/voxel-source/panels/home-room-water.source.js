import * as THREE from "../vendor/three.module.min.js";

// Signed distance into the water, in room units. The same contours place
// the stones, plants, shallows and foam, including around the lighthouse.
export const lighthouse = [-12.7, .1];
export const seaStacks = [[11.5, -11.8, 1.4], [-14.2, -3.5, 1.1], [15.5, 9.8, 1.2], [-10.5, 10.5, 1]];
export function coast(x, z) {
  const shore = Math.hypot((x - .22) / 8.67, (z - .27) / 7.32);
  return (shore - 1) * 7.7 + .19 * Math.sin(1.46 * x + .31 * z) + .21 * Math.cos(z * 1.8);
}

function seaDepth(x, z) {
  let depth = Math.min(coast(x, z), Math.hypot(x - lighthouse[0], z - lighthouse[1]) - 1.78);
  for (const [sx, sz, r] of seaStacks) depth = Math.min(depth, Math.hypot(x - sx, z - sz) - r);
  return depth;
}

const brook = [
  [-24, -10], [-9, -8.6], [2, -8.1], [7.4, -6.6], [9.88, -3.04], [9.22, 1.35],
  [9.68, 4.82], [7.34, 8.33], [3.2, 9.28], [.5, 8.34], [-2.46, 8.95],
  [-5.55, 8.16], [-8.8, 9.26], [-12.71, 8.8], [-17.3, 12.49], [-24, 12.9],
];
export function streamDepth(x, z) {
  let distance = Infinity;
  for (let i = 1; i < brook.length; i++) {
    const [ax, az] = brook[i - 1], [bx, bz] = brook[i];
    const dx = bx - ax, dz = bz - az;
    const t = THREE.MathUtils.clamp(((x - ax) * dx + (z - az) * dz) / (dx * dx + dz * dz), 0, 1);
    const u = x - ax - dx * t, v = z - az - dz * t;
    distance = Math.min(distance, u * u + v * v);
  }
  return 1.24 + .14 * Math.sin(x * 1.27 + z) - Math.sqrt(distance);
}

export function pondDepth(x, z) {
  const pool = 2.26 - Math.hypot((x + 3.1) * .39, z - 8.75);
  const inlet = 1.5 - Math.hypot((x - 1.84) * .34, z - 8.64);
  const bend = 2.64 - Math.hypot((x - 7.37) * .87, (z - 7.37) * .8);
  return Math.max(pool, inlet, bend) + Math.sin(x * 1.32 - z * .71) * .15;
}

// A single indexed surface per landscape. Sample the shoreline at build
// time, then interpolate depth on the GPU. The outer sea extends to the fog.
function surfaceGeometry(depthAt, step, extent, sea) {
  const positions = [], depths = [], indices = [];
  const count = Math.ceil(extent / step);
  const pitch = count * 2 + 1;
  const coord = index => sea && Math.abs(index) === count ? Math.sign(index) * 105 : index * step;
  for (let j = -count; j <= count; j++) for (let i = -count; i <= count; i++) {
    const x = coord(i), z = coord(j);
    const depth = depthAt(x, z);
    positions.push(x, 0, z);
    depths.push(depth);
    if (i === -count || j === -count) continue;
    const end = depths.length - 1, start = end - pitch - 1;
    if (!sea && depth + depths[start] + depths[end - 1] + depths[start + 1] < 0) continue;
    indices.push(start, end - 1, end, start, end, start + 1);
  }
  const geo = new THREE.BufferGeometry();
  geo.setAttribute("position", new THREE.Float32BufferAttribute(positions, 3));
  geo.setAttribute("shore", new THREE.Float32BufferAttribute(depths, 1));
  geo.setIndex(indices);
  geo.computeVertexNormals();
  return geo;
}

const waterShader = `
  varying vec3 vWater;
  varying vec4 vMirror;
  uniform sampler2D reflection;
  uniform float tide, chop, daylight, sunset, waterKind, rain, reflectionStrength;
  uniform vec3 lamps[4];
  uniform vec4 koi[3];
  uniform vec3 deepWater, shallowWater;

  float hashWater(vec2 p) {
    vec3 p3 = fract(p.xyx * vec3(.1031, .1030, .0973));
    p3 += dot(p3, p3.yzx + 33.33);
    return fract((p3.x + p3.y) * p3.z);
  }
  float waveNoise(vec2 p) {
    vec2 i = floor(p), f = fract(p);
    f *= f * (3. - 2. * f);
    return mix(mix(hashWater(i), hashWater(i + vec2(1., 0.)), f.x),
               mix(hashWater(i + vec2(0., 1.)), hashWater(i + 1.), f.x), f.y);
  }

  // A sequence of stepped patches under the ripples, seen through the water.
  void drawKoi(inout vec3 color, vec2 p, vec4 pose, float phase) {
    vec2 delta = p - pose.xy;
    vec2 local = vec2(dot(delta, pose.zw), dot(delta, vec2(-pose.w, pose.z)));
    float u = local.x;
    float v = abs(local.y + max(0., -u) * .32 * sin(tide * 10. + phase));
    if (u < -.56 || u > .45) return;
    float halfWidth = u < -.35 ? .137 : u < -.19 ? .068 : u > .34 ? .085 : .127;
    if (v > halfWidth && (v > .204 || abs(u - .06) > .061)) return;
    float spot = sin(u * 14. + phase * 2. + local.y * 7.);
    vec3 tint = spot > .16 || v > .138 ? vec3(1.,.76,.47) : vec3(1.,.13,.03);
    if (u > .23 && u < .34 && v > .06) tint = vec3(.05,.03,.02);
    color = mix(color, tint * (.31 + daylight * .78), .93);
  }

  vec3 surface(vec3 lit, vec3 viewDir, vec2 p, float depth, float crest, float swell) {
    vec2 uv = vMirror.xy / vMirror.w * vec2(-.5, .5) + .5;
    vec2 ripple = vec2(swell - .5, crest - .5) * chop;
    vec3 mirrored = texture2D(reflection, uv + ripple * vec2(.019, .034)).rgb;
    float grazing = 1. - max(0., viewDir.y);
    float reflectivity = (.165 + .48 * grazing * grazing) * reflectionStrength;
    if (waterKind > 1.5) {
      for (int i = 0; i < 3; i++) drawKoi(lit, p + ripple * .09, koi[i], float(i));
    }
    vec3 col = mix(lit, mirrored * mix(vec3(.18,.25,.54), vec3(.77,.84,.89), daylight), reflectivity);
    float sea = 1. - step(.5, waterKind);
    float lightLevel = .19 + .81 * daylight;
    float moonlight = 1. - smoothstep(0., .42, daylight);
    col += vec3(.006, .046, .082) * moonlight * (.49 + .6 * swell + .23 * crest);
    float d = depth + .34 * (swell - .54) + .12 * (crest - .5);
    float edge = 1. - smoothstep(.08, .43, d);
    float surf = smoothstep(.58, .99, cos(d * 6.3 + tide * 1.46)) * smoothstep(.35, .73, crest);
    float foam = (edge * (.37 + .63 * crest) + surf * (1. - smoothstep(.6, 1.45, d))) * sea;
    col = mix(col, vec3(.67,.94,1.) * lightLevel, min(.94, foam));

    // Short glints in the direction of the sun and broken pools of lantern light.
    float spark = smoothstep(.72, .95, crest + (swell - .45) * .2);
    vec2 eye = viewDir.xz / max(length(viewDir.xz), .001);
    float path = smoothstep(.97, .998, dot(eye, vec2(.72,.694)));
    vec3 glimmer = mix(vec3(.54,.92,1.), vec3(1.65,.61,.21), sunset);
    col += glimmer * spark * lightLevel * (.14 + sea * (.27 + path * 1.24));
    if (daylight < .93) for (int i = 0; i < 4; i++) {
      vec2 source = lamps[i].xz - p;
      vec2 ray = source + viewDir.xz * lamps[i].y / max(.22, viewDir.y);
      vec2 spread = ray * vec2(1.8, .95) + ripple * .93;
      float falloff = 1. / (1. + 4. * dot(spread, spread));
      col += vec3(1.,.36,.065) * (1. - daylight) * falloff * (.22 + 2.6 * spark + .46 * smoothstep(.55,.82,crest));
    }
    if (rain > 0.) {
      vec2 cell = p * 1.15;
      float seed = hashWater(floor(cell));
      float phase = fract(tide * 1.6 + seed * 14.);
      vec2 center = vec2(seed, hashWater(floor(cell) + 37.)) - .5;
      float radius = length(fract(cell) - .5 + center * .29);
      float ring = 1. - smoothstep(.013, .059, abs(radius - phase * .36));
      col += vec3(.13,.27,.36) * (1. - phase) * ring * rain * (.29 + .71 * daylight) * smoothstep(.15,.48,seed);
    }
    return col;
  }
`;

// Reuse Lambert's shadow, fog and clipping code. Only the water colour and
// reflected light change; the ripples run on the room's existing ambient clock.
function makeMaterial(uniforms) {
  const material = new THREE.MeshLambertMaterial();
  material.onBeforeCompile = shader => {
    Object.assign(shader.uniforms, uniforms);
    shader.vertexShader = "attribute float shore; varying vec3 vWater; varying vec4 vMirror;\n" +
      shader.vertexShader.replace("#include <project_vertex>", `
        #include <project_vertex>
        vWater = vec3(position.xz, shore);
        vMirror = gl_Position;
      `);
    shader.fragmentShader = shader.fragmentShader
      .replace("#include <common>", "#include <common>\n" + waterShader)
      .replace("#include <color_fragment>", `
        vec2 p = floor(vWater.xy * 17.) / 17.;
        float depth = max(0., vWater.z);
        float stream = 1. - step(.5, abs(waterKind - 1.));
        float sea = 1. - step(.5, waterKind);
        // Arc length around the house keeps current speed stable at the bends.
        vec2 q = p - tide * vec2(.105,.17);
        if (stream > .5) q = vec2(atan(p.y, p.x) * 9.2 - tide, length(p));
        float swell = waveNoise(q * vec2(.81,1.14));
        vec2 wind = mix(vec2(1.6 * q.x - .87 * q.y, 6.24 * q.y + 3.51 * q.x), q * vec2(1.95,6.9), stream);
        float crest = waveNoise(wind + swell * 1.47 + tide * .29);
        float cap = waveNoise(wind * vec2(1.78,1.25) - tide * .37);
        crest = crest * .56 + cap * .44;
        float body = smoothstep(.04, mix(1.43, 3.55, sea), depth + .68 * (swell - .38));
        vec3 base = mix(shallowWater, deepWater, body);
        float caustic = abs(sin(p.x * 4. + swell * 6. + tide) + sin(p.y * 5. - swell * 2.1 - tide * .65));
        base += (1. - smoothstep(.03, .28, caustic)) * vec3(.046,.149,.106) * (1. - body);
        diffuseColor.rgb = base * (.46 + swell * .46 + crest * .24) * (.48 + daylight * .52);
      `)
      .replace("#include <opaque_fragment>", `
        vec3 viewDir = inverseTransformDirection(vViewPosition, viewMatrix);
        outgoingLight = surface(outgoingLight + diffuseColor.rgb * .14, viewDir, p, depth, crest, swell);
        #include <opaque_fragment>
      `);
  };
  return material;
}

const surfaces = {
  coastal: { depth: seaDepth, step: .48, extent: 23, deep: "#034a87", shallow: "#20c9b4", kind: 0, speed: .81, chop: 1.2 },
  cabin: { depth: streamDepth, step: .32, extent: 24, deep: "#114658", shallow: "#45a897", kind: 1, speed: .91, chop: .83 },
  washitsu: { depth: pondDepth, step: .26, extent: 12, deep: "#0c4346", shallow: "#398973", kind: 2, speed: .48, chop: .52 },
};

export function createWater(root, level) {
  const target = new THREE.WebGLRenderTarget(400, 256);
  const uniforms = {
    tide: { value: 0 }, chop: { value: 0 }, waterKind: { value: 0 },
    daylight: { value: 1 }, sunset: { value: 0 }, reflection: { value: target.texture },
    reflectionStrength: { value: 1 },
    deepWater: { value: new THREE.Color() }, shallowWater: { value: new THREE.Color() },
    lamps: { value: Array.from({ length: 4 }, () => new THREE.Vector3()) },
    koi: { value: Array.from({ length: 3 }, () => new THREE.Vector4()) },
    rain: { value: 0 },
  };
  const material = makeMaterial(uniforms);
  const mirror = new THREE.PerspectiveCamera();
  const flip = new THREE.Matrix4().makeScale(1, -1, 1).setPosition(0, 2 * level, 0);
  const reverseX = new THREE.Vector3(-1, 1, 1);
  const lastView = new THREE.Matrix4(), lastProjection = new THREE.Matrix4();
  const clear = new THREE.Color(), sky = new THREE.Color();
  const ambient = new THREE.AmbientLight("#ffffff", 2.6);
  // Only static outdoor scenery needs a second view. Exclude the water itself,
  // the lawn, indoor furniture, particles and shadows from this small target.
  mirror.matrixAutoUpdate = false;
  mirror.layers.set(1);
  ambient.layers.set(1);
  root.add(ambient);
  let dirty = true, active = null;
  const planes = new Map();
  function swim(index, x, z, rx, rz, angle) {
    const s = Math.sin(angle), c = Math.cos(angle);
    const length = Math.hypot(rx * s, rz * c);
    uniforms.koi.value[index].set(x + rx * c, z + rz * s, -rx * s / length, rz * c / length);
  }
  function tick(time) {
    if (!active) return false;
    uniforms.tide.value = time * active.speed;
    if (active === surfaces.washitsu) {
      // Elliptical routes stay inside the pools and pass under the lily pads.
      swim(0, -3.43, 8.88, 2.91, .87, time * .37 + 2.52);
      swim(1, -3.05, 8.41, 2.7, -.72, time * .3 + .13);
      swim(2, 7.19, 7.33, 1.43, 1.74, time * .35 + 3.26);
    }
    return true;
  }
  return {
    setWorld(name, theme, light, condition, time) {
      active = surfaces[name];
      if (!active) return;
      if (!planes.has(name)) {
        const geometry = surfaceGeometry(active.depth, active.step, active.extent, name === "coastal");
        const sheet = new THREE.Mesh(geometry, material);
        sheet.position.y = level;
        sheet.receiveShadow = true;
        theme.mesh.layers.enable(1);
        theme.glowMesh?.layers.enable(1);
        theme.snowCaps.layers.enable(1);
        theme.group.add(sheet);
        planes.set(name, sheet);
      }
      const rain = condition === "rain" || condition === "storm";
      const power = { night: 0, dusk: .64, day: 1, dawn: .78 }[light];
      uniforms.waterKind.value = active.kind;
      tick(time);
      uniforms.rain.value = condition === "storm" ? 1 : rain ? .65 : 0;
      uniforms.lamps.value.forEach((source, i) => {
        const lamp = theme.lanterns[i];
        if (lamp) source.set(lamp[0], lamp[1] - level, lamp[2]);
        else source.set(0, 0, -200);
      });
      uniforms.deepWater.value.set(active.deep);
      uniforms.shallowWater.value.set(active.shallow);
      uniforms.daylight.value = power * (rain ? .57 : 1);
      uniforms.sunset.value = light === "dusk" || light === "dawn" ? 1 : 0;
      uniforms.chop.value = active.chop * (rain ? 1.72 : 1);
      sky.set({ day: "#518dc5", dusk: "#c17585", dawn: "#fcaa95", night: "#293b63" }[light]);
      if (rain) sky.multiplyScalar(.51);
      dirty = true;
    },
    tick,
    capture(renderer, camera, strength = 1) {
      if (!active) return;
      uniforms.reflectionStrength.value = renderer.clippingPlanes.length ? 0 : strength;
      if (!uniforms.reflectionStrength.value) return;
      camera.updateMatrixWorld();
      if (!dirty && lastView.equals(camera.matrixWorld) && lastProjection.equals(camera.projectionMatrix)) return;
      mirror.matrix.copy(flip).multiply(camera.matrixWorld).scale(reverseX);
      mirror.projectionMatrix.copy(camera.projectionMatrix);
      mirror.matrixWorldNeedsUpdate = true;
      const previous = renderer.getRenderTarget(), alpha = renderer.getClearAlpha();
      const shadowUpdate = renderer.shadowMap.needsUpdate;
      renderer.getClearColor(clear);
      try {
        renderer.shadowMap.needsUpdate = false;
        renderer.setRenderTarget(target);
        renderer.setClearColor(sky, 1);
        renderer.render(root, mirror);
        lastView.copy(camera.matrixWorld);
        lastProjection.copy(camera.projectionMatrix);
        dirty = false;
      } finally {
        renderer.setRenderTarget(previous);
        renderer.setClearColor(clear, alpha);
        renderer.shadowMap.needsUpdate = shadowUpdate;
      }
    },
    dispose() {
      target.dispose();
      material.dispose();
      for (const sheet of planes.values()) sheet.geometry.dispose();
    },
  };
}
