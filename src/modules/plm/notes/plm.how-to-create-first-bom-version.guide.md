# PLM — How to Create First BOM Version
## Create the first Bill of Materials for a product through an ECO

> Source: Odoo Tour Recorder export
> `Tour/PLM-2-How-to-Create-First-BOM-Version.json`

---

## 1. Overview

This manual explains how to create the **first BOM version** of a product. The PLM app is used to create a new product, a new BOM and new BOM versions. Here the BOM is created from an ECO and then pushed to the **Effective** stage.

### Before you start

- You have access to the PLM app and may approve ECOs.
- The product exists, is an **approved item** and has **no BOM yet**.
- The component you need already exists (e.g. `02BB 023`).
- The active company (top bar) is **Jinasena Agricultural Machinery (Pvt) Ltd.**

### Example data used in this manual

| Field | Value |
|---|---|
| ECO description / product / BOM name | [TEST] FBV <random suffix> (item code starting with M-) |
| ECO type | New Product Introduction |
| Apply on | Bill of Materials |
| Component | 02BB 023 |

### Step summary

| Section | Steps | Purpose |
|---|---|---|
| A | 1–3 | Open the PLM app, go to the New Product Introduction ECOs and start a new ECO. |
| B | 4–6 | Name the ECO after the item code, apply it on the Bill of Materials and choose the product. |
| C | 7–11 | Enter the BOM name, open the BOM form with “Create and edit…”, add a component line and save. |
| D | 12–20 | Find the ECO on the board, move it to Validated, approve it and apply the changes. |

---

## Section A — Open Engineering Changes and create the ECO (Steps 1–3)

### Step 1: Open the PLM app

| | |
|---|---|
| **Navigation** | Odoo Home → Apps |
| **Action** | Click the **PLM** (Product Lifecycle Management) app icon. |
| **Description** | This app is used to create a new product, a new BOM and new BOM versions. |

*Screenshot: Odoo Apps home screen — PLM app icon* (`01-plm-app.png`)

### Step 2: Start the First BOM Version process

| | |
|---|---|
| **Navigation** | PLM → Overview |
| **Action** | On the **New Product Introduction** card, click **Engineering Changes**. |
| **Description** | Click here to start the First BOM Version process. |

*Screenshot: PLM Overview — Engineering Changes button* (`02-engineering-changes.png`)

### Step 3: Create a new ECO

| | |
|---|---|
| **Navigation** | PLM → Engineering Change Orders |
| **Action** | Click **New**. |
| **Description** | Creates a new ECO (Engineering Change Order). |

*Screenshot: Engineering Change Orders — New button* (`03-new-eco.png`)

---

## Section B — Describe the ECO and choose the product (Steps 4–6)

### Step 4: Enter the ECO name (item code)

| | |
|---|---|
| **Navigation** | PLM → ECO form |
| **Action** | Click the **Description** field, type the item code (e.g. `M-JMC10D-V1.0`) and press **Enter**. |
| **Description** | According to our standard, the product code must start with **M-**. Because this is a new BOM version, the next sequence number preceded by `-V` is added to the end of the product code. |

*Screenshot: ECO form — Description field* (`04-eco-name.png`)

### Step 5: Apply on Bill of Materials

| | |
|---|---|
| **Navigation** | PLM → ECO form |
| **Action** | Select the **Bill of Materials** radio button under **Apply on**. |
| **Description** | The ECO introduces a BOM for the product. |

*Screenshot: ECO form — Apply on: Bill of Materials* (`05-apply-on-bom.png`)

### Step 6: Choose the product

| | |
|---|---|
| **Navigation** | PLM → ECO form |
| **Action** | Click the **Product** field, type the item code and pick the item from the dropdown. |
| **Description** | Since this is the first BOM you intend to create for the product, the product must **not already have a BOM**. The product must also be an **approved item** (see the New Item/Product manual); an unapproved product shows “The Selected Product Should be Approved to Proceed”. |

*Screenshot: ECO form — Product field* (`06-product-code.png`)
*Screenshot: Product chosen* (`06c-product-chosen.png`)

---

## Section C — Create the first BOM (Steps 7–11)

### Step 7: Enter the BOM name

| | |
|---|---|
| **Navigation** | PLM → ECO form |
| **Action** | Click the **Bill of Materials** field and type the **same item code** as the BOM name. |
| **Description** | The BOM carries the same code as the item. |

*Screenshot: ECO form — Bill of Materials field* (`07-bom-name.png`)

### Step 8: Create and edit…

| | |
|---|---|
| **Navigation** | PLM → ECO form |
| **Action** | Click **Create and edit…** in the dropdown. |
| **Description** | Opens the new Bill of Materials form. |

*Screenshot: Bill of Materials dropdown — Create and edit…* (`08-create-and-edit.png`)

### Step 9: Add a BOM line

