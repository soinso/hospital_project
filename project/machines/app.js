import * as THREE from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";
import { GLTFLoader } from "three/addons/loaders/GLTFLoader.js";
import { MeshoptDecoder } from "three/addons/libs/meshopt_decoder.module.js";

const DEFAULT_DESIGN = "whitezone";
const VIEW_DIRECTION = new THREE.Vector3(1, 0.72, 1.18).normalize();
const XRAY_OPACITY = 0.22;
const CLOTH_NAMES = { diaper: "ผ้าอ้อม", pillow: "ปลอกหมอน", towel: "ผ้าเช็ดมือ" };
const TEXT = {
  loading: "กำลังโหลดแบบจำลอง",
  error: "โหลดแบบจำลองไม่สำเร็จ ตรวจการเชื่อมต่อแล้วลองใหม่",
  catalogError: "โหลดรายการแบบไม่สำเร็จ ลองโหลดหน้านี้ใหม่",
  single: "แบบนี้มีฉบับเดียว จึงยังเทียบไม่ได้",
};

const loader = new GLTFLoader();
loader.setMeshoptDecoder(MeshoptDecoder);

const toYUp = ([x, y, z]) => new THREE.Vector3(x, z, -y);

function disposeTree(root) {
  root.traverse((node) => {
    if (node.geometry) node.geometry.dispose();
    const materials = node.material ? [].concat(node.material) : [];
    materials.forEach((material) => material.dispose());
  });
}

class Viewer {
  constructor(element, onCameraChange) {
    this.element = element;
    this.canvas = element.querySelector("canvas");
    this.status = element.querySelector(".status");
    this.statusText = element.querySelector(".status-text");
    this.renderer = new THREE.WebGLRenderer({ canvas: this.canvas, antialias: true, alpha: true });
    this.renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
    this.scene = new THREE.Scene();
    this.scene.add(new THREE.HemisphereLight(0xffffff, 0x8a93a3, 2.2));
    const sun = new THREE.DirectionalLight(0xffffff, 1.6);
    sun.position.set(1, 2, 1.4);
    this.scene.add(sun);
    this.camera = new THREE.PerspectiveCamera(32, 1, 1, 50000);
    this.controls = new OrbitControls(this.camera, this.canvas);
    this.controls.enableDamping = true;
    this.controls.addEventListener("change", () => onCameraChange?.(this));
    this.model = null;
    this.rig = null;
    this.cloth = null;
    this.home = null;
    this.request = 0;
    this.xray = false;
    element.querySelector(".retry").addEventListener("click", () => this.retry?.());
    new ResizeObserver(() => this.resize()).observe(this.canvas);
  }

  setStatus(state, text) {
    this.status.dataset.state = state;
    this.statusText.textContent = text ?? "";
  }

  resize() {
    const { clientWidth: width, clientHeight: height } = this.canvas;
    if (!width || !height) return;
    this.renderer.setSize(width, height, false);
    this.camera.aspect = width / height;
    this.camera.updateProjectionMatrix();
  }

  clear() {
    if (this.model) {
      this.scene.remove(this.model);
      disposeTree(this.model);
    }
    if (this.cloth) {
      this.scene.remove(this.cloth);
      disposeTree(this.cloth);
    }
    this.model = null;
    this.cloth = null;
    this.rig = null;
  }

