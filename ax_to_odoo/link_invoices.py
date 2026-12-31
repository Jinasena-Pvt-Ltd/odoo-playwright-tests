#!/usr/bin/env python3
"""
Link AX invoices that already existed in Odoo to the migrated sales orders (found by Customer Reference).

  python link_invoices.py            # dry run
  python link_invoices.py --commit   # link them
"""
import argparse, json, os

from ax_to_odoo import HERE, build_orders, link_invoice
from fill_stock import connect

ap = argparse.ArgumentParser()
ap.add_argument("--commit", action="store_true")
ap.add_argument("--only")
a = ap.parse_args()
cfg = json.load(open(os.path.join(HERE, "config.json")))
orders = build_orders(os.path.join(HERE, "Sales_Orders_with_Item_Qty.xlsx"),
                      os.path.join(HERE, "Sales Orders with payment journals.xlsx"), cfg.get("exclude_order_prefixes", ["A"]))
o = connect()
print("Mode:", "COMMIT" if a.commit else "DRY RUN (add --commit to write)")
for x in orders.values():
    if not x["inv_no"] or (a.only and x["so"] != a.only):
        continue
    so = o.one("sale.order", [("client_order_ref", "=", x["so"])], ["id", "name"])
    inv = o.one("account.move", [("ref", "=", x["inv_no"]), ("move_type", "=", "out_invoice"), ("state", "!=", "cancel")],
                ["id", "name"])
    if not so or not inv:
        print(f"  {x['so']}: {'order' if not so else 'invoice ' + x['inv_no']} not in Odoo"); continue
    msg = link_invoice(o, so["id"], inv["id"], a.commit)
    print(f"  {x['so']} {so['name']}: {'; '.join(msg) or 'already linked'}")
