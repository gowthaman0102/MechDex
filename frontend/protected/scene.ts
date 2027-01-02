import * as T from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";
import {
  camera,
  offset,
  type V,
  type Overlay,
  type Primitive,
} from "./inspection";
import type { Revision } from "./wire";

const vector = (v: V) => new T.Vector3(...v);
function solid(p: Primitive) {
  const [x, y, z] = p.dimensions;
  const g =
    p.shape === "box"
      ? new T.BoxGeometry(x, y, z).translate(x / 2, y / 2, z / 2)
      : new T.CylinderGeometry(x, x, y, 64)
          .rotateX(Math.PI / 2)
          .translate(0, 0, y / 2);
  const [a, b, c] = p.rotation,
    [u, v, w] = p.origin;
  return g.applyMatrix4(
    new T.Matrix4().set(...a, u, ...b, v, ...c, w, 0, 0, 0, 1)
  );
}
function release(group: T.Object3D) {
  group.traverse((obj) => {
    if (obj instanceof T.Mesh || obj instanceof T.Line) {
      obj.geometry.dispose();
      for (const m of [obj.material].flat()) m.dispose();
    }
  });
  group.clear();
}
let lastAspect = 0;
export const views = {
  Isometric: [1, -1, 0.8],
  Front: [0, -1, 0],
  Top: [0, 0, 1],
  Right: [1, 0, 0],
} as const;
export type Display = {
  ids: string[];
  hidden: string[];
  points?: V[];
  overlay?: Overlay;
  target?: string;
  install: boolean;
  travel: number;
  length: number;
};
export function mount(
  canvas: HTMLCanvasElement,
  r: Revision,
  key: string,
  pick: (id: string) => void,
  lost: () => void
) {
  const renderer = new T.WebGLRenderer({ canvas, antialias: true });
  const scene = new T.Scene(),
    helpers = new T.Group(),
    eye = new T.PerspectiveCamera(38);
  scene.background = new T.Color(0xedf2f7);
  eye.up.set(0, 0, 1);
  const controls = new OrbitControls(eye, canvas);
  const meshes = new Map<
    string,
    T.Mesh<T.BufferGeometry, T.MeshStandardMaterial>
  >();
  const light = new T.DirectionalLight(0xffffff, 2.0);
  light.position.set(3, -4, 6);
  const rim = new T.DirectionalLight(0xdce8f5, 0.75);
  rim.position.set(-4, 4, 2);
  scene.add(
    helpers,
    light,
    rim,
    new T.HemisphereLight(0xffffff, 0xb8c6d4, 1.8)
  );
  const bounds = new T.Box3();
  let first = true,
    disposed = false,
    down: number[] | undefined;
  const ray = new T.Raycaster();
  function start(e: PointerEvent) {
    down = e.button === 0 ? [e.clientX, e.clientY] : undefined;
  }
  function end(e: PointerEvent) {
    const d = down;
    down = undefined;
    if (!d || Math.hypot(d[0] - e.clientX, d[1] - e.clientY) > 4) return;
    const b = canvas.getBoundingClientRect();
    ray.setFromCamera(
      new T.Vector2(
        (2 * (e.clientX - b.left)) / b.width - 1,
        1 - (2 * (e.clientY - b.top)) / b.height
      ),
      eye
    );
    const hit = ray.intersectObjects(
      [...meshes.values()].filter((x) => x.visible),
      false
    )[0];
    if (hit) pick(hit.object.name);
  }
  function loss(e: Event) {
    e.preventDefault();
    if (!disposed) lost();
  }
  // Mount and the first display update share a synchronous layout pass.
  // Keep camera fitting intact but submit only the complete first scene.
  let composing = true;
  let lastStruct:
    | {
        ids: string[];
        hidden: string[];
        points?: V[];
        overlay?: Overlay;
        target: string;
        install: boolean;
        length: number;
      }
    | undefined;
  let movingRefs: T.Object3D[] = [];
  const sameArr = (a: string[], b: string[]) =>
    a === b || (a.length === b.length && a.every((v, i) => v === b[i]));
  const samePoints = (a?: V[], b?: V[]) =>
    a === b ||
    (!!a &&
      !!b &&
      a.length === b.length &&
      a.every(
        (p, i) => p[0] === b[i][0] && p[1] === b[i][1] && p[2] === b[i][2]
      ));
  let width = 0,
    height = 0,
    pixelRatio = 0;
  function draw() {
    if (disposed || composing) return;
    const dist = eye.position.distanceTo(controls.target);
    eye.near = Math.max(1e-9, dist / 1e5);
    eye.far = Math.max(
      dist * 100,
      bounds.getSize(new T.Vector3()).length() * 100
    );
    eye.updateProjectionMatrix();
    renderer.render(scene, eye);
    camera.key = key;
    camera.position = eye.position.toArray();
    camera.target = controls.target.toArray();
    lastAspect = eye.aspect;
    canvas.dataset.camera = JSON.stringify([camera.position, camera.target]);
    canvas.dataset.buffers = String(renderer.info.memory.geometries);
  }
  function resize() {
    const { clientWidth: w, clientHeight: h } = canvas;
    if (disposed || !w || !h) return;
    const ratio = Math.min(window.devicePixelRatio, 2);
    if (w === width && h === height && ratio === pixelRatio) return;
    width = w;
    height = h;
    pixelRatio = ratio;
    renderer.setPixelRatio(ratio);
    renderer.setSize(w, h, false);
    eye.aspect = w / h;
    draw();
  }
  let animation = 0;
  const reduced = matchMedia("(prefers-reduced-motion: reduce)");
  function cancel() {
    if (!animation) return;
    cancelAnimationFrame(animation);
    for (const event of cancelEvents)
      document.removeEventListener(event, cancel, true);
    reduced.removeEventListener("change", cancel);
    window.removeEventListener("blur", cancel);
    animation = 0;
    delete canvas.dataset.transition;
  }
  function shortcuts(event: KeyboardEvent) {
    if (
      event.target !== canvas ||
      event.ctrlKey ||
      event.metaKey ||
      event.altKey ||
      event.isComposing
    )
      return;
    const change = event.shiftKey ? 0.1 : 0.24;
    const step = event.key;
    const delta = step === "ArrowLeft" || step === "ArrowUp" ? -change : change;
    const offset = eye.position.clone().sub(controls.target);
    if (step === "+" || step === "=" || step === "-") {
      eye.position
        .copy(controls.target)
        .addScaledVector(offset, step === "-" ? 1.12 : 1 / 1.12);
    } else if (step.startsWith("Arrow")) {
      const horizontal = step === "ArrowLeft" || step === "ArrowRight";
      if (event.shiftKey) {
        const axis = new T.Vector3().setFromMatrixColumn(
          eye.matrixWorld,
          horizontal ? 0 : 1
        );
        axis.multiplyScalar(offset.length() * delta * (horizontal ? 1 : -1));
        controls.target.add(axis);
        eye.position.add(axis);
      } else {
        const axis = horizontal
          ? eye.up
          : new T.Vector3().setFromMatrixColumn(eye.matrixWorld, 0);
        offset.applyAxisAngle(axis, delta);
        eye.position.copy(controls.target).add(offset);
      }
    } else return;
    event.preventDefault();
    controls.update();
  }
  function frame(
    mode: keyof typeof views | "Focus" | "Fit",
    ids: string[] = [],
    smooth = false
  ) {
    cancel();
    const b = new T.Box3();
    for (const mesh of meshes.values())
      if (mode !== "Focus" || ids.includes(mesh.name)) b.expandByObject(mesh);
    if (mode !== "Focus" || helpers.children.length) b.expandByObject(helpers);
    if (b.isEmpty()) return;
    const direction =
      mode === "Fit" || mode === "Focus"
        ? eye.position.clone().sub(controls.target)
        : new T.Vector3(...views[mode]);
    // Fit projected corners including perspective depth along the chosen view.
    const z = direction.normalize(),
      right = new T.Vector3().crossVectors(eye.up, z);
    if (right.lengthSq() < 1e-12) right.set(1, 0, 0);
    right.normalize();
    const up = new T.Vector3().crossVectors(z, right);
    const half = b.getSize(new T.Vector3()).multiplyScalar(0.5),
      slope = Math.tan((eye.fov * Math.PI) / 360);
    let distance = 0;
    for (const x of [-half.x, half.x])
      for (const y of [-half.y, half.y])
        for (const w of [-half.z, half.z]) {
          const v = new T.Vector3(x, y, w);
          distance = Math.max(
            distance,
            v.dot(z) +
              (1.18 *
                Math.max(
                  Math.abs(v.dot(right)) / eye.aspect,
                  Math.abs(v.dot(up))
                )) /
                slope
          );
        }
    if (smooth && !reduced.matches && !document.hidden && !composing) {
      const origin = controls.target.clone(),
        center = b.getCenter(new T.Vector3());
      const axis = eye.position.clone().sub(origin),
        startDistance = axis.length();
      axis.normalize();
      const rotation = new T.Quaternion().setFromUnitVectors(axis, z);
      const start = performance.now();
      canvas.dataset.transition = mode;
      for (const event of cancelEvents)
        document.addEventListener(event, cancel, {
          capture: true,
          passive: true,
        });
      reduced.addEventListener("change", cancel);
      window.addEventListener("blur", cancel);
      const tick = (now: number) => {
        if (disposed || reduced.matches || document.hidden) return cancel();
        const t = Math.min(1, Math.max(0, (now - start) / 260));
        const w = t * t * (3 - 2 * t);
        const next =
          t === 1
            ? z
            : axis
                .clone()
                .applyQuaternion(new T.Quaternion().slerp(rotation, w));
        controls.target.lerpVectors(origin, center, w);
        eye.position
          .copy(controls.target)
          .addScaledVector(
            next,
            t === 1 ? distance : T.MathUtils.lerp(startDistance, distance, w)
          );
        controls.update();
        if (t < 1) animation = requestAnimationFrame(tick);
        else {
          cancel();
          draw();
        }
      };
      animation = requestAnimationFrame(tick);
      return;
    }
    b.getCenter(controls.target);
    eye.position
      .copy(controls.target)
      .addScaledVector(direction.normalize(), distance);
    controls.update();
    draw();
  }
  const cancelEvents = [
    "pointerdown",
    "wheel",
    "touchstart",
    "keydown",
    "visibilitychange",
  ];
  const observer = new ResizeObserver(resize);
  function dispose() {
    if (disposed) return;
    disposed = true;
    lastStruct = undefined;
    movingRefs = [];
    cancel();
    canvas.removeEventListener("keydown", shortcuts);
    observer.disconnect();
    canvas.removeEventListener("pointerdown", start);
    canvas.removeEventListener("pointerup", end);
    canvas.removeEventListener("webglcontextlost", loss);
    controls.removeEventListener("change", draw);
    controls.dispose();
    release(scene);
    meshes.clear();
    renderer.dispose();
    renderer.forceContextLoss();
  }
  try {
    for (const p of r.parts) {
      const g = new T.BufferGeometry();
      g.setAttribute("position", new T.Float32BufferAttribute(p.v.flat(), 3));
      g.setIndex(p.f.flat());
      g.computeVertexNormals();
      const mesh = new T.Mesh(
        g,
        new T.MeshStandardMaterial({
          side: T.DoubleSide,
          roughness: 0.76,
          metalness: 0.04,
          flatShading: true,
        })
      );
      const crease = new T.LineSegments(
        new T.EdgesGeometry(g, 20),
        new T.LineBasicMaterial({
          color: 0x425b70,
          transparent: true,
          opacity: 0.34,
          depthWrite: false,
        })
      );
      crease.userData.crease = true;
      mesh.add(crease);
      mesh.name = p.id;
      scene.add(mesh);
      meshes.set(p.id, mesh);
      bounds.expandByObject(mesh);
    }
    canvas.dataset.bounds = JSON.stringify([
      bounds.min.toArray(),
      bounds.max.toArray(),
    ]);
    eye.position.set(1, -1, 1);
    resize();
    const saved =
      camera.key === key &&
      camera.position &&
      camera.target &&
      lastAspect > 0 &&
      Math.abs(lastAspect / eye.aspect - 1) <= 0.25
        ? [camera.position, camera.target]
        : undefined;
    if (saved) {
      first = false;
      eye.position.copy(vector(saved[0]));
      controls.target.copy(vector(saved[1]));
      controls.update();
      eye.position.copy(vector(saved[0]));
      eye.lookAt(controls.target);
      draw();
    } else frame("Isometric");
    controls.addEventListener("change", draw);
    canvas.addEventListener("keydown", shortcuts);
    observer.observe(canvas);
    canvas.addEventListener("pointerdown", start);
    canvas.addEventListener("pointerup", end);
    canvas.addEventListener("webglcontextlost", loss);
  } catch (e) {
    dispose();
    throw e;
  }
  function update(d: Display) {
    const {
      ids,
      hidden,
      points,
      overlay: o,
      target,
      install,
      travel,
      length,
    } = d;
    cancel();
    const shift = o
      ? vector(offset(o, travel, length, install))
      : new T.Vector3();
    const nextTarget = target ?? "";
    const structurallyEqual =
      !first &&
      !!lastStruct &&
      lastStruct.target === nextTarget &&
      lastStruct.install === install &&
      lastStruct.length === length &&
      lastStruct.overlay === o &&
      sameArr(lastStruct.ids, ids) &&
      sameArr(lastStruct.hidden, hidden) &&
      samePoints(lastStruct.points, points);
    if (structurallyEqual) {
      if (movingRefs.length) {
        for (const obj of movingRefs) obj.position.copy(shift);
        canvas.dataset.visible = JSON.stringify(
          [...meshes.values()]
            .filter((x) => x.visible)
            .map((x) => [
              x.name,
              x.position.toArray(),
              x.material.color.getHex(),
            ])
        );
      }
      composing = false;
      draw();
      return;
    }
    lastStruct = {
      ids: [...ids],
      hidden: [...hidden],
      points,
      overlay: o,
      target: nextTarget,
      install,
      length,
    };
    movingRefs = [];
    release(helpers);
    function outline(g: T.BufferGeometry, color: number, at = new T.Vector3()) {
      const line = new T.LineSegments(
        new T.EdgesGeometry(g, 14),
        new T.LineBasicMaterial({ color, depthTest: false, transparent: true })
      );
      line.position.copy(at);
      line.renderOrder = 3;
      helpers.add(line);
      return line;
    }
    for (const [id, m] of meshes) {
      const movesWithOccurrence = o?.scope === "occurrence" && target === id;
      m.visible = !hidden.includes(id);
      m.position.set(0, 0, 0);
      if (movesWithOccurrence) {
        m.position.copy(shift);
        movingRefs.push(m);
      }
      const i = ids.indexOf(id),
        muted = i < 0 && !!ids.length;
      m.material.color.setHex(
        i === 0 ? 0x0b8cba : i === 1 ? 0xed7135 : 0x8297a8
      );
      m.material.transparent = muted;
      m.material.opacity = muted ? 0.26 : 1;
      m.material.depthWrite = !muted;
      const crease = m.children.find(
        (child): child is T.LineSegments =>
          child instanceof T.LineSegments && !!child.userData.crease
      );
      if (crease) {
        crease.visible = m.visible && i < 0;
        (crease.material as T.LineBasicMaterial).opacity = muted ? 0.14 : 0.34;
      }
      if (m.visible && i >= 0) {
        const line = outline(
          m.geometry,
          i === 0 ? 0x064368 : 0x862609,
          m.position
        );
        if (movesWithOccurrence) movingRefs.push(line);
      }
    }
    if (o && !hidden.includes(target || "")) {
      const g = solid(o.start);
      g.computeBoundingBox();
      canvas.dataset.start = JSON.stringify(g.boundingBox);
      if (length) {
        const delta = vector(o.displacement);
        outline(g, 0x087849);
        outline(g, 0x8434b0, delta);
        const sweep = solid(o.occupied);
        helpers.add(
          new T.Mesh(
            sweep,
            new T.MeshBasicMaterial({
              color: 0x057895,
              transparent: true,
              opacity: 0.09,
              depthWrite: false,
            })
          )
        );
        const origin = g.boundingBox!.getCenter(new T.Vector3());
        const arrow = new T.ArrowHelper(
          delta.clone().normalize(),
          origin,
          length,
          0x182c47,
          length * 0.06,
          length * 0.03
        );
        arrow.line.geometry = arrow.line.geometry.clone();
        arrow.cone.geometry = arrow.cone.geometry.clone();
        arrow.traverse((x) => {
          if (x instanceof T.Mesh || x instanceof T.Line) {
            x.material.depthTest = false;
            x.renderOrder = 5;
          }
        });
        helpers.add(arrow);
      }
      if (o.scope === "envelope only") {
        const envelope = new T.Mesh(
          g,
          new T.MeshBasicMaterial({
            color: 0x008a91,
            transparent: true,
            opacity: 0.3,
            depthWrite: false,
          })
        );
        envelope.position.copy(shift);
        helpers.add(envelope);
        const line = outline(g, 0x005a58, shift);
        movingRefs.push(envelope, line);
      } else g.dispose();
    } else delete canvas.dataset.start;
    const markers: T.Vector3[] = [];
    if (points && !ids.some((id) => hidden.includes(id))) {
      const size = bounds.getSize(new T.Vector3()).length() * 0.009;
      for (const p of points) {
        const dot = new T.Mesh(
          new T.SphereGeometry(size, 16, 12),
          new T.MeshBasicMaterial({
            color: 0xb01359,
            depthTest: false,
            transparent: true,
          })
        );
        dot.position.copy(vector(p));
        dot.renderOrder = 8;
        helpers.add(dot);
        markers.push(dot.position);
      }
      const line = new T.Line(
        new T.BufferGeometry().setFromPoints(markers),
        new T.LineBasicMaterial({
          color: 0xb01359,
          depthTest: false,
          transparent: true,
        })
      );
      line.renderOrder = 7;
      helpers.add(line);
    }
    if (first) {
      first = false;
      frame("Isometric");
    }
    canvas.dataset.witness = JSON.stringify(markers.map((x) => x.toArray()));
    canvas.dataset.visible = JSON.stringify(
      [...meshes.values()]
        .filter((x) => x.visible)
        .map((x) => [x.name, x.position.toArray(), x.material.color.getHex()])
    );
    composing = false;
    draw();
  }
  return { update, frame, dispose };
}