  async show(version) {
    const request = ++this.request;
    this.retry = () => this.show(version);
    this.clear();
    if (!version.model) {
      this.setStatus("missing", version.missing);
      return null;
    }
    this.setStatus("loading", TEXT.loading);
    try {
      const [gltf, anim] = await Promise.all([
        loader.loadAsync(version.model),
        version.anim ? fetch(version.anim).then((r) => (r.ok ? r.json() : Promise.reject(new Error(r.status)))) : null,
      ]);
      if (request !== this.request) return null;
      this.model = gltf.scene;
      this.model.traverse((node) => {
        if (!node.isMesh) return;
        for (const material of [].concat(node.material)) {
          material.metalness = Math.min(material.metalness ?? 0, 0.1);
          material.roughness = Math.max(material.roughness ?? 1, 0.6);
          material.userData.opacity = material.transparent ? material.opacity : 1;
          material.userData.transparent = material.transparent;
        }
      });
      this.scene.add(this.model);
      if (anim) this.attach(anim);
      this.applyXray();
      this.frame();
      this.setStatus("ready");
      return anim;
    } catch (error) {
      if (request === this.request) this.setStatus("error", TEXT.error);
      console.warn(error);
      return null;
    }
  }

  attach(anim) {
    this.rig = {};
    for (const [name, spec] of Object.entries(anim.rig.nodes ?? {})) {
      const node = this.model.getObjectByName(name);
      if (node) this.rig[name] = { node, origin: toYUp(spec.origin), axis: toYUp(spec.direction).normalize() };
    }
    for (const [name, spec] of Object.entries(anim.rig.arms ?? {})) {
      const node = this.model.getObjectByName(name);
      if (node) this.rig[name] = { node, origin: toYUp(spec.origin), axis: toYUp(spec.direction).normalize(), sign: spec.sign ?? 1 };
    }
    const spacer = this.model.getObjectByName("spacer");
    if (spacer && anim.rig.spacer) this.rig.spacer = { node: spacer, axis: toYUp(anim.rig.spacer.direction) };
    const material = new THREE.MeshStandardMaterial({ color: 0xffffff, side: THREE.DoubleSide, roughness: 0.85 });
    this.cloth = new THREE.Mesh(new THREE.BufferGeometry(), material);
    this.scene.add(this.cloth);
  }

  pose(anim, track, frame) {
    if (!this.rig) return;
    const quaternion = new THREE.Quaternion();
    (anim.nodeOrder ?? []).forEach((name, index) => {
      const part = this.rig[name];
      if (!part || !frame.n) return;
      const [angle, x, y, z, ...hinge] = frame.n[index];
      const axis = hinge.length === 6 ? toYUp(hinge.slice(0, 3)).normalize() : part.axis;
      const origin = hinge.length === 6 ? toYUp(hinge.slice(3)) : part.origin;
      quaternion.setFromAxisAngle(axis, THREE.MathUtils.degToRad(angle));
      part.node.quaternion.copy(quaternion);
      part.node.position.copy(origin).sub(origin.clone().applyQuaternion(quaternion)).add(toYUp([x, y, z]));
    });
    (anim.order ?? []).forEach((name, index) => {
      const part = this.rig[name];
      if (!part) return;
      quaternion.setFromAxisAngle(part.axis, THREE.MathUtils.degToRad(part.sign * frame.a[index]));
      part.node.quaternion.copy(quaternion);
      part.node.position.copy(part.origin).sub(part.origin.clone().applyQuaternion(quaternion));
    });
    if (this.rig.spacer) this.rig.spacer.node.position.copy(this.rig.spacer.axis).multiplyScalar(frame.s ?? 0);
    this.cloth.material.color.set(anim.cloths[track]);
    this.cloth.geometry.dispose();
    this.cloth.geometry = clothGeometry(frame.c);
  }

  applyXray() {
    if (!this.model) return;
    this.model.traverse((node) => {
      if (!node.isMesh) return;
      for (const material of [].concat(node.material)) {
        material.transparent = this.xray || material.userData.transparent;
        material.opacity = this.xray ? Math.min(XRAY_OPACITY, material.userData.opacity) : material.userData.opacity;
        material.depthWrite = !material.transparent;
        material.needsUpdate = true;
      }
    });
  }

