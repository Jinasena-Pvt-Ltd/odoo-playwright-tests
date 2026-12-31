#!/usr/bin/env python3
"""
Find invoices that Odoo shows as paid (fully or partly) although AX has NO payment for them,
e.g. 00008984_055 / S00438 / FTI/2026/00081 - paid by an entry from the earlier import.

  python fix_extra_payments.py                          # dry run: list what paid each such invoice
  python fix_extra_payments.py --commit                 # unreconcile: invoice back to Not Paid
                                                        #   (the payment stays, as customer credit)
  python fix_extra_payments.py --commit --cancel        # unreconcile AND cancel that payment / entry
  python fix_extra_payments.py --only 00008984_055      # one AX order

Only payments/entries whose reference does NOT match any AX voucher of the order are touched.
Settings come from .env (ODOO_URL, ODOO_DB, ODOO_USER, ODOO_API_KEY).
"""
import argparse, json, os

from ax_to_odoo import HERE, build_orders
from fill_stock import connect


def counterparts(o, inv_id):
    """Receivable lines of the invoice and the journal entries reconciled against them."""
    rec = o.call("account.move.line", "search_read",
                 [[("move_id", "=", inv_id), ("account_type", "=", "asset_receivable")]],
                 fields=["id", "matched_credit_ids"])
    partial_ids = [p for l in rec for p in l["matched_credit_ids"]]
    out = []
    if partial_ids:
        for p in o.read("account.partial.reconcile", partial_ids, ["amount", "credit_move_id"]):
            line = o.read("account.move.line", [p["credit_move_id"][0]], ["move_id"])[0]
            mv = o.read("account.move", [line["move_id"][0]], ["id", "name", "ref", "date", "journal_id", "state"])[0]
            pay = o.call("account.payment", "search_read", [[("move_id", "=", mv["id"])]], fields=["id"])
            out.append(dict(amount=p["amount"], move=mv, payment_id=pay[0]["id"] if pay else None,
                            credit_line=p["credit_move_id"][0]))
    return [l["id"] for l in rec], out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--commit", action="store_true", help="write to Odoo (default is dry run)")
    ap.add_argument("--cancel", action="store_true", help="also cancel the unwanted payment / entry")
    ap.add_argument("--only", help="just this AX sales order number")
    a = ap.parse_args()

    cfg = json.load(open(os.path.join(HERE, "config.json")))
    orders = build_orders(os.path.join(HERE, "Sales_Orders_with_Item_Qty.xlsx"),
                          os.path.join(HERE, "Sales Orders with payment journals.xlsx"),
                          cfg.get("exclude_order_prefixes", ["A"]))
    o = connect()
    print("Mode:", "COMMIT" if a.commit else "DRY RUN (add --commit to write)")
    found = 0
    for x in orders.values():
        if a.only and x["so"] != a.only:
            continue
        if not x["inv_no"]:
            continue
        inv = o.one("account.move", [("ref", "=", x["inv_no"]), ("move_type", "=", "out_invoice"),
                                     ("state", "=", "posted")], ["id", "name", "amount_total", "amount_residual"])
        if not inv or inv["amount_residual"] >= inv["amount_total"] - 0.01:
            continue  # not in Odoo, or nothing paid
        rec_lines, paid_by = counterparts(o, inv["id"])
        vouchers = [p["voucher"] for p in x["payments"]]
        extra = [c for c in paid_by
                 if not any(v in (c["move"]["ref"] or "") or v in (c["move"]["name"] or "") for v in vouchers)
                 and not str(c["move"]["ref"] or "").startswith(("ROUNDING", "SETTLE"))]
        if not extra:
            continue
        found += 1
        so = o.one("sale.order", [("client_order_ref", "=", x["so"])], ["name"])
        print(f"\n{x['so']} {so['name'] if so else ''} invoice {inv['name']} ({x['inv_no']}) "
              f"total {inv['amount_total']:,.2f}, due in Odoo {inv['amount_residual']:,.2f}; "
              f"AX payments: {vouchers or 'NONE'}")
        for c in extra:
            m = c["move"]
            print(f"   paid by {m['name']} ref={m['ref']!s} date={m['date']} journal={m['journal_id'][1]} "
                  f"amount {c['amount']:,.2f}  -> not in AX")
        if not a.commit:
            print("   would unreconcile" + (" and cancel" if a.cancel else ""))
            continue
        # undo only the matches with the extra entries
        o.call("account.move.line", "remove_move_reconcile", [[c["credit_line"] for c in extra]])
        for c in extra:
            if not a.cancel:
                continue
            if c["payment_id"]:
                o.call("account.payment", "action_draft", [[c["payment_id"]]])
                o.call("account.payment", "action_cancel", [[c["payment_id"]]])
            else:
                o.call("account.move", "button_draft", [[c["move"]["id"]]])
                o.call("account.move", "button_cancel", [[c["move"]["id"]]])
        after = o.read("account.move", [inv["id"]], ["amount_residual", "payment_state"])[0]
        print(f"   done: invoice due now {after['amount_residual']:,.2f} ({after['payment_state']})"
              + ("; payment cancelled" if a.cancel else "; payment kept as customer credit"))
    if not found:
        print("No invoices paid by entries that AX does not have.")


if __name__ == "__main__":
    main()
