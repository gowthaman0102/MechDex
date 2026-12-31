import { useRef, useEffect, useState } from "react";
import * as T from "three";
import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";
import { Box, Focus, Plus, Minus, Scan, Rotate3D } from "lucide-react";
import { Pair, Result, fmt } from "./domain";

export function Viewer({ data, pair }: { data: Result; pair: Pair }) {
  const ref = useRef<HTMLDivElement>(null);
  const commands = useRef<(op: string) => void>(() => {});
  const [isolated, setIsolated] = useState(false);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    const el = ref.current!;
    let renderer: T.WebGLRenderer;
    try {
      renderer = new T.WebGLRenderer({ antialias: true, alpha: true });
    } catch {
      setFailed(true);
      return;
    }
    renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
    el.prepend(renderer.domElement);
    const scene = new T.Scene();
    const camera = new T.OrthographicCamera(-1, 1, 1, -1, 0.01, 1e5);
    camera.up.set(0, 0, 1);
    const controls = new OrbitControls(camera, renderer.domElement);
    const light = new T.DirectionalLight(0xffffff, 2.3);
    light.position.set(4, -2, 6);
    const rim = new T.DirectionalLight(0xb5deff, 2.1);
    rim.position.set(-3, 3, 1);
    scene.add(new T.HemisphereLight(0xf0faff, 0x8da4ba, 1.6), light, rim);
    const bounds = new T.Box3();
    const active = (i: number) => pair.a === i || pair.b === i;
    data.parts.forEach((p, i) => {
      if (!isolated || active(i))
        p.v.forEach((v) => bounds.expandByPoint(new T.Vector3(...v)));
    });
    const center = bounds.getCenter(new T.Vector3());
    const span = bounds.getSize(new T.Vector3()).length();
    data.parts.forEach((p, i) => {
      if (isolated && !active(i)) return;
      const g = new T.BufferGeometry();
      // Work around a local origin before converting industrial coordinates to float32.
      const pos = p.v.flatMap((v) => new T.Vector3(...v).sub(center).toArray());
      g.setAttribute("position", new T.Float32BufferAttribute(pos, 3));
      g.setIndex(p.f.flat());
      g.computeVertexNormals();
      const color =
        i === pair.a ? 0x2578b8 : i === pair.b ? 0xeb8541 : 0xa2b5c2;
      const mesh = new T.Mesh(
        g,
        new T.MeshStandardMaterial({
          color,
          roughness: 0.48,
          metalness: 0.18,
          side: T.DoubleSide,
          transparent: !active(i),
          opacity: active(i) ? 1 : 0.24,
        }),
      );
      const lines = new T.LineSegments(
        new T.EdgesGeometry(g, 24),
        new T.LineBasicMaterial({
          color: 0x173750,
          transparent: true,
          opacity: active(i) ? 0.55 : 0.16,
        }),
      );
      scene.add(mesh, lines);
    });
    const marker = el.querySelector<SVGLineElement>(".measure")!;
    const dots = el.querySelectorAll<SVGCircleElement>(".end");
    const tag = el.querySelector<HTMLDivElement>(".tag")!;
    const axes = el.querySelectorAll<SVGGElement>(".axis");
    function draw() {
      const w = el.clientWidth,
        h = el.clientHeight;
      renderer.render(scene, camera);
      const [a, b] = pair.points.map((v) => {
        const q = new T.Vector3(...v).sub(center).project(camera);
        return [((q.x + 1) * w) / 2, ((1 - q.y) * h) / 2];
      });
      [a, b].forEach(([x, y], i) => {
        marker.setAttribute("x" + (i + 1), String(x));
        marker.setAttribute("y" + (i + 1), String(y));
        dots[i].setAttribute("cx", String(x));
        dots[i].setAttribute("cy", String(y));
      });
      tag.style.left = (a[0] + b[0]) / 2 + "px";
      tag.style.top = (a[1] + b[1]) / 2 - 21 + "px";
      axes.forEach((axis, i) => {
        const d = new T.Vector3()
          .setComponent(i, 1)
          .applyQuaternion(camera.quaternion.clone().invert());
        const x = 24 * d.x,
          y = -24 * d.y;
        axis.children[0].setAttribute("x2", String(x));
        axis.children[0].setAttribute("y2", String(y));
        axis.children[1].setAttribute("x", String(x * 1.37));
        axis.children[1].setAttribute("y", String(y * 1.37 + 3));
      });
    }
    function fit() {
      const w = el.clientWidth,
        h = el.clientHeight;
      if (!w || !h) return;
      renderer.setSize(w, h, false);
      const scale = (span / Math.min(w, h)) * 0.93;
      Object.assign(camera, {
        top: (h * scale) / 2,
        bottom: (-h * scale) / 2,
        left: (-w * scale) / 2,
        right: (w * scale) / 2,
        near: span * 0.001,
        far: span * 20,
      });
      camera.updateProjectionMatrix();
      draw();
    }
    commands.current = (op) => {
      if (op === "reset") {
        controls.target.set(0, 0, 0);
        camera.position
          .set(0.72, -1.35, 0.9)
          .normalize()
          .multiplyScalar(3 * span);
        camera.zoom = 1;
      } else
        camera.zoom = Math.min(
          25,
          Math.max(0.15, camera.zoom * (op === "in" ? 1.25 : 0.8)),
        );
      camera.updateProjectionMatrix();
      controls.update();
      draw();
    };
    controls.minZoom = 0.15;
    controls.maxZoom = 25;
    controls.addEventListener("change", draw);
    commands.current("reset");
    fit();
    const observer = new ResizeObserver(fit);
    observer.observe(el);
    return () => {
      observer.disconnect();
      controls.dispose();
      scene.traverse((o) => {
        if (o instanceof T.Mesh || o instanceof T.LineSegments) {
          o.geometry.dispose();
          o.material.dispose();
        }
      });
      renderer.dispose();
      renderer.forceContextLoss();
      renderer.domElement.remove();
    };
  }, [data, pair, isolated]);
  return (
    <section className="card view">
      <div className="paneltitle">
        <Box size={17} />
        3D inspection
        <span className="ml-auto micro">{data.parts.length} SOLIDS · MM</span>
      </div>
      {failed ? (
        <p className="p-6">
          WebGL 2 unavailable. Enable hardware acceleration or open the{" "}
          <a href="/legacy">Canvas viewer</a> and reselect your file.
        </p>
      ) : (
        <div className="stage" ref={ref}>
          <svg aria-hidden="true" className="overlay">
            <line className="measure" />
            <circle className="end" r={4} />
            <circle className="end" r={4} />
          </svg>
          <div className="tag">{fmt(pair.gap)} mm</div>
          <svg className="triad" viewBox="-42 -42 84 84">
            {["X", "Y", "Z"].map((a, i) => (
              <g
                className="axis"
                key={a}
                color={["#bd4742", "#128673", "#326dc5"][i]}
              >
                <line stroke="currentColor" strokeWidth={2} />
                <text fontSize="11" textAnchor="middle" fill="currentColor">
                  {a}
                </text>
              </g>
            ))}
          </svg>
          <div className="tools">
            {[
              ["in", "Zoom in", Plus],
              ["out", "Zoom out", Minus],
              ["reset", "Fit model", Scan],
            ].map(([op, name, Icon]) => (
              <button
                key={String(op)}
                type="button"
                aria-label={String(name)}
                title={String(name)}
                onClick={() => commands.current(String(op))}
              >
                <Icon size={17} />
              </button>
            ))}
          </div>
          {data.parts.length > 2 && (
            <button className="solo" onClick={() => setIsolated(!isolated)}>
              <Focus size={15} />
              {isolated ? "Show all" : "Isolate pair"}
            </button>
          )}
        </div>
      )}
      <div className="legend">
        <span>
          <i />
          Solid {pair.a + 1}
        </span>
        <span>
          <i />
          Solid {pair.b + 1}
        </span>
        <small className="ml-auto flex items-center gap-1">
          <Rotate3D size={15} /> Drag to orbit · Scroll to zoom
        </small>
      </div>
    </section>
  );
}