  frame() {
    const box = new THREE.Box3().setFromObject(this.model);
    const sphere = box.getBoundingSphere(new THREE.Sphere());
    const distance = sphere.radius / Math.sin(THREE.MathUtils.degToRad(this.camera.fov / 2)) * 0.85;
    this.home = { target: sphere.center.clone(), position: sphere.center.clone().addScaledVector(VIEW_DIRECTION, distance) };
    this.camera.near = Math.max(1, distance / 200);
    this.camera.far = distance * 20;
    this.camera.updateProjectionMatrix();
    this.reset();
  }

  reset() {
    if (!this.home) return;
    this.controls.target.copy(this.home.target);
    this.camera.position.copy(this.home.position);
    this.controls.update();
  }

  render() {
    this.controls.update();
    this.renderer.render(this.scene, this.camera);
  }
}

function clothGeometry(strips) {
  const positions = [];
  const indices = [];
  for (const strip of strips) {
    if (strip[0] === "q") {
      const base = positions.length / 3;
      for (let i = 0; i < 12; i += 3) positions.push(strip[1 + i], strip[3 + i], -strip[2 + i]);
      indices.push(base, base + 1, base + 2, base, base + 2, base + 3);
      continue;
    }
    const [axis, v0, v1, flat] = strip;
    const base = positions.length / 3;
    const count = flat.length / 2;
    for (let i = 0; i < count; i += 1) {
      const u = flat[2 * i];
      const z = flat[2 * i + 1];
      for (const v of [v0, v1]) {
        const [x, y] = axis === "x" ? [u, v] : [v, u];
        positions.push(x, z, -y);
      }
    }
    for (let i = 0; i < count - 1; i += 1) {
      const a = base + 2 * i;
      indices.push(a, a + 1, a + 3, a, a + 3, a + 2);
    }
  }
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute("position", new THREE.Float32BufferAttribute(positions, 3));
  geometry.setIndex(indices);
  geometry.computeVertexNormals();
  return geometry;
}

const elements = {
  nav: document.getElementById("designs"),
  menu: document.getElementById("menu-button"),
  title: document.getElementById("design-title"),
  versions: document.getElementById("versions"),
  compare: document.getElementById("compare-toggle"),
  viewers: document.getElementById("viewers"),
  template: document.getElementById("viewer-template"),
  cards: document.getElementById("cards"),
  player: document.getElementById("player"),
  play: document.getElementById("play"),
  scrub: document.getElementById("scrub"),
  speed: document.getElementById("speed"),
  cloths: document.getElementById("cloths"),
  xray: document.getElementById("xray"),
  caption: document.getElementById("caption"),
};

const state = { catalog: null, design: null, versions: [], compare: false, viewers: [], anim: null, track: null, time: 0, playing: true, syncing: false };

function designs() {
  return state.catalog.groups.flatMap((group) => group.designs);
}

function findDesign(id) {
  return designs().find((design) => design.id === id) ?? designs().find((design) => design.id === DEFAULT_DESIGN);
}

function renderNav() {
  elements.nav.replaceChildren();
  for (const group of state.catalog.groups) {
    const heading = document.createElement("h3");
    heading.textContent = group.title;
    elements.nav.append(heading);
    for (const design of group.designs) {
      const button = document.createElement("button");
      button.type = "button";
      button.className = "design-link";
      button.dataset.id = design.id;
      const label = document.createElement("span");
      label.textContent = design.title;
      const badge = document.createElement("span");
      badge.className = "badge";
      badge.textContent = `${design.versions.length} ฉบับ`;
      button.append(label, badge);
      button.addEventListener("click", () => {
        location.hash = `${design.id}/${design.versions.at(-1).id}`;
        setMenu(false);
      });
      elements.nav.append(button);
    }
  }
}

function setMenu(open) {
  elements.nav.dataset.open = String(open);
  elements.menu.setAttribute("aria-expanded", String(open));
  if (open) elements.nav.querySelector("[aria-current='true'], button")?.focus();
}

