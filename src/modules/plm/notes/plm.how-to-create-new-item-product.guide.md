# PLM — How to Create New Item/Product
## Item Master File: request, complete and approve a new item

> Source: Odoo Tour Recorder export
> `Tour/PLM-1-How-to-create-New-Item-Product.json`

---

## 1. Overview

This manual explains how to create a **new item / product**. The PLM app is used to create a new product, a new BOM and new BOM versions. Here a new product request is raised with an ECO, then store staff complete the product master record and approve it.

### Before you start

- You have access to the PLM and Inventory apps and may approve items.
- The active company (top bar) is **Jinasena Agricultural Machinery (Pvt) Ltd.**
- The item does not exist yet (check by name first).

### Example data used in this manual

| Field | Value |
|---|---|
| ECO description / item name | [TEST] Bearing 6205 <random suffix> |
| Apply on | Product Only |
| Product Type | Storable Product |
| Product Category | RM-GE-02 |
| Internal Reference = Barcode | Unique code (e.g. TST…) |

### Step summary

| Section | Steps | Purpose |
|---|---|---|
| A | 1–3 | Open the PLM app and start a new Engineering Change Order (ECO). |
| B | 4–7 | Name the ECO, apply it on Product only, enter the new item name and save. |
| C | 8–17 | Open the Product master, find the requested item and fill in its reference, barcode, type and category. |
| D | 18–21 | Request approval, approve the item, check traceability and return home. |

---

## Section A — Open Engineering Changes and create the ECO (Steps 1–3)

### Step 1: Open the PLM app

| | |
|---|---|
| **Navigation** | Odoo Home → Apps |
| **Action** | Click the **PLM** (Product Lifecycle Management) app icon. |
| **Description** | This app is used to create a new product, a new BOM and new BOM versions. |

*Screenshot: Odoo Apps home screen — PLM app icon* (`01-plm-app.png`)

### Step 2: Open Engineering Changes

| | |
|---|---|
| **Navigation** | PLM → Overview |
| **Action** | Click the **Engineering Changes** button. |
| **Description** | Click here to start the process. |

*Screenshot: PLM Overview — Engineering Changes button* (`02-engineering-changes.png`)

### Step 3: Create a new ECO

| | |
|---|---|
| **Navigation** | PLM → Engineering Change Orders |
| **Action** | Click **New**. |
| **Description** | Creates a new ECO (Engineering Change Order). |

*Screenshot: Engineering Change Orders list — New button* (`03-new-eco.png`)

---

## Section B — Describe the item and save the request (Steps 4–7)

### Step 4: Enter the ECO name

| | |
|---|---|
| **Navigation** | PLM → ECO form |
| **Action** | Click the **Description** field, type a short code that describes the new item (e.g. `Bearing 6205`) and press **Enter**. |
| **Description** | Once the record is saved this text is used as the tag, and the ECO number that is created becomes associated with it. |

*Screenshot: ECO form — Description field* (`04-eco-name.png`)

### Step 5: Apply on Product Only

| | |
|---|---|
| **Navigation** | PLM → ECO form |
| **Action** | Select the **Product Only** radio button under **Apply on**. |
| **Description** | The ECO introduces a product, not a BOM change. |

*Screenshot: ECO form — Apply on: Product Only* (`05-apply-on-product.png`)

### Step 6: Enter the item name

| | |
|---|---|
| **Navigation** | PLM → ECO form |
| **Action** | Click the **Product** field, type the item **Name** and press **Enter**. |
| **Description** | If there is an exact match it will be displayed in the dropdown: make sure this does not happen, i.e. the item does not already exist. |

*Screenshot: ECO form — Product field* (`06-item-name.png`)
*Screenshot: Dropdown while typing: no matching existing item must appear* (`06b-no-match.png`)

### Step 7: Save the record

| | |
|---|---|
| **Navigation** | PLM → ECO form |
| **Action** | Click the **Save** (cloud) icon. |
| **Description** | A request for the item is generated. It must be completed by a staff member at the store; the next steps show how. |

*Screenshot: ECO form — Save button* (`07-save.png`)
*Screenshot: Saved ECO* (`07b-saved.png`)

---

## Section C — Complete the item in Inventory (Steps 8–17)

### Step 8: Open the Home menu

| | |
|---|---|
| **Navigation** | Any screen |
| **Action** | Click the **Home menu** icon (top left). |
| **Description** | Returns to the apps screen. |

*Screenshot: ECO form — Home menu icon* (`08-home-menu.png`)

### Step 9: Open Inventory

| | |
|---|---|
| **Navigation** | Odoo Home → Apps |
| **Action** | Click the **Inventory** app. |
| **Description** | Shows how the store staff handle the item you requested. |

