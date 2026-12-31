#!/usr/bin/env python3
"""
Fill inventory stock for the migrated AX sales orders, so their deliveries can be done in Odoo 17.

For each migrated order (found by Customer Reference = AX order number) it looks at the open delivery
moves, works out how much stock is missing at the delivery's source location, and adds exactly that
with an inventory adjustment (stock.quant, inventory mode). Stock already on hand is used first.

  python fill_stock.py                          # dry run: show what is missing, write nothing
  python fill_stock.py --commit                 # add the missing stock
  python fill_stock.py --commit --make-storable # also turn consumable products into storable first
  python fill_stock.py --commit --validate      # add stock, then validate the deliveries
                                                #   (AX orders were already delivered; done date = AX invoice date)
  python fill_stock.py --only 00009002_055      # one order

Same connection settings as ax_to_odoo.py: env vars ODOO_URL, ODOO_DB, ODOO_USER, ODOO_API_KEY.
Optional in config.json: "stock_location": "WH/Stock" to put all stock in one location instead of
each delivery's source location.
"""
import argparse, csv, json, os, re, sys, xmlrpc.client
from collections import defaultdict

from ax_to_odoo import HERE, Odoo, build_orders

INV = {"inventory_mode": True}


def connect():
    env = {k: (os.environ.get(k) or "").strip().strip('"').strip("'") for k in
           ("ODOO_URL", "ODOO_DB", "ODOO_USER", "ODOO_API_KEY")}
    if not all(env.values()):
        sys.exit("Missing Odoo settings: put ODOO_URL, ODOO_DB, ODOO_USER, ODOO_API_KEY in the .env file next to this script")
    url = env["ODOO_URL"] if env["ODOO_URL"].startswith("http") else "https://" + env["ODOO_URL"]
    print("Connecting to:", url, "| database:", env["ODOO_DB"])
    return Odoo(url.rstrip("/"), env["ODOO_DB"], env["ODOO_USER"], env["ODOO_API_KEY"])


def norm(code):
    return re.sub(r"[^A-Z0-9]", "", str(code or "").upper())


def branch_of(x, by_code):
    """Branch code of an AX order: the AX invoice number carries it (26SEP_BRGA_00005 -> BRGA);
    otherwise look for a known warehouse code / place name in the payment references."""
    m = re.search(r"_([A-Z]{2,6})_\d+$", str(x.get("inv_no") or ""))
    if m:
        return norm(m.group(1)), f"invoice {x['inv_no']}"
    refs = [p.get("text") or "" for p in x.get("payments", [])]
    for ref in refs:
        parts = [norm(t) for t in re.split(r"[/\s]+", ref) if t]
        for t in parts:
            if t in by_code:
                return t, f"payment ref {ref}"
        for t in parts:
            if t in PLACE_HINTS:
                return PLACE_HINTS[t], f"payment ref {ref}"
    return None, None


# words seen in AX payment references -> AX branch code
PLACE_HINTS = {"GALLE": "BRGA", "KANDY": "BRKA", "NE": "BRNE", "BU": "BRBU", "EMB": "BREM",
               "BRKU": "BRKU", "BREK": "BREK"}


def move_picking(o, pick_id, wh, so_id):
    """Odoo forbids changing the operation type of a confirmed delivery, so: create the same delivery in the
    branch warehouse (same order lines, same procurement group, so it shows on the sales order) and cancel
    the old one. Returns the new picking id."""
    old = o.read("stock.picking", [pick_id], ["partner_id", "location_dest_id", "origin", "group_id",
                                              "scheduled_date", "move_ids"])[0]
    moves = [m for m in o.read("stock.move", old["move_ids"],
                               ["name", "product_id", "product_uom_qty", "product_uom", "sale_line_id", "state"])
             if m["state"] not in ("done", "cancel")]
    loc, ptype, dest = wh["lot_stock_id"][0], wh["out_type_id"][0], old["location_dest_id"][0]
    group = old["group_id"] and old["group_id"][0]
    partner = old["partner_id"] and old["partner_id"][0]
    new = o.create("stock.picking", {
        "picking_type_id": ptype, "location_id": loc, "location_dest_id": dest, "partner_id": partner,
        "origin": old["origin"], "group_id": group, "scheduled_date": old["scheduled_date"],
        "move_ids": [(0, 0, {"name": m["name"], "product_id": m["product_id"][0], "product_uom_qty": m["product_uom_qty"],
                             "product_uom": m["product_uom"][0], "location_id": loc, "location_dest_id": dest,
                             "picking_type_id": ptype, "warehouse_id": wh["id"], "group_id": group, "partner_id": partner,
                             "sale_line_id": m["sale_line_id"] and m["sale_line_id"][0]}) for m in moves]})
    o.call("stock.picking", "action_confirm", [[new]])
    o.call("stock.picking", "action_cancel", [[pick_id]])
    try:  # keep the order's warehouse in line; not essential if Odoo refuses on a locked order
        o.write("sale.order", [so_id], {"warehouse_id": wh["id"]})
    except xmlrpc.client.Fault:
        pass
    return new


