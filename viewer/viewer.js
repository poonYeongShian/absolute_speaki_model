// Figure viewer shared by every character. `npm run pack -- <character>` bundles it into <character>/index.html.
// While the camera moves it rasterizes with physically based materials, studio lights and
// soft shadows. With "Real light" switched on, a WebGPU path tracer refines the same studio once the camera rests.
import * as THREE from "three/webgpu";
import { GLTFLoader } from "three/addons/loaders/GLTFLoader.js";
import { RectAreaLightTexturesLib } from "three/addons/lights/RectAreaLightTexturesLib.js";
import { WebGPUPathTracer } from "three-gpu-pathtracer/webgpu";

const $ = id => document.getElementById(id), stage = $("stage");
const PI = Math.PI, clamp = (x, a, b) => Math.min(b, Math.max(a, x));
// The character's own settings, from the page's settings block: the portrait shown when 3D fails, and the
// face-print materials that sit a hair above the skin. Without a block, no portrait and every mesh casts shadows.
const settings = { portrait: "", shadowless: [] };
try { Object.assign(settings, JSON.parse($("settings").textContent)); } catch {}
// name, yaw, pitch. The studio view uses a gentle perspective, the others are near orthographic.
const views = [["Studio", -.48, .177], ["Front", 0, 0], ["Side", -PI / 2, 0], ["Back", PI, 0], ["Top", 0, PI / 2]];
const backdrops = { lilac: "#c8adff", peach: "#ffb9aa", sky: "#98d5f4", night: "#423859" };
// Cyclorama paint for each theme, chosen to read like the page colours under studio light.
const studioPaint = { lilac: "#ddd2f7", peach: "#f7d5c8", sky: "#c4dcee", night: "#4a4266" };

for (const [x, y, s, gold] of [[22, 27, 31, 1], [24.7, 25.8, 13, 0], [77, 65, 31, 0], [75.9, 69, 14, 1], [69.3, 18, 21, 0], [17.5, 72, 16, 0], [80, 37, 16, 1]])
  $("stars").insertAdjacentHTML("beforeend", '<svg viewBox="0 0 24 24" class="spark ' + (gold ? "sun" : "") + '" style="--t:' + y + "%;--l:" + x + "%;--s:" + s + 'px"><use href="#twinkle"/></svg>');
function closePalette() {
  $("palette").classList.remove("open"); $("mobile-palette").setAttribute("aria-expanded", "false");
}
let onTheme = () => {};
for (const [name, color] of Object.entries(backdrops)) {
  const button = document.createElement("button");
  button.className = "swatch"; button.style.setProperty("--color", color);
  button.title = name[0].toUpperCase() + name.slice(1) + " background";
  button.setAttribute("aria-label", button.title);
  button.setAttribute("aria-pressed", name === "lilac");
  button.innerHTML = '<svg viewBox="0 0 24 24"><use href="#check"/></svg>';
  button.onclick = () => {
    document.body.dataset.theme = name;
    document.querySelectorAll(".swatch").forEach(b => b.setAttribute("aria-pressed", b === button));
    document.querySelector('meta[name="theme-color"]').content = getComputedStyle(document.body).getPropertyValue("--bg");
    closePalette(); onTheme(name);
  };
  $("palette").append(button);
}
$("mobile-palette").onclick = () => $("mobile-palette").setAttribute("aria-expanded", $("palette").classList.toggle("open"));
document.addEventListener("pointerdown", event => { if (!event.target.closest("#mobile-palette,#palette")) closePalette(); });
if (!document.fullscreenEnabled) $("fullscreen").hidden = true;
$("fullscreen").onclick = async () => {
  try { if (document.fullscreenElement) await document.exitFullscreen(); else await document.documentElement.requestFullscreen(); }
  catch { $("fullscreen").title = "Full screen is unavailable in this window"; }
};
document.onfullscreenchange = () => {
  const on = !!document.fullscreenElement;
  const btn = $("fullscreen"); btn.querySelector("use").setAttribute("href", on ? "#collapse" : "#expand");
  btn.setAttribute("aria-label", btn.title = on ? "Exit full screen" : "Enter full screen");
};
function data(id) {
  const encoded = $(id).textContent.trim();
  if (Uint8Array.fromBase64) return Uint8Array.fromBase64(encoded);
  const str = atob(encoded), bytes = new Uint8Array(str.length);
  for (let i = 0; i < str.length; i++) bytes[i] = str.charCodeAt(i);
  return bytes;
}
function status(text) { $("light").textContent = text; $("light").hidden = !text; }

