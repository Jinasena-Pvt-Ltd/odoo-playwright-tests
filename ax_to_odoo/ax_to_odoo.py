#!/usr/bin/env python3
"""
AX -> Odoo 17 sales migration (sale orders -> invoices -> payments) over XML-RPC.

  python ax_to_odoo.py --offline                 # parse files only, print plan, no connection
  python ax_to_odoo.py                           # connect, preflight + read-only dry run
  python ax_to_odoo.py --commit --limit 3        # write the first 3 orders
  python ax_to_odoo.py --commit                  # write everything (safe to re-run)

Needs: pip install openpyxl     Credentials: env vars ODOO_URL, ODOO_DB, ODOO_USER, ODOO_API_KEY
"""
import argparse, csv, json, os, re, sys, urllib.request, xmlrpc.client
from collections import defaultdict
from datetime import datetime
import openpyxl

HERE = os.path.dirname(os.path.abspath(__file__))


def load_env(path=os.path.join(HERE, ".env")):
    """Read KEY=value lines from .env (next to the scripts) into the environment.
    Values in .env win over variables set earlier in the console, so the file is the one place to edit."""
    if not os.path.exists(path):
        return False
    with open(path, encoding="utf-8-sig") as fh:
        for line in fh:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, val = line.partition("=")
            key = key.strip()
            if key.lower().startswith("export "):
                key = key[7:].strip()
            val = val.strip()
            if len(val) >= 2 and val[0] == val[-1] and val[0] in "\"'":
                val = val[1:-1]
            os.environ[key] = val
    return True


ENV_LOADED = load_env()
CSV_COLS = ["so", "order_date", "cust", "cust_name", "currency", "status", "line_no", "item",
            "line_text", "item_name", "qty", "uom", "unit_price", "line_amount", "inv_qty",
            "inv_line_amount", "inv_no", "inv_date", "inv_amount", "paid", "outstanding",
            "settle_date", "voucher", "pay_journal", "pay_method", "pay_ref", "bank_acct"]


def null(v):
    return None if v in (None, "", "NULL") else v


def d(v):
    v = null(v)
    if v is None:
        return None
    return v.date() if isinstance(v, datetime) else datetime.strptime(str(v)[:10], "%Y-%m-%d").date()


def num(v):
    v = null(v)
    return None if v is None else float(v)


# ---------------------------------------------------------------- parsing
def read_csv(path):
    """Headerless UTF-16 export; item descriptions contain raw line breaks, so a new
    record is detected by its '<SO>_<company>,<date>' prefix and physical lines are re-joined."""
    txt = open(path, encoding="utf-16", newline="").read().replace("\r\n", "\n")
    recs, cur = [], ""
    for line in txt.split("\n"):
        if re.match(r"^[A-Za-z0-9]+_\d{3},\d{4}-\d\d-\d\d ", line):
            if cur:
                recs.append(cur)
            cur = line
        elif cur:
            cur += "\n" + line
    if cur:
        recs.append(cur)
    out = []
    for r in recs:
        parts = r.split(",")
        if len(parts) != len(CSV_COLS):
            raise ValueError(f"Bad CSV record ({len(parts)} fields, expected {len(CSV_COLS)}): {r[:80]!r}")
        out.append(dict(zip(CSV_COLS, parts)))
    return out


def read_lines_xlsx(path):
    """Item-lines workbook (same 27 columns, same order as the old CSV, with a header row)."""
    ws = openpyxl.load_workbook(path, read_only=True, data_only=True).active
    rows = list(ws.iter_rows(values_only=True))
    if len(rows[0]) < len(CSV_COLS):
        raise ValueError(f"{path}: expected {len(CSV_COLS)} columns, found {len(rows[0])}")
    return [dict(zip(CSV_COLS, ["" if v is None else v for v in r])) for r in rows[1:] if r[0]]


def read_lines(path):
    return read_csv(path) if path.lower().endswith(".csv") else read_lines_xlsx(path)


def read_xlsx(path):
    ws = openpyxl.load_workbook(path, read_only=True).active
    rows = list(ws.iter_rows(values_only=True))
    hdr = rows[0]
    return [dict(zip(hdr, r)) for r in rows[1:] if r[0]]


