import * as THREE from "../vendor/three.module.min.js";
import { OrbitControls } from "../vendor/OrbitControls.js";

// Bedrock faces -Z. In the cottage the resident faces the camera at +Z.
function point([x, y, z] = [0, 0, 0]) {
  return new THREE.Vector3(x, y, -z);
}

function rotation([x, y, z] = [0, 0, 0]) {
  const rad = Math.PI / 180;
  return new THREE.Euler(x * rad, -y * rad, -z * rad, "ZYX");
}

// Bake the cube transforms once, batching all faces belonging to a joint.
function boneGeometry(cubes, pivot, { texture_width: width, texture_height: height }) {
  const positions = [], uvs = [], indices = [];
  for (const cube of cubes) {
    const { origin: [x, y, z], size: [sx, sy, sz], inflate = 0 } = cube;
    const left = x - inflate, right = x + sx + inflate;
    const bottom = y - inflate, top = y + sy + inflate;
    const front = -z + inflate, back = -z - sz - inflate;
    const center = point(cube.pivot || [x + sx / 2, y + sy / 2, z + sz / 2]);
    const turn = new THREE.Quaternion().setFromEuler(rotation(cube.rotation));
    function face(name, a, b, c, d) {
      const rect = cube.uv[name];
      if (!rect) return;
      const first = positions.length / 3;
      for (const corner of [a, b, c, d]) {
        const vertex = new THREE.Vector3(...corner).sub(center).applyQuaternion(turn).add(center).sub(pivot);
        positions.push(vertex.x, vertex.y, vertex.z);
      }
      const { uv: [u, v], uv_size: [w, h] } = rect;
      const u0 = u / width, u1 = (u + w) / width, v0 = 1 - v / height, v1 = 1 - (v + h) / height;
      uvs.push(u0, v0, u1, v0, u1, v1, u0, v1);
      indices.push(first, first + 2, first + 1, first, first + 3, first + 2);
    }
    face("north", [left,top,front], [right,top,front], [right,bottom,front], [left,bottom,front]);
    face("south", [right,top,back], [left,top,back], [left,bottom,back], [right,bottom,back]);
    face("east", [left,top,back], [left,top,front], [left,bottom,front], [left,bottom,back]);
    face("west", [right,top,front], [right,top,back], [right,bottom,back], [right,bottom,front]);
    face("up", [left,top,back], [right,top,back], [right,top,front], [left,top,front]);
    face("down", [left,bottom,front], [right,bottom,front], [right,bottom,back], [left,bottom,back]);
  }
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute("position", new THREE.Float32BufferAttribute(positions, 3));
  geometry.setAttribute("uv", new THREE.Float32BufferAttribute(uvs, 2));
  geometry.setIndex(indices);
  geometry.computeVertexNormals();
  return geometry;
}