function buildViewers(count) {
  for (const viewer of state.viewers) {
    viewer.clear();
    viewer.renderer.dispose();
  }
  elements.viewers.replaceChildren();
  state.viewers = [];
  for (let i = 0; i < count; i += 1) {
    const fragment = elements.template.content.cloneNode(true);
    const element = fragment.querySelector(".viewer");
    elements.viewers.append(fragment);
    const viewer = new Viewer(element, syncCameras);
    viewer.xray = elements.xray.checked;
    const reset = element.querySelector(".reset");
    reset.addEventListener("click", () => viewer.reset());
    if (count === 1) {
      reset.classList.add("single-reset");
      element.querySelector(".stage").append(reset);
    }
    element.classList.add("has-reset");
    state.viewers.push(viewer);
  }
}

function syncCameras(source) {
  if (state.syncing || state.viewers.length < 2) return;
  state.syncing = true;
  for (const viewer of state.viewers) {
    if (viewer === source || !viewer.home || !source.home) continue;
    const scale = viewer.home.position.distanceTo(viewer.home.target) / source.home.position.distanceTo(source.home.target);
    const offset = source.camera.position.clone().sub(source.controls.target).multiplyScalar(scale);
    const shift = source.controls.target.clone().sub(source.home.target).multiplyScalar(scale);
    viewer.controls.target.copy(viewer.home.target).add(shift);
    viewer.camera.position.copy(viewer.controls.target).add(offset);
    viewer.controls.update();
  }
  state.syncing = false;
}

function versionById(id) {
  return state.design.versions.find((version) => version.id === id) ?? state.design.versions.at(-1);
}

function renderVersions() {
  elements.versions.replaceChildren();
  elements.versions.hidden = state.compare;
  state.design.versions.forEach((version) => {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "version";
    button.setAttribute("role", "tab");
    button.setAttribute("aria-selected", String(version.id === state.versions[0]?.id));
    button.append(version.label);
    const date = document.createElement("small");
    date.textContent = version.date;
    button.append(date);
    button.addEventListener("click", () => {
      location.hash = `${state.design.id}/${version.id}`;
    });
    elements.versions.append(button);
  });
}

function renderCards() {
  elements.cards.replaceChildren();
  for (const version of state.versions) {
    const card = document.createElement("article");
    card.className = "card";
    const heading = document.createElement("h3");
    heading.textContent = version.label;
    const date = document.createElement("small");
    date.textContent = version.date;
    heading.append(date);
    const list = document.createElement("dl");
    for (const [term, value] of [["ขนาด", version.size], ["น้ำหนัก", version.mass], ["ต้นทุน", version.cost], ["สิ่งที่เปลี่ยน", version.change]]) {
      const dt = document.createElement("dt");
      dt.textContent = term;
      const dd = document.createElement("dd");
      dd.textContent = value;
      list.append(dt, dd);
    }
    card.append(heading, list);
    elements.cards.append(card);
  }
}

function fillSelects() {
  state.viewers.forEach((viewer, index) => {
    const select = viewer.element.querySelector(".viewer-version");
    select.replaceChildren(
      ...state.design.versions.map((version) => {
        const option = document.createElement("option");
        option.value = version.id;
        option.textContent = `${version.label} · ${version.date}`;
        return option;
      }),
    );
    select.value = state.versions[index].id;
    select.onchange = () => {
      state.versions[index] = versionById(select.value);
      renderCards();
      loadViewer(index);
    };
  });
}

async function loadViewer(index) {
  const anim = await state.viewers[index].show(state.versions[index]);
  if (index === 0 && !state.compare) setAnimation(anim);
}

function setAnimation(anim) {
  state.anim = anim;
  elements.player.hidden = !anim;
  if (!anim) return;
  const tracks = Object.keys(anim.tracks);
  state.track = tracks[0];
  state.time = 0;
  elements.speed.value = String(anim.speed ?? 1);
  elements.cloths.replaceChildren();
  tracks.forEach((track) => {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "cloth";
    button.setAttribute("role", "radio");
    const dot = document.createElement("i");
    dot.style.background = anim.cloths[track];
    button.append(dot, CLOTH_NAMES[track] ?? track);
    button.addEventListener("click", () => selectTrack(track));
    elements.cloths.append(button);
  });
  elements.cloths.hidden = tracks.length < 2;
  selectTrack(state.track);
}

