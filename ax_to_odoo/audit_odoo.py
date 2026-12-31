#!/usr/bin/env python3
"""
Audit: compare the two AX Excel files with what is in Odoo 17.  READ-ONLY - writes nothing to Odoo.

For every AX sales order it finds the Odoo transactions (by Customer Reference = AX order number) and checks:
  Order     customer, order date, confirmed, AX number in notes, totals
  Lines     per item code: quantity, unit price, discount, net amount
  Invoice   exists + posted, invoice date, untaxed / total amount (1 rupee AX rounding tolerated), linked to order
  Payments  every AX voucher: found, amount, date, journal; invoice balance vs AX outstanding
  Delivery  invoiced in AX -> delivered in full from the AX branch warehouse; not invoiced -> nothing delivered

  python audit_odoo.py                     # all orders -> audit_report.xlsx
  python audit_odoo.py --only 00009002_055

Same connection settings as ax_to_odoo.py: env vars ODOO_URL, ODOO_DB, ODOO_USER, ODOO_API_KEY.
"""
import argparse, json, os, sys
from collections import defaultdict

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter

from ax_to_odoo import HERE, build_orders, expected_journal, read_xlsx
from fill_stock import branch_of, connect, norm

MONEY_TOL = 1.0     # AX rounds invoice totals to whole rupees
LINE_TOL = 0.01