export function createYsmRig(root, module, onStatus) {
  const group = new THREE.Group(), meshes = [], joints = new Map();
  const { bones, description } = module.geometry;
  const material = new THREE.MeshLambertMaterial({ alphaTest: .45 });
  for (const bone of bones) {
    const node = new THREE.Group();
    node.name = bone.name;
    const rest = rotation(bone.rotation);
    node.rotation.copy(rest);
    joints.set(bone.name, { node, pivot: point(bone.pivot), rest });
  }
  for (const bone of bones) {
    const { node, pivot } = joints.get(bone.name);
    const parent = joints.get(bone.parent);
    node.position.copy(pivot);
    if (parent) node.position.sub(parent.pivot);
    (parent?.node || group).add(node);
    if (!bone.cubes?.length) continue;
    const mesh = new THREE.Mesh(boneGeometry(bone.cubes, pivot, description), material);
    mesh.userData.station = "resident";
    mesh.castShadow = true;
    meshes.push(mesh);
    node.add(mesh);
  }

  const box = new THREE.Box3().setFromObject(group, true);
  const scale = 1.9 / Math.max(.001, box.max.y - box.min.y);
  const feet = -box.min.y * scale;
  const hips = joints.get("Waist").node.getWorldPosition(new THREE.Vector3());
  const hipHeight = hips.y * scale + feet;
  group.scale.setScalar(scale);
  group.position.set(-hips.x * scale, feet, -hips.z * scale);
  group.visible = false;
  root.add(group);

  let ready = false, failed = false, disposed = false, dirty = false;
  const texture = new THREE.TextureLoader().load(module.atlas, loaded => {
    if (disposed) return;
    material.map = loaded;
    material.needsUpdate = true;
    group.visible = ready = dirty = true;
    onStatus?.(true);
  }, undefined, () => {
    if (disposed) return;
    failed = true;
    onStatus?.(false);
  });
  texture.colorSpace = THREE.SRGBColorSpace;
  texture.minFilter = texture.magFilter = THREE.NearestFilter;
  texture.generateMipmaps = false;

  // Only the cottage controls the pose. The pack's expressions never run here.
  let time = 0, step = 0;
  function turnJoint(name, x, y = 0, z = 0) {
    const joint = joints.get(name);
    if (!joint) return;
    const { node, rest } = joint;
    node.rotation.set(rest.x + x, rest.y + y, rest.z + z, rest.order);
  }
  function pose(dt, { distance = 0, speed = 0, sitting = 0, attention = 0,
    gazeYaw = 0, gazePitch = 0, reduced = false, reading = false }) {
    time += dt;
    step += distance * 6.6;
    const walking = reduced ? 0 : Math.min(1, speed / .85) * (1 - sitting);
    const wave = reduced ? 0 : Math.min(1, attention * 2);
    const swing = Math.sin(step) * walking;
    const breathing = reduced ? 0 : Math.sin(time * 2) * .014;
    const leaning = reading ? sitting : 0;
    // Lower the hip as the supporting leg angles away from vertical.
    const stride = .54 * swing;
    const drop = hipHeight * (1 - Math.cos(stride));
    group.position.y = feet + sitting * (.76 - hipHeight) + Math.abs(swing) * .032 - drop;
    turnJoint("Body", leaning * .12 + breathing);
    turnJoint("AllHead", leaning * .19 + gazePitch * wave, THREE.MathUtils.clamp(gazeYaw, -.65, .65) * wave);
    // Optional split skirts hinge forward over the knees and clear the seat.
    turnJoint("SkirtFront", -.75 * sitting - .18 * Math.abs(swing));
    turnJoint("SkirtRear", .21 * sitting + .09 * Math.abs(swing));
    // Aim the greeting in front of the hair, including models with splayed arms.
    const waveAngle = -2.32 - (joints.get("RightArm")?.rest.z || 0) + Math.sin(time * 7) * .21;
    for (const side of ["Right", "Left"]) {
      const forward = side === "Right" ? swing : -swing;
      const greeting = side === "Right" ? wave : 0;
      turnJoint(side + "Leg", (side === "Right" ? -stride : stride) - sitting * 1.46);
      turnJoint(side + "Shin", .48 * Math.max(0, -forward) + sitting * 1.38);
      turnJoint(side + "Arm", (.48 * forward - sitting * .92) * (1 - greeting) - greeting * .72,
        0, greeting * waveAngle);
      turnJoint(side + "Hand", -.22 * leaning, 0, greeting * Math.sin(time * 7) * .22);
    }
    const redraw = dirty || !reduced;
    dirty = false;
    return redraw;
  }
  return {
    meshes, pose, get ready() { return ready; }, get failed() { return failed; },
    dispose() {
      disposed = true;
      group.removeFromParent();
      for (const mesh of meshes) mesh.geometry.dispose();
      material.dispose();
      texture.dispose();
    },
  };
}

