import { utc, intervalMm, lengthMm, lengthNumber, volume } from "./values";
import {
  exactEvaluation,
  findingTitle,
  cursor,
  resultAge,
  pairVerdict,
  previewDistance,
  inspectorCheckSummary,
} from "./designScope";
import { Precision } from "./Precision";
import {
  useCallback,
  useMemo,
  useLayoutEffect,
  useRef,
  useState,
  type MutableRefObject,
} from "react";
import type {
  Revision,
  Bundle,
  Summary,
  PathEvidence,
  Spec,
  Rule,
  Finding,
  Policy,
  RelatedCheckRef,
  WorklistPriorityItem,
} from "./wire";
import { assets, overlay, witness, matches, type Frozen } from "./inspection";
import { mount, views, type Display } from "./scene";
import type { Controls } from "./workspace";
import { inspect, link, review } from "./routes";
import AccessChecks from "./AccessChecks";
import { FindingAdvice } from "./FindingAdvice";
import type { AdviceScope } from "./findingAdviceLogic";
import { WorklistPanel } from "./WorklistPanel";
import { BomQuantitiesPanel } from "./BomQuantitiesPanel";
import "./inspection.css";
export type Initial = {
  sync: (next: string) => void;
  rows: Summary[];
  evidence?: PathEvidence;
  part: string;
  obstacle: string;
  specs: Spec[];
  rules: Rule[];
};
function criterion(
  rule?: Pick<
    Policy,
    | "minimum_mm"
    | "version"
    | "id"
    | "reference"
    | "source_value"
    | "unit"
    | "tolerance_mm"
    | "scope"
    | "contact_allowed"
  > | null
) {
  return rule ? (
    <p>
      Minimum {rule.minimum_mm} mm · {rule.reference} ({rule.source_value}{" "}
      {rule.unit}) · {rule.scope} v{rule.version} · {rule.id} · tolerance{" "}
      {rule.tolerance_mm ?? "unavailable"} mm · contact{" "}
      {rule.contact_allowed ? "conditional" : "restricted"}
    </p>
  ) : (
    <p>Effective rule unavailable</p>
  );
}
function measurementSummary(gap: number, deficit: number | null, min?: number) {
  return (
    <>
      Gap {lengthMm(gap)} ·{" "}
      {deficit === null
        ? "Deficit unavailable"
        : "Deficit " + lengthMm(deficit)}
      {min !== undefined &&
        gap > min &&
        " · Spare " + lengthMm(gap - min) + " (derived)"}
    </>
  );
}
function measurement(gap: number, deficit: number | null, min?: number) {
  return (
    <>
      Gap {gap} mm ·{" "}
      {deficit === null ? "Deficit unavailable" : "Deficit " + deficit + " mm"}
      {min !== undefined &&
        gap > min &&
        " · Spare " + Number((gap - min).toPrecision(12)) + " mm (derived)"}
    </>
  );
}
function Static({ f }: { f: Finding }) {
  const e = f.evaluation;
  return (
    <>
      <h3>
        Static · {f.status} · {f.severity}
      </h3>
      <p>{measurement(f.gap, f.deficit, e?.rule?.minimum_mm)}</p>
      <p>
        {e?.geometric} · {e?.outcome} · Common volume {volume(f.overlap)} · No
        clash region supplied
      </p>
      {criterion(e?.rule)}
      <p>
        {e?.basis} · {e?.policy_engine} · Contact tolerance{" "}
        {e?.contact_tolerance_mm ?? "unavailable"} mm · Volume tolerance{" "}
        {e?.volume_tolerance_mm3 ?? "unavailable"} mm³
      </p>
      <Precision label="common volume" value={f.overlap} expanded />
      <p>Finding {f.id}</p>
    </>
  );
}
function Stage({
  r,
  display,
  pick,
  cache,
  availability,
  focusRef,
}: {
  r: Revision;
  display: Display;
  pick: (id: string) => void;
  cache: string;
  availability: (v: boolean) => void;
  focusRef?: MutableRefObject<(() => void) | null>;
}) {
  const canvas = useRef<HTMLCanvasElement>(null),
    scene = useRef<ReturnType<typeof mount> | null>(null),
    handler = useRef(pick);
  const [error, fail] = useState(false),
    [retry, reset] = useState(0);
  handler.current = pick;
  useLayoutEffect(() => availability(error), [error, availability]);
  useLayoutEffect(() => {
    if (!focusRef) return;
    focusRef.current = () => {
      if (!error && display.ids.length)
        scene.current?.frame("Focus", display.ids, false);
    };
    return () => {
      focusRef.current = null;
    };
  }, [focusRef, error, display.ids]);
  useLayoutEffect(() => {
    if (error || !canvas.current) return;
    try {
      scene.current = mount(
        canvas.current,
        r,
        cache,
        (id) => handler.current(id),
        () => fail(true)
      );
    } catch {
      fail(true);
    }
    return () => {
      scene.current?.dispose();
      scene.current = null;
    };
  }, [r, cache, error, retry]);
  useLayoutEffect(() => {
    try {
      scene.current?.update(display);
    } catch {
      fail(true);
    }
  }, [display, retry, error]);
  if (error)
    return (
      <p role="alert">
        WebGL unavailable or lost. Text evidence remains available.
        <button
          onClick={() => {
            reset(retry + 1);
            fail(false);
          }}
        >
          Retry 3D
        </button>
      </p>
    );
  return (
    <>
      <div className="tools" role="group" aria-label="Camera">
        {(["Fit", "Focus", ...Object.keys(views), "Reset"] as const).map(
          (x) => (
            <button
              key={x}
              disabled={x === "Focus" && !display.ids.length}
              onClick={() =>
                scene.current?.frame(
                  x === "Reset" ? "Isometric" : (x as keyof typeof views),
                  display.ids,
                  x !== "Reset" && Object.hasOwn(views, x)
                )
              }
            >
              {x}
            </button>
          )
        )}
      </div>
      <canvas
        key={retry}
        ref={canvas}
        tabIndex={0}
        aria-describedby="cadHints"
        aria-label="Assembly in world millimetres. Use occurrence controls below for keyboard inspection."
      />
    </>
  );
}
export default function Inspection({
  c,
  r,
  bundle,
  initial,
}: {
  c: Controls;
  r: Revision;
  bundle?: Bundle;
  initial: Initial;
}) {
  const { rows, evidence: m } = initial;
  const ids = c.ids.slice(0, 4);
  const components = c.components;
  const label = (id: string) =>
    components.find((x) => x.id === id)?.label ?? "Unresolved";
  const o = overlay(m),
    inputs = m?.inputs as Frozen | undefined,
    s = inputs?.spec.normalized;
  const target = s?.target_id ?? undefined,
    length = s?.travel ?? 0;
  const [travel, position] = useState(0),
    [hidden, hide] = useState<string[]>([]);
  const [pair, setPair] = useState<string[]>(
    initial.part ? [initial.part] : []
  );
  const [finding, setFinding] = useState(c.ids[4] ?? ""),
    [motion, setMotion] = useState(!!m);
  const [obstacle, select] = useState(
    initial.obstacle ||
      m?.obstacles.find((x) => x.role === "obstacle")?.obstacle_id ||
      ""
  );
  const [second, two] = useState(false);
  const [filters, filter] = useState(["", "", "", "", ""]);
  const f = r.pairs.find((x) => x.id === finding);
  const obs = motion
    ? m?.obstacles.find((x) => x.obstacle_id === obstacle)
    : undefined;
  const active = motion
    ? [target, obs?.obstacle_id].filter((x): x is string => !!x)
    : f
    ? [f.left_id, f.right_id]
    : pair;
  const points = witness(motion ? obs?.points_world_mm : f?.points);
  const [search, find] = useState("");
  const [expanded, expand] = useState(false);
  const [playing, play] = useState(false);
  const [reduced, reduce] = useState(
    () => matchMedia("(prefers-reduced-motion: reduce)").matches
  );
  const [lost, setLost] = useState(false);
  const stageFocus = useRef<(() => void) | null>(null);
  const locateSelection =
    !lost && active.length > 0 ? () => stageFocus.current?.() : undefined;
  const locateContactPose =
    motion && obs?.first_contact_mm != null && length > 0
      ? () => move(obs.first_contact_mm!)
      : undefined;
  const clock = useRef(0);
  const pose = useRef(travel);
  const pause = () => {
    cancelAnimationFrame(clock.current);
    clock.current = 0;
    play(false);
  };
  function move(v: number) {
    pause();
    pose.current = v;
    position(v);
  }
  function preview(restart = false) {
    if (document.hidden || reduced || lost || !o || !motion || !length) return;
    cancelAnimationFrame(clock.current);
    const start = restart || pose.current >= length ? 0 : pose.current;
    const began = performance.now();
    play(true);
    pose.current = start;
    position(start);
    const tick = (now: number) => {
      if (
        document.hidden ||
        matchMedia("(prefers-reduced-motion: reduce)").matches
      )
        return pause();
      const value = cursor(start, length, now - began);
      pose.current = value;
      position(value);
      if (value >= length) return pause();
      clock.current = requestAnimationFrame(tick);
    };
    clock.current = requestAnimationFrame(tick);
  }
  useLayoutEffect(() => {
    const media = matchMedia("(prefers-reduced-motion: reduce)");
    const preference = () => {
      pause();
      reduce(media.matches);
    };
    const key = (e: KeyboardEvent) => {
      if (e.altKey || e.ctrlKey || e.metaKey || e.isComposing) return;
      if (
        e.key === "Escape" ||
        (e.target instanceof HTMLElement && e.target.tagName === "CANVAS")
      )
        pause();
    };
    const interrupt = (e: Event) => {
      if (!(e.target instanceof Element && e.target.closest(".playback")))
        pause();
    };
    const loss = () => {
      pause();
      setLost(true);
    };
    document.addEventListener("webglcontextlost", loss, true);
    document.addEventListener("pointerdown", interrupt, true);
    document.addEventListener("wheel", pause, true);
    document.addEventListener("keydown", key);
    document.addEventListener("visibilitychange", pause);
    window.addEventListener("blur", pause);
    media.addEventListener("change", preference);
    return () => {
      cancelAnimationFrame(clock.current);
      document.removeEventListener("webglcontextlost", loss, true);
      document.removeEventListener("pointerdown", interrupt, true);
      document.removeEventListener("wheel", pause, true);
      document.removeEventListener("keydown", key);
      document.removeEventListener("visibilitychange", pause);
      window.removeEventListener("blur", pause);
      media.removeEventListener("change", preference);
    };
  }, []);
  useLayoutEffect(() => {
    pause();
  }, [motion, obstacle, finding, hidden, expanded]);
  const resolved = obs && inputs?.resolution?.[obs.obstacle_id];
  const resolution =
    resolved?.rule?.id === obs?.rule_id || (!resolved?.rule && !obs?.rule_id)
      ? resolved
      : undefined;
  const choose = (id: string) => {
    setFinding("");
    setMotion(false);
    const next =
      second && active.length && active[0] !== id ? [active[0], id] : [id];
    setPair(next);
    two(false);
    const fs = matches(r.pairs, next[0], next[1]);
    if (fs.length === 1) setFinding(fs[0].id);
  };
  function show(x: Finding) {
    setMotion(false);
    setFinding(x.id);
    setPair([]);
    two(false);
  }
  function jumpCheck(
    kind: string,
    checkId: string,
    resultId?: string | null,
    obstacleId?: string | null
  ) {
    if (kind === "static") {
      const target = r.pairs.find((p) => p.id === checkId);
      if (target) show(target);
    } else if (resultId) {
      location.hash = inspect(ids, bundle?.id, resultId, "", obstacleId ?? "");
    }
  }
  const jumpCheckRef = useRef(jumpCheck);
  jumpCheckRef.current = jumpCheck;
  const locateRef = useRef(locateSelection);
  locateRef.current = locateSelection;
  const poseRef = useRef(locateContactPose);
  poseRef.current = locateContactPose;
  const handleJumpWorklist = useCallback(
    (it: WorklistPriorityItem) =>
      jumpCheckRef.current(it.kind, it.check_id, it.result_id, it.obstacle_id),
    []
  );
  const handleSelectCheck = useCallback(
    (ref: RelatedCheckRef) =>
      jumpCheckRef.current(
        ref.kind,
        ref.check_id,
        ref.result_id,
        ref.obstacle_id
      ),
    []
  );
  const chooseRef = useRef(choose);
  chooseRef.current = choose;
  const handleSelectOccurrence = useCallback(
    (id: string) => chooseRef.current(id),
    []
  );
  const handleLocateTarget = useCallback(() => locateRef.current?.(), []);
  const handleLocatePose = useCallback(() => poseRef.current?.(), []);
  const accessChecksPanel = useMemo(
    () => <AccessChecks c={c} specs={initial.specs} rules={initial.rules} />,
    [c, initial.specs, initial.rules]
  );
  const findingAdvice = useMemo<{
    key: string;
    locateLabel: string;
    poseLabel?: string;
    hasPose: boolean;
    scope: AdviceScope;
  } | null>(() => {
    if (motion && m && inputs && s) {
      return {
        key: [
          c.identity.id,
          c.p?.role ?? "",
          r.project_id,
          r.model_id,
          r.id,
          m.run_id,
          bundle?.id ?? "",
          m.spec_id,
          m.id,
          obs?.obstacle_id ?? "whole",
        ].join("/"),
        locateLabel: obs ? "Locate obstacle in 3D" : "Locate path in 3D",
        poseLabel:
          obs?.first_contact_mm != null
            ? `Jump to contact pose (${lengthMm(obs.first_contact_mm)})`
            : undefined,
        hasPose: obs?.first_contact_mm != null && length > 0,
        scope: {
          kind: "path",
          projectId: r.project_id,
          modelId: r.model_id,
          revisionId: r.id,
          runId: m.run_id,
          specId: m.spec_id,
          resultId: m.id,
          obstacleId: obs?.obstacle_id,
          bundleId: bundle?.id,
        },
      };
    }
    if (f) {
      return {
        key: [
          c.identity.id,
          c.p?.role ?? "",
          r.project_id,
          r.model_id,
          r.id,
          r.run_id,
          bundle?.id ?? "",
          f.id,
        ].join("/"),
        locateLabel: "Locate pair in 3D",
        hasPose: false,
        scope: {
          kind: "static",
          projectId: r.project_id,
          modelId: r.model_id,
          revisionId: r.id,
          runId: r.run_id,
          findingId: f.id,
          bundleId: bundle?.id,
        },
      };
    }
    return null;
  }, [
    c.identity.id,
    c.p?.role,
    motion,
    m,
    inputs,
    s,
    f,
    r.project_id,
    r.model_id,
    r.id,
    r.run_id,
    bundle?.id,
    obs?.obstacle_id,
    obs?.first_contact_mm,
    length,
  ]);
  const checks = [
    ...r.pairs.map((x) => ({
      id: x.id,
      kind: "static",
      state: x.status,
      severity: x.severity,
      parts: [x.left_id, x.right_id],
      text: x.evaluation?.outcome,
      open: () => show(x),
    })),
    ...rows.map((x) => {
      const detail =
        bundle?.snapshot.motions.find((v) => v.id === x.id) ??
        (x.id === m?.id ? m : undefined);
      const spec = initial.specs.find((v) => v.id === x.spec_id);
      return {
        id: x.id,
        kind: x.kind,
        state: x.outcome,
        severity:
          bundle?.snapshot.checks.find((v) => v.result_id === x.id)?.severity ??
          "unavailable",
        parts: [
          spec?.target_id ?? "",
          ...(detail?.obstacles.map((a) => a.obstacle_id) ?? []),
        ],
        text: x.reason,
        open: () => {
          if (x.id !== m?.id) location.hash = inspect(ids, bundle?.id, x.id);
          else {
            setMotion(true);
            setFinding("");
            setPair([]);
          }
        },
      };
    }),
  ];
  const shown = checks.filter((x) =>
    [
      x.id +
        " " +
        x.kind +
        " " +
        x.state +
        " " +
        x.text +
        " " +
        x.parts.map((a) => label(a) + a).join(),
      x.kind,
      x.severity,
      x.state,
      "",
    ].every(
      (v, i) =>
        !filters[i] ||
        (i === 4
          ? x.parts.includes(filters[i])
          : i
          ? v === filters[i]
          : v.toLowerCase().includes(filters[i].toLowerCase()))
    )
  );
  const valid =
    useMemo(() => assets(r, components), [r, components]) &&
    active.every((id) => components.some((c) => c.id === id));
  const display = useMemo(
    () => ({
      ids: active,
      hidden,
      points,
      overlay: motion ? o : undefined,
      target,
      install: m?.kind === "installation",
      travel,
      length,
    }),
    [active.join(), hidden, points, motion, o, target, m, travel, length]
  );
  const staticCount =
    r.pairs.length + " static " + (r.pairs.length === 1 ? "check" : "checks");
  const scopeSummary = inspectorCheckSummary({
    bundle,
    status: c.status,
    staticPairCount: r.pairs.length,
    staticUnchecked: r.unchecked,
  });
  const single = r.pairs.length === 1 ? r.pairs[0] : null;
  const marks = [
    ...new Set([
      0,
      ...(obs?.contact_interval_mm ??
        (obs?.first_contact_mm != null ? [obs.first_contact_mm] : [])),
      length,
    ]),
  ];
  const href = inspect(
    f ? [...ids, f.id] : ids,
    bundle?.id,
    motion ? m?.id : "",
    !motion && !f ? active[0] : "",
    obs?.obstacle_id
  );
  useLayoutEffect(() => initial.sync(href), [initial, href]);
  return (
    <div className={"inspection grid gap-3" + (expanded ? " wideStage" : "")}>
      <div className="modelHeading">
        <div>
          <h1>
            {r.model} · R{r.number}
          </h1>
          <span>
            {bundle &&
            bundle.revision_id === r.id &&
            bundle.run_id === r.run_id &&
            bundle.project_id === r.project_id &&
            bundle.model_id === r.model_id
              ? resultAge(c.status, bundle)
              : "Result status unavailable"}
          </span>
        </div>
        <button
          className="quiet"
          aria-expanded={expanded}
          onClick={() => expand(!expanded)}
        >
          {expanded ? "Collapse view" : "Expand view"}
        </button>
      </div>
      <div className="dock">
        {!motion && (
          <div className="compactEvidence">
            <b>
              {f ? pairVerdict(f) : single ? findingTitle(single) : staticCount}
            </b>
            {f ? (
              <span>
                {label(f.left_id)} · {label(f.right_id)}
                <br />
                Measured {lengthMm(f.gap)}
                {f.evaluation?.rule &&
                  " · Required " + lengthMm(f.evaluation.rule.minimum_mm)}
              </span>
            ) : (
              <span>
                {single ? (
                  <>
                    {lengthMm(single.gap)} measured
                    {single.evaluation?.rule &&
                      " / " +
                        lengthMm(single.evaluation.rule.minimum_mm) +
                        " required"}
                  </>
                ) : (
                  <>
                    Attention needed ·{" "}
                    {r.pairs.filter((x) => findingTitle(x) !== "Clear").length}
                  </>
                )}{" "}
                · {scopeSummary.dockSummary}
              </span>
            )}
          </div>
        )}
        {motion && m && (
          <div className="compactEvidence">
            <b>
              Overall · {m.kind} · {m.outcome}
            </b>
            {obs && (
              <>
                <strong className="verdict" data-state={obs.outcome}>
                  Selected {obs.role} · {label(obs.obstacle_id)} · {obs.outcome}
                </strong>
                {obs.contact_interval_mm ? (
                  <span>
                    Contact bounds {intervalMm(obs.contact_interval_mm)}
                  </span>
                ) : (
                  <span>Minimum gap {lengthMm(obs.minimum_gap_mm)}</span>
                )}
              </>
            )}
          </div>
        )}
        <section>
          {motion && o && length > 0 && (
            <div className="transport" role="group" aria-label="Path preview">
              {valid &&
                !lost &&
                (m?.kind === "installation" || m?.kind === "removal") && (
                  <>
                    {!reduced ? (
                      <div className="tools playback">
                        <button onClick={() => (playing ? pause() : preview())}>
                          {playing
                            ? "Pause"
                            : travel >= length
                            ? "Replay"
                            : "Play"}
                        </button>
                        <button onClick={() => preview(true)}>Restart</button>
                        <output
                          aria-live="off"
                          aria-label="Illustrative travel"
                        >
                          {previewDistance(travel)}
                        </output>
                      </div>
                    ) : (
                      <p>
                        Reduced motion is on. Use the slider or exact positions.
                      </p>
                    )}
                  </>
                )}
              <label className="seek">
                <span className="sr-only">Travel (mm)</span>
                <span className="travelScale" aria-hidden>
                  {marks.map((t) => (
                    <i key={t} style={{ left: (t / length) * 100 + "%" }} />
                  ))}
                  {obs?.contact_interval_mm?.length === 2 && (
                    <span
                      className="travelBand"
                      style={{
                        left: (obs.contact_interval_mm[0] / length) * 100 + "%",
                        width:
                          Math.max(
                            0,
                            ((obs.contact_interval_mm[1] -
                              obs.contact_interval_mm[0]) /
                              length) *
                              100
                          ) + "%",
                      }}
                    />
                  )}
                </span>
                <input
                  onKeyDown={pause}
                  type="range"
                  min={0}
                  max={length}
                  step="any"
                  value={travel}
                  onChange={(e) => move(+e.target.value)}
                />
              </label>
            </div>
          )}
          {valid ? (
            <Stage
              r={r}
              display={display}
              pick={choose}
              availability={setLost}
              focusRef={stageFocus}
              cache={[
                c.identity.id,
                c.p?.role,
                r.project_id,
                r.id,
                r.digest,
              ].join("/")}
            />
          ) : (
            <p role="alert">
              Geometry unavailable or invalid. Text evidence only.
            </p>
          )}
          {motion && o && length > 0 && (
            <>
              <p>
                Illustrative travel only · green start → purple end · fixed
                orientation · translucent sweep. Results apply to the full path.
              </p>
              <div className="tools">
                <details className="exactTravel">
                  <summary>Exact travel</summary>
                  <label>
                    Pose mm
                    <input
                      key={travel}
                      onFocus={pause}
                      required
                      type="number"
                      min={0}
                      max={length}
                      step="any"
                      defaultValue={travel}
                      onKeyDown={(e) => {
                        if (e.key === "Enter") e.currentTarget.blur();
                      }}
                      onBlur={(e) => {
                        const v = e.target.valueAsNumber;
                        const next = Number.isFinite(v)
                          ? Math.max(0, Math.min(length, v))
                          : travel;
                        e.target.value = String(next);
                        move(next);
                      }}
                    />
                  </label>
                </details>
                {marks.map((t) => (
                  <button key={t} onClick={() => move(t)}>
                    {t === 0 ? "Start" : t === length ? "End" : "Contact"} {t}
                  </button>
                ))}
              </div>
            </>
          )}
          {valid && (
            <p id="cadHints">
              Drag to orbit · right drag to pan · wheel or pinch to zoom ·
              scroll outside canvas. Arrow keys rotate, Shift + arrows pan, +
              and − zoom. +Z up, front from −Y. Focus or isolate occluded
              selections.
            </p>
          )}{" "}
          <div className="tools">
            <button
              onClick={() => {
                setPair([]);
                setFinding("");
                setMotion(false);
                two(false);
              }}
            >
              Clear selection
            </button>
            <button
              disabled={!active.length}
              onClick={() =>
                hide(
                  components.map((x) => x.id).filter((x) => !active.includes(x))
                )
              }
            >
              Isolate
            </button>
            <button
              disabled={!active.length}
              onClick={() => hide([...new Set([...hidden, ...active])])}
            >
              Hide
            </button>
            <button onClick={() => hide([])}>Restore all</button>Hidden{" "}
            {hidden.length}
          </div>
        </section>
        <section aria-live="polite" className="readout">
          {motion && m && inputs && s && (
            <>
              <div
                className="verdictCard"
                data-tone={
                  m.outcome === "clear"
                    ? "clear"
                    : m.outcome === "blocked"
                    ? "blocked"
                    : "warn"
                }
              >
                <div className="aiAdvisoryHead">
                  <h2>
                    Overall check · {m.kind} · {m.outcome}
                  </h2>
                  <span
                    className="statusPill"
                    data-tone={
                      m.outcome === "clear"
                        ? "clear"
                        : m.outcome === "blocked"
                        ? "blocked"
                        : "warn"
                    }
                  >
                    {m.outcome === "clear"
                      ? "✓ Clear"
                      : m.outcome === "blocked"
                      ? "× Blocked"
                      : "! Review"}
                  </span>
                </div>
                {m.reason && (
                  <p role="alert">
                    {m.reason} {m.retryable ? "Retryable" : ""}
                  </p>
                )}
                {obs && (
                  <>
                    <h3 className="verdict" data-state={obs.outcome}>
                      Selected {obs.role} · {label(obs.obstacle_id)} ·{" "}
                      {obs.geometric} · {obs.outcome}
                    </h3>
                    <div className="metricStrip">
                      <div>
                        <span>Start / End gap</span>
                        <strong>
                          {lengthNumber(obs.start_gap_mm)} /{" "}
                          {lengthNumber(obs.end_gap_mm)} mm
                        </strong>
                      </div>
                      <div>
                        <span>Minimum gap</span>
                        <strong>{lengthMm(obs.minimum_gap_mm)}</strong>
                      </div>
                      <div className="metricDiff">
                        <span>Blocked bounds</span>
                        <strong>
                          {obs.contact_interval_mm
                            ? intervalMm(obs.contact_interval_mm)
                            : "None"}
                        </strong>
                      </div>
                    </div>
                  </>
                )}
              </div>
              {obs && (
                <>
                  <p className="stageMetaNote">
                    Minimum{" "}
                    {measurementSummary(
                      obs.minimum_gap_mm,
                      obs.deficit_mm,
                      resolution?.rule?.minimum_mm
                    )}
                  </p>
                  <p className="stageMetaNote">
                    Swept common volume {volume(obs.swept_overlap_mm3)} · not
                    instantaneous
                  </p>
                  <p className="stageMetaNote">
                    First contact travel {lengthMm(obs.first_contact_mm)} ·
                    Bounds {intervalMm(obs.contact_interval_mm)} ·{" "}
                    {obs.contact_method}
                  </p>
                  {obs.contact_interval_mm && obs.geometric === "clash" && (
                    <p className="stageMetaNote">
                      Positive overlap inside contact bounds. Boundaries denote
                      closed occupancy.
                    </p>
                  )}
                  <details>
                    <summary>Applied rule &amp; tolerances</summary>
                    {criterion(resolution?.rule)}
                  </details>
                  <p className="stageMetaNote">
                    {resolution?.basis} · Permitted interface{" "}
                    {obs.permitted_interface ? "yes" : "no"}
                  </p>
                </>
              )}
              {m.obstacles.map((a) => (
                <button
                  key={a.obstacle_id}
                  data-obstacle={a.obstacle_id}
                  aria-pressed={a.obstacle_id === obstacle}
                  onClick={() => select(a.obstacle_id)}
                >
                  {a.role} {label(a.obstacle_id)} · {a.outcome}
                  {m.obstacles.some(
                    (v) =>
                      v.obstacle_id !== a.obstacle_id &&
                      label(v.obstacle_id) === label(a.obstacle_id)
                  ) && <> · {a.obstacle_id}</>}
                </button>
              ))}
              {!o ? (
                <p>
                  Overlay unavailable. Check binding, scope and supported
                  motion.
                </p>
              ) : (
                <>
                  <p>
                    {o.scope} · {o.start.shape} {o.start.dimensions.join(" × ")}{" "}
                    mm {o.start.shape === "cylinder" && "(radius × length)"} ·{" "}
                    {length
                      ? "Stroke " +
                        length +
                        " mm · direction " +
                        o.displacement.map((x) => x / length).join(", ")
                      : "Static pose only. No approach or reachability verified."}
                  </p>
                  <details>
                    <summary>World coordinates &amp; axes</summary>
                    <p>
                      World origin {o.start.origin.join(", ")} →{" "}
                      {o.start.origin
                        .map((x, i) => x + o.displacement[i])
                        .join(", ")}{" "}
                      mm · axes {JSON.stringify(o.start.rotation)}
                    </p>
                  </details>
                </>
              )}
              <details>
                <summary>Motion records &amp; tolerances</summary>
                {obs && (
                  <p>
                    Exact start {obs.start_gap_mm} mm · end {obs.end_gap_mm} mm
                    · min {obs.minimum_gap_mm} mm · deficit{" "}
                    {obs.deficit_mm ?? "unavailable"} mm
                  </p>
                )}
                <p>
                  {inputs.scope} · {s.reference} · {s.frame} · {s.trajectory} ·
                  rotation {s.rotation_degrees}° · contact {inputs.contact_mm}{" "}
                  mm · volume {inputs.volume_mm3} mm³
                </p>
                <p>
                  Motion run {m.run_id} · Result {m.id} · Spec v
                  {inputs.spec.version} {m.spec_id}
                </p>
                <p>Frozen inputs and binding</p>
                {JSON.stringify(inputs.spec.nominal)} ·{" "}
                {JSON.stringify(inputs.binding)}
              </details>
            </>
          )}
          {f && (
            <>
              <div
                className="resultSummary verdictCard"
                data-tone={
                  f.status === "clear"
                    ? "clear"
                    : f.status === "contact" || f.status === "incomplete"
                    ? "warn"
                    : "blocked"
                }
              >
                <div className="aiAdvisoryHead">
                  <h2>{pairVerdict(f)}</h2>
                  <span
                    className="statusPill"
                    data-tone={
                      f.status === "clear"
                        ? "clear"
                        : f.status === "contact" || f.status === "incomplete"
                        ? "warn"
                        : "blocked"
                    }
                  >
                    {f.status === "clear"
                      ? "✓ Clear"
                      : f.status === "clash"
                      ? "× Overlap"
                      : f.status === "clearance"
                      ? "× Shortfall"
                      : "! Review"}
                  </span>
                </div>
                <strong>
                  {label(f.left_id)} · {label(f.right_id)}
                </strong>
                <div className="metricStrip">
                  <div>
                    <span>Measured</span>
                    <strong>{lengthMm(f.gap)}</strong>
                  </div>
                  <div>
                    <span>Required</span>
                    <strong>
                      {f.evaluation?.rule
                        ? lengthMm(f.evaluation.rule.minimum_mm)
                        : "Unavailable"}
                    </strong>
                  </div>
                  <div className="metricDiff">
                    <span>Difference</span>
                    <strong>
                      {f.deficit != null && f.deficit > 0
                        ? "−" + lengthMm(f.deficit)
                        : f.evaluation?.rule &&
                          f.gap > f.evaluation.rule.minimum_mm
                        ? "+" + lengthMm(f.gap - f.evaluation.rule.minimum_mm)
                        : f.evaluation?.rule
                        ? "0 mm"
                        : "Unavailable"}
                    </strong>
                  </div>
                </div>
                <p className="stageMetaNote">
                  {scopeSummary.staticPairNote} ·{" "}
                  {f.evaluation?.outcome ?? "Outcome unavailable"} ·{" "}
                  {f.severity} severity
                </p>
              </div>
            </>
          )}
          {!motion && !f && pair.length === 0 && (
            <>
              <h2>Check results</h2>
              <p>
                {scopeSummary.staticOverviewNote}. Select a result to inspect
                its measured and required gap.
              </p>
              {r.pairs
                .slice()
                .sort(
                  (x, y) =>
                    Number(x.status === "clear") - Number(y.status === "clear")
                )
                .slice(0, 3)
                .map((x) => (
                  <button
                    className="quickCheck"
                    key={x.id}
                    onClick={() => show(x)}
                  >
                    <span>
                      {label(x.left_id)} · {label(x.right_id)}
                    </span>
                    <strong data-outcome={x.status}>{findingTitle(x)}</strong>
                    <span>
                      Measured gap {lengthMm(x.gap)}
                      {x.evaluation?.rule &&
                        " · Required gap " +
                          lengthMm(x.evaluation.rule.minimum_mm)}
                    </span>
                  </button>
                ))}
            </>
          )}

          {!motion && !f && pair.length > 0 && (
            <h2>
              {pair.length === 2
                ? matches(r.pairs, pair[0], pair[1]).length
                  ? "Choose a matching check"
                  : "No evaluation for this pair"
                : "Select a solid or check"}
            </h2>
          )}
          {obs && (
            <>
              <Precision
                label="swept common volume"
                value={obs.swept_overlap_mm3}
                expanded
              />
              {(String(obs.start_gap_mm) !== lengthNumber(obs.start_gap_mm) ||
                String(obs.end_gap_mm) !== lengthNumber(obs.end_gap_mm) ||
                String(obs.minimum_gap_mm) !==
                  lengthNumber(obs.minimum_gap_mm) ||
                (obs.first_contact_mm != null &&
                  String(obs.first_contact_mm) !==
                    lengthNumber(obs.first_contact_mm))) && (
                <details className="precision" open>
                  <summary>Exact path clearances</summary>
                  <span>
                    Start {obs.start_gap_mm} mm · End {obs.end_gap_mm} mm ·
                    Minimum {obs.minimum_gap_mm} mm
                    {obs.first_contact_mm != null
                      ? ` · First contact travel ${obs.first_contact_mm} mm`
                      : ""}
                  </span>
                </details>
              )}
            </>
          )}
          {c.write && (
            <div className="stageActionRow">
              <a
                className="editDesign correctionCta"
                href={link(ids.slice(0, 2))}
              >
                Upload a correction
              </a>
            </div>
          )}

          {(obs || f || active.length > 0) && (
            <details
              key={f?.id ?? obs?.obstacle_id ?? active.join()}
              className="technical"
            >
              <summary>Part IDs, witnesses &amp; check details</summary>
              {f && <Static f={f} />}{" "}
              {active.map((id, i) => (
                <p key={i}>
                  {i ? "Orange B" : "Blue A"} · {label(id)} · {id}{" "}
                  {hidden.includes(id) && "(hidden)"}
                </p>
              ))}
              {(obs || f) && (
                <p>
                  {points
                    ? "Magenta witnesses · world mm " +
                      points.map((x) => x.join(", ")).join(" → ")
                    : "Witness unavailable"}
                </p>
              )}
            </details>
          )}
          {findingAdvice && (
            <FindingAdvice
              key={findingAdvice.key}
              c={c}
              revisionNumber={r.number}
              onLocateTarget={valid ? handleLocateTarget : undefined}
              locateLabel={findingAdvice.locateLabel}
              onLocatePose={
                findingAdvice.hasPose ? handleLocatePose : undefined
              }
              poseLabel={findingAdvice.poseLabel}
              scope={findingAdvice.scope}
              onSelectCheck={handleSelectCheck}
            />
          )}
          <p>Only the evaluated scope applies. No fabrication approval.</p>
        </section>
      </div>
      <div className="tools viewActions">
        <h2>CAD inspection</h2>
        <a href={link(f ? [...ids, f.id] : ids, bundle?.id)}>
          Return to workspace
        </a>
        <a href={href}>Open selected evidence link</a>
        <a href={review(ids, bundle?.id)}>Compare and review</a>
        {history.state?.fromReview && (
          <button onClick={() => history.back()}>Return to comparison</button>
        )}
        {bundle && <a href={inspect(ids)}>All revision evaluations</a>}
      </div>
      <details className="versionData">
        <summary>Versions &amp; technical details</summary>
        <label>
          Search designs
          <input
            type="search"
            value={search}
            onChange={(event) => find(event.target.value)}
          />
        </label>
        <div className="versionChoices">
          {c.rows
            .filter((row) =>
              (row.model + " " + row.filename + " " + row.id)
                .toLowerCase()
                .includes(search.toLowerCase())
            )
            .map((row) => (
              <button
                key={row.id}
                className="quiet"
                onClick={() =>
                  c.act(async () => {
                    const status = await c.get(
                      "/api/projects/{project}/revisions/{key}/validation",
                      { project: r.project_id, key: row.id }
                    );
                    const b = exactEvaluation(status, row);
                    if (c.active())
                      location.hash = b
                        ? inspect(
                            [r.project_id, row.model_id, row.id, b.run_id],
                            b.id
                          )
                        : link([r.project_id, row.model_id, row.id]);
                  }, "Loading model…")
                }
              >
                {row.model} · R{row.number} · {row.filename}
                {c.rows.some(
                  (other) =>
                    other.id !== row.id &&
                    other.model === row.model &&
                    other.number === row.number &&
                    other.filename === row.filename
                ) && <> · {row.id}</>}
              </button>
            ))}
        </div>
        {bundle ? (
          <p>
            Validation bundle {bundle.seq} · {utc(bundle.created)}
          </p>
        ) : (
          <p>Independent runs · currentness unverified</p>
        )}
        {r.project} · {r.filename} · Static snapshot: {r.review_state} (see
        Compare and review for bundle decisions) · Bundle{" "}
        {bundle?.id ?? "Not selected"} · Static run {r.run_id} · Revision {r.id}
      </details>
      <div className="dock">
        <section>
          <h2>Parts · Occurrences</h2>
          <p>
            An occurrence is one specific instance of a part in your design.
          </p>
          <label>
            <input
              type="checkbox"
              checked={second}
              disabled={!active.length}
              onChange={(e) => two(e.target.checked)}
            />{" "}
            Pick second solid for static pair
          </label>
          {components.map((x) => (
            <div key={x.id}>
              <button
                data-part={x.id}
                aria-pressed={active.includes(x.id)}
                onClick={() => choose(x.id)}
              >
                {x.label} · Solid {x.trace?.solid_index ?? "?"}/
                {x.trace?.solid_count ?? "?"}{" "}
                {components.some(
                  (other) => other.id !== x.id && other.label === x.label
                ) && <> · {x.id}</>}{" "}
                {hidden.includes(x.id) && "hidden"}
              </button>
              {active.includes(x.id) && (
                <details>
                  <summary>
                    Placement · {x.trace?.identity ?? "unknown"} ·{" "}
                    {x.classification}
                  </summary>
                  {x.trace?.path
                    ?.map(
                      (n) => n?.instance_name || n?.product_name || n?.instance
                    )
                    .join(" / ") || "Anonymous"}{" "}
                  · {x.id} · Centre {x.center.join(", ")} mm · size{" "}
                  {x.size.join(", ")} mm · source {x.source_unit} ·{" "}
                  {JSON.stringify(x.trace)}
                </details>
              )}
            </div>
          ))}
          {active.length === 2 &&
            matches(r.pairs, active[0], active[1]).map((x) => (
              <button key={x.id} onClick={() => show(x)}>
                Static pair · {x.id}
              </button>
            ))}
        </section>
        <section>
          <h2>
            Checks · {shown.length} of {checks.length}
          </h2>
          {!bundle && (
            <p>
              Revision summaries include targets. Select a motion to include its
              measured obstacles in the filter.
            </p>
          )}
          <div className="grid gap-2 sm:grid-cols-2">
            {["Search", "Type", "Severity", "Status", "Occurrence"].map(
              (name, i) => {
                const props = {
                  value: filters[i],
                  onChange: (e: { target: { value: string } }) =>
                    filter(
                      filters.map((v, j) => (j === i ? e.target.value : v))
                    ),
                };
                return (
                  <label key={name}>
                    {name}
                    {i ? (
                      <select aria-label={name} {...props}>
                        <option value="">All</option>
                        {i === 4
                          ? components.map((x) => (
                              <option key={x.id} value={x.id}>
                                {x.label} {x.id}
                              </option>
                            ))
                          : [
                              ...new Set(
                                checks.map(
                                  (x) => [x.kind, x.severity, x.state][i - 1]
                                )
                              ),
                            ].map((v) => <option key={v}>{v}</option>)}
                      </select>
                    ) : (
                      <input aria-label={name} {...props} />
                    )}
                  </label>
                );
              }
            )}
          </div>
          <button onClick={() => filter(["", "", "", "", ""])}>
            Reset filters
          </button>
          {!shown.length && <p>No matching checks</p>}
          {shown.map((x) => (
            <button
              data-check={x.id}
              key={x.id}
              aria-pressed={x.id === (motion ? m?.id : finding)}
              onClick={x.open}
            >
              {x.kind} {x.parts.filter(Boolean).map(label).join(" / ")} ·{" "}
              {x.state} · {x.severity} · {x.id}
            </button>
          ))}
          <p>{scopeSummary.checksHeadingSummary}</p>
          <p>{scopeSummary.secondaryScopeNote}</p>
          {scopeSummary.bundleChecks.map((x, i) => (
            <p key={i}>
              {x.kindLabel} · {x.required ? "required" : "optional"} ·{" "}
              {x.stateLabel}
              {x.reason ? ` · ${x.reason}` : ""}
            </p>
          ))}
        </section>
      </div>
      <WorklistPanel
        c={c}
        projectId={r.project_id}
        revisionId={r.id}
        runId={bundle?.run_id ?? r.run_id}
        bundleId={bundle?.id}
        onJumpToItem={handleJumpWorklist}
      />
      {accessChecksPanel}
      <BomQuantitiesPanel
        c={c}
        projectId={r.project_id}
        revisionId={r.id}
        onSelectOccurrence={handleSelectOccurrence}
      />
    </div>
  );
}
