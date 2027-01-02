import {
  checkKindLabel,
  countLabel,
  resultAge,
  reviewStatusLabel,
  reviewSummaryText,
} from "./designScope";
import { Precision } from "./Precision";
import { gapSummaryMm, intervalMm, lengthMm, utc, volume } from "./values";
import { criteriaChangeLabel, pathRouteChangeLabel } from "./recommendLogic";
import { useLayoutEffect, useState, useRef, type ReactNode } from "react";
import type { Controls } from "./workspace";
import type {
  Bundle,
  Evidence,
  Finding,
  PathEvidence,
  ReviewEvent,
  Revision,
  Submission,
} from "./wire";
import type { Frozen } from "./inspection";
import { inspect, link, review } from "./routes";
import {
  approvable,
  current,
  designated,
  earlier,
  labels,
  signed,
  comparisonMarginDisplay,
  validReason,
  type Choice,
} from "./reviewCore";
import { download, type ReviewData } from "./reviewData";
import { Problem } from "./api";
import { ReviewIntelligencePanel } from "./ReviewIntelligencePanel";
import { ReviewDrawingPanel } from "./ReviewDrawingPanel";
import { BomQuantitiesPanel } from "./BomQuantitiesPanel";
import { AlternativesPanel } from "./AlternativesPanel";
import "./review.css";

type Props = { c: Controls; r: Revision; b?: Bundle; data: ReviewData };
type Scope = { s: Evidence; b?: Bundle };
function time(s: string) {
  return (
    <time dateTime={s} title={s}>
      {utc(s)}
      {s !== new Date(s).toISOString() && <small> · {s}</small>}
    </time>
  );
}
// The marker lives only as long as the authenticated inspection round trip.
let origin:
  | { hash: string; key: string; expanded: boolean; y: number; nonce: string }
  | undefined;