class Audit:
    def __init__(self, o, cfg):
        self.o, self.cfg = o, cfg
        self.issues = []           # [ax, odoo, area, check, ax value, odoo value, level]
        self.rows = []              # one summary row per order
        self.pay_rows = []          # one row per AX payment
        self.line_rows = []         # one row per AX item line
        whs = o.call("stock.warehouse", "search_read", [[]], fields=["id", "code"])
        self.wh_code = {w["id"]: w["code"] for w in whs}
        self.by_code = {norm(w["code"]): w for w in whs}
        for ax_code, odoo_code in cfg.get("warehouse_map", {}).items():
            w = next((w for w in whs if w["code"] == odoo_code), None)
            if w: self.by_code[norm(ax_code)] = w
        self.ptype_wh = {}
        self.journal_code = {}
        for ax, code in cfg.get("journal_map", {}).items():
            self.journal_code[ax] = code

    def bad(self, x, so, area, check, axv, odv, level="ERROR"):
        self.issues.append([x["so"], so or "", area, check, fmt(axv), fmt(odv), level])

    # ------------------------------------------------------------------ one order
    def order(self, x):
        o, res = self.o, {}
        so = o.one("sale.order", [("client_order_ref", "=", x["so"])],
                   ["id", "name", "state", "partner_id", "date_order", "amount_untaxed", "amount_total",
                    "order_line", "invoice_ids", "note"])
        if not so:
            self.bad(x, "", "Order", "sales order in Odoo", "exists", "NOT FOUND")
            self.rows.append([x["so"], "", x["cust"], x["status"], "MISSING", "-", "-", "-", "-", "MISSING"])
            return
        n0 = len(self.issues)
        name = so["name"]

        # ---- order header
        ref = o.read("res.partner", [so["partner_id"][0]], ["ref"])[0]["ref"] if so["partner_id"] else None
        if ref != x["cust"]:
            self.bad(x, name, "Order", "customer account", x["cust"], f"{ref} ({so['partner_id'][1]})")
        if str(so["date_order"])[:10] != str(x["date"]):
            self.bad(x, name, "Order", "order date", x["date"], str(so["date_order"])[:10], "WARN")
        if so["state"] not in ("sale", "done"):
            self.bad(x, name, "Order", "status", "confirmed", so["state"])
        if x["so"] not in (so.get("note") or "") and name != x["so"]:
            self.bad(x, name, "Order", "AX number in notes", x["so"], "missing", "WARN")
        ax_net = sum(l["net"] for l in x["lines"].values())
        if abs(so["amount_untaxed"] - ax_net) > LINE_TOL:
            self.bad(x, name, "Order", "amount without tax", ax_net, so["amount_untaxed"])
        res["order"] = area_result(self.issues, n0)

        # ---- lines, compared per item code
        n1 = len(self.issues)
        odoo_lines = defaultdict(lambda: dict(qty=0.0, net=0.0, price=None, disc=None))
        sols = o.read("sale.order.line", so["order_line"],
                      ["product_id", "product_uom_qty", "price_unit", "discount", "price_subtotal", "display_type",
                       "qty_delivered", "qty_invoiced"])
        codes = {}
        pids = list({l["product_id"][0] for l in sols if l["product_id"]})
        if pids:
            codes = {p["id"]: p["default_code"] for p in o.read("product.product", pids, ["default_code"])}
        for l in sols:
            if l["display_type"] or not l["product_id"]:
                continue
            d = odoo_lines[codes.get(l["product_id"][0])]
            d["qty"] += l["product_uom_qty"]; d["net"] += l["price_subtotal"]
            d["price"], d["disc"] = l["price_unit"], l["discount"]
        ax_lines = defaultdict(lambda: dict(qty=0.0, net=0.0, price=None, disc=None, name=""))
        for l in x["lines"].values():
            d = ax_lines[l["item"]]
            d["qty"] += l["qty"]; d["net"] += l["net"]; d["price"], d["disc"], d["name"] = l["price"], l["discount"], l["name"]
        for item in sorted(set(ax_lines) | set(odoo_lines), key=str):
            a, b = ax_lines.get(item), odoo_lines.get(item)
            status = "OK"
            if not b:
                self.bad(x, name, "Lines", f"item {item}", "on AX order", "missing in Odoo"); status = "MISSING"
            elif not a:
                self.bad(x, name, "Lines", f"item {item}", "not on AX order", "extra in Odoo"); status = "EXTRA"
            else:
                for key, label in (("qty", "quantity"), ("price", "unit price"), ("disc", "discount %"), ("net", "net amount")):
                    if abs((a[key] or 0) - (b[key] or 0)) > LINE_TOL:
                        self.bad(x, name, "Lines", f"{item} {label}", a[key], b[key]); status = "DIFF"
            self.line_rows.append([x["so"], name, item, (a or {}).get("name", ""),
                                   (a or {}).get("qty"), (b or {}).get("qty"),
                                   (a or {}).get("price"), (b or {}).get("price"),
                                   (a or {}).get("net"), (b or {}).get("net"), status])
        res["lines"] = area_result(self.issues, n1)

        # ---- invoice
        n2 = len(self.issues)
        inv = None
        if x["inv_no"]:
            invs = o.call("account.move", "search_read",
                          [[("ref", "=", x["inv_no"]), ("move_type", "=", "out_invoice"), ("state", "!=", "cancel")]],
                          fields=["id", "name", "state", "invoice_date", "amount_untaxed", "amount_total",
                                  "amount_residual", "invoice_origin", "partner_id", "payment_state"])
            if not invs:
                self.bad(x, name, "Invoice", f"invoice {x['inv_no']}", "exists", "NOT FOUND")
            else:
                if len(invs) > 1:
                    self.bad(x, name, "Invoice", "duplicate invoices", 1, len(invs))
                inv = invs[0]
                if inv["state"] != "posted":
                    self.bad(x, name, "Invoice", "status", "posted", inv["state"])
                if str(inv["invoice_date"]) != str(x["inv_date"]):
                    self.bad(x, name, "Invoice", "invoice date", x["inv_date"], inv["invoice_date"])
                if abs(inv["amount_untaxed"] - ax_net) > LINE_TOL:
                    self.bad(x, name, "Invoice", "amount without tax", ax_net, inv["amount_untaxed"])
                if x["inv_amount"] is not None:
                    diff = inv["amount_total"] - x["inv_amount"]
                    if abs(diff) > MONEY_TOL:
                        self.bad(x, name, "Invoice", "invoice total", x["inv_amount"], inv["amount_total"])
                    elif abs(diff) > LINE_TOL:
                        self.bad(x, name, "Invoice", "invoice total (AX rounding)", x["inv_amount"], inv["amount_total"], "INFO")
                if inv["id"] not in so["invoice_ids"]:
                    self.bad(x, name, "Invoice", "linked to sales order", name, inv["invoice_origin"] or "not linked")
        else:
            live = o.search("account.move", [("id", "in", so["invoice_ids"]), ("state", "!=", "cancel")]) if so["invoice_ids"] else []
            if live:
                self.bad(x, name, "Invoice", "invoice", "none in AX", f"{len(live)} in Odoo")
        res["invoice"] = area_result(self.issues, n2)
        if not x["inv_no"] and len(self.issues) == n2:
            res["invoice"] = "n/a (not invoiced)"

        # ---- payments
        n3 = len(self.issues)
        pid = inv["partner_id"][0] if inv else (so["partner_id"][0] if so["partner_id"] else None)
        paid_odoo = 0.0
        for p in x["payments"]:
            found = self.payment(p, pid, x)
            st = "OK"
            if not found:
                self.bad(x, name, "Payments", f"voucher {p['voucher']}", p["amount"], "NOT FOUND"); st = "MISSING"
            else:
                paid_odoo += found["amount"]
                if abs(found["amount"] - p["amount"]) > MONEY_TOL:
                    self.bad(x, name, "Payments", f"{p['voucher']} amount", p["amount"], found["amount"]); st = "DIFF"
                if str(found["date"]) != str(p["date"]):
                    self.bad(x, name, "Payments", f"{p['voucher']} date", p["date"], found["date"], "WARN"); st = st if st != "OK" else "DATE"
                want = expected_journal(x, p, self.cfg)
                if found["kind"] == "payment" and want and found["journal"] != want:
                    self.bad(x, name, "Payments", f"{p['voucher']} journal", f"{want} (AX {p['journal']})", found["journal"], "WARN")
            self.pay_rows.append([x["so"], name, p["voucher"], p["journal"], p["date"], p["amount"],
                                  found["ref"] if found else "", found["journal"] if found else "",
                                  found["date"] if found else "", found["amount"] if found else "", st])
        if inv and inv["state"] == "posted":
            ax_out = (x["inv_amount"] or 0) - sum(p["amount"] for p in x["payments"])
            if abs(inv["amount_residual"] - max(ax_out, 0)) > MONEY_TOL:
                self.bad(x, name, "Payments", "invoice balance due", round(max(ax_out, 0), 2), inv["amount_residual"])
            elif inv["amount_residual"] > LINE_TOL and ax_out <= LINE_TOL:
                self.bad(x, name, "Payments", "balance left (AX rounding)", 0, inv["amount_residual"], "INFO")
        res["payments"] = area_result(self.issues, n3) if x["payments"] or inv else "n/a"

        # ---- delivery
        n4 = len(self.issues)
        out = o.call("stock.move", "search_read",
                     [[("sale_line_id", "in", so["order_line"]), ("state", "=", "done")]],
                     fields=["product_id", "quantity", "picking_code", "picking_id", "location_id", "location_dest_id",
                             "date"])
        shipped = defaultdict(float)
        whs = set()
        dates = set()
        for m in out:
            code = codes.get(m["product_id"][0])
            if m["picking_code"] == "outgoing":
                shipped[code] += m["quantity"]
                pick = o.read("stock.picking", [m["picking_id"][0]], ["picking_type_id"])[0]
                whs.add(self.type_wh(pick["picking_type_id"][0]))
                dates.add(str(m["date"])[:10])
            elif m["picking_code"] == "incoming":   # customer returns
                shipped[code] -= m["quantity"]
        if x["inv_no"]:
            for item, a in ax_lines.items():
                if abs(shipped.get(item, 0) - a["qty"]) > LINE_TOL:
                    self.bad(x, name, "Delivery", f"{item} delivered qty", a["qty"], shipped.get(item, 0))
            code, src = branch_of(x, self.by_code)
            if code and whs:
                want = self.by_code.get(code)
                want_code = want["code"] if want else code
                if {w for w in whs if w} != {want_code}:
                    self.bad(x, name, "Delivery", "warehouse", f"{want_code} (from {src})", ", ".join(sorted(w or "?" for w in whs)))
            if dates and dates != {str(x["inv_date"])}:
                self.bad(x, name, "Delivery", "delivery date", x["inv_date"], ", ".join(sorted(dates)), "WARN")
        else:
            net = {k: v for k, v in shipped.items() if abs(v) > LINE_TOL}
            if net:
                self.bad(x, name, "Delivery", "delivered", "nothing (not invoiced in AX)",
                         ", ".join(f"{k} x{v:g}" for k, v in net.items()))
        res["delivery"] = area_result(self.issues, n4)

        overall = "OK" if len(self.issues) == n0 or all(i[6] == "INFO" for i in self.issues[n0:]) else \
            ("CHECK" if all(i[6] in ("INFO", "WARN") for i in self.issues[n0:]) else "ERROR")
        self.rows.append([x["so"], name, x["cust"], x["status"], res["order"], res["lines"], res["invoice"],
                          res["payments"], res["delivery"], overall])

    def type_wh(self, type_id):
        if type_id not in self.ptype_wh:
            t = self.o.read("stock.picking.type", [type_id], ["warehouse_id"])[0]
            self.ptype_wh[type_id] = self.wh_code.get(t["warehouse_id"][0]) if t["warehouse_id"] else None
        return self.ptype_wh[type_id]

    def payment(self, p, pid, x):
        """Find the Odoo transaction for one AX voucher: a customer payment, or the advance receipt entry."""
        o = self.o
        dom = [("ref", "ilike", p["voucher"]), ("state", "=", "posted")]
        if pid: dom.append(("partner_id", "=", pid))
        for pay in o.call("account.payment", "search_read", [dom + [("payment_type", "=", "inbound")]],
                          fields=["amount", "date", "journal_id", "ref"]):
            # a voucher split over several invoices has one memo per invoice
            if not x["inv_no"] or x["inv_no"] in (pay["ref"] or "") or "|" not in (pay["ref"] or ""):
                code = o.read("account.journal", [pay["journal_id"][0]], ["code"])[0]["code"]
                return dict(kind="payment", amount=pay["amount"], date=pay["date"], journal=code, ref=pay["ref"])
        moves = o.call("account.move", "search_read", [[("move_type", "=", "entry"), ("state", "=", "posted"),
                                                        ("ref", "ilike", p["voucher"])] +
                                                       (["|", ("partner_id", "=", pid), ("line_ids.partner_id", "=", pid)] if pid else [])],
                       fields=["id", "ref", "date", "journal_id"])
        receipt = next((m for m in moves if not str(m["ref"]).startswith(("SETTLE", "ROUNDING"))), None)
        if not receipt:
            return None
        lines = o.call("account.move.line", "search_read", [[("move_id", "=", receipt["id"])]], fields=["debit"])
        code = o.read("account.journal", [receipt["journal_id"][0]], ["code"])[0]["code"]
        settled = any(str(m["ref"]).startswith("SETTLE") for m in moves)
        return dict(kind="advance", amount=sum(l["debit"] for l in lines) / 2 if len(lines) > 2 else max(l["debit"] for l in lines),
                    date=receipt["date"], journal=code + ("" if settled else " (not settled)"), ref=receipt["ref"])


