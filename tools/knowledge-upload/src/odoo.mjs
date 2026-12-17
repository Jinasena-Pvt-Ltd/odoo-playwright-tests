// Tiny JSON-RPC client over Odoo's /jsonrpc endpoint (works with a password
// or an API key — API keys can't be used for web-session login).
let nextId = 1;

export class Odoo {
  constructor({ url, db, login, key }) {
    this.url = url;
    this.db = db;
    this.login = login;
    this.key = key;
    this.uid = null;
  }

  async #rpc(service, method, args) {
    const res = await fetch(`${this.url}/jsonrpc`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ jsonrpc: "2.0", method: "call", id: nextId++, params: { service, method, args } }),
    });
    if (!res.ok) throw new Error(`HTTP ${res.status} from ${this.url}/jsonrpc`);
    const json = await res.json();
    if (json.error) throw new Error(json.error.data?.message || json.error.message || "Odoo RPC error");
    return json.result;
  }

  async authenticate() {
    const uid = await this.#rpc("common", "login", [this.db, this.login, this.key]);
    if (!uid) throw new Error(`Odoo login failed for "${this.login}" on database "${this.db}"`);
    this.uid = uid;
    return uid;
  }

  async call(model, method, args = [], kwargs = {}) {
    if (!this.uid) await this.authenticate();
    return this.#rpc("object", "execute_kw", [this.db, this.uid, this.key, model, method, args, kwargs]);
  }
}