def undo_deliveries(o, so, commit):
    """Return (reverse) done deliveries of an order that AX never invoiced. The goods go back into the
    warehouse they left, serial numbers included, and the order's Delivered quantity goes back to 0."""
    done = o.call("stock.picking", "search_read", [[("sale_id", "=", so["id"]), ("picking_type_code", "=", "outgoing"),
                                                    ("state", "=", "done")]], fields=["id", "name"])
    out = []
    for p in done:
        if o.one("stock.picking", [("return_id", "=", p["id"]), ("state", "!=", "cancel")]):
            out.append(f"{p['name']} already returned"); continue
        if not commit:
            out.append(f"would return {p['name']}"); continue
        moves = o.call("stock.move", "search_read", [[("picking_id", "=", p["id"]), ("state", "=", "done")]],
                       fields=["id", "product_id", "quantity", "product_uom"])
        ctx = {"active_id": p["id"], "active_ids": [p["id"]], "active_model": "stock.picking"}
        w = o.create("stock.return.picking", {"picking_id": p["id"], "product_return_moves": [
            (0, 0, {"product_id": m["product_id"][0], "quantity": m["quantity"], "move_id": m["id"],
                    "uom_id": m["product_uom"][0], "to_refund": True}) for m in moves]}, context=ctx)
        try:
            res = o.call("stock.return.picking", "create_returns", [[w]], context=ctx)
        except xmlrpc.client.Fault as e:
            if "create_returns" not in str(e.faultString):
                raise
            res = o.call("stock.return.picking", "action_create_returns", [[w]], context=ctx)
        ret = res["res_id"]
        # fill the return with the same quantities / serial numbers that went out
        for rm in o.call("stock.move", "search_read", [[("picking_id", "=", ret)]],
                         fields=["id", "product_id", "product_uom_qty", "product_uom", "has_tracking",
                                 "origin_returned_move_id", "move_line_ids", "location_id", "location_dest_id"]):
            if rm["has_tracking"] == "none":
                o.write("stock.move", [rm["id"]], {"quantity": rm["product_uom_qty"]})
            else:
                lines = o.call("stock.move.line", "search_read",
                               [[("move_id", "=", rm["origin_returned_move_id"][0]), ("lot_id", "!=", False)]],
                               fields=["lot_id", "quantity"])
                if rm["move_line_ids"]:
                    o.call("stock.move.line", "unlink", [rm["move_line_ids"]])
                for l in lines:
                    o.create("stock.move.line", {"move_id": rm["id"], "picking_id": ret, "product_id": rm["product_id"][0],
                                                 "product_uom_id": rm["product_uom"][0], "lot_id": l["lot_id"][0],
                                                 "quantity": l["quantity"], "location_id": rm["location_id"][0],
                                                 "location_dest_id": rm["location_dest_id"][0]})
            o.write("stock.move", [rm["id"]], {"picked": True})
        o.call("stock.picking", "button_validate", [[ret]],
               context={"skip_backorder": True, "skip_sms": True, "skip_immediate": True})
        r = o.read("stock.picking", [ret], ["name", "state"])[0]
        out.append(f"{p['name']} returned by {r['name']}" + ("" if r["state"] == "done" else f" (state {r['state']} - check it)"))
    return "; ".join(out) or "no AX invoice - no delivery done"