// The Blender studio, converted from its 590 unit, Z up space into the glTF's metres, Y up.
const S = .1 / 590;
const fromBlender = (x, y, z) => new THREE.Vector3(x * S, z * S, -(y - 66) * S);
// name, position, disk diameter, Blender power, colour. Radiance follows Cycles' disk lights.
const softboxes = [
  ["Key", [-460, -690, 1100], 560, 11.6, [1, .89, .79]],
  ["Fill", [700, -310, 510], 600, 3.95, [.78, .84, 1]],
  ["Rim", [-240, 630, 920], 460, 8.2, [.91, .92, 1]],
  ["Edge", [630, 475, 730], 420, 8.5, [1, .86, .65]],
  ["Bounce", [0, -740, 125], 650, 2, [1, .84, .76]],
];
const aim = fromBlender(0, 0, 270), target = new THREE.Vector3(0, .05, 0);

function studio(scene) {

  THREE.RectAreaLightNode.setLTC(RectAreaLightTexturesLib.init());
  const lights = {};
  for (const [name, p, size, power, color] of softboxes) {
    const radiance = 4e6 * power / (PI * PI * size * size);
    const light = new THREE.RectAreaLight(new THREE.Color(...color), radiance, size * S, size * S);
    light.isCircular = true; light.visibleToCameraRays = false;
    light.position.copy(fromBlender(...p)); light.lookAt(aim);
    light.userData.radiance = radiance;
    scene.add(light); lights[name] = light;
  }
  // The rasterizer cannot shadow area lights, so a soft spot stands in for the key while moving.
  const key = lights.Key, area = PI * (key.width / 2) ** 2;
  const spot = new THREE.SpotLight(key.color, key.userData.radiance * area, 0, .62, 1, 2);
  spot.position.copy(key.position); spot.target.position.copy(aim);
  spot.castShadow = true; spot.shadow.mapSize.set(2048, 2048); spot.shadow.radius = 9; spot.shadow.blurSamples = 16;
  spot.shadow.bias = -.0004; spot.shadow.normalBias = .0006; spot.shadow.camera.near = .05; spot.shadow.camera.far = 1.2;
  scene.add(spot, spot.target);
  // The sky of the Blender world: an even blue-white glow.
  const sky = new THREE.DataTexture(new Float32Array(16 * 8 * 4).map((_, i) => [.82, .85, 1, 1][i % 4]), 16, 8, THREE.RGBAFormat, THREE.FloatType);
  sky.mapping = THREE.EquirectangularReflectionMapping; sky.colorSpace = THREE.LinearSRGBColorSpace; sky.needsUpdate = true;
  scene.environment = sky; scene.environmentIntensity = .48;
  // The Blender scene's seamless cyclorama. The camera often sits outside it, so it is single
  // sided: the near wall is culled and only the far, lit wall shows behind the figure.
  // Its floor is a wide disc, so level cameras far outside the studio still see floor below the horizon.
  const profile = [new THREE.Vector2(1100 * S, 0)];
  for (let i = 1; i <= 24; i++) { const t = PI / 2 * i / 24; profile.push(new THREE.Vector2((1100 + 770 * Math.sin(t)) * S, 770 * (1 - Math.cos(t)) * S)); }
  profile.push(new THREE.Vector2(1870 * S, 1600 * S), new THREE.Vector2(1870 * S, 3400 * S));
  const paint = new THREE.MeshStandardMaterial({ color: studioPaint.lilac, roughness: .72, metalness: 0, side: THREE.BackSide });
  const cyclorama = new THREE.Mesh(new THREE.LatheGeometry(profile, 128), paint);
  cyclorama.position.y = -.00004; cyclorama.receiveShadow = true; cyclorama.name = "Cyclorama";
  const floor = new THREE.Mesh(new THREE.CircleGeometry(14, 160).rotateX(-PI / 2), paint.clone());
  floor.material.side = THREE.FrontSide; floor.position.y = -.00004; floor.receiveShadow = true; floor.name = "Floor";
  scene.add(cyclorama, floor);
  return { lights, spot, paint: { color: { set: c => { paint.color.set(c); floor.material.color.set(c); } }, set visible(v) { cyclorama.visible = floor.visible = v; } } };
}

