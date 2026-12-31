#!/usr/bin/env python3
"""
Set migrated customer payments to the full AX amount.

AX rounds invoices to whole rupees (306,818) while Odoo keeps the exact total (306,817.70), so the
importer trimmed the last payment by the difference (256,818.00 -> 256,817.70).  This script puts the
AX amount back:
  1. unmatches the payment from the invoice
  2. resets it to draft, sets the AX amount, posts it again
  3. matches it with the invoice again - the invoice is Paid and the extra (e.g. 0.30) stays as
     unused credit on the customer
Only payments that differ from AX by at most 1 rupee are changed; anything bigger is reported.
Payments already matched with a bank statement are skipped.  Advance receipts (ADVR) are not touched.

  python fix_payment_amounts.py                       # dry run: list the payments
  python fix_payment_amounts.py --only 00008975_055   # one AX order (S00433)
  python fix_payment_amounts.py --commit              # change them
"""
import argparse, json, os, xmlrpc.client

from ax_to_odoo import HERE, build_orders
from fill_stock import connect

MAX_DIFF = 1.0


def find_payment(o, p, x, partner_id):
    dom = [("ref", "ilike", p["voucher"]), ("state", "=", "posted"), ("payment_type", "=", "inbound"),
           ("partner_id", "=", partner_id)]
    for pay in o.call("account.payment", "search_read", [dom],
                      fields=["id", "name", "amount", "ref", "move_id", "is_matched", "journal_id"]):
        # a voucher split over several invoices has one memo per invoice
        if x["inv_no"] in (pay["ref"] or "") or "|" not in (pay["ref"] or ""):
            return pay
    return None


def receivable_lines(o, move_id, open_only=False):
    dom = [("move_id", "=", move_id), ("account_type", "=", "asset_receivable")]
    if open_only:
        dom.append(("reconciled", "=", False))
    return o.search("account.move.line", dom)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--commit", action="store_true", help="write to Odoo (default is dry run)")
    ap.add_argument("--only", help="just this AX sales order number")
    a = ap.parse_args()

    cfg = json.load(open(os.path.join(HERE, "config.json")))
    orders = build_orders(os.path.join(HERE, "Sales_Orders_with_Item_Qty.xlsx"),
                          os.path.join(HERE, "Sales Orders with payment journals.xlsx"),
                          cfg.get("exclude_order_prefixes", ["A"]))
    adv = cfg.get("advance_journal", "ADVR")
    o = connect()
    print("Mode:", "COMMIT" if a.commit else "DRY RUN (add --commit to write)")
    changed = skipped = 0
    for x in orders.values():
        if a.only and x["so"] != a.only:
            continue
        if not x["inv_no"] or not x["payments"]:
            continue
        inv = o.one("account.move", [("ref", "=", x["inv_no"]), ("move_type", "=", "out_invoice"),
                                     ("state", "=", "posted")], ["id", "name", "partner_id"])
        if not inv:
            continue
        so = o.one("sale.order", [("client_order_ref", "=", x["so"])], ["name"])
        label = f"{x['so']} {so['name'] if so else ''}"
        for p in x["payments"]:
            if p["voucher"].upper().startswith(adv):
                continue
            pay = find_payment(o, p, x, inv["partner_id"][0])
            if not pay:
                continue
            diff = round(p["amount"] - pay["amount"], 2)
            if abs(diff) < 0.005:
                continue
            head = f"{label} {p['voucher']} {pay['name']}: {pay['amount']:,.2f} -> {p['amount']:,.2f} (AX)"
            if abs(diff) > MAX_DIFF:
                print(f"  ! {head}: differs by {diff:,.2f} - more than rounding, check it by hand"); skipped += 1; continue
            if pay["is_matched"]:
                print(f"  ! {head}: already matched with a bank statement - change it by hand"); skipped += 1; continue
            if not a.commit:
                print(f"  would change {head}"); changed += 1; continue
            try:
                lines = receivable_lines(o, pay["move_id"][0])
                o.call("account.move.line", "remove_move_reconcile", [lines])
                o.call("account.payment", "action_draft", [[pay["id"]]])
                o.write("account.payment", [pay["id"]], {"amount": p["amount"]})
                o.call("account.payment", "action_post", [[pay["id"]]])
                line = receivable_lines(o, pay["move_id"][0], open_only=True)
                due = o.read("account.move", [inv["id"]], ["amount_residual"])[0]["amount_residual"]
                if line and due > 0.001:
                    o.call("account.move", "js_assign_outstanding_line", [[inv["id"]], line[0]])
                due = o.read("account.move", [inv["id"]], ["amount_residual"])[0]["amount_residual"]
                credit = -sum(l["amount_residual"] for l in o.read("account.move.line",
                              receivable_lines(o, pay["move_id"][0], open_only=True), ["amount_residual"]))
                print(f"  changed {head}; invoice {inv['name']} due {due:,.2f}, customer credit {credit:,.2f}")
                changed += 1
            except xmlrpc.client.Fault as e:
                print(f"  ERROR {head}: {str(e.faultString).strip().splitlines()[-1][:250]}"); skipped += 1
    print(f"\n{'Changed' if a.commit else 'Would change'}: {changed}   skipped / errors: {skipped}")


if __name__ == "__main__":
    main()