export function forgetOrigin() {
  origin = undefined;
}
function identityOf(a: HTMLAnchorElement) {
  return JSON.stringify([
    a.closest("section")?.className,
    a.closest("tr")?.dataset.row,
    a.closest("td")?.cellIndex,
    a.hash,
  ]);
}
const mm = (n?: number | null) => (n == null ? "Unavailable" : n + " mm");
const ids = (s: Evidence) => [s.project_id, s.model_id, s.id, s.run_id];
function Open({
  href,
  className,
  children,
}: {
  href: string;
  className?: string;
  children: ReactNode;
}) {
  return (
    <a
      className={className}
      href={href}
      onClick={(e) => {
        if (!e.ctrlKey && !e.metaKey && !e.shiftKey && !e.altKey) {
          e.preventDefault();
          const nonce = crypto.randomUUID();
          origin = {
            hash: location.hash,
            key: identityOf(e.currentTarget),
            expanded: !!e.currentTarget
              .closest("td")
              ?.querySelector(".identities[open]"),
            y: scrollY,
            nonce,
          };
          history.replaceState({ nonce }, "");
          location.hash = href;
          history.replaceState({ fromReview: true }, "", href);
        }
      }}
    >
      {children}
    </a>
  );
}
function GapSummary({ scope: { s }, f }: { scope: Scope; f?: Finding }) {
  if (!f) return <>Unavailable</>;
  const rule = f.evaluation?.rule;
  const balance = comparisonMarginDisplay(f.gap, rule?.minimum_mm, f.deficit);
  return (
    <div
      className="gapValue"
      data-extended={
        [f.gap, rule?.minimum_mm, balance?.text.split(" ")[0]].some(
          (value) => value != null && String(value).length > 7
        ) || undefined
      }
    >
      <strong>{gapSummaryMm(f.gap)}</strong>
      <span>
        R{s.number} · {f.status}
      </span>
      {rule && (
        <>
          <span>
            Min. {lengthMm(rule.minimum_mm)} · v{rule.version}
          </span>
          {balance && <span className={balance.kind}>{balance.text}</span>}
        </>
      )}
    </div>
  );
}
function FindingView({ scope, f }: { scope: Scope; f?: Finding }) {
  if (!f) return <>Unavailable</>;
  const { s, b } = scope,
    rule = f.evaluation?.rule;
  return (
    <>
      <GapSummary scope={scope} f={f} />
      <Open href={inspect([...ids(s), f.id], b?.id)}>Inspect finding</Open>
      <p>
        {f.status} · {f.severity} · {f.evaluation?.geometric} ·{" "}
        {f.evaluation?.outcome}
      </p>
      <p>
        Gap {lengthMm(f.gap)} · deficit {lengthMm(f.deficit)} · common volume{" "}
        {volume(f.overlap)}
      </p>
      <Precision label="common volume" value={f.overlap} />
      {rule ? (
        <p>
          Minimum {lengthMm(rule.minimum_mm)}{" "}
          {f.gap > rule.minimum_mm &&
            "· spare " + lengthMm(f.gap - rule.minimum_mm) + " (derived)"}{" "}
          · {rule.reference} · v{rule.version} · tolerance{" "}
          <span className="toleranceValue">{mm(rule.tolerance_mm)}</span>
        </p>
      ) : (
        <p>Effective rule unavailable</p>
      )}
      <p>
        {f.evaluation?.basis} · contact tolerance{" "}
        <span className="toleranceValue">
          {mm(f.evaluation?.contact_tolerance_mm)}
        </span>
      </p>
      {[f.left_id, f.right_id].map((id, index) => (
        <p key={id}>
          <Open href={inspect(ids(s), b?.id, "", id)}>
            Occurrence {index === 0 ? "A" : "B"}
          </Open>
        </p>
      ))}
      <details className="identities">
        <summary>Identifiers &amp; exact values</summary>
        <p>Exact gap · {f.gap} mm</p>
        {f.deficit != null && <p>Exact deficit · {f.deficit} mm</p>}
        <p>Finding · {f.id}</p>
        <p>Run · {s.run_id}</p>
        <p>Occurrence A · {f.left_id}</p>
        <p>Occurrence B · {f.right_id}</p>
        {rule && <p>Rule · {rule.id}</p>}
      </details>
    </>
  );
}
function Motion({ scope, m }: { scope: Scope; m?: PathEvidence }) {
  if (!m) return <>Unavailable</>;
  const { s, b } = scope,
    i = m.inputs as Frozen;
  return (
    <>
      <Open href={inspect(ids(s), b?.id, m.id)}>
        Inspect {m.kind} {m.id}
      </Open>
      <p>
        {m.outcome} · {m.reason} · motion run {m.run_id}
      </p>
      <p>
        Spec {m.spec_id} v{i.spec.version} · {i.spec.nominal.reference} ·{" "}
        {String(m.inputs.engine)} · contact tolerance {mm(i.contact_mm)}
      </p>
      <details>
        <summary>Normalized inputs and binding</summary>
        {JSON.stringify(i.spec.normalized)} {JSON.stringify(i.binding)}
      </details>
      {!m.obstacles.length && <p>No measured obstacles available</p>}
      {m.obstacles.map((o) => {
        const a = i.resolution[o.obstacle_id],
          rule = a?.rule;
        return (
          <article key={o.obstacle_id}>
            <Open href={inspect(ids(s), b?.id, m.id, "", o.obstacle_id)}>
              Inspect {o.role} {o.obstacle_id}
            </Open>
            <p>
              {o.outcome} · {o.geometric} · start {lengthMm(o.start_gap_mm)} ·
              end {lengthMm(o.end_gap_mm)}
            </p>
            <p>
              Minimum gap {lengthMm(o.minimum_gap_mm)} · deficit{" "}
              {lengthMm(o.deficit_mm)} · swept common volume{" "}
              {volume(o.swept_overlap_mm3)}
            </p>
            <p>
              First contact travel {lengthMm(o.first_contact_mm)} · bounds{" "}
              {o.contact_interval_mm
                ? intervalMm(o.contact_interval_mm)
                : "Unavailable"}{" "}
              · {o.contact_method}
            </p>
            <Precision
              label="swept common volume"
              value={o.swept_overlap_mm3}
            />
            <details className="identities">
              <summary>Exact obstacle measurements</summary>
              <p>
                Start {o.start_gap_mm} mm · End {o.end_gap_mm} mm · Minimum{" "}
                {o.minimum_gap_mm} mm
                {o.deficit_mm != null ? ` · Deficit ${o.deficit_mm} mm` : ""}
              </p>
            </details>
            {o.geometric === "clash" && o.contact_interval_mm && (
              <p>
                Positive overlap inside the contact bounds. Volume covers the
                whole sweep.
              </p>
            )}
            <p>
              {rule
                ? rule.reference +
                  " v" +
                  rule.version +
                  " · " +
                  rule.id +
                  " · margin " +
                  lengthMm(rule.minimum_mm) +
                  " · tolerance " +
                  mm(rule.tolerance_mm)
                : "Rule unavailable"}{" "}
              · {a?.basis}
            </p>
          </article>
        );
      })}
    </>
  );
}
function identity({ s, b }: Scope) {
  return (
    <>
      <p>
        {s.project} / {s.model} · R{s.number} · {s.filename}
      </p>
      <p>
        Revision {s.id} · parent {s.parent_id ?? "Initial"} · {time(s.created)}
      </p>
      <p>
        SHA-256 {s.digest} · {s.engine} · {s.units}
      </p>
      <p>
        Static run {s.run_id} · rule {s.rule_id} v{s.rule_version}
      </p>
      {b && (
        <>
          <p>
            Bundle {b.id} · {time(b.created)} · configuration {b.configuration}
          </p>
          <p>
            Static evaluation{" "}
            {b.snapshot.evaluated_at
              ? time(b.snapshot.evaluated_at)
              : "time unavailable"}{" "}
            / mapping version {b.snapshot.mapping_version} ·{" "}
            {countLabel(b.snapshot.checks.length, "requested check")} · not
            requested{" "}
            {b.snapshot.not_requested.map(checkKindLabel).join(", ") || "none"}
          </p>
        </>
      )}
      <Open href={inspect(ids(s), b?.id)}>Inspect in 3D</Open>
    </>
  );
}
function Compare({ c, r, b, data: d }: Props) {
  const { selected, choices, comparison: x, difference: y, route } = d;
  const [target, set] = useState(selected);
  const [base, choose] = useState(route.base);
  const old = d.prior?.snapshot.static ?? d.previous;
  const prev = old ? { s: old, b: d.prior } : undefined,
    now = { s: b?.snapshot.static ?? r, b };
  function option(t: Choice) {
    return (
      <option key={t.id} value={t.id}>
        R{t.number} · {t.bundle ? "Bundle" : "Static"} {t.id.slice(0, 8)} ·{" "}
        {utc(t.time)}
      </option>
    );
  }
  const category = choices.filter((v) => earlier(v, target));
  const go = (t: Choice, id = "", filter = "") =>
    review([...c.ids.slice(0, 2), t.key, t.run], t.bundle, id, filter);
  type Row = {
    id: string;
    label: string;
    before: ReactNode;
    after: ReactNode;
    detail: ReactNode;
    summary?: ReactNode;
  };
  const rows: Row[] = [];
  function summary(
    left: Scope,
    right: Scope,
    earlierId: unknown,
    laterId?: unknown
  ) {
    return (
      <div className="pairedFacts">
        {[left, right].map((scope, i) => (
          <div className="compactSide" key={i}>
            <span className="sideLabel">{i ? "After" : "Before"}</span>
            <GapSummary
              scope={scope}
              f={scope.s.pairs.find(
                (item) => item.id === (i ? laterId : earlierId)
              )}
            />
          </div>
        ))}
      </div>
    );
  }
  function pair(scope: Scope, id: unknown) {
    return (
      <FindingView scope={scope} f={scope.s.pairs.find((z) => z.id === id)} />
    );
  }
  function path(scope: Scope, id: unknown) {
    return (
      <Motion
        scope={scope}
        m={scope.b?.snapshot.motions.find((z) => z.id === id)}
      />
    );
  }
  if (prev) {
    for (const row of x?.rows ?? []) {
      const match = "before" in row ? row : null;
      rows.push({
        id: row.after,
        label: row.change,
        before: pair(prev, match?.before),
        summary: summary(prev, now, match?.before, row.after),
        after: pair(now, row.after),
        detail: match ? (
          <>
            <span className="delta">Gap change {signed(match.delta)}</span>
            <span className="basis">
              Match ·{" "}
              {match.provenance?.length
                ? Array.from(new Set(match.provenance)).map((text, i) => {
                    const count = match.provenance!.filter(
                      (x) => x === text
                    ).length;
                    return (
                      <span
                        key={text}
                        className={
                          text.toLowerCase().includes("provisional")
                            ? "historical"
                            : undefined
                        }
                      >
                        {i > 0 ? " / " : ""}
                        {text}
                        {count > 1 ? " × " + count : ""}
                      </span>
                    );
                  })
                : "Unavailable"}
            </span>
            <span className="basis">
              Criteria ·{" "}
              {match.criteria_changed == null
                ? "Unavailable"
                : match.criteria_changed
                ? "Changed"
                : "Unchanged"}
            </span>
            <span className="basis">
              Mapping events ·{" "}
              {match.mapping_events == null
                ? "Unavailable"
                : match.mapping_events.join(", ") || "none"}
            </span>
          </>
        ) : (
          "No verified match"
        ),
      });
    }
    for (const id of x?.unmatched_before ?? [])
      rows.push({
        id,
        label: "Unmatched",
        before: pair(prev, id),
        summary: summary(prev, now, id),
        after: "Unavailable",
        detail: "No matched target",
      });
    for (const row of y?.paths ?? []) {
      const motionKind =
        now.b?.snapshot.motions.find((z) => z.id === row.after)?.kind ??
        prev.b?.snapshot.motions.find((z) => z.id === row.before)?.kind;
      rows.push({
        id: String(row.after),
        label: String(row.change),
        before: path(prev, row.before),
        after: path(now, row.after),
        detail: (
          <>
            <span className="delta">{signed(row.delta)}</span>
            <span className="basis">
              {pathRouteChangeLabel(
                motionKind,
                typeof row.route_changed === "boolean"
                  ? row.route_changed
                  : undefined
              )}
            </span>
            <span className="basis">
              {criteriaChangeLabel(
                typeof row.criteria_changed === "boolean"
                  ? row.criteria_changed
                  : undefined
              )}
            </span>
            {row.binding != null && (
              <details className="identities">
                <summary>Target binding details</summary>
                <p>
                  Exact delta{" "}
                  {typeof row.delta === "number"
                    ? `${row.delta > 0 ? "+" : ""}${row.delta} mm`
                    : "unavailable"}{" "}
                  · {JSON.stringify(row.binding)}
                </p>
              </details>
            )}
          </>
        ),
      });
    }
    for (const id of y?.unmatched_paths ?? [])
      rows.push({
        id,
        label: "Unmatched",
        before: path(prev, id),
        after: "Unavailable",
        detail: "Earlier motion only",
      });
  }
  const shown = rows.filter((z) => !route.filter || route.filter === z.label);
  return (
    <section className="comparison">
      <h2 tabIndex={-1}>Compare evaluations</h2>
      <div role="status" className="returnNote" />
      <div className="reviewCompareSelectors">
        <label>
          Target evaluation
          <select
            aria-label="Target evaluation"
            value={target.id}
            onChange={(e) => {
              set(choices.find((t) => t.id === e.target.value)!);
              choose("");
            }}
          >
            {choices.map(option)}
          </select>
        </label>
        <label>
          Baseline evaluation
          <select
            aria-label="Baseline evaluation"
            value={base}
            onChange={(e) => choose(e.target.value)}
          >
            <option value="">No comparison</option>
            {category.map(option)}
          </select>
        </label>
      </div>
      {!category.length && <p>No earlier evaluation of this type.</p>}
      <div className="g03Controls">
        <a className="secondaryLink" href={go(target, base)}>
          Open selected scope
        </a>
        <span className="g03MetaText">
          {target.bundle ? "Bundle comparison" : "Static comparison"} ·{" "}
          {category.length} earlier option{category.length === 1 ? "" : "s"}
        </span>
      </div>
      <details className="recordReferences">
        <summary>Selected scope IDs &amp; configuration</summary>
        {[target, choices.find((v) => v.id === base)].map(
          (t) =>
            t && (
              <p key={t.id}>
                R{t.number} {t.key} · parent{" "}
                {c.rows.find((z) => z.id === t.key)?.parent_id ?? "initial"} ·{" "}
                {time(t.time)} · run {t.run} ·{" "}
                {t.bundle ? "bundle " + t.bundle : "static only"} ·
                configuration {t.configuration ?? "unavailable"}
              </p>
            )
        )}
      </details>
      {(target.id !== selected.id || base !== route.base) && (
        <p role="status">
          Selection not applied. Decisions and exports still refer to the open
          target {selected.id}.
        </p>
      )}
      {prev && (
        <>
          <h3>Applied comparison</h3>
          <div className="columns">
            <div>
              <h3>Baseline</h3>
              {identity(prev)}
            </div>
            <div>
              <h3>Target</h3>
              {identity(now)}
            </div>
          </div>
          {y && (
            <p>
              Geometry: {y.geometry_changed ? "changed" : "unchanged"} ·
              Classification:{" "}
              {y.classification_changed ? "changed" : "unchanged"} · Scope:{" "}
              {y.scope_changed ? "changed" : "unchanged"} · CAD engine:{" "}
              {y.engine_changed ? "changed" : "unchanged"} · mapping versions{" "}
              {d.prior?.snapshot.mapping_version} →{" "}
              {b?.snapshot.mapping_version}
            </p>
          )}
          <p>
            {x?.method ?? String(y?.static.change ?? "Unavailable")} ·
            Provisional matches may pair different parts. Confirm the parts and
            the rules before treating a change as a design correction.
          </p>
          <label>
            Change filter
            <select
              aria-label="Change filter"
              value={route.filter}
              onChange={(e) =>
                (location.hash = go(selected, route.base, e.target.value))
              }
            >
              <option value="">All</option>
              {Array.from(new Set(rows.map((v) => v.label))).map((v) => (
                <option key={v}>{v}</option>
              ))}
            </select>
          </label>
          <p>
            {shown.length} of {countLabel(rows.length, "comparison row")} ·
            signed gap change in mm
          </p>
          {!shown.length && (
            <p>
              No matching changes.{" "}
              <a href={go(selected, route.base)}>Reset filter</a>
            </p>
          )}
          <div className="scroll">
            <table>
              <thead>
                <tr>
                  <th>Server change</th>
                  <th>Before</th>
                  <th>After</th>
                </tr>
              </thead>
              <tbody>
                {shown.map((z) => (
                  <tr key={z.id} data-row={z.id}>
                    <th scope="row">
                      {z.label}
                      <p>{z.detail}</p>
                      {z.summary}
                    </th>
                    <td>
                      <span className="sideLabel">
                        Before
                        {z.summary && (
                          <span className="detailsNote"> details</span>
                        )}
                      </span>
                      {z.before}
                    </td>
                    <td>
                      <span className="sideLabel">
                        After
                        {z.summary && (
                          <span className="detailsNote"> details</span>
                        )}
                      </span>
                      {z.after}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
    </section>
  );
}
function References({
  title,
  rows,
}: {
  title: string;
  rows: [string, string][];
}) {
  return (
    <details className="recordReferences">
      <summary>{title}</summary>
      <dl>
        {rows.map(([label, value]) => (
          <div key={label}>
            <dt>{label}</dt>
            <dd>{value}</dd>
          </div>
        ))}
      </dl>
    </details>
  );
}
function History({ events }: { events: ReviewEvent[] }) {
  return (
    <section className="decisions">
      <h2>Bundle decisions</h2>
      {!events.length && <p>Pending review</p>}
      {events.map((x) => (
        <article key={x.id}>
          <h3>
            v{x.version} · {x.decision} ·{" "}
            {x.version === events.length
              ? "Latest for this bundle"
              : "Historical decision"}
          </h3>
          <time dateTime={x.created}>{utc(x.created)}</time>
          <p>{x.reason}</p>
          <References
            title={"Reviewer and decision IDs · v" + x.version}
            rows={[
              ["Actor", x.actor],
              ["Designation", x.designation],
              ["Decision", x.id],
              ["Predecessor", x.previous ?? "none"],
              ["Source timestamp", x.created],
            ]}
          />
        </article>
      ))}
    </section>
  );
}
function Decision({ c, data: d, b }: Props & { b: Bundle }) {
  const [decision, select] =
      useState<Submission["decision"]>("request_changes"),
    [reason, set] = useState("");
  const dialog = useRef<HTMLDialogElement>(null),
    trigger = useRef<HTMLButtonElement>(null);
  const last = d.decisions.at(-1);
  const ready = current(b, c.status),
    pass = approvable(b, c.status);
  const scope = designated(c.model, c.identity.id, d.designations, d.events);
  const can = c.p?.role === "reviewer" && scope && ready;
  const blockers = b.snapshot.checks.filter((x) => x.state !== "passed");
  function confirm() {
    dialog.current?.close();
    c.act(async () => {
      try {
        const row = await c.send(
          "POST /api/projects/{project}/bundles/{bundle}/decisions",
          {
            decision,
            reason: reason.trim(),
            previous: last?.id ?? null,
            request_key: crypto.randomUUID(),
          },
          { ...c.context, bundle: b.id }
        );
        if (
          row.bundle_id !== b.id ||
          row.actor !== c.identity.id ||
          row.version !== (last?.version ?? 0) + 1 ||
          row.decision !== decision
        )
          throw new Problem(502);
        return "Decision recorded v" + row.version;
      } catch (e) {
        const code = e instanceof Problem ? e.status : 0;
        return code === 409
          ? "Conflict. Evidence or decision changed. Check history and reconfirm."
          : code === 403
          ? "Access or designation changed. Check current scope."
          : code === 422
          ? "Invalid decision. Check reason."
          : "Result unconfirmed. Verify refreshed decision history before any new submission.";
      }
    }, "Recording decision…");
  }
  return (
    <section className="readiness">
      <h2>Review readiness</h2>
      <p>
        R{b.snapshot.static.number} / bundle {b.id}
      </p>
      <p>
        {resultAge(c.status, b)} ·{" "}
        {pass ? "Checks allow scoped approval" : "Approval blocked"} ·{" "}
        {last?.decision ?? "pending"} · No fabrication release
      </p>
      {b.retryable && <p>Retryable computation</p>}
      {!b.snapshot.checks.length && <p>No requested checks</p>}
      {blockers.map((x) => (
        <p key={x.subject}>
          <a
            href="#evidence"
            onClick={(e) => {
              e.preventDefault();
              document.getElementById(x.subject)?.focus();
            }}
          >
            {x.kind} · {x.state} · {x.reason ?? x.subject}
          </a>
        </p>
      ))}
      <p>
        {scope
          ? "Model designation " + scope.id
          : "No applicable reviewer designation for this account"}
        . Application designation does not certify external qualifications.
      </p>
      {!ready && (
        <a href={link(c.ids.slice(0, 3))}>Check current validation history</a>
      )}
      {can && (
        <>
          <label>
            Disposition
            <select
              aria-label="Disposition"
              value={decision}
              onChange={(e) => select(e.target.value as Submission["decision"])}
            >
              {Object.entries(labels).map(([v, l]) => (
                <option key={v} value={v} disabled={v === "approve" && !pass}>
                  {l}
                </option>
              ))}
            </select>
          </label>
          <label>
            Decision reason
            <textarea
              required
              maxLength={500}
              value={reason}
              onChange={(e) => set(e.target.value)}
            />
          </label>
          <button
            ref={trigger}
            disabled={!validReason(reason) || (decision === "approve" && !pass)}
            onClick={() => dialog.current?.showModal()}
          >
            Review decision
          </button>
          <dialog
            ref={dialog}
            aria-labelledby="confirmTitle"
            onClose={() => trigger.current?.focus()}
          >
            <h2 id="confirmTitle">Confirm {labels[decision]}</h2>
            <div
              className="confirmationBody"
              tabIndex={0}
              role="region"
              aria-label="Decision details"
            >
              <p>
                <strong>
                  Model {b.snapshot.static.model} · R{b.snapshot.static.number}
                </strong>
              </p>
              <p>
                Scope:{" "}
                {b.snapshot.checks
                  .map((x) => x.kind + " (" + x.state + ")")
                  .join(", ") || "empty"}{" "}
                · {countLabel(b.snapshot.checks.length, "requested check")}
              </p>
              <p className="decisionReason">
                <strong>Reason</strong> {reason}
              </p>
              {blockers.map((x) => (
                <p key={x.subject}>
                  {x.kind} {x.state} {x.reason ?? x.subject}
                </p>
              ))}
              <p>Bundle {b.id}</p>
              <p>
                Revision {b.revision_id} · run {b.run_id} · predecessor{" "}
                {last?.id ?? "none"}
              </p>
            </div>
            <div className="decisionActions">
              <button
                ref={(node) => {
                  if (node) node.autofocus = true;
                }}
                onClick={() => dialog.current?.close()}
              >
                Cancel
              </button>
              <button onClick={confirm}>Confirm decision</button>
            </div>
          </dialog>
        </>
      )}
    </section>
  );
}
function Exports({ c, data: d, b }: Props & { b: Bundle }) {
  const [v, set] = useState(d.decisions.length);
  const selected = d.decisions.find((x) => x.version === v);
  return (
    <section className="exports">
      <h2>Report and evidence</h2>
      <p>
        <strong>
          {b.snapshot.static.model} · R{b.snapshot.static.number}
        </strong>
      </p>
      <References
        title="Report identifiers"
        rows={[
          ["Project", b.project_id],
          ["Model", b.model_id],
          ["Revision", b.revision_id],
          ["Bundle", b.id],
          ["Static run", b.run_id],
        ]}
      />
      {c.p?.role === "viewer" ? (
        <p>Export unavailable for viewers.</p>
      ) : (
        <>
          <p className={v !== d.decisions.length ? "historical" : ""}>
            Selected HTML · decision v{v} · {selected?.decision ?? "pending"}{" "}
            {v !== d.decisions.length ? "(historical)" : ""}
          </p>
          <p>
            Latest for this bundle · v{d.decisions.length} ·{" "}
            {d.decisions.find((x) => x.version === d.decisions.length)
              ?.decision ?? "pending"}
          </p>
          <p>{resultAge(c.status, b)}. No fabrication release.</p>
          <label>
            Report version
            <select
              aria-label="Report version"
              aria-describedby="report-timestamp"
              value={v}
              onChange={(e) => set(+e.target.value)}
            >
              <option value="0">v0 · pending</option>
              {d.decisions.map((x) => (
                <option key={x.id} value={x.version}>
                  v{x.version} · {x.decision}
                </option>
              ))}
            </select>
          </label>
          <p className="decisionStamp" id="report-timestamp">
            {selected ? (
              <>
                Decision recorded{" "}
                <time dateTime={selected.created}>{utc(selected.created)}</time>
              </>
            ) : (
              "Pending review · no decision timestamp"
            )}
          </p>
          <button
            onClick={() =>
              c.act(() => download(c, b, v, c.active), "Checking report…")
            }
          >
            Download HTML report
          </button>
          <p>
            JSON contains engineering evidence only. Decision history is in the
            versioned HTML.
          </p>
          <button onClick={() => c.act(() => download(c, b, null, c.active))}>
            Static JSON
          </button>
          {b.snapshot.motions.map((m) => (
            <button
              key={m.id}
              onClick={() => c.act(() => download(c, b, m, c.active))}
            >
              {m.kind} JSON · {m.id}
            </button>
          ))}
        </>
      )}
    </section>
  );
}
function Audit({ c, data: d }: Props) {
  const [page, set] = useState(0);
  if (!d.manager) return null;
  const events = d.events.slice(page * 100, page * 100 + 100);
  return (
    <>
      <section className="scope">
        <h2>Model designations</h2>
        {c.owner && (
          <form
            onSubmit={(e) => {
              e.preventDefault();
              const f = new FormData(e.currentTarget);
              c.act(async () => {
                await c.send(
                  "POST /api/projects/{project}/designations",
                  {
                    reviewer: String(f.get("reviewer")),
                    model_id: c.model,
                    active: f.get("state") === "active",
                    reason: String(f.get("reason")).trim(),
                  },
                  c.context
                );
                return "Designation recorded";
              });
            }}
          >
            <label>
              Reviewer
              <select name="reviewer" aria-label="Reviewer" required>
                <option value="">Choose project reviewer</option>
                {d.members
                  .filter((x) => x.role === "reviewer")
                  .map((x) => (
                    <option key={x.user_id}>{x.user_id}</option>
                  ))}
              </select>
            </label>
            <label>
              Designation action
              <select name="state">
                <option value="active">Designate</option>
                <option value="inactive">Revoke</option>
              </select>
            </label>
            <label>
              Designation reason
              <input required pattern=".*\S.*" maxLength={500} name="reason" />
            </label>
            <button>Record designation</button>
          </form>
        )}
        {d.designations
          .filter((x) => x.model_id === c.model)
          .map((x) => (
            <p key={x.id}>
              {x.active ? "Granted" : "Revoked"} · {x.reviewer} · {x.reason} ·{" "}
              {time(x.created)} · {x.id} by {x.author}
            </p>
          ))}
      </section>
      <section className="audit" id="review-audit">
        <h2>Project audit · chronological</h2>
        <p>
          Page {page + 1} · {d.events.length} retrieved events
        </p>
        <button disabled={!page} onClick={() => set(page - 1)}>
          Previous events
        </button>
        <button
          disabled={(page + 1) * 100 >= d.events.length}
          onClick={() => set(page + 1)}
        >
          Next events
        </button>
        {!events.length && <p>No events returned</p>}
        {events.map((e) => {
          const x = d.decisions.find((v) => v.id === e.subject),
            a = d.designations.find((v) => v.id === e.subject);
          return (
            <article data-event={e.id} key={e.id}>
              <strong>{e.action}</strong> ·{" "}
              <time dateTime={e.occurred} title={e.occurred}>
                {utc(e.occurred)}
              </time>
              <p className="g03MetaText">
                Event #{e.id} · Actor {e.actor ?? "unavailable"} · subject{" "}
                {e.subject ?? "unavailable"} {e.role}{" "}
                {e.minimum_mm != null && mm(e.minimum_mm)}
              </p>
              {x && (
                <p>
                  v{x.version} · {x.reason} · predecessor {x.previous ?? "none"}
                </p>
              )}
              {a && <p>{a.reason}</p>}
            </article>
          );
        })}
      </section>
    </>
  );
}
export default function Review(props: Props) {
  const { c, b, r, data: d } = props;
  useLayoutEffect(() => {
    const saved = origin;
    forgetOrigin();
    if (
      !saved ||
      saved.hash !== location.hash ||
      history.state?.nonce !== saved.nonce
    )
      return;
    const found = Array.from(
      document.querySelectorAll<HTMLAnchorElement>(".review a")
    ).find((a) => identityOf(a) === saved.key);
    if (found) {
      const details = found
        .closest("td")
        ?.querySelector<HTMLDetailsElement>(".identities");
      if (saved.expanded && details) details.open = true;
      window.scrollTo(0, saved.y);
      found.focus({ preventScroll: true });
      found.scrollIntoView({ block: saved.expanded ? "center" : "nearest" });
    } else {
      const message = document.querySelector(".returnNote");
      if (message)
        message.textContent =
          "The original evidence link is no longer available.";
      document.querySelector<HTMLElement>(".comparison h2")?.focus();
    }
  }, []);
  const scope = { s: b?.snapshot.static ?? r, b };
  const checks = b?.snapshot.checks ?? [];
  const obstacleCount =
    b?.snapshot.motions.reduce((sum, m) => sum + m.obstacles.length, 0) ?? 0;
  const notRequestedCount = b?.snapshot.not_requested.length ?? 0;
  const statusBadge = b
    ? reviewStatusLabel(checks, notRequestedCount)
    : undefined;
  return (
    <div className="review grid gap-4">
      <section>
        <div className="reviewHeaderTop">
          <div>
            <h1>Engineering review</h1>
            <p className="reviewHeaderSub">
              {scope.s.project} / {scope.s.model} · R{scope.s.number} ·{" "}
              {scope.s.filename}
            </p>
          </div>
          <div className="reviewHeaderActions">
            <Open className="primaryLink" href={inspect(ids(scope.s), b?.id)}>
              Inspect in 3D
            </Open>
            <a className="secondaryLink" href={link(c.ids, b?.id)}>
              Return to workspace
            </a>
          </div>
        </div>
        <div className="reviewMetaStrip">
          {b && statusBadge ? (
            <>
              <span className="statusPill" data-tone={statusBadge.tone}>
                {statusBadge.label}
              </span>
              <span className="g03MetaText">
                {reviewSummaryText(
                  checks,
                  scope.s.pairs.length,
                  obstacleCount,
                  notRequestedCount
                )}
              </span>
            </>
          ) : (
            <span className="g03MetaText">
              Static evaluation only. Choose a validation bundle for decisions
              and reports.
            </span>
          )}
        </div>
        <details className="recordReferences">
          <summary>Technical record &amp; provenance</summary>
          {identity(scope)}
        </details>
        <nav className="reviewJumpNav" aria-label="Review sections">
          {(
            [
              ["Compare", "review-compare"],
              ["Intelligence", "review-intel"],
              ...(b
                ? ([
                    ["Decision", "review-decision"],
                    ["Reports", "review-exports"],
                  ] as const)
                : []),
              ["Drawings & checks", "review-drawings"],
              ["BOM & materials", "review-bom"],
              ["Alternatives", "review-alternatives"],
            ] as const
          ).map(([label, targetId]) => (
            <button
              key={targetId}
              type="button"
              onClick={() => {
                const el = document.getElementById(targetId);
                if (!el) return;
                el.scrollIntoView({ behavior: "auto", block: "start" });
                const h = el.querySelector<HTMLElement>("h2, h3");
                if (h) {
                  h.tabIndex = -1;
                  h.focus({ preventScroll: true });
                }
              }}
            >
              {label}
            </button>
          ))}
        </nav>
      </section>
      <div id="review-compare">
        <Compare {...props} />
      </div>
      <div id="review-intel">
        <ReviewIntelligencePanel
          c={c}
          projectId={r.project_id}
          targetRevisionId={r.id}
          targetRunId={b?.run_id ?? r.run_id}
          targetBundleId={b?.id}
          priorBundle={d.prior}
          previousRevision={d.previous}
        />
      </div>
      {b && (
        <>
          <div id="review-decision">
            <Decision {...props} b={b} />
          </div>
          <History events={d.decisions} />
          <div id="review-exports">
            <Exports {...props} b={b} />
          </div>
        </>
      )}
      <section className="frozen">
        <h2>Frozen evidence</h2>
        {b && (
          <details>
            <summary>Frozen occurrence mappings and static inputs</summary>
            {JSON.stringify(b.snapshot.mappings)}
            <p>{JSON.stringify(b.snapshot.static_inputs)}</p>
          </details>
        )}
        {checks.map((x) => (
          <article tabIndex={-1} key={x.subject} id={x.subject}>
            <h3>
              {x.required ? "Required" : "Optional"} · {x.kind} · {x.state} ·{" "}
              {x.severity}
            </h3>
            <p>{x.reason}</p>
            {x.kind === "static" ? (
              <FindingView
                scope={scope}
                f={scope.s.pairs.find((f) => f.id === x.subject)}
              />
            ) : (
              <Motion
                scope={scope}
                m={b?.snapshot.motions.find((m) => m.id === x.result_id)}
              />
            )}
          </article>
        ))}
        {!b &&
          r.pairs.map((f) => (
            <article key={f.id}>
              <FindingView scope={scope} f={f} />
            </article>
          ))}
        <a href={link(c.ids.slice(0, 3))}>
          Return to validation and recheck inputs
        </a>
      </section>
      <Audit {...props} />
      <div id="review-drawings">
        <ReviewDrawingPanel
          c={c}
          r={r}
          b={b}
          approvedHead={
            !!b &&
            current(b, c.status) &&
            d.decisions.at(-1)?.decision === "approve"
          }
        />
      </div>
      <div id="review-bom">
        <BomQuantitiesPanel
          c={c}
          projectId={r.project_id}
          revisionId={r.id}
          inspectBaseHref={inspect(c.ids, b?.id ?? "")}
        />
      </div>
      <div id="review-alternatives">
        <AlternativesPanel c={c} projectId={r.project_id} revisionId={r.id} />
      </div>
    </div>
  );
}