function selectTrack(track) {
  state.track = track;
  state.time = 0;
  elements.cloths.querySelectorAll(".cloth").forEach((button, index) => {
    button.setAttribute("aria-checked", String(Object.keys(state.anim.tracks)[index] === track));
  });
  elements.scrub.max = String(state.anim.tracks[track].frames.length - 1);
  setPlaying(true);
}

function setPlaying(playing) {
  state.playing = playing;
  elements.play.dataset.playing = String(playing);
  elements.play.setAttribute("aria-label", playing ? "หยุด" : "เล่น");
}

function route() {
  const [designId, versionId] = decodeURIComponent(location.hash.slice(1)).split("/");
  const design = findDesign(designId);
  const designChanged = state.design !== design;
  state.design = design;
  elements.title.textContent = design.title;
  document.title = `${design.title} · แบบเครื่องพับผ้า`;
  elements.nav.querySelectorAll(".design-link").forEach((button) => button.setAttribute("aria-current", String(button.dataset.id === design.id)));
  const canCompare = design.versions.length > 1;
  elements.compare.disabled = !canCompare;
  elements.compare.parentElement.title = canCompare ? "" : TEXT.single;
  if (!canCompare) state.compare = false;
  elements.compare.checked = state.compare;
  if (state.compare) {
    if (designChanged || state.versions.length !== 2) state.versions = [design.versions.at(-2), design.versions.at(-1)];
  } else {
    state.versions = [versionById(versionId)];
  }
  elements.viewers.dataset.compare = String(state.compare);
  buildViewers(state.versions.length);
  if (state.compare) {
    fillSelects();
    setAnimation(null);
  }
  renderVersions();
  renderCards();
  state.versions.forEach((_, index) => loadViewer(index));
}

let last = performance.now();
function tick(now) {
  const delta = Math.min((now - last) / 1000, 0.1);
  last = now;
  if (state.anim && state.track) {
    const track = state.anim.tracks[state.track];
    const count = track.frames.length;
    if (state.playing) {
      state.time = (state.time + delta * state.anim.fps * Number(elements.speed.value)) % count;
      elements.scrub.value = String(Math.floor(state.time));
    }
    const frame = track.frames[Math.floor(state.time) % count];
    state.viewers[0]?.pose(state.anim, state.track, frame);
    const caption = track.captions[frame.t];
    if (elements.caption.textContent !== caption) elements.caption.textContent = caption;
  }
  for (const viewer of state.viewers) viewer.render();
  requestAnimationFrame(tick);
}

elements.menu.addEventListener("click", () => setMenu(elements.nav.dataset.open !== "true"));
document.addEventListener("keydown", (event) => {
  if (event.key === "Escape" && elements.nav.dataset.open === "true") {
    setMenu(false);
    elements.menu.focus();
  }
});
elements.compare.addEventListener("change", () => {
  state.compare = elements.compare.checked;
  route();
});
elements.play.addEventListener("click", () => setPlaying(!state.playing));
elements.scrub.addEventListener("input", () => {
  setPlaying(false);
  state.time = Number(elements.scrub.value);
});
elements.xray.addEventListener("change", () => {
  for (const viewer of state.viewers) {
    viewer.xray = elements.xray.checked;
    viewer.applyXray();
  }
});
window.addEventListener("hashchange", route);

async function start() {
  try {
    const response = await fetch("data/catalog.json");
    if (!response.ok) throw new Error(String(response.status));
    state.catalog = await response.json();
  } catch (error) {
    elements.title.textContent = TEXT.catalogError;
    console.warn(error);
    return;
  }
  renderNav();
  route();
  requestAnimationFrame(tick);
}

start();