export function previewYsm(canvas, module, onLoad) {
  const scene = new THREE.Scene();
  const camera = new THREE.OrthographicCamera(-1, 1, 1, -1, .01, 24);
  camera.position.set(1.8, 1.5, 5);
  const light = new THREE.DirectionalLight(0xfff6e5, 1.65);
  light.position.set(3, 6, 5);
  scene.add(light, new THREE.HemisphereLight(0xffffff, 0xe3ede9, 2.15));
  const renderer = new THREE.WebGLRenderer({ canvas, alpha: true, antialias: true });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
  const controls = new OrbitControls(camera, canvas);
  controls.target.set(0, .97, 0);
  controls.enablePan = false;
  controls.minZoom = .55;
  controls.maxZoom = 3;
  controls.update();

  let action = "idle", frame = 0, last = 0, loaded = false, settled = false;
  let disposed = false, intersecting = true, needsRender = true;
  const hostDialog = canvas?.closest?.("dialog") || null;

  function isVisible() {
    if (disposed) return false;
    if (typeof document !== "undefined" && document.hidden) return false;
    if (canvas && canvas.isConnected === false) return false;
    if (hostDialog && !hostDialog.open) return false;
    return intersecting;
  }

  function isReduced() {
    const motion = typeof document !== "undefined" ? document.documentElement?.dataset?.motion : "";
    if (motion === "off") return true;
    return Boolean(typeof window !== "undefined" && window.matchMedia?.("(prefers-reduced-motion: reduce)")?.matches);
  }

  function stop() {
    if (frame) {
      cancelAnimationFrame(frame);
      frame = 0;
    }
  }

  function schedule(dirty = false) {
    if (dirty) needsRender = true;
    if (disposed || frame || !isVisible()) return;
    frame = requestAnimationFrame(tick);
  }

  const rig = createYsmRig(scene, module, ok => {
    if (disposed) return;
    if (!ok) {
      stop();
      if (!settled) { settled = true; onLoad(false); }
      return;
    }
    schedule(true);
  });

  function onVisibility() {
    if (isVisible()) {
      last = 0;
      schedule(true);
    } else {
      stop();
    }
  }

  const resize = new ResizeObserver(() => {
    const width = Math.max(1, canvas.clientWidth), height = Math.max(1, canvas.clientHeight);
    const half = Math.max(1.21, height / width);
    camera.left = -half * width / height;
    camera.right = -camera.left;
    camera.top = half;
    camera.bottom = -half;
    camera.updateProjectionMatrix();
    renderer.setSize(width, height, false);
    schedule(true);
  });
  resize.observe(canvas);

  const intersection = typeof IntersectionObserver === "function"
    ? new IntersectionObserver(entries => {
        const entry = entries[entries.length - 1];
        intersecting = Boolean(entry ? entry.isIntersecting : true);
        if (intersecting) {
          last = 0;
          schedule(true);
        } else {
          stop();
        }
      })
    : null;
  intersection?.observe(canvas);

  const onControlChange = () => schedule(true);
  controls.addEventListener("change", onControlChange);
  if (typeof document !== "undefined") document.addEventListener("visibilitychange", onVisibility);
  hostDialog?.addEventListener?.("close", stop);

  function tick(now) {
    frame = 0;
    if (disposed) return;
    if (rig.failed) {
      if (!settled) { settled = true; onLoad(false); }
      return;
    }
    if (!isVisible() || !rig.ready) return;
    const staticPose = isReduced() && action === "idle";
    if (!needsRender && last && now - last < 32) {
      if (!staticPose) frame = requestAnimationFrame(tick);
      return;
    }
    const dt = last ? Math.min(.1, (now - last) / 1000) : 0;
    last = now;
    const speed = action === "walk" ? .85 : 0;
    const animated = rig.pose(dt, { speed, distance: speed * dt, sitting: Number(action === "sit"),
      attention: Number(action === "wave"), reduced: staticPose });
    if (animated || needsRender || !loaded) {
      needsRender = false;
      renderer.render(scene, camera);
    }
    if (!loaded) {
      loaded = settled = true;
      onLoad(true);
    }
    if (animated && !staticPose && isVisible()) {
      frame = requestAnimationFrame(tick);
    }
  }
  schedule(true);
  return {
    setAction(value) { action = value; last = 0; schedule(true); },
    setView(name) {
      const views = {front: [0, .97, 5], side: [5, .97, 0], back: [0, .97, -5], reset: [1.8, 1.5, 5]};
      camera.position.set(...views[name]);
      camera.zoom = 1;
      camera.updateProjectionMatrix();
      controls.update();
      schedule(true);
    },
    dispose() {
      disposed = true;
      stop();
      if (typeof document !== "undefined") document.removeEventListener("visibilitychange", onVisibility);
      hostDialog?.removeEventListener?.("close", stop);
      intersection?.disconnect();
      controls.removeEventListener("change", onControlChange);
      resize.disconnect();
      controls.dispose();
      rig.dispose();
      renderer.dispose();
      renderer.forceContextLoss();
    },
  };
}
