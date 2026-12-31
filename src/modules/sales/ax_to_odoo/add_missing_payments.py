#!/usr/bin/env python3
"""
Add AX customer payments (RCPT... vouchers) that are missing in Odoo.

For every AX order with an invoice, each AX payment voucher is looked up in Odoo (any posted or draft
entry of that customer whose reference contains the voucher number, the same check as the audit).
A voucher that is not found is registered on the Odoo invoice:
    journal  : from the AX payment method (C-CASHBOC -> BOC, C-CASHCOMM -> COMM, journal_map)
    date     : AX payment date
    amount   : AX amount settled to this invoice
    memo     : "<voucher> | <AX invoice no>"
If the AX amount is at most 1 rupee more than what is still due in Odoo (AX rounds invoices to whole
rupees, Odoo keeps cents), the full AX amount is paid and the extra stays as customer credit.  Anything bigger is skipped and
reported.  Advance receipts (ADVR) are not handled here - the importer does those.

If a voucher was added twice (an earlier run of this script, when the voucher already existed as a
journal entry with the customer only on its lines), the added payment is cancelled and the existing
entry is matched with the invoice instead.

If the customer already has unused credit in Odoo (a payment not matched to any invoice), it is shown
as a warning: check it is not the same money before committing.

  python add_missing_payments.py                       # dry run: list missing vouchers
  python add_missing_payments.py --commit              # register them
  python add_missing_payments.py --only 00008985_055   # one AX order
"""
import argparse, json, os, xmlrpc.client

from ax_to_odoo import HERE, build_orders, expected_journal
from fill_stock import connect


def by_partner(pid):
    """Customer on the entry itself OR on its lines (journal entries often only have it on the lines)."""
    return ["|", ("partner_id", "=", pid), ("line_ids.partner_id", "=", pid)]


def voucher_in_odoo(o, voucher, partner_id):
    return bool(o.one("account.move", [("ref", "ilike", voucher), ("state", "!=", "cancel")] + by_partner(partner_id),
                      ["id"]))


def repair_duplicate(o, x, p, inv, partner, commit):
    """An earlier run of this script added a payment for a voucher that already existed as an unused
    credit entry.  Cancel the added payment and pay the invoice with the existing credit instead."""
    memo = f"{p['voucher']} | {x['inv_no']}"
    dup = o.one("account.payment", [("ref", "=", memo), ("state", "=", "posted")], ["id", "name", "amount", "move_id"])
    if not dup:
        return None
    credit = [c for c in o.call("account.move.line", "search_read",
              [[("partner_id", "=", partner), ("account_type", "=", "asset_receivable"), ("parent_state", "=", "posted"),
                ("reconciled", "=", False), ("balance", "<", 0), ("move_id", "!=", dup["move_id"][0]),
                ("move_id.ref", "ilike", p["voucher"])]], fields=["id", "move_id", "amount_residual"])]
    if not credit:
        return None
    c = credit[0]
    msg = (f"duplicate payment {dup['name']} {dup['amount']:,.2f} for {p['voucher']} - existing entry "
           f"{c['move_id'][1]} ({-c['amount_residual']:,.2f}) is the real one")
    if not commit:
        return "would cancel " + msg + " and use it on the invoice"
    lines = o.search("account.move.line", [("move_id", "=", dup["move_id"][0]), ("account_type", "=", "asset_receivable")])
    o.call("account.move.line", "remove_move_reconcile", [lines])
    o.call("account.payment", "action_draft", [[dup["id"]]])
    o.call("account.payment", "action_cancel", [[dup["id"]]])
    o.call("account.move", "js_assign_outstanding_line", [[inv["id"]], c["id"]])
    left = o.read("account.move", [inv["id"]], ["amount_residual"])[0]["amount_residual"]
    return f"cancelled {msg}; matched it with the invoice, now due {left:,.2f}"


