const labels = ["projects", "models", "revisions", "runs", "findings"];
const uuid = /^[a-f0-9]{8}-(?:[a-f0-9]{4}-){3}[a-f0-9]{12}$/;
export function parse(hash: string) {
  if (hash === "" || hash === "#/" || hash === "#/projects")
    return { ids: [] as string[], bundle: "" };
  if (!hash.startsWith("#/")) return null;
  const [path, ...search] = hash.slice(2).split("?");
  const parts = path.split("/");
  if (parts.length % 2 || parts.length > 10 || search.length > 1) return null;
  const ids: string[] = [];
  for (let i = 0; i < parts.length; i += 2) {
    if (parts[i] !== labels[i / 2] || !uuid.test(parts[i + 1])) return null;
    ids.push(parts[i + 1]);
  }
  if (search[0]?.startsWith("review=1")) {
    if (ids.length !== 4) return null;
    const q = new URLSearchParams(search[0]);
    const bundle = q.get("bundle") || "",
      base = q.get("base") || "",
      filter = q.get("filter") || "";
    if (
      [bundle, base].some((v) => v && !uuid.test(v)) ||
      !/^([a-zA-Z ]{1,45})?$/.test(filter) ||
      hash !== review(ids, bundle, base, filter)
    )
      return null;
    return { ids, bundle, review: { base, filter } };
  }
  if (search[0]?.startsWith("inspect=1")) {
    if (ids.length < 4) return null;
    const q = new URLSearchParams(search[0]);
    const bundle = q.get("bundle") || "",
      motion = q.get("motion") || "",
      part = q.get("part") || "",
      obstacle = q.get("obstacle") || "";
    if (
      [bundle, motion, part, obstacle].some((v) => v && !uuid.test(v)) ||
      (ids[4] && (motion || part)) ||
      (part && motion) ||
      (obstacle && !motion) ||
      hash !== inspect(ids, bundle, motion, part, obstacle)
    )
      return null;
    return { ids, bundle, inspection: { motion, part, obstacle } };
  }
  const bundle = search[0]?.slice(7) ?? "";
  if (
    search.length &&
    (ids.length < 4 || !search[0].startsWith("bundle=") || !uuid.test(bundle))
  )
    return null;
  return { ids, bundle };
}
export function link(ids: string[], bundle = "") {
  return (
    (ids.length
      ? "#/" + ids.map((id, i) => labels[i] + "/" + id).join("/")
      : "#/projects") + (bundle && ids.length >= 4 ? "?bundle=" + bundle : "")
  );
}

export function inspect(
  ids: string[],
  bundle = "",
  motion = "",
  part = "",
  obstacle = ""
) {
  return (
    link(ids) +
    "?inspect=1" +
    (bundle ? "&bundle=" + bundle : "") +
    (motion ? "&motion=" + motion : "") +
    (part ? "&part=" + part : "") +
    (obstacle ? "&obstacle=" + obstacle : "")
  );
}

export function review(ids: string[], bundle = "", base = "", filter = "") {
  return (
    link(ids.slice(0, 4)) +
    "?review=1" +
    (bundle ? "&bundle=" + bundle : "") +
    (base ? "&base=" + base : "") +
    (filter ? "&filter=" + encodeURIComponent(filter) : "")
  );
}