| | |
|---|---|
| **Navigation** | Bill of Materials form |
| **Action** | Under **Components**, click **Add a line**. |
| **Description** | Adds a component row to the BOM. |

*Screenshot: Create Bill of Materials — Add a line* (`09-add-line.png`)

### Step 10: Enter the component code

| | |
|---|---|
| **Navigation** | Bill of Materials form |
| **Action** | Click the **Component** field, type the component code (e.g. `02BB 023`) and press **Enter**. |
| **Description** | The matching component is selected for the line. |

*Screenshot: Create Bill of Materials — Component field* (`10-component.png`)
*Screenshot: Component chosen* (`10c-component-chosen.png`)

### Step 11: Save the BOM

| | |
|---|---|
| **Navigation** | Bill of Materials form |
| **Action** | Click **Save & Close**. |
| **Description** | The BOM is saved and linked to the ECO. |

*Screenshot: Create Bill of Materials — Save & Close button* (`11-save-bom.png`)
*Screenshot: BOM linked to the ECO* (`11b-bom-linked.png`)

---

## Section D — Validate, approve and apply (Steps 12–20)

### Step 12: Back to PLM Overview

| | |
|---|---|
| **Navigation** | PLM → ECO form |
| **Action** | Click **PLM Overview** in the breadcrumb. |
| **Description** | Leaving the form saves the ECO. |

*Screenshot: ECO form — PLM Overview breadcrumb* (`12-back-to-overview.png`)

### Step 13: Open the Engineering Changes board

| | |
|---|---|
| **Navigation** | PLM → Overview |
| **Action** | On the **New Product Introduction** card, click **Engineering Changes**. |
| **Description** | Shows the ECO kanban board. |

*Screenshot: PLM Overview — Engineering Changes button* (`13-open-eco-board.png`)

### Step 14: Search for the item code

| | |
|---|---|
| **Navigation** | PLM → Engineering Change Orders |
| **Action** | Type your item code in the search box and press **Enter**. |
| **Description** | Filters the board down to your ECO. |

*Screenshot: Engineering Change Orders — search box* (`14-search-eco.png`)

### Step 15: Move the ECO to Validated

| | |
|---|---|
| **Navigation** | PLM → Engineering Change Orders |
| **Action** | Drag your ECO card from the **New** column into the **Validated** column. |
| **Description** | Moves the ECO to the Validated stage so that it can be approved. |

*Screenshot: Engineering Change Orders — Validated column* (`15-drag-validated.png`)
*Screenshot: ECO in the Validated column* (`15b-validated.png`)

### Step 16: Open the ECO

| | |
|---|---|
| **Navigation** | PLM → Engineering Change Orders |
| **Action** | Click the ECO card. |
| **Description** | Opens the ECO form. |

*Screenshot: Engineering Change Orders — ECO card* (`16-open-eco.png`)

### Step 17: Open the Approvals tab

| | |
|---|---|
| **Navigation** | PLM → ECO form |
| **Action** | Click the **Approvals** tab. |
| **Description** | Shows the approval details. |

*Screenshot: ECO form — Approvals tab* (`17-approvals-tab.png`)

### Step 18: Approve

| | |
|---|---|
| **Navigation** | PLM → ECO form |
| **Action** | Click **Approve**. |
| **Description** | Records your approval. |

*Screenshot: ECO form — Approve button* (`18-approve.png`)

### Step 19: Apply Changes

| | |
|---|---|
| **Navigation** | PLM → ECO form |
| **Action** | Click **Apply Changes**. |
| **Description** | The ECO moves to the **Effective** stage. You can also set the date from which the ECO takes effect. |

*Screenshot: ECO form — Apply Changes button* (`19-apply-changes.png`)
*Screenshot: ECO applied (Effective stage)* (`19b-applied.png`)

### Step 20: Back to PLM Overview

| | |
|---|---|
| **Navigation** | PLM → ECO form |
| **Action** | Click **PLM Overview** in the breadcrumb. |
| **Description** | Ends the process. |

*Screenshot: ECO form — breadcrumb* (`20-back-to-overview-end.png`)

---

## QA notes

- The tour is named “PLM_2 - How to Create First BOM Version”; this guide is numbered PLM_3 because PLM_2 is the New Item/Product guide.
- The tour creates a brand-new product from the ECO Product field. On this server an ECO only accepts an **approved** product (“The Selected Product Should be Approved to Proceed”), so the automated run first creates an approved `[TEST]` product in the background; approving a new item is shown in the PLM_2 manual.
- The tour’s separate “Edit” / “Press Enter” steps for one field are merged into one step each.
- The automated run uses `[TEST]`-prefixed data; the ECO and BOM are deleted and the product archived afterwards.
- Each screenshot is captured immediately before the step’s action with the target framed in red (temporary CSS outline). Screenshots come from one clean, passing run (admin role).
- Screenshots may show a red “Database neutralized for testing” banner on the test database; this is not part of the normal screen.