*Screenshot: Odoo Apps home screen — Inventory app icon* (`09-inventory-app.png`)

### Step 10: Open the Products menu

| | |
|---|---|
| **Navigation** | Inventory → menu bar |
| **Action** | Click **Products**. |
| **Description** | Opens the Product menu. |

*Screenshot: Inventory — Products menu* (`10-products-menu.png`)

### Step 11: Open the Product master

| | |
|---|---|
| **Navigation** | Inventory → Products |
| **Action** | Click **Products** in the dropdown. |
| **Description** | Opens the Product master. |

*Screenshot: Products dropdown — Products entry* (`11-product-master.png`)

### Step 12: Search the requested item

| | |
|---|---|
| **Navigation** | Inventory → Products |
| **Action** | Type the item you requested into the search box and press **Enter**. |
| **Description** | Filters the list down to the requested item. |

*Screenshot: Products — search box* (`12-search-item.png`)

### Step 13: Open the product

| | |
|---|---|
| **Navigation** | Inventory → Products |
| **Action** | Click the product row. |
| **Description** | Opens the product form. |

*Screenshot: Products list — requested item* (`13-open-product.png`)

### Step 14: Enter the Internal Reference

| | |
|---|---|
| **Navigation** | Inventory → Product form |
| **Action** | Click **Internal Reference**, type a suitable reference and press **Enter**. |
| **Description** | The internal reference cannot be a duplicate. |

*Screenshot: Product form — Internal Reference* (`14-internal-reference.png`)

### Step 15: Enter the Barcode

| | |
|---|---|
| **Navigation** | Inventory → Product form |
| **Action** | Click **Barcode**, type the **same** internal reference and press **Enter**. |
| **Description** | The barcode uses the same value as the internal reference. |

*Screenshot: Product form — Barcode* (`15-barcode.png`)

### Step 16: Select the Product Type

| | |
|---|---|
| **Navigation** | Inventory → Product form |
| **Action** | Select the **Product Type** (here **Storable Product**). |
| **Description** | A storable product is a product for which you manage stock (the Inventory app must be installed). A consumable product is one for which stock is not managed. A service is a non-material product you provide. |

*Screenshot: Product form — Product Type* (`16-product-type.png`)

### Step 17: Select the Product Category

| | |
|---|---|
| **Navigation** | Inventory → Product form |
| **Action** | Click **Product Category**, type the category code (e.g. `RM-GE-02`) and pick it from the dropdown. |
| **Description** | Select the product category that matches the item you are creating. |

*Screenshot: Product form — Product Category* (`17-product-category.png`)
*Screenshot: Category chosen* (`17c-category-chosen.png`)

---

## Section D — Request approval and approve the item (Steps 18–21)

### Step 18: Request Item Approval

| | |
|---|---|
| **Navigation** | Inventory → Product form |
| **Action** | Click **Request Item Approval**. |
| **Description** | To complete the record you must request approval. |

*Screenshot: Product form — Request Item Approval button* (`18-request-approval.png`)

### Step 19: Approve the item

| | |
|---|---|
| **Navigation** | Inventory → Product form |
| **Action** | Click **Approve Item**. |
| **Description** | Approves the item. |

*Screenshot: Product form — Approve Item button* (`19-approve-item.png`)
*Screenshot: Item approved* (`19b-approved.png`)

### Step 20: Check Traceability (Inventory tab)

| | |
|---|---|
| **Navigation** | Inventory → Product form |
| **Action** | Click the **Inventory** tab. |
| **Description** | For a serial-numbered item, this must be indicated in the **Traceability** section shown here. |

*Screenshot: Product form — Inventory tab* (`20-inventory-tab.png`)
*Screenshot: Traceability section* (`20b-traceability.png`)

### Step 21: Return to the Home menu

| | |
|---|---|
| **Navigation** | Any screen |
| **Action** | Click the **Home menu** icon. |
| **Description** | Ends the process. |

*Screenshot: Product form — Home menu icon* (`21-home-menu.png`)

---

## QA notes

- The tour reuses the name “PLM_1”; this guide is numbered PLM_2 to avoid clashing with the BOM revisions guide.
- The tour’s separate “Press Enter” / “Edit” steps for one field are merged into one step each; the duplicate Barcode step is a single step here.
- The automated run uses a `[TEST]`-prefixed item name, a generated unique internal reference/barcode and category `RM-GE-02`; the ECO is deleted and the product archived afterwards.
- Each screenshot is captured immediately before the step’s action with the target framed in red (temporary CSS outline). Screenshots come from one clean, passing run (admin role).
- Screenshots may show a red “Database neutralized for testing” banner on the test database; this is not part of the normal screen.