def build_orders(csv_path, xlsx_path, exclude=()):
    """-> {so_no: order dict}. The lines file repeats each item line once per payment row, so lines are
    de-duplicated on (SO, line_no); payments come from the xlsx, de-duplicated on (invoice, voucher).
    Orders starting with an `exclude` prefix (e.g. "A" = repair orders, not sales) are dropped."""
    orders = {}
    skipped = set()
    for r in read_lines(csv_path):
        if str(r["so"]).startswith(tuple(exclude)):
            skipped.add(r["so"]); continue
        o = orders.setdefault(r["so"], dict(
            so=r["so"], date=d(r["order_date"]), cust=r["cust"], cust_name=r["cust_name"].strip(),
            currency=r["currency"], status=r["status"], lines={}, inv_no=None, inv_date=None,
            inv_amount=None, term=None, payments={}))
        ln = float(r["line_no"])
        if ln not in o["lines"]:
            qty, price, net = float(r["qty"]), float(r["unit_price"]), float(r["line_amount"])
            gross = qty * price
            o["lines"][ln] = dict(
                no=ln, item=r["item"].strip(), name=r["item_name"].strip(),
                text=r["line_text"].strip(), uom=r["uom"], qty=qty, price=price, net=net,
                discount=round((1 - net / gross) * 100, 4) if gross else 0.0)
        if null(r["inv_no"]):
            o["inv_no"], o["inv_date"], o["inv_amount"] = r["inv_no"], d(r["inv_date"]), num(r["inv_amount"])
    for x in read_xlsx(xlsx_path):
        o = orders.get(x["Sales_Order"])
        if o is None:
            if str(x["Sales_Order"]).startswith(tuple(exclude)):
                skipped.add(x["Sales_Order"])
            else:
                print(f"WARN payments-file order {x['Sales_Order']} has no item lines - not imported", file=sys.stderr)
            continue
        o["term"] = null(x["Payment_Term"])
        v = null(x["Payment_Voucher"])
        if v:
            key = (x["Invoice_No"], v)
            p = o["payments"].setdefault(key, dict(
                voucher=v, date=d(x["Payment_Date"]), journal=null(x["Payment_Method"]),
                amount=0.0, text=null(x["Payment_Text"]), settle=d(x["Settlement_Date"])))
            p["amount"] += num(x["Amonut_Settle_to_this_Invoice"]) or 0.0
    for o in orders.values():
        o["payments"] = sorted(o["payments"].values(), key=lambda p: (p["date"], p["voucher"]))
    if skipped:
        print(f"Excluded (not sales orders): {', '.join(sorted(skipped))}")
    return orders


# ---------------------------------------------------------------- branch / journal rule
def ax_branch(x):
    """AX branch code from the AX invoice number: 26AUG_RCTM_00008 -> RCTM."""
    m = re.search(r"_([A-Z]{2,6})_\d+$", str(x.get("inv_no") or ""))
    return m.group(1) if m else None


def expected_journal(x, p, cfg):
    """Odoo journal code an AX payment should be in: from the AX payment method only
    (C-CASHBOC -> BOC, C-CASHCOMM -> COMM); no method -> default_payment_journal."""
    return cfg.get("journal_map", {}).get(p["journal"]) or cfg.get("default_payment_journal")


# ---------------------------------------------------------------- odoo client
class UrllibTransport(xmlrpc.client.Transport):
    """XML-RPC over urllib, so Windows system proxy settings / HTTPS_PROXY are honoured
    (the stock transport connects directly and fails behind a corporate proxy)."""
    def __init__(self, scheme):
        super().__init__()
        self._scheme = scheme

    def request(self, host, handler, request_body, verbose=False):
        self.verbose = verbose
        req = urllib.request.Request(f"{self._scheme}://{host}{handler}", data=request_body,
                                     headers={"Content-Type": "text/xml", "User-Agent": "ax-odoo-import"})
        with urllib.request.urlopen(req, timeout=300) as resp:
            return self.parse_response(resp)


class Odoo:
    def __init__(self, url, db, user, key):
        self.db, self.key = db, key
        tr = UrllibTransport(url.split("://")[0])
        common = xmlrpc.client.ServerProxy(f"{url}/xmlrpc/2/common", transport=tr, allow_none=True)
        self.uid = common.authenticate(db, user, key, {})
        if not self.uid:
            msg = ["Authentication failed (server reached, but it rejected the login)."]
            try:
                v = common.version()
                msg.append(f"Server is Odoo {v.get('server_version')} - so the address is right.")
            except Exception as e:
                msg.append(f"Could not read server version: {e}")
            msg.append(f"Key length: {len(key)} characters (an Odoo API key is normally 40).")
            for alt in {user.lower(), user.strip()} - {user}:
                if common.authenticate(db, alt, key, {}):
                    msg.append(f"BUT the login works as {alt!r} - set ODOO_USER to that.")
                    break
            else:
                msg.append("Check: (1) ODOO_USER is your exact Odoo login, shown in Settings > Users;")
                msg.append("       (2) the key was created in THIS database by the same user;")
                msg.append("       (3) the database name: " + repr(db))
            sys.exit("\n".join(msg))
        self.m = xmlrpc.client.ServerProxy(f"{url}/xmlrpc/2/object", transport=tr, allow_none=True)

    def call(self, model, method, args=None, **kw):
        try:
            return self.m.execute_kw(self.db, self.uid, self.key, model, method, args or [], kw)
        except xmlrpc.client.Fault as e:
            # Odoo cannot send some results over XML-RPC (None from action_post, or a recordset from
            # reconcile). The action itself has already run and been committed, so treat it as success.
            if "cannot marshal" in str(e.faultString):
                return None
            raise

    def search(self, model, domain, **kw):
        return self.call(model, "search", [domain], **kw)

    def read(self, model, ids, fields):
        return self.call(model, "read", [ids], fields=fields)

    def one(self, model, domain, fields=("id",)):
        r = self.call(model, "search_read", [domain], fields=list(fields), limit=1)
        return r[0] if r else None

    def create(self, model, vals, **kw):
        return self.call(model, "create", [vals], **kw)

    def write(self, model, ids, vals, **kw):
        return self.call(model, "write", [ids, vals], **kw)


