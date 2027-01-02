import { memo, useEffect, useRef, useState } from "react";
import { Problem, request } from "./api";
import { bomCostDisplay, bomMassDisplay, bomReconciles } from "./g04Logic";
import { passiveLoadError } from "./recommendLogic";
import type { MaterialRecord, ModelBom } from "./wire";
import type { Controls } from "./workspace";

type Props = {
  c: Controls;
  projectId: string;
  revisionId: string;
  onSelectOccurrence?: (occurrenceId: string) => void;
  inspectBaseHref?: string;
};

export const BomQuantitiesPanel = memo(function BomQuantitiesPanel({
  c,
  projectId,
  revisionId,
  onSelectOccurrence,
  inspectBaseHref,
}: Props) {
  const scopeKey = `${c.identity.id}:${
    c.p?.role ?? ""
  }:${projectId}:${revisionId}`;
  const activeKey = useRef(scopeKey);
  const [bom, setBom] = useState<ModelBom | null>(null);
  const [materials, setMaterials] = useState<MaterialRecord[]>([]);
  const [errMsg, setErrMsg] = useState("");
  const [statusMsg, setStatusMsg] = useState("");
  const [busy, setBusy] = useState(false);
  const [matName, setMatName] = useState("");
  const [matDensity, setMatDensity] = useState("");
  const [matYield, setMatYield] = useState("");
  const [matRef, setMatRef] = useState("");
  const [assignClassId, setAssignClassId] = useState("");
  const [assignMatId, setAssignMatId] = useState("");
  const [assignReason, setAssignReason] = useState("");
  const actionCtrl = useRef<AbortController | null>(null);
  const assignKey = useRef<{ sig: string; key: string } | null>(null);
  const canWrite = c.p?.role === "owner" || c.p?.role === "engineer";
  const canExport = c.p?.role !== "viewer";

  const refreshBom = async (signal: AbortSignal) => {
    try {
      const [bomData, matList] = await Promise.all([
        c.get("/api/projects/{project}/revisions/{key}/bom", {
          project: projectId,
          key: revisionId,
        }),
        c.get("/api/projects/{project}/materials", { project: projectId }),
      ]);
      if (signal.aborted || activeKey.current !== scopeKey) return;
      setBom(bomData);
      setMaterials(matList);
      setErrMsg("");
    } catch (err) {
      if (err instanceof DOMException && err.name === "AbortError") return;
      if (activeKey.current !== scopeKey) return;
      if (err instanceof Problem && [401, 403, 404].includes(err.status)) {
        setBom(null);
        setMaterials([]);
      }
      setErrMsg(
        passiveLoadError(err, "Could not load model bill of materials.")
      );
    }
  };

  useEffect(() => {
    activeKey.current = scopeKey;
    actionCtrl.current?.abort();
    assignKey.current = null;
    setBom(null);
    setMaterials([]);
    setBusy(false);
    setErrMsg("");
    setStatusMsg("");
    const ctrl = new AbortController();
    void refreshBom(ctrl.signal);
    return () => {
      ctrl.abort();
      actionCtrl.current?.abort();
    };
  }, [scopeKey]);

  const handleDownloadCsv = async () => {
    if (!bom || !canExport || busy) return;
    const startKey = scopeKey;
    actionCtrl.current?.abort();
    const ctrl = new AbortController();
    actionCtrl.current = ctrl;
    setBusy(true);
    setErrMsg("");
    setStatusMsg("Preparing traceable CSV...");
    try {
      const path = `/api/projects/${encodeURIComponent(
        projectId
      )}/revisions/${encodeURIComponent(revisionId)}/bom.csv`;
      const response = await request<Response>(path, {
        attachment: true,
        signal: ctrl.signal,
      });
      const ctype = response.headers.get("content-type") ?? "";
      const disp = response.headers.get("content-disposition") ?? "";
      if (!ctype.includes("text/csv") || !disp.includes("attachment"))
        throw new Problem(502);
      const blob = await response.blob();
      const me = await c.get("/api/me");
      const projects = await c.get("/api/projects");
      if (ctrl.signal.aborted || !c.active() || activeKey.current !== startKey)
        return;
      if (
        me.id !== c.identity.id ||
        !projects.some(
          (x) =>
            x.id === projectId && x.role === c.p?.role && x.role !== "viewer"
        )
      )
        throw new Problem(403);
      const url = URL.createObjectURL(blob);
      try {
        const el = document.createElement("a");
        el.href = url;
        el.download = `MechDex-BOM-${revisionId}-R${bom.revision_number}.csv`;
        el.click();
      } finally {
        window.setTimeout(() => URL.revokeObjectURL(url), 1000);
      }
      setStatusMsg(`Downloaded MechDex-BOM-R${bom.revision_number}.csv.`);
    } catch (err) {
      if (err instanceof DOMException && err.name === "AbortError") return;
      if (activeKey.current !== startKey) return;
      if (err instanceof Problem && [401, 403, 404].includes(err.status)) {
        c.refresh("Access changed or resource unavailable.");
        return;
      }
      setStatusMsg("");
      setErrMsg(err instanceof Problem ? err.message : "CSV export failed.");
    } finally {
      if (activeKey.current === startKey) setBusy(false);
    }
  };

  const handleCreateMaterial = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!canWrite || busy) return;
    const startKey = scopeKey;
    actionCtrl.current?.abort();
    const ctrl = new AbortController();
    actionCtrl.current = ctrl;
    setBusy(true);
    setErrMsg("");
    try {
      await request(
        `/api/projects/${encodeURIComponent(projectId)}/materials`,
        {
          method: "POST",
          csrf: c.identity.csrf,
          body: {
            name: matName.trim(),
            density_g_cm3: Number(matDensity),
            yield_strength_mpa: matYield.trim() ? Number(matYield) : null,
            source_reference: matRef.trim(),
          },
          signal: ctrl.signal,
        }
      );
      if (ctrl.signal.aborted || activeKey.current !== startKey) return;
      setMatName("");
      setMatDensity("");
      setMatYield("");
      setMatRef("");
      setStatusMsg("Sourced material recorded.");
      await refreshBom(ctrl.signal);
    } catch (err) {
      if (err instanceof DOMException && err.name === "AbortError") return;
      if (activeKey.current !== startKey) return;
      if (err instanceof Problem && [401, 403, 404].includes(err.status)) {
        c.refresh("Access changed or resource unavailable.");
        return;
      }
      setErrMsg(
        err instanceof Problem ? err.message : "Could not save material."
      );
    } finally {
      if (activeKey.current === startKey) setBusy(false);
    }
  };

  const handleAssignMaterial = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!canWrite || !assignClassId || !assignMatId || busy) return;
    const startKey = scopeKey;
    const payload = {
      material_id: assignMatId,
      reason: assignReason.trim(),
    };
    const sig = JSON.stringify({ cls: assignClassId, ...payload });
    if (!assignKey.current || assignKey.current.sig !== sig) {
      assignKey.current = { sig, key: crypto.randomUUID() };
    }
    actionCtrl.current?.abort();
    const ctrl = new AbortController();
    actionCtrl.current = ctrl;
    setBusy(true);
    setErrMsg("");
    try {
      await request(
        `/api/projects/${encodeURIComponent(
          projectId
        )}/classes/${encodeURIComponent(assignClassId)}/material`,
        {
          method: "POST",
          csrf: c.identity.csrf,
          body: { ...payload, request_key: assignKey.current.key },
          signal: ctrl.signal,
        }
      );
      if (ctrl.signal.aborted || activeKey.current !== startKey) return;
      assignKey.current = null;
      setAssignReason("");
      setStatusMsg("Material assigned to component class.");
      await refreshBom(ctrl.signal);
    } catch (err) {
      if (err instanceof DOMException && err.name === "AbortError") return;
      if (activeKey.current !== startKey) return;
      if (err instanceof Problem && [401, 403, 404].includes(err.status)) {
        assignKey.current = null;
        c.refresh("Access changed or resource unavailable.");
        return;
      }
      if (err instanceof Problem && [409, 422].includes(err.status)) {
        assignKey.current = null;
      }
      setErrMsg(
        err instanceof Problem ? err.message : "Could not assign material."
      );
    } finally {
      if (activeKey.current === startKey) setBusy(false);
    }
  };

  return (
    <section className="g04Panel g04BomPanel">
      <div className="g03IntelHead">
        <h2>Bill of materials &amp; quantities</h2>
        <span className="g03Pill">Model-derived · Leaf solids only</span>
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
      {bom ? (
        <>
          <p className="g03MetaText">
            R{bom.revision_number} ({bom.filename}) ·{" "}
            {bom.eligible_groups_count} verified groups ·{" "}
            {bom.unresolved_items_count} unresolved items ·{" "}
            {bom.total_included_occurrences} included solids (reconciled{" "}
            {bomReconciles(bom) ? "OK" : "check"}: {bom.reconciled_quantity_sum}
            ) · CAD volume {Number(bom.total_volume_mm3.toPrecision(8))} mm³ ·
            Mass:{" "}
            {bom.total_known_mass_kg != null
              ? `${Number(bom.total_known_mass_kg.toPrecision(8))} kg`
              : "Unknown (density missing on some/all lines)"}
          </p>
          <p className="g03MetaText">{bom.limitations}</p>

          <div className="g03Controls">
            {canExport ? (
              <button
                type="button"
                disabled={busy}
                onClick={() => void handleDownloadCsv()}
              >
                Download BOM CSV
              </button>
            ) : (
              <span className="g03MetaText">
                CSV export unavailable for viewers.
              </span>
            )}
          </div>

          <div
            className="g04TableWrap"
            role="region"
            aria-label="Bill of materials table"
            tabIndex={0}
          >
            <table>
              <thead>
                <tr>
                  <th>Line</th>
                  <th>Specification</th>
                  <th>Qty</th>
                  <th>Extents (mm)</th>
                  <th>Total Volume (mm³)</th>
                  <th>Mass</th>
                  <th>Cost</th>
                  <th>Occurrences</th>
                </tr>
              </thead>
              <tbody>
                {[...bom.groups, ...bom.unresolved_items].map((line) => (
                  <tr key={line.line_id}>
                    <td>
                      {line.line_id} · {line.status}
                    </td>
                    <td>
                      {line.specification}
                      {line.material_name ? ` (${line.material_name})` : ""}
                      {line.unresolved_reason && (
                        <div className="g03MetaText">
                          {line.unresolved_reason}
                        </div>
                      )}
                    </td>
                    <td>
                      {line.quantity} {line.unit}
                    </td>
                    <td>
                      {line.envelope_size_mm
                        .map((v) => Number(v.toPrecision(6)))
                        .join(" × ")}
                    </td>
                    <td>{Number(line.total_volume_mm3.toPrecision(8))}</td>
                    <td>
                      {bomMassDisplay(line.total_mass_kg, line.mass_status)}
                    </td>
                    <td>
                      {bomCostDisplay(
                        line.total_cost,
                        line.currency,
                        line.cost_status
                      )}
                    </td>
                    <td>
                      {line.occurrence_ids.map((oid, idx) =>
                        onSelectOccurrence ? (
                          <button
                            key={oid}
                            type="button"
                            className="quiet"
                            onClick={() => onSelectOccurrence(oid)}
                          >
                            {line.occurrence_labels[idx] ?? oid.slice(0, 8)}
                          </button>
                        ) : inspectBaseHref ? (
                          <a key={oid} href={`${inspectBaseHref}&part=${oid}`}>
                            {line.occurrence_labels[idx] ?? oid.slice(0, 8)}
                          </a>
                        ) : (
                          <span key={oid}>
                            {line.occurrence_labels[idx] ?? oid.slice(0, 8)}
                          </span>
                        )
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          {canWrite && (
            <details>
              <summary>Sourced materials &amp; class assignment</summary>
              <div className="g04Split">
                <form onSubmit={(e) => void handleCreateMaterial(e)}>
                  <label>
                    Material name
                    <input
                      required
                      maxLength={80}
                      value={matName}
                      onChange={(e) => setMatName(e.target.value)}
                      placeholder="Al-6061-T6"
                    />
                  </label>
                  <label>
                    Density (g/cm³)
                    <input
                      type="number"
                      step="any"
                      min="0.01"
                      max="30"
                      required
                      value={matDensity}
                      onChange={(e) => setMatDensity(e.target.value)}
                    />
                  </label>
                  <label>
                    Yield strength MPa (optional)
                    <input
                      type="number"
                      step="any"
                      min="0.1"
                      value={matYield}
                      onChange={(e) => setMatYield(e.target.value)}
                    />
                  </label>
                  <label>
                    Source reference
                    <input
                      required
                      maxLength={500}
                      value={matRef}
                      onChange={(e) => setMatRef(e.target.value)}
                      placeholder="ASM / MMPDS datasheet"
                    />
                  </label>
                  <button type="submit" disabled={busy}>
                    {busy ? "Saving..." : "Add sourced material"}
                  </button>
                </form>

                {c.classes.length > 0 && materials.length > 0 && (
                  <form onSubmit={(e) => void handleAssignMaterial(e)}>
                    <label>
                      Component class
                      <select
                        required
                        value={assignClassId}
                        onChange={(e) => setAssignClassId(e.target.value)}
                      >
                        <option value="">Choose class</option>
                        {c.classes.map((cls) => (
                          <option key={cls.id} value={cls.id}>
                            {cls.name}
                          </option>
                        ))}
                      </select>
                    </label>
                    <label>
                      Sourced material
                      <select
                        required
                        value={assignMatId}
                        onChange={(e) => setAssignMatId(e.target.value)}
                      >
                        <option value="">Choose material</option>
                        {materials.map((m) => (
                          <option key={m.id} value={m.id}>
                            {m.name} ({m.density_g_cm3} g/cm³)
                          </option>
                        ))}
                      </select>
                    </label>
                    <label>
                      Assignment reason
                      <input
                        required
                        maxLength={500}
                        value={assignReason}
                        onChange={(e) => setAssignReason(e.target.value)}
                      />
                    </label>
                    <button type="submit" disabled={busy}>
                      {busy ? "Assigning..." : "Assign material to class"}
                    </button>
                  </form>
                )}
              </div>
            </details>
          )}
        </>
      ) : (
        !errMsg && <p className="g03MetaText">Loading BOM quantities...</p>
      )}
    </section>
  );
});
