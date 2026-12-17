// Turn one of our generated manuals (tools/tour2playwright output) into an
// article name + a body that renders correctly in Odoo Knowledge.
//
// The manuals style everything with CSS classes in a <style> block. Knowledge
// drops that block (and Odoo strips class/style when you PASTE), but inline
// styles in a body written over RPC are stored as-is — so classes are swapped
// for their inline equivalents here, including width:100% on every screenshot.

export const LANG_NAMES = {
  en_US: "English",
  si_LK: "Sinhala",
  ta_IN: "Tamil",
};

const STEP_BLOCK = "margin-bottom:32px;padding-bottom:24px;border-bottom:1px solid #e5e7eb;";

const CLASS_STYLES = {
  "t2p-meta": "color:#6b7280;font-size:0.85rem;margin-bottom:20px;",
  "t2p-desc": "margin-bottom:24px;",
  "t2p-step-desc": "color:#444d56;font-size:0.92rem;background:#f6f8fa;border-left:3px solid #d0d7de;border-radius:4px;padding:8px 14px;margin:8px 0;",
  "t2p-shot": "width:100%;height:auto;max-width:100%;border:1px solid #d0d7de;border-radius:6px;margin-top:10px;",
  "t2p-hint": "background:#fff8e1;border:1px solid #f5d76e;border-radius:6px;padding:8px 12px;font-size:0.9rem;",
  "t2p-missing": "color:#9ca3af;font-style:italic;",
  "t2p-footer": "color:#9ca3af;font-size:0.8rem;margin-top:32px;",
};

const decode = (s) =>
  s.replace(/&lt;/g, "<").replace(/&gt;/g, ">").replace(/&quot;/g, '"').replace(/&#39;/g, "'").replace(/&amp;/g, "&");

/** "employee.en_US.html" -> { slug: "employee", lang: "en_US" } */
export function parseManualFilename(file) {
  const m = file.match(/^(.+)\.([a-z]{2}_[A-Z]{2})\.html$/);
  return m ? { slug: m[1], lang: m[2] } : null;
}

export function articleName(title, lang) {
  return `${title} (${LANG_NAMES[lang] || lang})`;
}

/** @returns {{ title: string, body: string }} */
export function prepareArticle(html) {
  const title = decode((html.match(/<title>([\s\S]*?)<\/title>/) || [])[1] || "").trim();
  let body = (html.match(/<body[^>]*>([\s\S]*?)<\/body>/) || [])[1];
  if (!title || body === undefined) throw new Error("Not a tour2playwright manual: missing <title> or <body>");

  body = body
    .replace(/<h1>[\s\S]*?<\/h1>\s*/, "") // the article name already carries the title
    .replace(/<section class="t2p-step">/g, `<div style="${STEP_BLOCK}">`)
    .replace(/<\/section>/g, "</div>")
    .replace(/class="(t2p-[a-z-]+)"/g, (m, cls) => (CLASS_STYLES[cls] ? `style="${CLASS_STYLES[cls]}"` : m));

  const leftover = body.match(/class="t2p-[a-z-]+"/);
  if (leftover) throw new Error(`Unmapped class ${leftover[0]} — update CLASS_STYLES in prepare.mjs`);

  return { title, body: body.trim() };
}
