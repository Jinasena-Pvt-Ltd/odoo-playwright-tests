// Turn whatever the user gives for "which article" into an id.
//   "370"                                       -> 370
//   ".../knowledge/article/370"                 -> 370
//   ".../web#id=370&model=knowledge.article..." -> 370
//   "root"                                      -> false  (top-level Workspace article)
export function parseArticleRef(ref) {
  const s = String(ref ?? "").trim();
  if (s.toLowerCase() === "root") return false;
  const m = s.match(/^(\d+)$/) || s.match(/\/knowledge\/article\/(\d+)/) || s.match(/[#?&]id=(\d+)/);
  if (!m) throw new Error(`Can't read an article id from "${s}" — give an id, an article URL, or "root"`);
  return Number(m[1]);
}
