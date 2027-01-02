import { useState, useEffect, useRef } from "react";
import type { Controls } from "./workspace";
import { Problem } from "./api";
import { inspect } from "./routes";
import { FileBox, UploadCloud, X } from "lucide-react";
import { dragState, possibleReceipt, uploadError } from "./core";
import { link } from "./routes";
import type { RevisionHeader } from "./wire";
function formatFileSize(bytes: number) {
  if (bytes < 1000) return `${bytes} bytes`;
  if (bytes < 1_000_000)
    return `${(bytes / 1000).toFixed(1)} KB (${bytes} bytes)`;
  return `${(bytes / 1_000_000).toFixed(2)} MB (${bytes} bytes)`;
}
export function Upload({
  notice,
  c,
  revisions,
}: {
  notice: string;
  c: Controls;
  revisions: RevisionHeader[];
}) {
  const [file, pick] = useState<File>();
  const [parent, select] = useState("");
  const [error, fail] = useState("");
  const [pending, hold] = useState<{
    body: FormData;
    digest: string;
    checked: boolean;
  }>();
  const picker = useRef<HTMLInputElement>(null);
  const [drag, signal] = useState<ReturnType<typeof dragState>>();
  useEffect(() => {
    function protect(event: DragEvent) {
      if (event.dataTransfer?.types.includes("Files")) event.preventDefault();
      if (event.type === "drop") signal(undefined);
    }
    window.addEventListener("dragover", protect);
    window.addEventListener("drop", protect);
    return () => {
      window.removeEventListener("dragover", protect);
      window.removeEventListener("drop", protect);
    };
  }, []);
  function choose(files: FileList | null) {
    const input = picker.current;
    if (!input || pending || input.matches(":disabled")) return;
    if (!files || files.length !== 1) {
      input.value = "";
      pick(undefined);
      fail(files?.length ? "Drop exactly one file." : "");
    } else {
      if (input.files !== files) input.files = files;
      pick(files[0]);
      fail("");
    }
  }
  const { project } = c.context;
  const minimum = c.p?.minimum;
  if (minimum == null) return <p>Owner must configure a minimum.</p>;
  const invalid = file ? uploadError(file) : "";
  const check = async (intent: NonNullable<typeof pending>) => {
    const catalog = await c.get("/api/revisions", {}, { project_id: project });
    if (!c.active()) return;
    const match = possibleReceipt(
      catalog.items,
      c.model,
      parent,
      intent.digest
    );
    hold({ ...intent, checked: true });
    fail(
      match
        ? "Matching source and parent found at " +
            match.id +
            ". Replay the same request to confirm its identity."
        : "No matching source yet. The write may still be processing. Only retry this same request."
    );
  };
  async function save() {
    if (
      !file ||
      invalid ||
      (!parent && revisions.length) ||
      (pending && !pending.checked)
    )
      return;
    const body = pending?.body ?? new FormData();
    if (!pending) {
      Object.entries({
        project_id: project,
        model_id: c.model,
        minimum: String(minimum),
        request_key: crypto.randomUUID(),
      }).forEach(([k, v]) => body.set(k, v));
      if (parent) body.set("parent", parent);
      body.set("file", file);
    }
    const digest =
      pending?.digest ??
      Array.from(
        new Uint8Array(
          await crypto.subtle.digest("SHA-256", await file.arrayBuffer())
        ),
        (v) => v.toString(16).padStart(2, "0")
      ).join("");
    if (!c.active()) return;
    const intent = { body, digest, checked: false };
    hold(intent);
    fail("");
    let saved = false;
    try {
      const r = await c.send("POST /api/revisions", body);
      saved = true;
      const ctx = { project, key: r.id };
      const [row, status] = await Promise.all([
        c.get("/api/revisions/{key}", ctx, { run_id: r.run_id }),
        c.get("/api/projects/{project}/revisions/{key}/validation", ctx),
      ]);
      if (
        row.id !== r.id ||
        row.digest !== digest ||
        row.model_id !== c.model ||
        row.project_id !== project ||
        (row.parent_id ?? "") !== parent ||
        row.run_id !== r.run_id
      )
        throw Error();
      const header = status.history.find(
        (h) => h.id === status.latest && h.run_id === r.run_id
      );
      if (c.active())
        location.hash = inspect([project, c.model, r.id, r.run_id], header?.id);
    } catch (e) {
      if (!c.active()) return;
      if (
        e instanceof Problem &&
        ([401, 403, 404].includes(e.status) ||
          (!saved && [409, 413, 422].includes(e.status)))
      ) {
        hold(undefined);
        if (!saved && [413, 422].includes(e.status))
          fail("File rejected. Check STEP geometry, size and upload settings.");
        throw e;
      }
      fail(
        "The upload may have finished. Check version history before trying again."
      );
      await check(intent);
    }
  }
  return (
    <>
      <h2 className="transferTitle">
        {revisions.length
          ? "Corrected revision"
          : "Upload your first STEP file"}
      </h2>
      <p>
        {!revisions.length
          ? "STEP carries your 3D design."
          : "Choose the version you corrected. Uploading saves a new revision and runs the checks again."}{" "}
        Default clearance {minimum} mm.
      </p>
      {notice.startsWith("Conflict") && (
        <p role="alert">
          Reloaded after a conflict. Check lineage, reselect the intended parent
          and choose the file again.
        </p>
      )}
      <form
        className="transfer"
        onSubmit={(e) => {
          e.preventDefault();
          c.act(save, "Transferring STEP and awaiting CAD processing…");
        }}
      >
        {!!revisions.length && (
          <label>
            Intended parent
            <select
              required
              disabled={!!pending}
              value={parent}
              onChange={(e) => select(e.target.value)}
            >
              <option value="">Choose parent</option>
              {revisions.map((r) => (
                <option key={r.id} value={r.id}>
                  R{r.number} · {r.filename} · {r.id.slice(0, 8)}
                </option>
              ))}
            </select>
          </label>
        )}
        {parent &&
          (() => {
            const parentRev = revisions.find((r) => r.id === parent);
            return (
              <p className="parentChoice">
                Selected parent · R{parentRev?.number}
                {parentRev ? ` · ${parentRev.filename}` : ""} ·{" "}
                <a href={link([project, c.model, parent])}>
                  Open parent revision
                </a>
                <span className="recordId">{parent}</span>
              </p>
            );
          })()}
        <div
          className="dropZone"
          data-selected={!!file}
          data-drag={drag}
          onDragOver={(e) => {
            e.preventDefault();
            if (pending || picker.current?.matches(":disabled")) return;
            const state = dragState(
              e.dataTransfer.files,
              e.dataTransfer.items.length
            );
            signal(state);
            e.dataTransfer.dropEffect = "copy";
          }}
          onDragLeave={(e) => {
            if (
              !(
                e.relatedTarget instanceof Node &&
                e.currentTarget.contains(e.relatedTarget)
              )
            )
              signal(undefined);
          }}
          onDrop={(e) => {
            e.preventDefault();
            signal(undefined);
            if (!e.dataTransfer.files.length) {
              if (!pending && !picker.current?.matches(":disabled"))
                fail("Drop exactly one file.");
              return;
            }
            choose(e.dataTransfer.files);
          }}
        >
          <label>
            <span>
              <UploadCloud aria-hidden size={22} />
              Choose or drop one file
            </span>
            <input
              type="file"
              ref={picker}
              required
              disabled={!!pending}
              accept=".step,.stp"
              aria-describedby="fileHelp fileState"
              aria-invalid={!!invalid}
              onChange={(e) => choose(e.currentTarget.files)}
            />
          </label>
          <p id="fileHelp">.step or .stp · up to 5 MB (5,000,000 bytes)</p>
          <div role="status">
            {drag === "invalid"
              ? "Invalid selection. Drop one supported file."
              : drag === "valid"
              ? "Release to select this file."
              : drag
              ? "Release to check this file."
              : ""}
          </div>
        </div>
        <div id="fileState" aria-live="polite">
          {file && (
            <div className="chosen">
              <FileBox aria-hidden size={20} />
              <span>
                {file.name} · {formatFileSize(file.size)}
              </span>
              {!pending && (
                <button
                  className="quiet"
                  type="button"
                  onClick={() => {
                    choose(null);
                    picker.current?.focus();
                  }}
                >
                  <X size={16} aria-hidden />
                  Remove file
                </button>
              )}
            </div>
          )}
          {(invalid || error) && <p role="alert">{invalid || error}</p>}
        </div>
        {pending && !pending.checked ? (
          <button
            type="button"
            onClick={() => c.act(() => check(pending), "Checking catalog…")}
          >
            Check upload
          </button>
        ) : (
          <button
            disabled={!file || !!invalid || (revisions.length > 0 && !parent)}
          >
            {pending ? "Replay identical upload" : "Upload STEP"}
          </button>
        )}
        <p>
          Leaving clears your selection. If interrupted, check version history
          before uploading again.
        </p>
      </form>
    </>
  );
}
