#!/usr/bin/env node
// knowledge-upload CLI — publish generated guides into Odoo Knowledge.
//
//   node src/cli.mjs whoami
//   node src/cli.mjs tree   [--parent <id|url>] [--search <text>]
//   node src/cli.mjs upload <domain> <slug> [--lang en_US,si_LK|all]
//                           [--parent <id|url|root>] [--article <id|url>] [--yes]
//
// `upload` is a dry run unless --yes is given. It never deletes or moves
// articles, and only updates articles it created itself (tracked in
// src/modules/<domain>/documentation/.knowledge-map.json) or one you name
// explicitly with --article.
import fs from "node:fs";
import path from "node:path";
import { REPO_ROOT, resolveTarget } from "./env.mjs";
import { Odoo } from "./odoo.mjs";
import { prepareArticle, parseManualFilename, articleName } from "./prepare.mjs";
import { parseArticleRef } from "./refs.mjs";

// Other people's private articles are never offered as destinations.
const PUBLIC = ["workspace", "shared"];
const MODEL = "knowledge.article";

function parseArgs(argv) {
  const pos = [];
  const flags = {};
  for (let i = 0; i < argv.length; i++) {
    const a = argv[i];
    if (!a.startsWith("--")) pos.push(a);
    else if (a === "--yes") flags.yes = true;
    else flags[a.slice(2)] = argv[++i];
  }
  return { pos, flags };
}

const label = (a) => `${a.icon ? a.icon + " " : ""}${a.name || "(untitled)"}`;
const mb = (n) => `${(n / 1024 / 1024).toFixed(2)} MB`;

async function pathOf(odoo, id) {
  if (id === false) return "(top level of Workspace)";
  const parts = [];
  for (let depth = 0; id && depth < 12; depth++) {
    const [a] = await odoo.call(MODEL, "read", [[id], ["name", "icon", "parent_id"]]);
    if (!a) break;
    parts.unshift(label(a));
    id = a.parent_id ? a.parent_id[0] : false;
  }
  return parts.join(" > ");
}

async function cmdWhoami(odoo, target) {
  const uid = await odoo.authenticate();
  const [u] = await odoo.call("res.users", "read", [[uid], ["name", "login"]]);
  const canCreate = await odoo.call(MODEL, "check_access_rights", ["create"], { raise_exception: false });
  console.log(`Instance : ${target.url}`);
  console.log(`Database : ${target.db}`);
  console.log(`Source   : ${target.source}`);
  console.log(`User     : ${u.name} <${u.login}> (uid ${uid})`);
  console.log(`Can create Knowledge articles: ${canCreate ? "yes" : "NO"}`);
}

async function cmdTree(odoo, target, flags) {
  let domain;
  let heading;
  if (flags.search) {
    domain = [["name", "ilike", flags.search], ["category", "in", PUBLIC]];
    heading = `Articles matching "${flags.search}"`;
  } else if (flags.parent !== undefined) {
    const id = parseArticleRef(flags.parent);
    domain = id === false ? [["parent_id", "=", false], ["category", "in", PUBLIC]] : [["parent_id", "=", id]];
    heading = `Inside: ${await pathOf(odoo, id)}`;
  } else {
    domain = [["parent_id", "=", false], ["category", "in", PUBLIC]];
    heading = "Top-level Workspace / Shared articles";
  }
  const rows = await odoo.call(MODEL, "search_read", [domain], {
    fields: ["name", "icon", "parent_id", "child_ids"],
    order: "sequence,id",
    limit: 200,
  });
  console.log(`${target.url}\n${heading}\n`);
  if (!rows.length) return console.log("(nothing here)");
  for (const r of rows) {
    const where = flags.search && r.parent_id ? `   in: ${r.parent_id[1]}` : "";
    const kids = r.child_ids.length ? `   [${r.child_ids.length} sub-article${r.child_ids.length === 1 ? "" : "s"}]` : "";
    console.log(`${String(r.id).padStart(5)}  ${label(r)}${kids}${where}`);
  }
}

function findManuals(docsDir, slug, langFlag) {
  const all = fs.existsSync(docsDir)
    ? fs.readdirSync(docsDir).map((f) => ({ f, p: parseManualFilename(f) })).filter((x) => x.p && x.p.slug === slug)
    : [];
  const wanted = langFlag === "all" ? null : (langFlag || "en_US").split(",");
  const picked = all.filter((x) => !wanted || wanted.includes(x.p.lang));
  if (!picked.length) {
    const have = all.map((x) => x.f).join(", ") || "none";
    throw new Error(`No manual for "${slug}" (${langFlag || "en_US"}) in ${docsDir}. Available: ${have}`);
  }
  return picked.map((x) => ({ file: x.f, lang: x.p.lang }));
}