def unused_credit(o, partner_id):
    """Customer receivable credits not matched to anything (unused payments)."""
    return o.call("account.move.line", "search_read",
                  [[("partner_id", "=", partner_id), ("account_type", "=", "asset_receivable"),
                    ("parent_state", "=", "posted"), ("reconciled", "=", False), ("balance", "<", 0)]],
                  fields=["move_id", "ref", "date", "amount_residual"])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--commit", action="store_true", help="write to Odoo (default is dry run)")
    ap.add_argument("--only", help="just this AX sales order number")
    a = ap.parse_args()

    cfg = json.load(open(os.path.join(HERE, "config.json")))
    orders = build_orders(os.path.join(HERE, "Sales_Orders_with_Item_Qty.xlsx"),
                          os.path.join(HERE, "Sales Orders with payment journals.xlsx"),
                          cfg.get("exclude_order_prefixes", ["A"]))
    adv_journal = cfg.get("advance_journal", "ADVR")
    o = connect()
    print("Mode:", "COMMIT" if a.commit else "DRY RUN (add --commit to write)")
    journals = {j["code"]: j["id"] for j in o.call("account.journal", "search_read",
                                                    [[("type", "in", ["bank", "cash"])]], fields=["code"])}
    added = skipped = 0
    for x in orders.values():
        if a.only and x["so"] != a.only:
            continue
        if not x["inv_no"] or not x["payments"]:
            continue
        inv = o.one("account.move", [("ref", "=", x["inv_no"]), ("move_type", "=", "out_invoice"),
                                     ("state", "=", "posted")], ["id", "name", "partner_id", "amount_residual"])
        if not inv:
            continue
        so = o.one("sale.order", [("client_order_ref", "=", x["so"])], ["name"])
        label = f"{x['so']} {so['name'] if so else ''} invoice {inv['name']}"
        partner = inv["partner_id"][0]
        warned = False
        for p in x["payments"]:
            if p["voucher"].upper().startswith(adv_journal):
                continue
            fixed = repair_duplicate(o, x, p, inv, partner, a.commit)
            if fixed:
                print(f"  {label}: {fixed}"); added += 1; continue
            if voucher_in_odoo(o, p["voucher"], partner):
                continue
            want = expected_journal(x, p, cfg)
            due = o.read("account.move", [inv["id"]], ["amount_residual"])[0]["amount_residual"]
            amt = p["amount"]
            head = f"{label}: {p['voucher']} {amt:,.2f} date {p['date']} -> {want} (AX {p['journal']})"
            if want not in journals:
                print(f"  ! {head}: journal '{want}' not found in Odoo"); skipped += 1; continue
            if due < 0.01:
                print(f"  ! {head}: invoice already fully paid in Odoo - not added"); skipped += 1; continue
            note = ""
            if amt > due:
                if amt - due <= 1:
                    note = f" ({amt - due:,.2f} AX rounding left as customer credit)"
                else:
                    print(f"  ! {head}: more than the {due:,.2f} still due - not added"); skipped += 1; continue
            if not warned:
                for c in unused_credit(o, partner):
                    print(f"  ? {label}: customer already has unused credit {-c['amount_residual']:,.2f} "
                          f"({c['move_id'][1]}, ref {c['ref'] or '-'}, {c['date']}) - check it is not this payment")
                warned = True
            if not a.commit:
                print(f"  would add {head}{note}"); added += 1; continue
            try:
                ctx = dict(active_model="account.move", active_ids=[inv["id"]])
                w = o.create("account.payment.register",
                             dict(amount=amt, payment_date=str(p["date"]), journal_id=journals[want],
                                  communication=f"{p['voucher']} | {x['inv_no']}"), context=ctx)
                o.call("account.payment.register", "action_create_payments", [[w]], context=ctx)
                left = o.read("account.move", [inv["id"]], ["amount_residual"])[0]["amount_residual"]
                print(f"  added {head}{note}; invoice now due {left:,.2f}"); added += 1
            except xmlrpc.client.Fault as e:
                print(f"  ERROR {head}: {str(e.faultString).strip().splitlines()[-1][:200]}"); skipped += 1
    print(f"\n{'Added' if a.commit else 'Would add'}: {added}   skipped / errors: {skipped}")


if __name__ == "__main__":
    main()
