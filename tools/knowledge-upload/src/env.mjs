// Minimal zero-dependency .env loader (same approach as tools/tour2playwright).
// Reads KEY=VALUE lines from the repo-root .env into process.env without
// overwriting variables already present in the real environment, then
// resolves which Odoo instance + credentials the upload should use.
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
// tools/knowledge-upload/src -> tools/knowledge-upload -> tools -> repo root
export const REPO_ROOT = path.resolve(__dirname, "..", "..", "..");

function parseEnv(text) {
  const out = {};
  for (const raw of text.split(/\r?\n/)) {
    const line = raw.trim();
    if (!line || line.startsWith("#")) continue;
    const eq = line.indexOf("=");
    if (eq === -1) continue;
    const key = line.slice(0, eq).trim();
    let val = line.slice(eq + 1).trim();
    if ((val.startsWith('"') && val.endsWith('"')) || (val.startsWith("'") && val.endsWith("'"))) {
      val = val.slice(1, -1);
    }
    out[key] = val;
  }
  return out;
}

const envPath = path.join(REPO_ROOT, ".env");
if (fs.existsSync(envPath)) {
  for (const [k, v] of Object.entries(parseEnv(fs.readFileSync(envPath, "utf8")))) {
    if (process.env[k] === undefined) process.env[k] = v;
  }
}

/**
 * Which instance to publish to.
 *  - If KNOWLEDGE_ODOO_URL is set, ALL of KNOWLEDGE_ODOO_DB / _LOGIN / _API_KEY
 *    must be set too. Credentials are never mixed across the two sets, so a
 *    test-instance password can't be sent to a different host.
 *  - Otherwise fall back to the test instance the suite already uses.
 */
export function resolveTarget(env = process.env) {
  if (env.KNOWLEDGE_ODOO_URL) {
    const missing = ["KNOWLEDGE_ODOO_DB", "KNOWLEDGE_ODOO_LOGIN", "KNOWLEDGE_ODOO_API_KEY"].filter((k) => !env[k]);
    if (missing.length) {
      throw new Error(`KNOWLEDGE_ODOO_URL is set, so these must be set too: ${missing.join(", ")}`);
    }
    return {
      url: env.KNOWLEDGE_ODOO_URL.replace(/\/+$/, ""),
      db: env.KNOWLEDGE_ODOO_DB,
      login: env.KNOWLEDGE_ODOO_LOGIN,
      key: env.KNOWLEDGE_ODOO_API_KEY,
      source: "KNOWLEDGE_* variables",
    };
  }
  const missing = ["ODOO_BASE_URL", "ODOO_DB", "ADMIN_EMAIL", "ADMIN_PASSWORD"].filter((k) => !env[k]);
  if (missing.length) throw new Error(`No target instance configured. Missing: ${missing.join(", ")}`);
  return {
    url: env.ODOO_BASE_URL.replace(/\/+$/, ""),
    db: env.ODOO_DB,
    login: env.ADMIN_EMAIL,
    key: env.ADMIN_PASSWORD,
    source: "ODOO_* test-instance variables",
  };
}
