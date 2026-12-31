#!/usr/bin/env python3
"""
Make migrated Odoo invoices show the same total as AX, using only the AX export data.

AX invoice amount = untaxed amount + VAT rounded to whole rupees (260,015 + 46,803 = 306,818), while Odoo
computes the exact VAT (46,802.70 -> 306,817.70).  For each AX order whose Odoo invoice total differs
from the AX invoice amount by less than 1 rupee (and whose untaxed amount equals AX), the script:
  1. remembers which payments/entries are matched with the invoice
  2. resets the invoice to draft (this unmatches them)
  3. sets the VAT line to the AX VAT (AX invoice amount - untaxed amount) and posts the invoice again
  4. checks the new total equals AX, then matches the same payments/entries again
Then a payment of 256,818.00 shows as "Paid 256,818.00" on the invoice and no rounding credit is left.
No Cash Rounding or extra account is needed.  Invoices in a locked period are skipped.

  python fix_invoice_rounding.py                                   # dry run
  python fix_invoice_rounding.py --only 00008975_055 --commit      # S00433 first
  python fix_invoice_rounding.py --commit                          # all
"""
import argparse, json, os, xmlrpc.client

from ax_to_odoo import HERE, build_orders
from fill_stock import connect


def matched_lines(o, inv_id):
    """Receivable lines of payments/entries currently matched with the invoice."""
    rec = o.call("account.move.line", "search_read",
                 [[("move_id", "=", inv_id), ("account_type", "=", "asset_receivable")]], fields=["matched_credit_ids"])
    partial_ids = [p for r in rec for p in r["matched_credit_ids"]]
    if not partial_ids:
        return []
    return list(dict.fromkeys(p["credit_move_id"][0] for p in
                              o.read("account.partial.reconcile", partial_ids, ["credit_move_id"])))


def lock_date(o, company_id):
    c = o.read("res.company", [company_id], ["period_lock_date", "fiscalyear_lock_date"])[0]
    d = [x for x in (c.get("period_lock_date"), c.get("fiscalyear_lock_date")) if x]
    return max(d) if d else None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--commit", action="store_true", help="write to Odoo (default is dry run)")
    ap.add_argument("--only", help="just this AX sales order number")
    a = ap.parse_args()

    cfg = json.load(open(os.path.join(HERE, "config.json")))
    orders = build_orders(os.path.join(HERE, "Sales_Orders_with_Item_Qty.xlsx"),
                          os.path.join(HERE, "Sales Orders with payment journals.xlsx"),
                          cfg.get("exclude_order_prefixes", ["A"]))
    o = connect()
    print("Mode:", "COMMIT" if a.commit else "DRY RUN (add --commit to write)")
    changed = skipped = 0
    for x in orders.values():
        if a.only and x["so"] != a.only:
            continue
        if not x["inv_no"] or not x["inv_amount"]:
            continue
        inv = o.one("account.move", [("ref", "=", x["inv_no"]), ("move_type", "=", "out_invoice"),
                                     ("state", "=", "posted")],
                    ["id", "name", "amount_total", "amount_untaxed", "amount_tax", "invoice_date", "company_id"])
        if not inv:
            continue
        diff = round(x["inv_amount"] - inv["amount_total"], 2)
        if abs(diff) < 0.005:
            continue
        so = o.one("sale.order", [("client_order_ref", "=", x["so"])], ["name"])
        ax_tax = round(x["inv_amount"] - inv["amount_untaxed"], 2)
        head = (f"{x['so']} {so['name'] if so else ''} invoice {inv['name']}: VAT {inv['amount_tax']:,.2f} -> "
                f"{ax_tax:,.2f}, total {inv['amount_total']:,.2f} -> {x['inv_amount']:,.2f} (AX)")
        if abs(diff) >= 1:
            print(f"  ! {head}: differs by {diff:+.2f} - more than rounding, check it by hand"); skipped += 1; continue
        tax_lines = o.call("account.move.line", "search_read",
                           [[("move_id", "=", inv["id"]), ("display_type", "=", "tax")]], fields=["id", "balance"])
        if len(tax_lines) != 1:
            print(f"  ! {head}: invoice has {len(tax_lines)} tax lines - change it by hand"); skipped += 1; continue
        lock = lock_date(o, inv["company_id"][0])
        if lock and str(inv["invoice_date"]) <= lock:
            print(f"  ! {head}: invoice date is in the locked period (lock date {lock})"); skipped += 1; continue
        if not a.commit:
            print(f"  would change {head}"); changed += 1; continue
        try:
            lines = matched_lines(o, inv["id"])
            o.call("account.move", "button_draft", [[inv["id"]]])
            # sales invoice: VAT is a credit (negative balance); the receivable line follows automatically
            o.write("account.move", [inv["id"]],
                    {"line_ids": [(1, tax_lines[0]["id"], {"amount_currency": -ax_tax, "balance": -ax_tax})]})
            o.call("account.move", "action_post", [[inv["id"]]])
            new = o.read("account.move", [inv["id"]], ["amount_total", "amount_tax"])[0]
            for lid in lines:  # match the same payments again, oldest first
                if o.read("account.move", [inv["id"]], ["amount_residual"])[0]["amount_residual"] < 0.001:
                    break
                if not o.read("account.move.line", [lid], ["reconciled"])[0]["reconciled"]:
                    o.call("account.move", "js_assign_outstanding_line", [[inv["id"]], lid])
            due = o.read("account.move", [inv["id"]], ["amount_residual"])[0]["amount_residual"]
            ok = "" if abs(new["amount_total"] - x["inv_amount"]) < 0.005 else \
                f"  !! Odoo kept total {new['amount_total']:,.2f} (VAT {new['amount_tax']:,.2f}) - tell Claude"
            print(f"  changed {head}; invoice due {due:,.2f}{ok}"); changed += 1
        except xmlrpc.client.Fault as e:
            print(f"  ERROR {head}: {str(e.faultString).strip().splitlines()[-1][:250]}"); skipped += 1
    print(f"\n{'Changed' if a.commit else 'Would change'}: {changed}   skipped / errors: {skipped}")


if __name__ == "__main__":
    main()