def link_invoice(o, so_id, inv_id, commit):
    """Connect an invoice that already existed in Odoo (made before this migration, its old sales order
    deleted) to the migrated sales order: each invoice line points at the order line with the same product,
    and the invoice's Source Document becomes the order number. Amounts are not touched."""
    so = o.read("sale.order", [so_id], ["name", "order_line", "invoice_ids"])[0]
    if inv_id in so["invoice_ids"]:
        return []
    inv = o.read("account.move", [inv_id], ["name", "invoice_origin", "invoice_line_ids"])[0]
    sols = [l for l in o.read("sale.order.line", so["order_line"], ["product_id", "display_type"])
            if not l["display_type"] and l["product_id"]]
    by_product = defaultdict(list)
    for l in sols:
        by_product[l["product_id"][0]].append(l["id"])
    links, unmatched = [], []
    for il in o.read("account.move.line", inv["invoice_line_ids"], ["product_id", "display_type", "sale_line_ids"]):
        if il["display_type"] != "product":
            continue
        match = by_product.get(il["product_id"] and il["product_id"][0])
        if match:
            links.append((il["id"], match.pop(0) if len(match) > 1 else match[0]))
        else:
            unmatched.append(il["product_id"] and il["product_id"][1])
    if unmatched or not links:
        return [f"NOT linked: invoice {inv['name']} has lines not on {so['name']}: {unmatched or 'no product lines'}"]
    if not commit:
        return [f"would link invoice {inv['name']} (origin {inv['invoice_origin']}) to {so['name']}"]
    for line_id, sol_id in links:
        o.write("account.move.line", [line_id], {"sale_line_ids": [(6, 0, [sol_id])]})
    o.write("account.move", [inv_id], {"invoice_origin": so["name"]})
    status = o.read("sale.order", [so_id], ["invoice_status"])[0]["invoice_status"]
    return [f"linked invoice {inv['name']} to {so['name']} (order now: {status})"]