def area_result(issues, start):
    new = issues[start:]
    if not new:
        return "OK"
    worst = "ERROR" if any(i[6] == "ERROR" for i in new) else "WARN" if any(i[6] == "WARN" for i in new) else "INFO"
    return f"{worst} ({len(new)})" if worst != "INFO" else "OK*"


def fmt(v):
    if isinstance(v, float):
        return round(v, 2)
    return "" if v is None else str(v)


# ------------------------------------------------------------------ report
FILL = {"OK": "C6EFCE", "ERROR": "FFC7CE", "WARN": "FFEB9C", "CHECK": "FFEB9C", "INFO": "DDEBF7",
        "MISSING": "FFC7CE", "DIFF": "FFC7CE", "EXTRA": "FFC7CE", "DATE": "FFEB9C"}


def sheet(wb, title, header, rows, status_cols=()):
    ws = wb.create_sheet(title)
    ws.append(header)
    for c in ws[1]:
        c.font = Font(bold=True, color="FFFFFF"); c.fill = PatternFill("solid", fgColor="44546A")
    for r in rows:
        ws.append(r)
        for ci in status_cols:
            cell = ws.cell(ws.max_row, ci + 1)
            key = str(cell.value or "").split(" ")[0].rstrip("*")
            if key in FILL:
                cell.fill = PatternFill("solid", fgColor=FILL[key])
    for i, col in enumerate(ws.columns, 1):
        ws.column_dimensions[get_column_letter(i)].width = min(45, max(10, max(len(str(c.value or "")) for c in col) + 2))
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions
    return ws


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--lines", default=os.path.join(HERE, "Sales_Orders_with_Item_Qty.xlsx"))
    ap.add_argument("--xlsx", default=os.path.join(HERE, "Sales Orders with payment journals.xlsx"))
    ap.add_argument("--config", default=os.path.join(HERE, "config.json"))
    ap.add_argument("--out", default=os.path.join(HERE, "audit_report.xlsx"))
    ap.add_argument("--only", help="just this AX sales order number")
    a = ap.parse_args()

    cfg = json.load(open(a.config)) if os.path.exists(a.config) else {}
    exclude = cfg.get("exclude_order_prefixes", ["A"])
    orders = build_orders(a.lines, a.xlsx, exclude)
    if a.only:
        orders = {k: v for k, v in orders.items() if k == a.only}
    o = connect()
    au = Audit(o, cfg)
    print(f"Auditing {len(orders)} orders (read-only)...")
    for x in orders.values():
        au.order(x)
        print(f"  {au.rows[-1][9]:<7} {x['so']} {au.rows[-1][1]}")

    # orders in the payments file that were not imported (no item lines / excluded)
    notes = []
    for r in read_xlsx(a.xlsx):
        so = r["Sales_Order"]
        if so not in orders and not a.only:
            why = "excluded (repair order)" if str(so).startswith(tuple(exclude)) else "no item lines in lines file"
            notes.append([so, why])
    notes = sorted({tuple(n) for n in notes})

    # Odoo orders carrying an AX-style reference that are not in the files
    extra = []
    if not a.only:
        for s in o.call("sale.order", "search_read", [[("client_order_ref", "=like", "%\\_055")]],
                        fields=["name", "client_order_ref", "state"]):
            if s["client_order_ref"] not in orders:
                extra.append([s["client_order_ref"], s["name"], s["state"]])

    wb = Workbook()
    ws = wb.active
    ws.title = "Summary"
    n = lambda lvl: sum(1 for i in au.issues if i[6] == lvl)
    stats = [["Orders audited", len(au.rows)],
             ["Orders OK", sum(1 for r in au.rows if r[9] == "OK")],
             ["Orders to check (warnings)", sum(1 for r in au.rows if r[9] == "CHECK")],
             ["Orders with errors", sum(1 for r in au.rows if r[9] in ("ERROR", "MISSING"))],
             ["Errors", n("ERROR")], ["Warnings", n("WARN")], ["Info (AX rounding etc.)", n("INFO")],
             ["AX lines compared", len(au.line_rows)], ["AX payments compared", len(au.pay_rows)],
             ["Payments-file orders not imported", len(notes)],
             ["Odoo orders with AX reference not in files", len(extra)]]
    ws.append(["AX -> Odoo audit"]); ws["A1"].font = Font(bold=True, size=14)
    for s in stats:
        ws.append(s)
    ws.column_dimensions["A"].width = 45; ws.column_dimensions["B"].width = 12
    sheet(wb, "Orders", ["AX order", "Odoo order", "Customer", "AX status", "Order", "Lines", "Invoice", "Payments",
                         "Delivery", "Overall"], au.rows, status_cols=range(4, 10))
    sheet(wb, "Issues", ["AX order", "Odoo order", "Area", "Check", "AX value", "Odoo value", "Level"],
          au.issues, status_cols=[6])
    sheet(wb, "Lines", ["AX order", "Odoo order", "Item", "Description", "AX qty", "Odoo qty", "AX price",
                        "Odoo price", "AX net", "Odoo net", "Result"], au.line_rows, status_cols=[10])
    sheet(wb, "Payments", ["AX order", "Odoo order", "AX voucher", "AX method", "AX date", "AX amount",
                           "Odoo reference", "Odoo journal", "Odoo date", "Odoo amount", "Result"],
          au.pay_rows, status_cols=[10])
    sheet(wb, "Not imported", ["AX order", "Reason"], notes)
    sheet(wb, "Extra in Odoo", ["Customer reference", "Odoo order", "State"], extra)
    try:
        wb.save(a.out)
    except PermissionError:
        sys.exit(f"Cannot write {a.out} - close it in Excel and run again.")

    print()
    for s in stats:
        print(f"  {s[0]:<45}{s[1]}")
    print(f"\nReport: {a.out}")


if __name__ == "__main__":
    main()
