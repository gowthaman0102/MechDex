import { memo, useEffect, useRef, useState } from "react";
import { Problem, request } from "./api";
import { comparisonStatusLabel, distinctAlternativePairs } from "./g04Logic";
import { passiveLoadError } from "./recommendLogic";
import { useAiStatus } from "./useAiStatus";
import type {
  AlternativesExplanation,
  MaterialRecord,
  StructuralComparisonReport,
  StructuralEvidenceRecord,
} from "./wire";
import type { Controls } from "./workspace";

type Props = {
  c: Controls;
  projectId: string;
  revisionId: string;
};

type ExplainState =
  | { kind: "idle" }
  | { kind: "loading" }
  | { kind: "done"; payload: AlternativesExplanation }
  | { kind: "error"; message: string };

export const AlternativesPanel = memo(function AlternativesPanel({
  c,
  projectId,
  revisionId,
}: Props) {
  const scopeKey = `${c.identity.id}:${
    c.p?.role ?? ""
  }:${projectId}:${revisionId}`;
  const activeKey = useRef(scopeKey);
  const canWrite = c.p?.role === "owner" || c.p?.role === "engineer";
  const [records, setRecords] = useState<StructuralEvidenceRecord[]>([]);
  const [materials, setMaterials] = useState<MaterialRecord[]>([]);
  const [baseId, setBaseId] = useState("");
  const [candId, setCandId] = useState("");
  const [comp, setComp] = useState<StructuralComparisonReport | null>(null);
  const [errMsg, setErrMsg] = useState("");
  const [statusMsg, setStatusMsg] = useState("");
  const [saving, setSaving] = useState(false);
  const [comparing, setComparing] = useState(false);
  const [explainState, setExplainState] = useState<ExplainState>({
    kind: "idle",
  });
  const [targetRev, setTargetRev] = useState(revisionId);
  const [role, setRole] = useState<"baseline" | "candidate">("candidate");
  const [sourceKind, setSourceKind] = useState<
    "geometry_only" | "imported_external"
  >("geometry_only");
  const [materialId, setMaterialId] = useState("");
  const [solverName, setSolverName] = useState("CalculiX");
  const [analysisType, setAnalysisType] = useState("linear_static");
  const [loadCaseId, setLoadCaseId] = useState("LC1");
  const [loadMag, setLoadMag] = useState("");
  const [loadDir, setLoadDir] = useState("-Z vertical");
  const [boundaryCond, setBoundaryCond] = useState("");
  const [meshCount, setMeshCount] = useState("");
  const [convOk, setConvOk] = useState(false);
  const [stressMpa, setStressMpa] = useState("");
  const [dispMm, setDispMm] = useState("");
  const [refNote, setRefNote] = useState("");
  const aiStatus = useAiStatus(c);
  const explainCtrl = useRef<AbortController | null>(null);
  const actionCtrl = useRef<AbortController | null>(null);
  const pendingKey = useRef<{ sig: string; key: string } | null>(null);

  const loadRecords = async (signal: AbortSignal) => {
    try {
      const [recs, mats] = await Promise.all([
        c.get("/api/projects/{project}/alternatives", { project: projectId }),
        c.get("/api/projects/{project}/materials", { project: projectId }),
      ]);
      if (signal.aborted || activeKey.current !== scopeKey) return;
      setRecords(recs);
      setMaterials(mats);
      const bDefault =
        recs.find((r) => r.variant_role === "baseline")?.id ??
        recs[0]?.id ??
        "";
      const cDefault =
        recs.find((r) => r.id !== bDefault && r.variant_role === "candidate")
          ?.id ??
        recs.find((r) => r.id !== bDefault)?.id ??
        "";
      setBaseId((prev) => (recs.some((r) => r.id === prev) ? prev : bDefault));
      setCandId((prev) =>
        recs.some((r) => r.id === prev && prev !== bDefault) ? prev : cDefault
      );
      setErrMsg("");
    } catch (err) {
      if (err instanceof DOMException && err.name === "AbortError") return;
      if (activeKey.current !== scopeKey) return;
      if (err instanceof Problem && [401, 403, 404].includes(err.status)) {
        setRecords([]);
        setMaterials([]);
        setBaseId("");
        setCandId("");
        setComp(null);
      }
      setErrMsg(
        passiveLoadError(err, "Could not load structural variant evidence.")
      );
    }
  };

  useEffect(() => {
    activeKey.current = scopeKey;
    explainCtrl.current?.abort();
    actionCtrl.current?.abort();
    pendingKey.current = null;
    setExplainState({ kind: "idle" });
    setTargetRev(revisionId);
    setRecords([]);
    setMaterials([]);
    setBaseId("");
    setCandId("");
    setComp(null);
    setSaving(false);
    setComparing(false);
    setErrMsg("");
    setStatusMsg("");
    const ctrl = new AbortController();
    void loadRecords(ctrl.signal);
    return () => {
      ctrl.abort();
      explainCtrl.current?.abort();
      actionCtrl.current?.abort();
    };
  }, [scopeKey]);

  const handleRecord = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!canWrite || !targetRev || saving) return;
    const startKey = scopeKey;
    const payload = {
      variant_role: role,
      material_id: materialId || null,
      evidence_source: sourceKind,
      solver_name:
        sourceKind === "imported_external" ? solverName.trim() : null,
      analysis_type:
        sourceKind === "imported_external" ? analysisType.trim() : null,
      load_case_id:
        sourceKind === "imported_external" ? loadCaseId.trim() : null,
      load_magnitude_n:
        sourceKind === "imported_external" && loadMag.trim()
          ? Number(loadMag)
          : null,
      load_direction:
        sourceKind === "imported_external" ? loadDir.trim() : null,
      boundary_conditions:
        sourceKind === "imported_external" ? boundaryCond.trim() : null,
      mesh_elements:
        sourceKind === "imported_external" && meshCount.trim()
          ? Number(meshCount)
          : null,
      convergence_verified: sourceKind === "imported_external" ? convOk : false,
      max_von_mises_mpa:
        sourceKind === "imported_external" && stressMpa.trim()
          ? Number(stressMpa)
          : null,
      max_displacement_mm:
        sourceKind === "imported_external" && dispMm.trim()
          ? Number(dispMm)
          : null,
      reference: refNote.trim(),
    };
    const sig = JSON.stringify({ targetRev, ...payload });
    if (!pendingKey.current || pendingKey.current.sig !== sig) {
      pendingKey.current = { sig, key: crypto.randomUUID() };
    }
    actionCtrl.current?.abort();
    const ctrl = new AbortController();
    actionCtrl.current = ctrl;
    setSaving(true);
    setErrMsg("");
    try {
      await request(
        `/api/projects/${encodeURIComponent(
          projectId
        )}/revisions/${encodeURIComponent(targetRev)}/structural-evidence`,
        {
          method: "POST",
          csrf: c.identity.csrf,
          body: { ...payload, request_key: pendingKey.current.key },
          signal: ctrl.signal,
        }
      );
      if (ctrl.signal.aborted || activeKey.current !== startKey) return;
      pendingKey.current = null;
      setRefNote("");
      setStatusMsg("Recorded structural variant evidence.");
      await loadRecords(ctrl.signal);
    } catch (err) {
      if (err instanceof DOMException && err.name === "AbortError") return;
      if (activeKey.current !== startKey) return;
      if (err instanceof Problem && [401, 403, 404].includes(err.status)) {
        pendingKey.current = null;
        c.refresh("Access changed or resource unavailable.");
        return;
      }
      if (err instanceof Problem && [409, 422].includes(err.status)) {
        pendingKey.current = null;
      }
      setErrMsg(
        err instanceof Problem
          ? err.message
          : "Could not save structural variant evidence."
      );
    } finally {
      if (activeKey.current === startKey) setSaving(false);
    }
  };

  const handleCompare = async () => {
    if (!distinctAlternativePairs(records, baseId, candId) || comparing) return;
    const startKey = scopeKey;
    actionCtrl.current?.abort();
    const ctrl = new AbortController();
    actionCtrl.current = ctrl;
    setComparing(true);
    setErrMsg("");
    setExplainState({ kind: "idle" });
    try {
      const rep = await request<StructuralComparisonReport>(
        `/api/projects/${encodeURIComponent(projectId)}/alternatives/compare`,
        {
          signal: ctrl.signal,
          query: { baseline_id: baseId, candidate_id: candId },
        }
      );
      if (ctrl.signal.aborted || activeKey.current !== startKey) return;
      setComp(rep);
    } catch (err) {
      if (err instanceof DOMException && err.name === "AbortError") return;
      if (activeKey.current !== startKey) return;
      if (err instanceof Problem && [401, 403, 404].includes(err.status)) {
        c.refresh("Access changed or resource unavailable.");
        return;
      }
      setErrMsg(err instanceof Problem ? err.message : "Comparison failed.");
    } finally {
      if (activeKey.current === startKey) setComparing(false);
    }
  };

  const handleExplain = async () => {
    if (!comp || !distinctAlternativePairs(records, baseId, candId)) return;
    const startKey = scopeKey;
    explainCtrl.current?.abort();
    const ctrl = new AbortController();
    explainCtrl.current = ctrl;
    setExplainState({ kind: "loading" });
    try {
      const url = `/api/projects/${encodeURIComponent(
        projectId
      )}/alternatives/compare/explain`;
      const data = await request<AlternativesExplanation>(url, {
        method: "POST",
        csrf: c.identity.csrf,
        body: { baseline_id: baseId, candidate_id: candId },
        signal: ctrl.signal,
      });
      if (activeKey.current !== startKey) return;
      setExplainState({ kind: "done", payload: data });
    } catch (err) {
      if (err instanceof DOMException && err.name === "AbortError") return;
      if (activeKey.current !== startKey) return;
      if (err instanceof Problem && [401, 403, 404].includes(err.status)) {
        c.refresh("Access changed or resource unavailable.");
        return;
      }
      setExplainState({
        kind: "error",
        message:
          err instanceof Problem
            ? err.status === 409
              ? "Comparison explanation already running."
              : err.message
            : "Could not explain comparison.",
      });
    }
  };

  const projectRevisions = c.rows.filter((x) => x.project_id === projectId);

  return (
    <section className="g04Panel g04AlternativesPanel">
      <div className="g03IntelHead">
        <h2>Structural alternatives comparison</h2>
        <span className="g03Pill">
          External simulation evidence only · No built-in FEA
        </span>
      </div>
      {statusMsg && (
        <p className="g03MetaText" role="status">
          {statusMsg}
        </p>
      )}
      {errMsg && (
        <p className="g03Warn" role="alert">
          {errMsg}
        </p>
      )}

      {records.length >= 2 ? (
        <div className="g03Controls">
          <label>
            Baseline variant
            <select
              aria-label="Baseline variant"
              value={baseId}
              onChange={(e) => {
                setBaseId(e.target.value);
                setComp(null);
              }}
            >
              {records.map((rec) => (
                <option key={rec.id} value={rec.id}>
                  {rec.model_name} R{rec.revision_number} ({rec.variant_role} ·{" "}
                  {rec.evidence_source})
                </option>
              ))}
            </select>
          </label>
          <label>
            Candidate variant
            <select
              aria-label="Candidate variant"
              value={candId}
              onChange={(e) => {
                setCandId(e.target.value);
                setComp(null);
              }}
            >
              {records.map((rec) => (
                <option key={rec.id} value={rec.id}>
                  {rec.model_name} R{rec.revision_number} ({rec.variant_role} ·{" "}
                  {rec.evidence_source})
                </option>
              ))}
            </select>
          </label>
          <button
            type="button"
            disabled={
              comparing || !distinctAlternativePairs(records, baseId, candId)
            }
            onClick={() => void handleCompare()}
          >
            {comparing ? "Comparing..." : "Compare bracket alternatives"}
          </button>
        </div>
      ) : (
        <p className="g03MetaText">
          Record at least two variant records in this project to compare
          structural alternatives conservatively.
        </p>
      )}

      {comp && (
        <div className="g04SubCard">
          <p>
            <strong>{comparisonStatusLabel(comp.comparison_status)}</strong>
          </p>
          <p>{comp.summary}</p>
          <div className="g03SummaryGrid">
            <div className="g03Stat">
              <span>Mass delta</span>
              <strong>
                {comp.mass_status === "computed_from_sourced_density" &&
                comp.mass_delta_kg != null
                  ? `${comp.mass_delta_kg >= 0 ? "+" : ""}${Number(
                      comp.mass_delta_kg.toPrecision(6)
                    )} kg`
                  : "Unknown (density missing)"}
              </strong>
            </div>
            <div className="g03Stat">
              <span>Stress delta</span>
              <strong>
                {comp.stress_delta_mpa != null
                  ? `${comp.stress_delta_mpa >= 0 ? "+" : ""}${Number(
                      comp.stress_delta_mpa.toPrecision(6)
                    )} MPa`
                  : "Simulation evidence required"}
              </strong>
            </div>
            <div className="g03Stat">
              <span>Displacement delta</span>
              <strong>
                {comp.displacement_delta_mm != null
                  ? `${comp.displacement_delta_mm >= 0 ? "+" : ""}${Number(
                      comp.displacement_delta_mm.toPrecision(6)
                    )} mm`
                  : "Simulation evidence required"}
              </strong>
            </div>
            <div className="g03Stat">
              <span>Yield SF (Base / Cand)</span>
              <strong>
                {comp.baseline_safety_factor != null &&
                comp.candidate_safety_factor != null
                  ? `${Number(
                      comp.baseline_safety_factor.toPrecision(4)
                    )} / ${Number(comp.candidate_safety_factor.toPrecision(4))}`
                  : "Unavailable"}
              </strong>
            </div>
          </div>

          {comp.incompatibility_reasons.length > 0 && (
            <ul className="g04List">
              {comp.incompatibility_reasons.map((r, i) => (
                <li key={i} className="g03Warn">
                  {r}
                </li>
              ))}
            </ul>
          )}
          {comp.missing_inputs.length > 0 && (
            <ul className="g04List">
              {comp.missing_inputs.map((m, i) => (
                <li key={i} className="g03MetaText">
                  Missing input: {m}
                </li>
              ))}
            </ul>
          )}
          <p className="g03MetaText">{comp.limitations}</p>

          <div className="g03Controls">
            <button
              type="button"
              disabled={
                explainState.kind === "loading" ||
                comp.comparison_status === "simulation_evidence_required"
              }
              onClick={() => void handleExplain()}
            >
              {explainState.kind === "loading"
                ? "Checking comparison..."
                : "Explain structural comparison (AI)"}
            </button>
            <span className="g03MetaText">
              {aiStatus?.status === "ready"
                ? `Local AI (${aiStatus.model ?? "ollama"})`
                : "Optional AI disabled or offline"}
            </span>
          </div>

          {explainState.kind === "error" && (
            <p className="g03Warn" role="alert">
              {explainState.message}
            </p>
          )}
          {explainState.kind === "done" && (
            <div className="g03AiSummaryBox">
              {explainState.payload.explanation ? (
                <>
                  <strong>
                    Advisory AI summary ({explainState.payload.provenance.model}
                    )
                  </strong>
                  <p>{explainState.payload.explanation.headline}</p>
                  <ul>
                    {(
                      explainState.payload.explanation.evidence_facts ?? []
                    ).map((f) => (
                      <li key={f.fact_id}>{f.statement}</li>
                    ))}
                  </ul>
                </>
              ) : (
                <>
                  <strong>Not AI inference</strong>
                  <p>
                    Deterministic comparison retained (
                    {explainState.payload.status}
                    {explainState.payload.reason_code
                      ? `: ${explainState.payload.reason_code}`
                      : ""}
                    ).
                  </p>
                </>
              )}
            </div>
          )}
        </div>
      )}

      {canWrite && (
        <details>
          <summary>Record structural variant or external FEA evidence</summary>
          <form onSubmit={(e) => void handleRecord(e)}>
            <div className="g03Controls">
              <label>
                Revision
                <select
                  value={targetRev}
                  onChange={(e) => setTargetRev(e.target.value)}
                >
                  {projectRevisions.map((x) => (
                    <option key={x.id} value={x.id}>
                      {x.model} · R{x.number} ({x.filename})
                    </option>
                  ))}
                </select>
              </label>
              <label>
                Variant role
                <select
                  value={role}
                  onChange={(e) =>
                    setRole(e.target.value as "baseline" | "candidate")
                  }
                >
                  <option value="baseline">Baseline</option>
                  <option value="candidate">Candidate</option>
                </select>
              </label>
              <label>
                Evidence source
                <select
                  value={sourceKind}
                  onChange={(e) =>
                    setSourceKind(
                      e.target.value as "geometry_only" | "imported_external"
                    )
                  }
                >
                  <option value="geometry_only">
                    Geometry only (no simulation)
                  </option>
                  <option value="imported_external">
                    Imported external FEA evidence
                  </option>
                </select>
              </label>
              <label>
                Sourced material (optional)
                <select
                  value={materialId}
                  onChange={(e) => setMaterialId(e.target.value)}
                >
                  <option value="">Unspecified (mass unknown)</option>
                  {materials.map((m) => (
                    <option key={m.id} value={m.id}>
                      {m.name} ({m.density_g_cm3} g/cm³)
                    </option>
                  ))}
                </select>
              </label>
            </div>

            {sourceKind === "imported_external" && (
              <div className="g03SummaryGrid">
                <label>
                  Solver
                  <input
                    required
                    value={solverName}
                    onChange={(e) => setSolverName(e.target.value)}
                  />
                </label>
                <label>
                  Analysis type
                  <input
                    required
                    value={analysisType}
                    onChange={(e) => setAnalysisType(e.target.value)}
                  />
                </label>
                <label>
                  Load case ID
                  <input
                    required
                    value={loadCaseId}
                    onChange={(e) => setLoadCaseId(e.target.value)}
                  />
                </label>
                <label>
                  Load magnitude (N)
                  <input
                    type="number"
                    step="any"
                    min="0.001"
                    required
                    value={loadMag}
                    onChange={(e) => setLoadMag(e.target.value)}
                  />
                </label>
                <label>
                  Load direction
                  <input
                    required
                    value={loadDir}
                    onChange={(e) => setLoadDir(e.target.value)}
                  />
                </label>
                <label>
                  Supports / restraints
                  <input
                    required
                    value={boundaryCond}
                    onChange={(e) => setBoundaryCond(e.target.value)}
                  />
                </label>
                <label>
                  Mesh elements
                  <input
                    type="number"
                    min="1"
                    required
                    value={meshCount}
                    onChange={(e) => setMeshCount(e.target.value)}
                  />
                </label>
                <label>
                  Max von Mises (MPa)
                  <input
                    type="number"
                    step="any"
                    min="0"
                    required
                    value={stressMpa}
                    onChange={(e) => setStressMpa(e.target.value)}
                  />
                </label>
                <label>
                  Max displacement (mm)
                  <input
                    type="number"
                    step="any"
                    min="0"
                    required
                    value={dispMm}
                    onChange={(e) => setDispMm(e.target.value)}
                  />
                </label>
                <label>
                  <input
                    type="checkbox"
                    checked={convOk}
                    onChange={(e) => setConvOk(e.target.checked)}
                  />{" "}
                  Mesh convergence verified
                </label>
              </div>
            )}

            <label>
              Source reference
              <input
                required
                maxLength={500}
                value={refNote}
                onChange={(e) => setRefNote(e.target.value)}
                placeholder="External simulation report / drawing ref"
              />
            </label>
            <button type="submit" disabled={saving}>
              {saving ? "Recording..." : "Record variant evidence"}
            </button>
          </form>
        </details>
      )}
    </section>
  );
});