def add_stock(o, pid, loc, qty, lot_name=None):
    """Inventory adjustment: raise on-hand at `loc` by `qty` (optionally for one lot / serial number)."""
    lot = None
    if lot_name:
        r = o.one("stock.lot", [("name", "=", lot_name), ("product_id", "=", pid)])
        lot = r["id"] if r else o.create("stock.lot", {"name": lot_name, "product_id": pid})
    q = o.one("stock.quant", [("product_id", "=", pid), ("location_id", "=", loc),
                              ("lot_id", "=", lot or False), ("package_id", "=", False)], ["id", "quantity"])
    if q:
        o.write("stock.quant", [q["id"]], {"inventory_quantity": q["quantity"] + qty}, context=INV)
        qid = q["id"]
    else:
        vals = {"product_id": pid, "location_id": loc, "inventory_quantity": qty}
        if lot: vals["lot_id"] = lot
        qid = o.create("stock.quant", vals, context=INV)
    o.call("stock.quant", "action_apply_inventory", [[qid]], context=INV)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--lines", default=os.path.join(HERE, "Sales_Orders_with_Item_Qty.xlsx"))
    ap.add_argument("--xlsx", default=os.path.join(HERE, "Sales Orders with payment journals.xlsx"))
    ap.add_argument("--config", default=os.path.join(HERE, "config.json"))
    ap.add_argument("--commit", action="store_true", help="write to Odoo (default is dry run)")
    ap.add_argument("--make-storable", action="store_true", help="change consumable products to storable")
    ap.add_argument("--validate", action="store_true", help="validate the deliveries after adding stock")
    ap.add_argument("--no-branch", action="store_true",
                    help="leave deliveries in their current warehouse (don't use the AX branch)")
    ap.add_argument("--undo-uninvoiced", action="store_true",
                    help="return deliveries already validated for orders that have no AX invoice")
    ap.add_argument("--only", help="just this AX sales order number")
    a = ap.parse_args()

    cfg = json.load(open(a.config)) if os.path.exists(a.config) else {}
    orders = build_orders(a.lines, a.xlsx, cfg.get("exclude_order_prefixes", ["A"]))
    if a.only:
        orders = {k: v for k, v in orders.items() if k == a.only}
    o = connect()
    print("Mode:", "COMMIT" if a.commit else "DRY RUN (add --commit to write)")

    fixed_loc = None
    if cfg.get("stock_location"):
        r = o.one("stock.location", [("complete_name", "=", cfg["stock_location"]), ("usage", "=", "internal")])
        if not r:
            sys.exit(f"stock_location '{cfg['stock_location']}' not found (use the full name, e.g. WH/Stock)")
        fixed_loc = r["id"]

    # ---- 0. branch warehouses (from AX invoice number / payment reference)
    whs = o.call("stock.warehouse", "search_read", [[]], fields=["id", "name", "code", "lot_stock_id", "out_type_id"])
    by_code = {norm(w["code"]): w for w in whs}
    for ax_code, odoo_code in cfg.get("warehouse_map", {}).items():
        w = next((w for w in whs if w["code"] == odoo_code), None)
        if not w:
            print(f"WARNING warehouse_map: Odoo warehouse code '{odoo_code}' (for AX '{ax_code}') does not exist - "
                  f"ignored. Use one of: {', '.join(w['code'] for w in whs)}")
            continue
        by_code[norm(ax_code)] = w
    use_branch = not fixed_loc and not a.no_branch
    if use_branch:
        print("Odoo warehouses:", ", ".join(f"{w['code']} ({w['name']})" for w in whs))

    # ---- 1. collect open delivery moves of the migrated orders
    pickings = {}                      # picking id -> (AX order, done date)
    need = defaultdict(float)          # (product, location) -> qty still to reserve
    need_by_order = defaultdict(list)  # (product, location) -> [(AX order, qty)] for naming serial numbers
    results = []
    for x in orders.values():
        so = o.one("sale.order", [("client_order_ref", "=", x["so"])], ["id", "name", "state"])
        if not so:
            results.append([x["so"], "", "", "", "SO not in Odoo"]); continue
        if so["state"] not in ("sale", "done"):
            results.append([x["so"], so["name"], "", "", f"SO not confirmed ({so['state']})"]); continue
        if not x["inv_no"]:
            # Not invoiced in AX = not delivered: no stock, no delivery. Optionally undo an earlier delivery.
            msg = "no AX invoice - delivery left open"
            if a.undo_uninvoiced:
                msg = undo_deliveries(o, so, a.commit)
            results.append([x["so"], so["name"], "", "", msg])
            print(f"[{msg}] {x['so']} {so['name']}")
            continue
        picks = o.call("stock.picking", "search_read",
                       [[("sale_id", "=", so["id"]), ("picking_type_code", "=", "outgoing"),
                         ("state", "not in", ["done", "cancel"])]], fields=["id", "name", "picking_type_id", "location_id"])
        if not picks:
            results.append([x["so"], so["name"], "", "", "no open delivery"]); continue
        target = None
        if use_branch:
            code, source = branch_of(x, by_code)
            if code and code in by_code:
                target = by_code[code]
            elif code:
                print(f"  ! {x['so']} {so['name']}: branch '{code}' (from {source}) has no Odoo warehouse - "
                      f"add it to \"warehouse_map\" in config.json; delivery left where it is")
            else:
                print(f"  ! {x['so']} {so['name']}: no branch in invoice number or payment reference - left where it is")
        for p in picks:
            if target and p["picking_type_id"][0] != target["out_type_id"][0]:
                frm = p["location_id"][1]
                if a.commit:
                    try:
                        p["id"] = move_picking(o, p["id"], target, so["id"])
                        p["name"] = o.read("stock.picking", [p["id"]], ["name"])[0]["name"]
                    except xmlrpc.client.Fault as e:
                        print(f"  ! {x['so']} {so['name']} {p['name']}: could not move to {target['code']}: "
                              f"{str(e.faultString).strip().splitlines()[-1][:200]}")
                        pickings[p["id"]] = (x["so"], so["name"], p["name"], x["inv_date"] or x["date"])
                        continue
                print(f"  {x['so']} {so['name']} {p['name']}: {'moved' if a.commit else 'would move'} "
                      f"{frm} -> {target['lot_stock_id'][1]} (branch {target['code']})")
            pickings[p["id"]] = (x["so"], so["name"], p["name"], x["inv_date"] or x["date"])
        moves = o.call("stock.move", "search_read",
                       [[("picking_id", "in", [p["id"] for p in picks]), ("state", "not in", ["done", "cancel"])]],
                       fields=["product_id", "location_id", "product_qty", "quantity"])
        for m in moves:
            # after a real move the new moves already sit in the branch; in a dry run, plan for the branch
            loc = fixed_loc or (target["lot_stock_id"][0] if target and not a.commit else m["location_id"][0])
            q =max(0.0, m["product_qty"] - (m["quantity"] or 0))
            need[(m["product_id"][0], loc)] += q
            if q: need_by_order[(m["product_id"][0], loc)].append((x["so"], q))

    # ---- 2. products must be storable to hold stock
    prod_ids = sorted({p for p, _ in need})
    prods = {p["id"]: p for p in o.read("product.product", prod_ids,
                                       ["display_name", "detailed_type", "tracking", "product_tmpl_id"])} if prod_ids else {}
    for pid, p in prods.items():
        if p["detailed_type"] == "product":
            continue
        if p["detailed_type"] == "consu" and a.make_storable and a.commit:
            try:
                o.write("product.template", [p["product_tmpl_id"][0]], {"detailed_type": "product"})
                p["detailed_type"] = "product"
                print(f"made storable: {p['display_name']}")
            except xmlrpc.client.Fault as e:
                print(f"could not make {p['display_name']} storable: {str(e.faultString).strip().splitlines()[-1]}")
        else:
            hint = " (add --make-storable)" if p["detailed_type"] == "consu" else ""
            print(f"skip {p['display_name']}: product type is {p['detailed_type']}, not storable{hint}")

    # ---- 3. add only the missing quantity at each location
    print(f"\n{'Product':<50}{'Location':<25}{'needed':>9}{'free':>9}{'add':>9}")
    for (pid, loc), qty in sorted(need.items()):
        p = prods[pid]
        if p["detailed_type"] != "product" or qty <= 0:
            continue
        quants = o.call("stock.quant", "search_read", [[("product_id", "=", pid), ("location_id", "child_of", loc)]],
                        fields=["quantity", "reserved_quantity"])
        free = sum(q["quantity"] - q["reserved_quantity"] for q in quants)
        add = round(max(0.0, qty - free), 4)
        locname = o.read("stock.location", [loc], ["complete_name"])[0]["complete_name"]
        print(f"{p['display_name'][:49]:<50}{locname[:24]:<25}{qty:>9.2f}{free:>9.2f}{add:>9.2f}")
        if add <= 0:
            continue
        if p["tracking"] == "none":
            if a.commit:
                add_stock(o, pid, loc, add)
            continue
        # Tracked product: AX has no serial/lot numbers, so name them after the AX order:
        #   serial: AX-00008975_055-1, AX-00008975_055-2 ...   lot: AX-00008975_055
        prefix = cfg.get("serial_prefix", "AX")
        left = add
        for ax, q in need_by_order[(pid, loc)]:
            take = min(q, left)
            left -= take
            if take <= 0:
                break
            if p["tracking"] == "serial":
                n = 0
                for _ in range(int(round(take))):
                    while True:  # next serial name not already holding stock
                        n += 1
                        name = f"{prefix}-{ax}-{n}"
                        lot = o.one("stock.lot", [("name", "=", name), ("product_id", "=", pid)])
                        if not lot or not o.one("stock.quant", [("lot_id", "=", lot["id"]), ("quantity", ">", 0),
                                                                ("location_id.usage", "=", "internal")]):
                            break
                    print(f"   serial {name}" + ("" if a.commit else " (would create)"))
                    if a.commit:
                        add_stock(o, pid, loc, 1, name)
            else:
                name = f"{prefix}-{ax}"
                print(f"   lot {name} qty {take}" + ("" if a.commit else " (would create)"))
                if a.commit:
                    add_stock(o, pid, loc, take, name)

    # ---- 4. optionally deliver
    for pick_id, (ax, so_name, pname, done_date) in pickings.items():
        status = "dry run"
        if a.commit:
            try:  # reserve the stock just added, so the delivery shows Ready
                o.call("stock.picking", "action_assign", [[pick_id]])
                st = o.read("stock.picking", [pick_id], ["state"])[0]["state"]
                status = "Ready" if st == "assigned" else f"reserved? state {st}"
            except xmlrpc.client.Fault as e:
                status = "ERROR reserving: " + str(e.faultString).strip().splitlines()[-1][:200]
        if a.validate and a.commit:
            try:
                o.call("stock.picking", "action_assign", [[pick_id]])
                for m in o.call("stock.move", "search_read", [[("picking_id", "=", pick_id),
                                                              ("state", "not in", ["done", "cancel"])]],
                                fields=["id", "product_uom_qty", "quantity", "has_tracking"]):
                    # untracked: deliver the full quantity; tracked: only what was reserved with serials
                    if m["has_tracking"] == "none" and (m["quantity"] or 0) < m["product_uom_qty"]:
                        o.write("stock.move", [m["id"]], {"quantity": m["product_uom_qty"]})
                    o.write("stock.move", [m["id"]], {"picked": True})
                ctx = {"skip_backorder": True, "skip_sms": True, "skip_immediate": True, "cancel_backorder": True}
                o.call("stock.picking", "button_validate", [[pick_id]], context=ctx)
                state = o.read("stock.picking", [pick_id], ["state"])[0]["state"]
                if state == "done":
                    when = f"{done_date} 00:00:00"
                    o.write("stock.picking", [pick_id], {"date_done": when})
                    mids = o.search("stock.move", [("picking_id", "=", pick_id)])
                    o.write("stock.move", mids, {"date": when})
                    o.write("stock.move.line", o.search("stock.move.line", [("move_id", "in", mids)]), {"date": when})
                    status = f"delivered (dated {done_date})"
                else:
                    status = f"not validated - state {state}, check it in Odoo"
            except xmlrpc.client.Fault as e:
                status = "ERROR " + str(e.faultString).strip().splitlines()[-1][:200]
        results.append([ax, so_name, pname, "", status])
        print(f"[{status}] {ax} {so_name} {pname}")

    with open(os.path.join(HERE, "stock_results.csv"), "w", newline="") as f:
        csv.writer(f).writerows([["ax_order", "odoo_order", "delivery", "", "result"]] + results)
    print("\nDone; see stock_results.csv")


if __name__ == "__main__":
    main()
