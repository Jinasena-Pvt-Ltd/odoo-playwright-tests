import { test } from "node:test";
import assert from "node:assert/strict";
import { prepareArticle, parseManualFilename, articleName } from "./prepare.mjs";
import { parseArticleRef } from "./refs.mjs";

const manual = `<!DOCTYPE html><html><head><title>Hire &amp; Onboard</title><style>.t2p-shot{max-width:100%}</style></head>
<body>
  <h1>Hire &amp; Onboard</h1>
  <div class="t2p-meta">User manual · English · 1 step</div>
  <section class="t2p-step">
    <h2>1. Click</h2>
    <div class="t2p-step-desc"><p>Longer text</p></div>
    <p class="t2p-hint">ℹ️ Required</p>
    <img class="t2p-shot" src="data:image/png;base64,AAAA" alt="Click" />
  </section>
  <div class="t2p-footer">Generated</div>
</body></html>`;

test("prepareArticle swaps classes for inline styles and drops the h1/style block", () => {
  const { title, body } = prepareArticle(manual);
  assert.equal(title, "Hire & Onboard");
  assert.ok(!body.includes("<h1>"));
  assert.ok(!body.includes("<style"));
  assert.ok(!/class="t2p-/.test(body));
  assert.match(body, /<img style="width:100%;height:auto;/);
  assert.match(body, /src="data:image\/png;base64,AAAA"/);
  assert.match(body, /border-left:3px solid #d0d7de/);
  assert.ok(!body.includes("<section"));
});

test("prepareArticle rejects a class it doesn't know, so generator drift is loud", () => {
  assert.throws(() => prepareArticle(manual.replace("t2p-footer", "t2p-brand-new")), /Unmapped class/);
});

test("prepareArticle rejects non-manual html", () => {
  assert.throws(() => prepareArticle("<p>hi</p>"), /Not a tour2playwright manual/);
});

test("filename and name helpers", () => {
  assert.deepEqual(parseManualFilename("employee.si_LK.html"), { slug: "employee", lang: "si_LK" });
  assert.equal(parseManualFilename(".knowledge-map.json"), null);
  assert.equal(articleName("Employee", "ta_IN"), "Employee (Tamil)");
  assert.equal(articleName("Employee", "fr_FR"), "Employee (fr_FR)");
});

test("parseArticleRef accepts ids, urls and root", () => {
  assert.equal(parseArticleRef("370"), 370);
  assert.equal(parseArticleRef("https://x.odoo.com/knowledge/article/370"), 370);
  assert.equal(parseArticleRef("https://x.odoo.com/web#id=370&model=knowledge.article"), 370);
  assert.equal(parseArticleRef("root"), false);
  assert.throws(() => parseArticleRef("nope"), /Can't read an article id/);
});