async function start() {
  const file = data("model");
  $("download").href = URL.createObjectURL(new Blob([file], { type: "model/gltf-binary" }));
  // ?raster removes the Real light toggle; without WebGPU the toggle only explains that it cannot run.
  const rasterOnly = new URLSearchParams(location.search).has("raster");
  const adapter = navigator.gpu && !rasterOnly ? await navigator.gpu.requestAdapter().catch(() => null) : null;
  const renderer = new THREE.WebGPURenderer({ canvas: stage, antialias: true, forceWebGL: !adapter, trackTimestamp: !!adapter });
  await renderer.init();
  renderer.toneMapping = THREE.AgXToneMapping; renderer.toneMappingExposure = 1;
  renderer.shadowMap.enabled = true; renderer.shadowMap.type = THREE.VSMShadowMap;
  const scene = new THREE.Scene();
  const gltf = await new GLTFLoader().parseAsync(file.buffer.slice(file.byteOffset, file.byteOffset + file.byteLength), "");
  gltf.scene.traverse(o => {
    if (!o.isMesh) return;
    // The face print sits a hair above the skin: let it take light but not cast shadows.
    const print = settings.shadowless.includes(o.material.name);
    o.castShadow = !print; o.receiveShadow = true;
  });
  scene.add(gltf.scene);
  const { lights, spot, paint } = studio(scene);
  const camera = new THREE.PerspectiveCamera(20, 1, .01, 50);

  let yaw = views[0][1], pitch = views[0][2], zoom = 1, px = 0, py = 0, persp = .18, active = 0;
  let spinning = false, transition = null, anim = 0, updated = 0, idleTimer = 0;
  let cx, cy, scale, dpr, lastKey = "", lastChange = 0;
  const reduced = matchMedia("(prefers-reduced-motion: reduce)");

  // Places the camera so 0.1 m at the pivot spans `scl` CSS pixels, with the pivot drawn at (x, y).
  function place(az, el, scl, x, y, p, w, h) {
    const fov = 7 + 15 * p / .18, visible = h / scl * .1, d = visible / 2 / Math.tan(fov * PI / 360);
    const ce = Math.cos(el), se = Math.sin(el);
    camera.fov = fov; camera.aspect = w / h; camera.near = Math.max(.01, d - .6); camera.far = d + 12;
    camera.position.set(Math.sin(az) * ce, se, Math.cos(az) * ce).multiplyScalar(d).add(target);
    camera.up.set(-Math.sin(az) * se, ce, -Math.cos(az) * se);
    camera.lookAt(target);
    camera.setViewOffset(w, h, w / 2 - x, h / 2 - y, w, h);
    camera.updateProjectionMatrix();
  }
  // Raster lighting: the key area light becomes the shadowed spot.
  function raster() { lights.Key.visible = false; spot.visible = true; renderer.render(scene, camera); }

  // Thumbnails for the view buttons, drawn once at 156 px.
  renderer.setPixelRatio(1); renderer.setSize(156, 156, false);
  views.forEach(([name, az, el], i) => {
    const button = document.createElement("button");
    button.className = "view"; button.title = name + " view"; button.setAttribute("aria-pressed", i === 0);
    const tile = document.createElement("canvas"); tile.width = tile.height = 156; tile.setAttribute("aria-hidden", "true");
    place(az, el, i ? 141 : 134, 78, 78, i ? 0 : .18, 156, 156);
    paint.visible = false; raster(); paint.visible = true;
    tile.getContext("2d").drawImage(stage, 0, 0);
    const label = document.createElement("span"); label.textContent = name;
    button.append(tile, label); button.onclick = () => preset(i); $("views").append(button);
  });

  // The path tracer: off until the Real light toggle is switched on, and built on first use.
  let tracer = null, ready = false, enabled = false, preparing = false, tracing = false, shown = false, checking = false, inflight = 0, batches = 0;
  const device = adapter && renderer.backend.device;
  // Trace about 0.7 megapixels and let the tracer smooth them up to the canvas.
  const traceScale = () => { if (tracer) tracer.renderScale = Math.min(1, Math.sqrt(700000 / (stage.width * stage.height))); };
  async function prepareTracer() {
    preparing = true; status("Real light: preparing…");
    tracer = new WebGPUPathTracer(renderer);
    Object.assign(tracer, { maxBounces: 5, maxSamples: 512, filterGlossyFactor: .5, renderDelay: 0, fadeDuration: 0, minSamples: 1,
      dynamicLowRes: false, adaptiveFrameBudget: false, frameBudget: 300000 });
    traceScale();
    lights.Key.visible = true; spot.visible = false;
    await tracer.setScene(scene, camera);
    lights.Key.visible = false; spot.visible = true;
    preparing = false; ready = true; tracing = false;
    if (!enabled) status("");
    lastChange = performance.now(); request();
  }
  function setRealLight(on) {
    if (on && !adapter) { status("Real light needs a browser with WebGPU"); return; }
    enabled = on; $("trace").setAttribute("aria-pressed", on);
    if (on) {
      if (!tracer && !preparing) prepareTracer().catch(error => {
        console.error(error); tracer = null; preparing = false; setRealLight(false); status("Real light is unavailable on this device");
      });
    } else { stopTracing(); status(""); }
    request();
  }
  function stopTracing() {
    if (!tracing) return;
    tracing = false; if (tracer) tracer.renderToCanvas = false;
  }
  async function poll() {
    checking = true;
    const counts = await tracer.getSampleCountsAsync().catch(() => null);
    checking = false;
    if (!counts || !tracing) return;
    if (!shown && counts.avg >= 4) { shown = true; tracer.renderToCanvas = true; }
    if (shown) status(tracer.complete ? "Real light: complete" : "Real light: " + Math.round(counts.avg) + " samples");
  }

  function frame(now) {
    anim = 0;
    if (spinning) { yaw += Math.min((now - updated) / 1000, .08) * .39; updated = now; }
    if (transition) {
      const t = clamp((now - transition.at) / 390, 0, 1);
      [yaw, pitch, zoom, px, py, persp] = transition.start.map((a, i) => a + (transition.end[i] - a) * t * t * (3 - 2 * t));
      if (t === 1) transition = null;
    }
    const w = stage.clientWidth, h = stage.clientHeight;
    const key = [yaw, pitch, zoom, px, py, persp, w, h, dpr].join();
    if (key !== lastKey) {
      lastKey = key; lastChange = now; stopTracing();
      place(yaw, pitch, scale * zoom, cx + px + persp * scale * (.13 * Math.cos(yaw) - .41 * Math.sin(yaw)), cy + py, persp, w, h);
    }
    $("zoom").value = Math.round(zoom * 100) + "%";
    const resting = !spinning && !transition && !pointers.size && now - lastChange > 220;
    if (enabled && ready && resting) {
      if (!tracing) { tracing = true; shown = false; batches = 0; tracer.renderToCanvas = false; tracer.updateCamera(); status("Real light: tracing…"); }
      // At most two batches in flight: the GPU stays fed but never queues more than it can finish.
      if (inflight < 2 && !tracer.complete) {
        inflight++; tracer.renderSample(); batches++;
        if (inflight < 2) request();
        device.queue.onSubmittedWorkDone().then(() => {
          inflight--;
          if (tracing && !checking && (batches % 3 === 0 || !shown)) poll();
          request();
        });
      } else if (tracer.complete && shown) status("Real light: complete");
    } else {
      raster();
      if (enabled && ready) status("Real light: waiting for the camera to rest");
      if (transition || spinning) request();
      else if (enabled) { clearTimeout(idleTimer); idleTimer = setTimeout(request, 240); }
    }
  }
  function request() { if (!anim) anim = requestAnimationFrame(frame); }
  function resize() {
    const w = stage.clientWidth, h = stage.clientHeight;
    dpr = Math.min(2, Math.max(1.45, devicePixelRatio || 1), Math.sqrt(3700000 / (w * h)));
    renderer.setPixelRatio(dpr); renderer.setSize(w, h, false);
    const rail = $("views").getBoundingClientRect();
    const mobile = getComputedStyle($("views")).flexDirection === "row";
    const bottom = mobile ? rail.top : document.querySelector("footer").getBoundingClientRect().top;
    const top = mobile ? document.querySelector("header").getBoundingClientRect().bottom : Math.min(67, h * .068);
    const room = bottom - top;
    cx = w * .5; cy = top + room * .475;
    scale = Math.min(room * (mobile ? .85 : .846), mobile ? w * .80 : (w - rail.right * 2 - 20) * .89);
    scale = Math.max(scale, 80);
    traceScale(); lastKey = ""; boundPan(); request();
  }
  function select(i) {
    active = i;
    [...$("views").children].forEach((b, k) => b.setAttribute("aria-pressed", i === k));
  }
  function setSpin(on) {
    spinning = on; updated = performance.now();
    if (on) { select(-1); transition = null; if (pitch > 1.53) pitch = 1.32; }
    $("spin").setAttribute("aria-pressed", on);
    $("spin").querySelector("use").setAttribute("href", on ? "#pause" : "#play");
    $("spin").querySelector("span").textContent = on ? "Pause rotation" : "Auto-rotate";
    request();
  }
  function preset(i) {
    setSpin(false); select(i);
    const [, az, el] = views[i], delta = az - yaw;
    const end = [yaw + Math.atan2(Math.sin(delta), Math.cos(delta)), el, 1, 0, 0, i === 0 ? .18 : 0];
    if (reduced.matches) { transition = null; [yaw, pitch, zoom, px, py, persp] = end; }
    else transition = { start: [yaw, pitch, zoom, px, py, persp], end, at: performance.now() };
    request();
  }
  function boundPan() {
    const limit = scale * Math.max(.22, zoom * .49);
    px = clamp(px, -limit, limit); py = clamp(py, -limit, limit);
  }
  function magnify(factor, x = cx, y = cy) {
    if (transition) { transition = null; select(-1); }
    const old = zoom; zoom = clamp(zoom * factor, .5, 4);
    px = (px + cx - x) * zoom / old + x - cx; py = (py + cy - y) * zoom / old + y - cy;
    boundPan(); request();
  }
  function turn(dx, dy) {
    transition = null; setSpin(false); select(-1);
    yaw -= dx; pitch = clamp(pitch + dy, -PI / 2 + .001, PI / 2 - .001); request();
  }
  onTheme = name => {
    paint.color.set(studioPaint[name]);
    if (ready) { tracer.updateMaterials(); stopTracing(); lastChange = performance.now(); }
    request();
  };
  $("spin").onclick = () => setSpin(!spinning);
  $("reset").onclick = () => preset(0);
  $("trace").onclick = () => setRealLight(!enabled);
  $("plus").onclick = () => magnify(1.2);
  $("minus").onclick = () => magnify(1 / 1.2);
  stage.addEventListener("wheel", e => {
    e.preventDefault();
    const v = e.deltaY * (e.deltaMode === 1 ? 18 : e.deltaMode === 2 ? 500 : 1);
    magnify(Math.exp(-clamp(v, -180, 180) * .0016), e.clientX, e.clientY);
  }, { passive: false });
  stage.addEventListener("dblclick", () => preset(0));
  stage.oncontextmenu = e => e.preventDefault();
  const pointers = new Map();
  const position = e => [e.clientX, e.clientY];
  function pair() {
    const [a, b] = pointers.values();
    return [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2, Math.max(1, Math.hypot(a[0] - b[0], a[1] - b[1]))];
  }
  stage.onpointerdown = e => {
    if (pointers.size >= 2) return;
    stage.setPointerCapture(e.pointerId); pointers.set(e.pointerId, position(e));
    stage.classList.add("dragging"); setSpin(false);
    if (transition) { transition = null; select(-1); }
  };
  stage.onpointermove = e => {
    if (!pointers.has(e.pointerId)) return;
    const [x, y] = pointers.get(e.pointerId), before = pointers.size === 2 ? pair() : null;
    pointers.set(e.pointerId, position(e));
    if (before) {
      const after = pair(); magnify(after[2] / before[2], before[0], before[1]);
      px += after[0] - before[0]; py += after[1] - before[1]; boundPan(); request();
    } else if (e.shiftKey || e.buttons === 2 || e.buttons === 4) {
      px += e.clientX - x; py += e.clientY - y; boundPan(); request();
    } else {
      const gain = 3.6 / Math.max(scale, 320);
      turn((e.clientX - x) * gain, (e.clientY - y) * gain);
    }
  };
  stage.onlostpointercapture = stage.onpointerup = stage.onpointercancel = e => {
    pointers.delete(e.pointerId); if (!pointers.size) stage.classList.remove("dragging");
    request();
  };
  document.addEventListener("keydown", e => {
    if (e.ctrlKey || e.metaKey || e.altKey) return;
    const keys = {
      ArrowLeft: () => turn(.14, 0), ArrowRight: () => turn(-.14, 0), ArrowUp: () => turn(0, .14), ArrowDown: () => turn(0, -.14),
      r: () => preset(0), R: () => preset(0), "0": () => preset(0), "+": () => magnify(1.2), "=": () => magnify(1.2), "-": () => magnify(1 / 1.2), Escape: closePalette,
    };
    if (e.key === " " && e.target === stage) { e.preventDefault(); setSpin(!spinning); }
    else if (Object.hasOwn(keys, e.key)) { e.preventDefault(); keys[e.key](); }
  });
  window.addEventListener("resize", resize);
  resize();
  $("loading").hidden = true;
  document.body.dataset.ready = "yes";
  $("trace").hidden = rasterOnly; $("trace").previousElementSibling.hidden = rasterOnly;
}
start().catch(error => {
  console.error(error);
  document.body.dataset.ready = "error";
  $("loading").hidden = true; $("error").hidden = false;
  if (settings.portrait) $("error").querySelector("img").src = settings.portrait;
  document.querySelector("footer").hidden = true;
});
