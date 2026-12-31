#!/usr/bin/env python3
"""
Put every migrated AX customer payment in the Odoo journal its AX payment method says:

    AX C-CASHBOC   -> Odoo BOC
    AX C-CASHCOMM  -> Odoo COMM      (journal_map in config.json; no Cash journal, also not for Colombo)
    AX no method   -> default_payment_journal in config.json

A posted payment cannot change journal in Odoo, so for each payment in the wrong journal the script:
  1. creates the same payment (customer, amount, date, reference) in the right journal and posts it
  2. unreconciles and cancels the old payment
  3. reconciles the new payment with the same invoice(s) the old one paid
Payments already matched with a bank statement are skipped (fix those by hand).
Advance receipts (ADVR journal entries) are not touched.

  python fix_payment_journals.py                       # dry run: list payments in the wrong journal
  python fix_payment_journals.py --commit              # move them
  python fix_payment_journals.py --only 00008982_055   # one AX order

Settings come from .env (ODOO_URL, ODOO_DB, ODOO_USER, ODOO_API_KEY).
"""
import argparse, json, os, xmlrpc.client

from ax_to_odoo import HERE, build_orders, expected_journal
from fill_stock import connect


def find_payment(o, p, x, partner_id):
    """The posted Odoo customer payment for one AX voucher (same matching as the audit)."""
    dom = [("ref", "ilike", p["voucher"]), ("state", "=", "posted"), ("payment_type", "=", "inbound")]
    if partner_id:
        dom.append(("partner_id", "=", partner_id))
    for pay in o.call("account.payment", "search_read", [dom],
                      fields=["id", "name", "amount", "date", "ref", "partner_id", "journal_id", "move_id",
                              "is_matched", "reconciled_invoice_ids", "destination_account_id"]):
        # a voucher split over several invoices has one memo per invoice
        if x["inv_no"] in (pay["ref"] or "") or "|" not in (pay["ref"] or ""):
            return pay
    return None


def receivable_lines(o, move_id, open_only=False):
    dom = [("move_id", "=", move_id), ("account_type", "=", "asset_receivable")]
    if open_only:
        dom.append(("reconciled", "=", False))
    return o.search("account.move.line", dom)


def move_payment(o, pay, journal_id):
    """Re-create `pay` in `journal_id`, cancel the old one, re-reconcile. Returns the new payment's name."""
    invoices = pay["reconciled_invoice_ids"]
    vals = {"payment_type": "inbound", "partner_type": "customer", "partner_id": pay["partner_id"][0],
            "amount": pay["amount"], "date": pay["date"], "journal_id": journal_id, "ref": pay["ref"]}
    if pay.get("destination_account_id"):
        # same receivable account as the old payment (some customers have none set on their contact)
        vals["destination_account_id"] = pay["destination_account_id"][0]
    new = o.create("account.payment", vals)
    try:
        o.call("account.payment", "action_post", [[new]])
    except xmlrpc.client.Fault as e:
        # Odoo refused the new payment: remove the draft so nothing half-done is left; old payment untouched
        o.call("account.payment", "unlink", [[new]])
        raise RuntimeError(f"{str(e.faultString).strip().splitlines()[-1][:150]} {diagnose(o, pay, journal_id)}")
    # free the invoice(s) from the old payment, then cancel it
    old_lines = receivable_lines(o, pay["move_id"][0])
    if old_lines:
        o.call("account.move.line", "remove_move_reconcile", [old_lines])
    o.call("account.payment", "action_draft", [[pay["id"]]])
    o.call("account.payment", "action_cancel", [[pay["id"]]])
    # pay the same invoice(s) with the new payment
    new_pay = o.read("account.payment", [new], ["name", "move_id"])[0]
    reconcile_with(o, new_pay["move_id"][0], invoices)
    return new_pay["name"]


def diagnose(o, pay, journal_id):
    """Say which account Odoo is missing for the new payment."""
    hints = []
    partner = o.read("res.partner", [pay["partner_id"][0]], ["property_account_receivable_id"])[0]
    if not partner["property_account_receivable_id"] and not pay.get("destination_account_id"):
        hints.append(f"customer '{pay['partner_id'][1]}' has no Account Receivable (contact > Accounting tab)")
    lines = o.call("account.payment.method.line", "search_read",
                   [[("journal_id", "=", journal_id), ("payment_type", "=", "inbound")]],
                   fields=["name", "payment_account_id"])
    if not lines:
        hints.append("journal has no incoming payment method (Journal > Incoming Payments tab)")
    elif not any(l["payment_account_id"] for l in lines):
        jname = o.read("account.journal", [journal_id], ["name", "company_id"])[0]
        comp = o.read("res.company", [jname["company_id"][0]], ["account_journal_payment_debit_account_id"])[0]
        if not comp["account_journal_payment_debit_account_id"]:
            hints.append(f"journal '{jname['name']}' incoming method has no Outstanding Receipts Account and the "
                         f"company has no default (Accounting settings > Default Accounts)")
    return "-> " + "; ".join(hints) if hints else ""


