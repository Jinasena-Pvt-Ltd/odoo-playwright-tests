#!/usr/bin/env python3
"""
Set the date of migrated payment entries in Odoo to the AX payment date.

For each AX payment voucher, the Odoo entry whose reference contains the voucher (customer payment or
journal entry such as JNRL/2026/07/0006; ROUNDING / SETTLE entries are ignored) is compared with the AX
payment date.  If they differ, the script:
  1. unmatches the entry from the invoice
  2. resets it to draft, sets the AX date, posts it again
  3. matches it with the invoice again
If Odoo's accounting lock date is on/after the AX date the entry is skipped (Odoo would refuse or move
the date): change Accounting > Configuration > Settings > Lock Dates first, then run again.

  python fix_payment_dates.py --only 00008985_055            # dry run for S00439
  python fix_payment_dates.py --only 00008985_055 --commit   # change it
  python fix_payment_dates.py                                # dry run, all orders
"""
import argparse, json, os, xmlrpc.client

from ax_to_odoo import HERE, build_orders
from fill_stock import connect


def find_entry(o, voucher, partner, inv_no):
    moves = o.call("account.move", "search_read",
                   [[("ref", "ilike", voucher), ("state", "=", "posted"), ("move_type", "=", "entry"),
                     "|", ("partner_id", "=", partner), ("line_ids.partner_id", "=", partner)]],
                   fields=["id", "name", "ref", "date", "journal_id", "company_id"])
    moves = [m for m in moves if not str(m["ref"]).startswith(("SETTLE", "ROUNDING"))]
    # a voucher split over several invoices has one memo per invoice
    return next((m for m in moves if inv_no in (m["ref"] or "")), None) or \
        next((m for m in moves if "|" not in (m["ref"] or "")), None)


def receivable_lines(o, move_id, open_only=False):
    dom = [("move_id", "=", move_id), ("account_type", "=", "asset_receivable")]
    if open_only:
        dom.append(("reconciled", "=", False))
    return o.search("account.move.line", dom)


def lock_date(o, company_id):
    """-> (latest lock date, description of each lock date set) for the company."""
    c = o.read("res.company", [company_id], ["name", "period_lock_date", "fiscalyear_lock_date"])[0]
    names = {"period_lock_date": "Journal Entries Lock Date (non-advisers)",
             "fiscalyear_lock_date": "All Users Lock Date"}
    set_ = {names[k]: c[k] for k in names if c.get(k)}
    return (max(set_.values()) if set_ else None,
            f"company '{c['name']}': " + ", ".join(f"{k} = {v}" for k, v in set_.items()))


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
        if not x["inv_no"] or not x["payments"]:
            continue
        inv = o.one("account.move", [("ref", "=", x["inv_no"]), ("move_type", "=", "out_invoice"),
                                     ("state", "=", "posted")], ["id", "name", "partner_id"])
        if not inv:
            continue
        so = o.one("sale.order", [("client_order_ref", "=", x["so"])], ["name"])
        label = f"{x['so']} {so['name'] if so else ''}"
        for p in x["payments"]:
            want = str(p["date"])[:10]
            m = find_entry(o, p["voucher"], inv["partner_id"][0], x["inv_no"])
            if not m or m["date"] == want:
                continue
            head = f"{label} {p['voucher']} {m['name']}: date {m['date']} -> {want} (AX)"
            lock, which = lock_date(o, m["company_id"][0])
            if lock and want <= lock:
                print(f"  ! {head}: still locked - {which}. Set every lock date before {want} "
                      f"(or clear it) for this company, then run again")
                skipped += 1; continue
            if not a.commit:
                print(f"  would change {head}"); changed += 1; continue
            try:
                was_matched = [l for l in receivable_lines(o, m["id"])
                               if l not in receivable_lines(o, m["id"], open_only=True)]
                if was_matched:
                    o.call("account.move.line", "remove_move_reconcile", [was_matched])
                o.call("account.move", "button_draft", [[m["id"]]])
                o.write("account.move", [m["id"]], {"date": want})
                o.call("account.move", "action_post", [[m["id"]]])
                now = o.read("account.move", [m["id"]], ["date"])[0]["date"]
                due = o.read("account.move", [inv["id"]], ["amount_residual"])[0]["amount_residual"]
                line = receivable_lines(o, m["id"], open_only=True)
                if line and due > 0.001:
                    o.call("account.move", "js_assign_outstanding_line", [[inv["id"]], line[0]])
                due = o.read("account.move", [inv["id"]], ["amount_residual"])[0]["amount_residual"]
                warn = "" if now == want else f"  !! Odoo saved date {now}, not {want} (lock date?)"
                print(f"  changed {head}; invoice {inv['name']} due {due:,.2f}{warn}"); changed += 1
            except xmlrpc.client.Fault as e:
                print(f"  ERROR {head}: {str(e.faultString).strip().splitlines()[-1][:250]}"); skipped += 1
    print(f"\n{'Changed' if a.commit else 'Would change'}: {changed}   skipped / errors: {skipped}")


if __name__ == "__main__":
    main()
