import * as THREE from "../vendor/three.module.min.js";

// Reuse the scene's depth for short-range contact shading and optical falloff.
// One scene render, one screen triangle. No second geometry or shadow pass.
export function createRoomLens(renderer, camera) {
  const gl = renderer.getContext();
  if (!renderer.extensions.has("EXT_color_buffer_float")) return null;
  // Use the native, antialiased renderer when a floating-point, multisample
  // color and depth pair is unavailable.
  const supports = format => gl.getInternalformatParameter(gl.RENDERBUFFER, format, gl.SAMPLES)?.includes(4);
  if (!supports(gl.RGBA16F) || !supports(gl.DEPTH_COMPONENT24)) return null;

  const target = new THREE.WebGLRenderTarget(1, 1, {
    type: THREE.HalfFloatType, samples: 4,
    depthTexture: new THREE.DepthTexture(1, 1, THREE.UnsignedIntType),
  });
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute("position", new THREE.Float32BufferAttribute([-1, -1, 0, 3, -1, 0, -1, 3, 0], 3));
  const size = new THREE.Vector2();
  const material = new THREE.ShaderMaterial({
    depthWrite: false, depthTest: false,
    uniforms: {
      frameColor: { value: target.texture },
      frameDepth: { value: target.depthTexture },
      pixels: { value: size },
      viewToWorld: { value: camera.matrixWorld },
      invProjection: { value: camera.projectionMatrixInverse },
      focus: { value: 1 },
      aperture: { value: 1 },
    },
    vertexShader: `
      varying vec2 vUv;
      void main() {
        vUv = position.xy * .5 + .5;
        gl_Position = vec4(position, 1.);
      }
    `,
    fragmentShader: `
      uniform sampler2D frameColor, frameDepth;
      uniform vec2 pixels;
      uniform mat4 invProjection, viewToWorld;
      uniform float focus, aperture;
      varying vec2 vUv;

      vec3 viewAt(vec2 uv) {
        float z = textureLod(frameDepth, uv, 0.0).r;
        vec4 pos = invProjection * vec4(vec3(uv, z) * 2. - 1., 1.);
        return pos.xyz / pos.w;
      }
      // Compare neighbouring surfaces against the local plane. Discard large
      // depth discontinuities so edges do not cast shadows on distant scenery.
      float contact(vec3 p, vec3 normal) {
        vec2 axis = vec2(.944, .33);
        float sum = 0.;
        float radius = clamp(.22 * pixels.y / (-p.z * invProjection[1][1]), 3., 32.);
        for (int i = 0; i < 12; ++i) {
          float stepSize = 1. + radius * (float(i) + .5) / 12.;
          vec2 uv = vUv + floor(axis * stepSize + .5) / pixels;
          vec3 ray = viewAt(uv) - p;
          float distanceSq = dot(ray, ray);
          float amount = max(0., dot(normal, ray) - .007) * inversesqrt(distanceSq + .001);
          sum += amount * max(0., 1. - distanceSq * 4.3);
          axis = mat2(-.7374, .6755, -.6755, -.7374) * axis;
        }
        return min(.52, sum * .119);
      }
      vec3 softFocus(vec3 center, float blur) {
        if (blur < .12) return center;
        vec2 stepUV = vec2(blur * pixels.y * .005, 0.);
        vec3 total = center * 2.;
        for (int i = 0; i < 12; ++i) {
          vec2 offset = stepUV * sqrt((float(i) + .5) / 12.) / pixels;
          total += textureLod(frameColor, vUv + offset, 0.0).rgb;
          stepUV = mat2(-.7374, .6755, -.6755, -.7374) * stepUV;
        }
        return total / 14.;
      }
      void main() {
        vec3 p = viewAt(vUv);
        vec3 normal = cross(dFdx(p), dFdy(p));
        normal *= inversesqrt(max(dot(normal, normal), 1e-15));
        vec3 world = (viewToWorld * vec4(p, 1.)).xyz;
        vec2 outside = abs(world.xz - vec2(0., .6)) - vec2(6.35, 5.65);
        float garden = smoothstep(.0, 5.4, max(outside.x, outside.y));
        float macro = (1. - smoothstep(5., 18., focus)) * smoothstep(1.9, 6.5, abs(-p.z - focus));
        vec3 color = textureLod(frameColor, vUv, 0.0).rgb;
        color = softFocus(color, max(garden, macro) * aperture);
        if (garden < 1.) color *= 1. - contact(p, normal) * (1. - garden);
        float brightness = dot(color, vec3(.2126, .7152, .0722));
        color = mix(color, vec3(brightness), garden * .13);
        float edge = dot(vUv - .5, vUv - .5);
        color *= 1. - .44 * smoothstep(.05, .60, edge);
        gl_FragColor = vec4(color, 1.);
        #include <tonemapping_fragment>
        #include <colorspace_fragment>
      }
    `,
  });
  const triangle = new THREE.Mesh(geometry, material);
  triangle.frustumCulled = false;
  const lensScene = new THREE.Scene();
  lensScene.add(triangle);
  const emptyScene = new THREE.Scene();
  const screen = new THREE.Camera();
  function prepare(distance, editing, style) {
    renderer.getDrawingBufferSize(size);
    if (size.x > 0 && size.y > 0) target.setSize(size.x, size.y);
    material.uniforms.focus.value = distance;
    // Keep the smaller skyline and water highlights legible behind the room.
    const scenic = ["loft", "coastal", "cabin", "washitsu"].includes(style);
    material.uniforms.aperture.value = editing ? 0 : scenic ? .59 : 1;
  }
  return {
    async compileAsync(scene) {
      renderer.getDrawingBufferSize(size);
      if (size.x > 0 && size.y > 0) target.setSize(size.x, size.y);
      // Prime Three.js's internal WebGLClipping.numPlanes before compileAsync()
      // (WebGLRenderer.compile does not invoke clipping.init; only render() does).
      const prevTarget = renderer.getRenderTarget();
      const prevShadow = renderer.shadowMap.needsUpdate;
      renderer.shadowMap.needsUpdate = false;
      renderer.setRenderTarget(target);
      try {
        renderer.render(emptyScene, camera);
      } finally {
        renderer.shadowMap.needsUpdate = prevShadow;
        renderer.setRenderTarget(prevTarget);
      }
      let sceneJob = Promise.resolve();
      if (scene) {
        renderer.setRenderTarget(target);
        try {
          if (typeof renderer.compileAsync === "function") sceneJob = renderer.compileAsync(scene, camera);
          else renderer.compile(scene, camera);
        } finally {
          renderer.setRenderTarget(prevTarget);
        }
      }
      let lensJob = Promise.resolve();
      if (typeof renderer.compileAsync === "function") lensJob = renderer.compileAsync(lensScene, screen);
      else renderer.compile(lensScene, screen);
      await Promise.all([sceneJob, lensJob]);
    },
    prebake(scene, distance, editing, style) {
      prepare(distance, editing, style);
      renderer.setRenderTarget(target);
      try {
        renderer.render(scene, camera);
      } finally {
        renderer.setRenderTarget(null);
      }
    },
    render(scene, distance, editing, style) {
      prepare(distance, editing, style);
      renderer.setRenderTarget(target);
      try {
        renderer.render(scene, camera);
      } finally {
        renderer.setRenderTarget(null);
      }
      renderer.render(lensScene, screen);
    },
    dispose() {
      target.dispose();
      geometry.dispose();
      material.dispose();
    },
  };
}