def reconcile_with(o, pay_move_id, invoice_ids):
    """Match the payment's open receivable line with each invoice that still has an amount due."""
    done = []
    for inv in invoice_ids:
        line = receivable_lines(o, pay_move_id, open_only=True)
        if not line:
            break
        if o.read("account.move", [inv], ["amount_residual"])[0]["amount_residual"] <= 0.001:
            continue
        o.call("account.move", "js_assign_outstanding_line", [[inv], line[0]])
        done.append(inv)
    return done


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

    journals = {j["code"]: j["id"] for j in o.call("account.journal", "search_read",
                                                    [[("type", "in", ["bank", "cash"])]], fields=["code"])}
    moved = skipped = ok = 0
    # leftovers from an interrupted run: draft payments for AX vouchers
    vouchers = [p["voucher"] for x in orders.values() if not a.only or x["so"] == a.only for p in x["payments"]]
    for v in vouchers:
        for d in o.call("account.payment", "search_read", [[("ref", "ilike", v), ("state", "=", "draft")]],
                        fields=["id", "name", "journal_id", "amount"]):
            if a.commit:
                o.call("account.payment", "unlink", [[d["id"]]])
                print(f"  removed leftover draft payment {v} {d['amount']:,.2f} ({d['journal_id'][1]})")
            else:
                print(f"  would remove leftover draft payment {v} {d['amount']:,.2f} ({d['journal_id'][1]})")
    for x in orders.values():
        if a.only and x["so"] != a.only:
            continue
        if not x["inv_no"] or not x["payments"]:
            continue
        inv = o.one("account.move", [("ref", "=", x["inv_no"]), ("move_type", "=", "out_invoice"),
                                     ("state", "=", "posted")], ["id", "partner_id"])
        partner = inv["partner_id"][0] if inv and inv["partner_id"] else None
        so = o.one("sale.order", [("client_order_ref", "=", x["so"])], ["name"])
        label = f"{x['so']} {so['name'] if so else ''}"
        for p in x["payments"]:
            want = expected_journal(x, p, cfg)
            pay = find_payment(o, p, x, partner)
            if not pay:
                continue  # advance receipt entry, or not in Odoo (the audit reports those)
            have = o.read("account.journal", [pay["journal_id"][0]], ["code"])[0]["code"]
            if have == want:
                # right journal - but a payment left unmatched (e.g. an interrupted earlier run) is matched now
                open_lines = receivable_lines(o, pay["move_id"][0], open_only=True)
                inv_due = inv and o.one("account.move", [("id", "=", inv["id"]), ("amount_residual", ">", 0.001)], ["name"])
                if open_lines and inv_due:
                    if a.commit:
                        reconcile_with(o, pay["move_id"][0], [inv["id"]])
                        print(f"  matched {label} {p['voucher']} ({pay['name']}, {have}) with invoice {inv_due['name']}")
                    else:
                        print(f"  would match {label} {p['voucher']} ({pay['name']}, {have}) with invoice {inv_due['name']}")
                    moved += 1
                else:
                    ok += 1
                continue
            head = f"{label} {p['voucher']} {pay['amount']:,.2f} ({pay['name']}): {have} -> {want} (AX {p['journal']})"
            if want not in journals:
                print(f"  ! {head}: journal '{want}' not found in Odoo"); skipped += 1; continue
            if pay["is_matched"]:
                print(f"  ! {head}: already matched with a bank statement - change it by hand"); skipped += 1; continue
            if not a.commit:
                print(f"  would move {head}"); moved += 1; continue
            try:
                new_name = move_payment(o, pay, journals[want])
                print(f"  moved {head} -> new payment {new_name}, old one cancelled"); moved += 1
            except (xmlrpc.client.Fault, RuntimeError) as e:
                msg = e.faultString if isinstance(e, xmlrpc.client.Fault) else str(e)
                print(f"  ERROR {head}: {str(msg).strip().splitlines()[-1][:300]}"); skipped += 1
    print(f"\n{'Would move' if not a.commit else 'Moved'}: {moved}   already in the right journal: {ok}   "
          f"skipped / errors: {skipped}")


if __name__ == "__main__":
    main()