async function cmdUpload(odoo, target, pos, flags) {
  const [domain, slug] = pos;
  if (!domain || !slug) throw new Error("usage: upload <domain> <slug> [--lang ..] [--parent ..] [--article ..] [--yes]");
  const docsDir = path.join(REPO_ROOT, "src", "modules", domain, "documentation");
  const manuals = findManuals(docsDir, slug, flags.lang);
  const mapPath = path.join(docsDir, ".knowledge-map.json");
  const map = fs.existsSync(mapPath) ? JSON.parse(fs.readFileSync(mapPath, "utf8")) : {};
  const mine = (map[target.url] ??= {});

  const explicitId = flags.article !== undefined ? parseArticleRef(flags.article) : undefined;
  if (explicitId === false) throw new Error("--article needs a real article id, not root");
  if (explicitId !== undefined && manuals.length !== 1) throw new Error("--article overwrites one article, so pick exactly one --lang");
  const parentId = flags.parent !== undefined ? parseArticleRef(flags.parent) : undefined;

  // Build the plan first; nothing is written until it's printed and --yes is given.
  const plan = [];
  for (const m of manuals) {
    const { title, body } = prepareArticle(fs.readFileSync(path.join(docsDir, m.file), "utf8"));
    const name = articleName(title, m.lang);
    let action;
    let id;
    if (explicitId !== undefined) {
      action = "OVERWRITE";
      id = explicitId;
    } else if (mine[m.file] && (await odoo.call(MODEL, "search", [[["id", "=", mine[m.file].id]]])).length) {
      action = "UPDATE";
      id = mine[m.file].id;
    } else {
      if (parentId === undefined) {
        throw new Error(`Choose a destination for "${name}": pass --parent <id|url|root> (see: node src/cli.mjs tree)`);
      }
      action = mine[m.file] ? "RE-CREATE (previous article is gone)" : "CREATE";
    }
    plan.push({ ...m, name, body, action, id });
  }

  if (parentId !== undefined && parentId !== false) {
    const [p] = await odoo.call(MODEL, "read", [[parentId], ["category"]]).catch(() => []);
    if (!p || !PUBLIC.includes(p.category)) throw new Error(`Article ${parentId} isn't a Workspace/Shared article you can publish under`);
  }

  console.log(`Target : ${target.url}  (db ${target.db}, ${target.source})`);
  if (parentId !== undefined) console.log(`Parent : ${await pathOf(odoo, parentId)}`);
  console.log("");
  for (const p of plan) {
    let extra = "";
    if (p.id) {
      const [a] = await odoo.call(MODEL, "read", [[p.id], ["name", "parent_id", "body"]]);
      if (!a) throw new Error(`Article ${p.id} not found`);
      extra = `  -> article ${p.id} "${a.name}" in ${await pathOf(odoo, a.parent_id ? a.parent_id[0] : false)}` +
        (p.action === "OVERWRITE" ? `  (replaces ${mb((a.body || "").length)} of existing content)` : "");
    }
    console.log(`${p.action.padEnd(10)} "${p.name}"  from ${p.file}  (${mb(p.body.length)})${extra}`);
  }

  if (!flags.yes) {
    console.log("\nDry run — nothing was written. Re-run with --yes to apply.");
    return;
  }

  console.log("");
  for (const p of plan) {
    let id = p.id;
    if (p.action === "UPDATE" || p.action === "OVERWRITE") {
      await odoo.call(MODEL, "write", [[id], { body: p.body }]);
    } else {
      const vals = { name: p.name, body: p.body };
      if (parentId) vals.parent_id = parentId;
      id = await odoo.call(MODEL, "create", [vals]);
    }
    const [back] = await odoo.call(MODEL, "read", [[id], ["body"]]);
    const sent = (p.body.match(/<img/g) || []).length;
    const stored = ((back.body || "").match(/<img/g) || []).length;
    if (stored !== sent) throw new Error(`Article ${id}: sent ${sent} images but ${stored} were stored`);
    mine[p.file] = { id, name: p.name, updated: new Date().toISOString() };
    fs.writeFileSync(mapPath, JSON.stringify(map, null, 2) + "\n");
    console.log(`${p.action === "CREATE" ? "created" : "updated"} ${target.url}/knowledge/article/${id}  (${stored} images verified)`);
  }
}

async function main() {
  const [cmd, ...rest] = process.argv.slice(2);
  const { pos, flags } = parseArgs(rest);
  if (!["whoami", "tree", "upload"].includes(cmd)) {
    console.error("Usage:\n  whoami\n  tree [--parent <id|url|root>] [--search <text>]\n  upload <domain> <slug> [--lang en_US,si_LK|all] [--parent <id|url|root>] [--article <id|url>] [--yes]");
    process.exit(cmd ? 1 : 0);
  }
  const target = resolveTarget();
  const odoo = new Odoo(target);
  if (cmd === "whoami") await cmdWhoami(odoo, target);
  else if (cmd === "tree") await cmdTree(odoo, target, flags);
  else await cmdUpload(odoo, target, pos, flags);
}

main().catch((e) => {
  console.error(`Error: ${e.message}`);
  process.exit(1);
});