# ---------------------------------------------------------------- importer
class Importer:
    def __init__(self, odoo, cfg, commit):
        self.o, self.cfg, self.commit = odoo, cfg, commit
        self.partners, self.products, self.terms, self.journals = {}, {}, {}, {}
        self.tax_id = self.pricelist_id = self.adv_journal = self.adv_account = self.default_journal_id = None
        self.rounding_acc = self.rounding_journal = None
        self.types_only = False
        self.note_field, self.note_html = "note", True
        self.qtype = self.ptype = None   # (field name, value) / (field name, {"Cash": v, "Credit": v})

    # -- quotation type and cash/credit: fields are found by their on-screen label
    def find_field(self, fields, labels):
        wanted = [l.lower() for l in labels]
        for w in wanted:
            for name, f in fields.items():
                if f["string"].strip().lower() == w and f["type"] in ("selection", "many2one", "char"):
                    return name, f
        return None, None

    def field_value(self, f, label):
        if f["type"] == "char":
            return label
        if f["type"] == "selection":
            for key, text in f["selection"]:
                if label.lower() in (str(key).lower(), text.lower()):
                    return key
            return None
        found = self.o.call(f["relation"], "name_search", [label], operator="=ilike", limit=2)
        return found[0][0] if len(found) == 1 else None

    def options(self, f):
        if f["type"] == "selection":
            return [text for _, text in f["selection"]]
        return [n for _, n in self.o.call(f["relation"], "name_search", [""], limit=20)]

    def resolve_types(self):
        errs = []
        fields = self.o.call("sale.order", "fields_get", [], attributes=["string", "type", "selection", "relation"])
        hint = ", ".join(f"{f['string']} ({n})" for n, f in sorted(fields.items())
                         if "type" in f["string"].lower() or "payment" in f["string"].lower())

        name, f = self.find_field(fields, [self.cfg.get("quotation_type_label", "Quotation Type")])
        if not name:
            errs.append(f"Quotation Type field not found. Similar fields: {hint}")
        else:
            val = self.field_value(f, self.cfg.get("quotation_type_value", "Sales"))
            if val is None:
                errs.append(f"No single quotation type 'Sales'. Options: {self.options(f)}")
            else:
                self.qtype = (name, val)

        labels = [self.cfg["payment_type_label"]] if self.cfg.get("payment_type_label") else \
            ["Order Payment Type", "Payment Type", "Order Type"]
        name, f = self.find_field(fields, labels)
        if not name:
            errs.append(f"Payment type field not found; set payment_type_label in config.json. Similar fields: {hint}")
        else:
            vals = {k: self.field_value(f, k) for k in ("Cash", "Credit")}
            if None in vals.values():
                errs.append(f"'{f['string']}' has no single Cash/Credit option. Options: {self.options(f)}")
            else:
                self.ptype = (name, vals)
        return errs

    # -- Odoo numbering: SO gets the next Odoo number (S00xxx); the AX number goes into the notes
    def resolve_note_field(self):
        fields = self.o.call("sale.order", "fields_get", [], attributes=["string", "type"])
        want = self.cfg.get("ax_note_field")
        if want:
            if want not in fields:
                return [f"ax_note_field '{want}' is not a field on sale.order"]
            self.note_field = want
        else:  # a field labelled "Notes", else the standard Terms & Conditions field
            self.note_field = next((n for n, f in fields.items() if f["string"].strip().lower() == "notes"
                                    and f["type"] in ("text", "html", "char")), "note")
        self.note_html = fields[self.note_field]["type"] == "html"
        print(f"AX order number will be written to sale.order.{self.note_field} "
              f"('{fields[self.note_field]['string']}')")
        return []

    def ax_note(self, x, current=""):
        text = f"AX Sales Order: {x['so']}"
        current = current or ""
        if x["so"] in current:
            return None  # already there
        if self.note_html:
            return f"<p>{text}</p>" + current
        return text + ("\n" + current if current else "")

    def renumber(self, so_id, x):
        """Give orders created with the AX number an Odoo number and keep the AX number in the notes.
        Invoices and deliveries that point at the old name are updated too."""
        if self.cfg.get("keep_ax_so_number", False):
            return []
        o, log = self.o, []
        cur = o.read("sale.order", [so_id], ["name", self.note_field])[0]
        note = self.ax_note(x, cur[self.note_field] or "")
        if cur["name"] == x["so"]:
            if not self.commit:
                return ["would get an Odoo number (AX number to notes)"]
            new = o.call("ir.sequence", "next_by_code", ["sale.order"])
            if not new:
                raise RuntimeError("No ir.sequence with code 'sale.order'")
            vals = {"name": new}
            if note: vals[self.note_field] = note
            o.write("sale.order", [so_id], vals)
            for model in ("account.move", "stock.picking"):
                fld = "invoice_origin" if model == "account.move" else "origin"
                ids = o.search(model, [(fld, "=", x["so"])])
                if ids: o.write(model, ids, {fld: new})
            log.append(f"renumbered {x['so']} -> {new}")
        elif note:
            if not self.commit:
                return ["would add AX number to notes"]
            o.write("sale.order", [so_id], {self.note_field: note})
            log.append("AX number added to notes")
        return log

    def pay_type(self, x):
        """Cash when the payment term means pay today, otherwise Credit."""
        if x["term"]:
            term = self.cfg["payment_term_map"].get(x["term"], x["term"])
        else:
            term = self.cfg.get("default_payment_term", "Immediate Payment")
        cash = [t.lower() for t in self.cfg.get("cash_terms", ["Immediate Payment", "Cash"])]
        return "Cash" if term.lower() in cash else "Credit"

    def type_vals(self, x):
        return {self.qtype[0]: self.qtype[1], self.ptype[0]: self.ptype[1][self.pay_type(x)]}

    def set_types(self, so_id, x):
        """Write only what differs, so re-runs are quiet."""
        want = self.type_vals(x)
        cur = self.o.read("sale.order", [so_id], list(want))[0]
        diff = {k: v for k, v in want.items()
                if (cur[k][0] if isinstance(cur[k], list) else cur[k]) != v}
        if not diff:
            return []
        if not self.commit:
            return [f"would set Sales / {self.pay_type(x)}"]
        self.o.write("sale.order", [so_id], diff)
        return [f"set Sales / {self.pay_type(x)}"]

    def pending(self, x, so):
        """Dry run for an order already in Odoo: read only."""
        out = ["would confirm SO"] if so["state"] in ("draft", "sent") else []
        if not x["inv_no"]:
            return out
        inv = self.o.one("account.move", [("ref", "=", x["inv_no"]), ("move_type", "=", "out_invoice")], ["id", "state"])
        if not inv:
            return out + self._plan(x)
        if inv["state"] == "draft":
            out.append("would post invoice")
        for p in x["payments"]:
            memo = f"{p['voucher']} | {x['inv_no']}"
            if self.is_adv(p):
                done = all(self.o.one("account.move", [("ref", "=", r), ("move_type", "=", "entry")])
                           for r in (memo, "SETTLE " + memo))
            else:
                done = self.payment_exists(p["voucher"], inv["id"])
            if not done:
                out.append(f"payment not in Odoo yet: {memo} {p['amount']}")
        return out

    # -- preflight: resolve reference data, report anything missing
    def preflight(self, orders):
        o, errs = self.o, []
        errs += self.resolve_types()
        errs += self.resolve_note_field()
        tax_name = self.cfg.get("sales_tax_name")
        dom = [("type_tax_use", "=", "sale"), ("amount_type", "=", "percent"), ("active", "=", True)]
        dom += [("name", "=", tax_name)] if tax_name else [("amount", "=", self.cfg.get("sales_tax_percent", 18)),
                                                            ("price_include", "=", False)]
        t = o.one("account.tax", dom)
        if t:
            self.tax_id = t["id"]
        else:
            errs.append(f"No sales tax found for {tax_name or str(self.cfg.get('sales_tax_percent', 18)) + '%'}")
        pl = o.one("product.pricelist", [("currency_id.name", "=", "LKR")])
        self.pricelist_id = pl["id"] if pl else None
        if not pl:
            print("NOTE: no LKR pricelist found; Odoo will use the customer's default pricelist.")
        for ax_code, odoo_code in self.cfg["journal_map"].items():
            j = o.one("account.journal", [("code", "=", odoo_code), ("type", "in", ["bank", "cash"])])
            if j:
                self.journals[ax_code] = j["id"]
            else:
                errs.append(f"Odoo bank/cash journal with code '{odoo_code}' (for AX '{ax_code}') not found")
        if self.cfg.get("advance_journal"):
            j = o.one("account.journal", [("code", "=", self.cfg["advance_journal"])])
            a = o.one("account.account", [("code", "=", self.cfg["advance_account_code"])])
            if j: self.adv_journal = j["id"]
            else: errs.append(f"Advance journal '{self.cfg['advance_journal']}' not found")
            if a: self.adv_account = a["id"]
            else: errs.append(f"Advance account '{self.cfg['advance_account_code']}' not found")
        if self.cfg.get("rounding_account_code"):
            a = o.one("account.account", [("code", "=", self.cfg["rounding_account_code"])])
            if a: self.rounding_acc = a["id"]
            else: errs.append(f"rounding_account_code '{self.cfg['rounding_account_code']}' not found")
            j = o.one("account.journal", [("code", "=", self.cfg.get("rounding_journal", "MISC"))])
            if j: self.rounding_journal = j["id"]
            else: errs.append(f"rounding_journal '{self.cfg.get('rounding_journal', 'MISC')}' not found")
        else:
            print("NOTE: no rounding_account_code in config.json - AX whole-rupee rounding differences "
                  "(0.16-0.40) will stay open on some invoices.")
        dj = self.cfg.get("default_payment_journal")
        if dj:
            j = o.one("account.journal", [("code", "=", dj), ("type", "in", ["bank", "cash"])])
            if j: self.default_journal_id = j["id"]
            else: errs.append(f"default_payment_journal '{dj}' not found as a bank/cash journal")
        blank = [x["so"] for x in orders.values() for p in x["payments"] if not p["journal"]]
        if blank and not dj:
            errs.append(f"Payments with no AX payment method on orders {sorted(set(blank))}: "
                        "set \"default_payment_journal\" in config.json to an Odoo journal short code")
        used = {p["journal"] for x in orders.values() for p in x["payments"] if p["journal"]}
        for miss in used - set(self.cfg["journal_map"]):
            errs.append(f"AX payment method '{miss}' has no entry in journal_map")
        for ax_term in {x["term"] for x in orders.values() if x["term"]}:
            name = self.cfg["payment_term_map"].get(ax_term)
            pt = o.one("account.payment.term", [("name", "=", name)]) if name else None
            if pt:
                self.terms[ax_term] = pt["id"]
            elif name and self.cfg.get("create_missing_terms") and self.commit:
                self.terms[ax_term] = self.make_term(name, ax_term)
            else:
                errs.append(f"Payment term '{ax_term}' -> '{name}' not found in Odoo")
        if any(x["term"] is None for x in orders.values()):
            nm = self.cfg.get("default_payment_term", "Immediate Payment")
            pt = o.one("account.payment.term", [("name", "=", nm)])
            if pt: self.terms[None] = pt["id"]
            else: errs.append(f"default_payment_term '{nm}' not found (needed for orders with no AX payment term)")
        missing_c = missing_p = 0
        for code in {x["cust"] for x in orders.values()}:
            r = o.one("res.partner", [("ref", "=", code)])
            if r: self.partners[code] = r["id"]
            else: missing_c += 1
        for code in {l["item"] for x in orders.values() for l in x["lines"].values()}:
            r = o.one("product.product", [("default_code", "=", code)])
            if r: self.products[code] = r["id"]
            else: missing_p += 1
        print(f"Customers: {len(self.partners)} found, {missing_c} to create | "
              f"Products: {len(self.products)} found, {missing_p} to create")
        return errs

    def make_term(self, name, ax_term):
        days = int(re.sub(r"\D", "", ax_term) or 0)
        f = self.o.call("account.payment.term.line", "fields_get", [], attributes=["type"])
        dayf = "nb_days" if "nb_days" in f else "days"
        return self.o.create("account.payment.term", {"name": name,
                             "line_ids": [(0, 0, {"value": "balance", dayf: days})]})

    def partner(self, x):
        if x["cust"] not in self.partners and self.commit:
            company = bool(re.search(r"\b(PVT|LTD|LIMITED)\b", x["cust_name"].upper()))
            self.partners[x["cust"]] = self.o.create("res.partner", dict(
                name=x["cust_name"], ref=x["cust"], customer_rank=1,
                company_type="company" if company else "person"))
        return self.partners.get(x["cust"])

    def product(self, l):
        if l["item"] not in self.products and self.commit:
            self.products[l["item"]] = self.o.create("product.product", dict(
                name=l["name"], default_code=l["item"], sale_ok=True,
                detailed_type=self.cfg.get("new_product_type", "product"),  # "product" = stock tracked
                invoice_policy="order", list_price=l["price"]))
        return self.products.get(l["item"])

    # -- one sales order end to end; each stage checks Odoo first, so re-runs resume safely
    def run_order(self, x):
        o, log = self.o, []
        so = o.one("sale.order", [("client_order_ref", "=", x["so"])], ["id", "state", "invoice_ids", "payment_term_id"])
        if self.types_only:
            if not so:
                return ["not found in Odoo (nothing created)"]
            return self.set_types(so["id"], x) or ["types already correct"]
        if not so and self.cfg.get("skip_if_invoice_exists", True) and x["inv_no"] and \
                o.one("account.move", [("ref", "=", x["inv_no"]), ("move_type", "=", "out_invoice")]):
            return [f"SKIPPED - invoice {x['inv_no']} already exists in Odoo (nothing created)"]
        if not so:
            if not self.commit:
                return [f"would create SO with {len(x['lines'])} line(s), Sales / {self.pay_type(x)}"] + self._plan(x)
            pid = self.partner(x)
            lines = [(0, 0, dict(product_id=self.product(l), name=(l["text"] or l["name"]),
                                 product_uom_qty=l["qty"], price_unit=l["price"], discount=l["discount"],
                                 tax_id=[(6, 0, [self.tax_id])])) for l in x["lines"].values()]
            vals = dict(partner_id=pid, client_order_ref=x["so"], date_order=f"{x['date']} 00:00:00",
                        order_line=lines)
            vals.update(self.type_vals(x))
            if self.cfg.get("keep_ax_so_number", False):
                vals["name"] = x["so"]
            else:  # keep the default terms & conditions text, AX number on top
                default = o.call("sale.order", "default_get", [[self.note_field]]).get(self.note_field) or ""
                vals[self.note_field] = self.ax_note(x, default)
            if self.pricelist_id: vals["pricelist_id"] = self.pricelist_id
            if x["term"] in self.terms: vals["payment_term_id"] = self.terms[x["term"]]
            sid = o.create("sale.order", vals)
            so = dict(id=sid, state="draft", invoice_ids=[], payment_term_id=vals.get("payment_term_id"))
            log.append("SO created")
        else:
            log += self.set_types(so["id"], x)
            log += self.renumber(so["id"], x)
            if not self.commit:
                return (log + self.pending(x, so)) or ["already complete"]
        if so["state"] in ("draft", "sent"):
            # This database requires a payment term to confirm; quotations left over from earlier runs may lack one.
            if not so.get("payment_term_id") and x["term"] in self.terms:
                o.write("sale.order", [so["id"]], {"payment_term_id": self.terms[x["term"]]})
                log.append("payment term set")
            o.call("sale.order", "action_confirm", [[so["id"]]])
            o.write("sale.order", [so["id"]], {"date_order": f"{x['date']} 00:00:00"})  # confirm resets it to now
            log.append("SO confirmed")
        if not x["inv_no"]:
            return log or ["SO exists (no invoice in AX)"]
        inv = o.one("account.move", [("ref", "=", x["inv_no"]), ("move_type", "=", "out_invoice")],
                    ["id", "state", "amount_total", "amount_residual"])
        if not inv:
            # Build the invoice straight from the order lines (linked via sale_line_ids). This does not
            # depend on delivered quantities or each product's invoicing policy.
            sod = o.read("sale.order", [so["id"]], ["partner_id", "name", "order_line"])[0]
            sols = [l for l in o.read("sale.order.line", sod["order_line"],
                    ["product_id", "name", "product_uom_qty", "price_unit", "discount", "tax_id", "display_type"])
                    if not l["display_type"]]
            vals = dict(move_type="out_invoice", partner_id=sod["partner_id"][0], ref=x["inv_no"],
                        invoice_origin=sod["name"], invoice_date=str(x["inv_date"]),
                        invoice_line_ids=[(0, 0, dict(product_id=l["product_id"][0], name=l["name"],
                                                       quantity=l["product_uom_qty"], price_unit=l["price_unit"],
                                                       discount=l["discount"], tax_ids=[(6, 0, l["tax_id"])],
                                                       sale_line_ids=[(6, 0, [l["id"]])])) for l in sols])
            if x["term"] in self.terms: vals["invoice_payment_term_id"] = self.terms[x["term"]]
            iv = dict(id=o.create("account.move", vals))
            o.call("account.move", "action_post", [[iv["id"]]])
            inv = o.read("account.move", [iv["id"]], ["id", "state", "amount_total", "amount_residual"])[0]
            log.append(f"invoice {x['inv_no']} posted total={inv['amount_total']}")
            if abs(inv["amount_total"] - (x["inv_amount"] or 0)) > 1:
                log.append(f"WARN total {inv['amount_total']} differs from AX {x['inv_amount']}")
        if inv["state"] == "draft":
            o.call("account.move", "action_post", [[inv["id"]]])
            inv = o.read("account.move", [inv["id"]], ["id", "state", "amount_total", "amount_residual"])[0]
            log.append("invoice posted")
        log += link_invoice(o, so["id"], inv["id"], self.commit)
        pays = x["payments"]
        for i, p in enumerate(pays):
            memo = f"{p['voucher']} | {x['inv_no']}"
            adv = self.is_adv(p)
            if adv:
                e1 = o.one("account.move", [("ref", "=", memo), ("move_type", "=", "entry")])
                e2 = o.one("account.move", [("ref", "=", "SETTLE " + memo), ("move_type", "=", "entry")])
                if e1 and e2:
                    continue
            elif self.payment_exists(p["voucher"], inv["id"]):
                continue
            cur = o.read("account.move", [inv["id"]], ["amount_residual"])[0]["amount_residual"]
            amt = p["amount"]
            # AX invoices are rounded to whole rupees; Odoo keeps cents, so a payment can be off by < 1 rupee.
            # The payment is always the real AX amount.  With rounding_account_code set the difference is
            # written off; otherwise up to 1 rupee extra stays as unused credit on the customer.
            writeoff = self.rounding_acc and not adv and 0.005 < abs(amt - cur) <= 1 and \
                (amt > cur or i == len(pays) - 1)
            if not writeoff and 0.005 < amt - cur <= 1:
                log.append(f"AX rounding: {round(amt - cur, 2)} left as customer credit")
            if amt > cur + 1 and not writeoff:
                why = "invoice already fully paid in Odoo by another entry - check it" if cur < 0.01 else f"{amt} > residual {cur}"
                log.append(f"SKIP payment {memo}: {why}"); continue
            if adv:
                log.append(self.advance(x, inv, p, amt, memo, e1, e2))
                continue
            ctx = dict(active_model="account.move", active_ids=[inv["id"]])
            vals = dict(amount=amt, payment_date=str(p["date"]),
                        journal_id=self.journal_for(x, p), communication=memo)
            if writeoff:
                vals.update(payment_difference_handling="reconcile", writeoff_account_id=self.rounding_acc,
                            writeoff_label="AX rounding")
            w = o.create("account.payment.register", vals, context=ctx)
            o.call("account.payment.register", "action_create_payments", [[w]], context=ctx)
            log.append(f"payment {memo} {amt}" + (f" (rounding {round(cur - amt, 2):+} written off)" if writeoff else ""))
        log += self.close_rounding(x, inv)
        return log or ["already complete"]

    def payment_exists(self, voucher, inv_id):
        """Any non-cancelled journal entry for this customer whose reference mentions the AX voucher
        (catches payments made by earlier script versions with a different memo format)."""
        pid = self.o.read("account.move", [inv_id], ["partner_id"])[0]["partner_id"][0]
        return bool(self.o.one("account.move", [("move_type", "=", "entry"), ("ref", "ilike", voucher),
                                                ("partner_id", "=", pid), ("state", "!=", "cancel")]))

    def close_rounding(self, x, inv):
        """If AX says the invoice is fully paid but Odoo still shows < 1 rupee open (AX rounding),
        post a small write-off entry and reconcile it so the invoice shows Paid."""
        o = self.o
        if not (self.rounding_acc and self.rounding_journal) or not x["payments"]:
            return []
        if sum(p["amount"] for p in x["payments"]) < (x["inv_amount"] or 0) - 0.01:
            return []  # not fully paid in AX either
        mv = o.read("account.move", [inv["id"]], ["amount_residual", "partner_id"])[0]
        res = round(mv["amount_residual"], 2)
        if not 0 < res <= 1:
            return []
        if o.one("account.move", [("ref", "=", "ROUNDING " + x["inv_no"]), ("move_type", "=", "entry"),
                                  ("state", "=", "posted")]):
            return []
        rec = o.call("account.move.line", "search_read", [[("move_id", "=", inv["id"]), ("account_type", "=", "asset_receivable"),
                                                            ("reconciled", "=", False)]], fields=["id", "account_id"])
        if not rec:
            return []
        pid, rec_acc, name = mv["partner_id"][0], rec[0]["account_id"][0], "AX rounding " + x["inv_no"]
        m = o.create("account.move", dict(move_type="entry", journal_id=self.rounding_journal, date=str(x["inv_date"]),
                     ref="ROUNDING " + x["inv_no"], partner_id=pid, line_ids=[
                         (0, 0, dict(account_id=self.rounding_acc, debit=res, credit=0, partner_id=pid, name=name)),
                         (0, 0, dict(account_id=rec_acc, debit=0, credit=res, partner_id=pid, name=name))]))
        o.call("account.move", "action_post", [[m]])
        cl = o.one("account.move.line", [("move_id", "=", m), ("account_id", "=", rec_acc)])
        o.call("account.move.line", "reconcile", [[r["id"] for r in rec] + [cl["id"]]])
        return [f"rounding {res} written off"]

    def journal_for(self, x, p):
        """Journal from the AX payment method only: C-CASHBOC -> BOC, C-CASHCOMM -> COMM (journal_map).
        No Cash journal, also not for the Colombo centre."""
        return self.journals.get(p["journal"]) or self.default_journal_id

    def is_adv(self, p):
        pre = self.cfg.get("advance_prefix", "ADVR")
        return bool(self.cfg.get("advance_journal")) and p["voucher"].upper().startswith(pre)

    def advance(self, x, inv, p, amt, memo, e1, e2):
        """ADVR receipts: (1) Dr bank/cash, Cr 'Sales - Advances' in the Advance Receipt journal;
        (2) on the settlement date Dr 'Sales - Advances', Cr receivable, reconciled to the invoice."""
        o = self.o
        pid = o.read("account.move", [inv["id"]], ["partner_id"])[0]["partner_id"][0]
        bank_acc = o.read("account.journal", [self.journal_for(x, p)], ["default_account_id"])[0]["default_account_id"][0]
        rec = o.call("account.move.line", "search_read", [[("move_id", "=", inv["id"]), ("account_type", "=", "asset_receivable"),
                                                            ("reconciled", "=", False)]], fields=["id", "account_id"])
        if not rec:
            return f"SKIP advance {memo}: no open receivable line on invoice"
        rec_acc = rec[0]["account_id"][0]
        out = []
        if e1:
            ln = o.one("account.move.line", [("move_id", "=", e1["id"]), ("credit", ">", 0)], ["credit"])
            amt = ln["credit"] if ln else amt
        else:
            def line(acc, dr, cr):
                return (0, 0, dict(account_id=acc, debit=dr, credit=cr, partner_id=pid, name=memo))
            m1 = o.create("account.move", dict(move_type="entry", journal_id=self.adv_journal, date=str(p["date"]),
                          ref=memo, partner_id=pid, line_ids=[line(bank_acc, amt, 0), line(self.adv_account, 0, amt)]))
            o.call("account.move", "action_post", [[m1]])
            out.append(f"advance receipt {memo} {amt}")
        sdate = max(p["settle"] or x["inv_date"], x["inv_date"])
        def line(acc, dr, cr):
            return (0, 0, dict(account_id=acc, debit=dr, credit=cr, partner_id=pid, name="SETTLE " + memo))
        m2 = o.create("account.move", dict(move_type="entry", journal_id=self.adv_journal, date=str(sdate),
                      ref="SETTLE " + memo, partner_id=pid,
                      line_ids=[line(self.adv_account, amt, 0), line(rec_acc, 0, amt)]))
        o.call("account.move", "action_post", [[m2]])
        cl = o.one("account.move.line", [("move_id", "=", m2), ("account_id", "=", rec_acc), ("credit", ">", 0)])
        o.call("account.move.line", "reconcile", [[r["id"] for r in rec] + [cl["id"]]])
        out.append(f"advance settled against invoice {amt}")
        return "; ".join(out)

    def _plan(self, x):
        out = []
        if x["inv_no"]: out.append(f"would invoice {x['inv_no']} ({x['inv_date']}, AX total {x['inv_amount']})")
        out += [f"would pay {p['voucher']} {p['amount']} on {p['date']} via {p['journal']}" for p in x["payments"]]
        return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--csv", "--lines", dest="csv", default=os.path.join(HERE, "Sales_Orders_with_Item_Qty.xlsx"),
                    help="item lines file (.xlsx, or the old headerless UTF-16 .csv)")
    ap.add_argument("--xlsx", default=os.path.join(HERE, "Sales Orders with payment journals.xlsx"))
    ap.add_argument("--config", default=os.path.join(HERE, "config.json"))
    ap.add_argument("--commit", action="store_true", help="actually write to Odoo (default is dry run)")
    ap.add_argument("--offline", action="store_true", help="parse files only; no Odoo connection")
    ap.add_argument("--types-only", action="store_true",
                    help="only set Quotation Type and Cash/Credit on orders already in Odoo")
    ap.add_argument("--only", help="process just this AX sales order number")
    ap.add_argument("--limit", type=int)
    a = ap.parse_args()

    cfg = json.load(open(a.config)) if os.path.exists(a.config) else {}
    orders = build_orders(a.csv, a.xlsx, cfg.get("exclude_order_prefixes", ["A"]))
    if a.only: orders = {k: v for k, v in orders.items() if k == a.only}
    print(f"Parsed {len(orders)} orders, {sum(len(x['lines']) for x in orders.values())} lines, "
          f"{sum(1 for x in orders.values() if x['inv_no'])} invoices, "
          f"{sum(len(x['payments']) for x in orders.values())} payments")
    if a.offline:
        for x in orders.values():
            print(f"{x['so']} {x['date']} {x['cust']} {x['status']:<10} lines={len(x['lines'])} "
                  f"inv={x['inv_no']} amt={x['inv_amount']} pays={[(p['voucher'], p['amount']) for p in x['payments']]}")
        return

    if not cfg:
        sys.exit(f"Config file not found: {a.config}")
    env ={k: (os.environ.get(k) or "").strip().strip('"').strip("'") for k in
           ("ODOO_URL", "ODOO_DB", "ODOO_USER", "ODOO_API_KEY")}
    if env["ODOO_URL"] and not env["ODOO_URL"].startswith("http"):
        env["ODOO_URL"] = "https://" + env["ODOO_URL"]
    print("Connecting to:", repr(env["ODOO_URL"]), "| database:", repr(env["ODOO_DB"]), "| user:", repr(env["ODOO_USER"]))
    if not all(env.values()):
        sys.exit("Missing Odoo settings: put ODOO_URL, ODOO_DB, ODOO_USER, ODOO_API_KEY in the .env file next to this script")
    try:
        odoo = Odoo(env["ODOO_URL"].rstrip("/"), env["ODOO_DB"], env["ODOO_USER"], env["ODOO_API_KEY"])
    except OSError as e:
        sys.exit(f"\nCannot reach {env['ODOO_URL']!r}: {e}\n"
                 "Check ODOO_URL spelling, that the page opens in your browser, and VPN/proxy/DNS settings.")
    except xmlrpc.client.Fault as e:
        sys.exit(f"\nOdoo rejected the request: {str(e)[:300]}\nCheck ODOO_DB (database name).")
    imp = Importer(odoo, cfg, a.commit)
    imp.types_only = a.types_only
    errs = imp.preflight(orders)
    if errs:
        print("\nPREFLIGHT PROBLEMS - fix these first:"); [print("  -", e) for e in errs]; sys.exit(1)
    print("Mode:", "COMMIT" if a.commit else "DRY RUN (add --commit to write)")
    results = []
    for n, x in enumerate(orders.values()):
        if a.limit and n >= a.limit: break
        try:
            msg, ok = "; ".join(imp.run_order(x)), "ok"
        except Exception as e:
            msg, ok = f"{type(e).__name__}: {str(e)[:300]}", "ERROR"
        print(f"[{ok}] {x['so']}: {msg}")
        results.append([x["so"], ok, msg])
    with open(os.path.join(HERE, "results.csv"), "w", newline="") as f:
        csv.writer(f).writerows([["sales_order", "status", "detail"]] + results)
    print(f"Done. {sum(r[1] == 'ERROR' for r in results)} errors; see results.csv")


if __name__ == "__main__":
    main()
