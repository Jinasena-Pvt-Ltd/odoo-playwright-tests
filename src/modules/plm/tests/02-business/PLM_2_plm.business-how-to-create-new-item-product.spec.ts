/**
 * Step 2 - Business Logic for the plm module.
 *
 * Covers the "PLM_2 - How to Create New Item/Product" Odoo Tour export: PLM app ->
 * Engineering Changes -> New ECO -> name + Apply on "Product" + new item name ->
 * Save -> Inventory -> Products -> search the new item -> open it -> internal
 * reference, barcode, product type, category -> Request Item Approval -> Approve
 * Item -> Inventory tab (traceability).
 *
 * Everything is driven through the UI. All created records are [TEST]-prefixed and
 * archived afterwards.
 *
 * See notes/plm.how-to-create-new-item-product.guide.md (and the matching
 * PLM_2_How-to-create-new-item-product.guide.html manual).
 *
 * Every guide screenshot is captured BEFORE the step's action, with the
 * element about to be used framed in red (see `shot` below).
 */
import { Page, Locator } from '@playwright/test';
import { test, expect } from '../../../../core/fixtures/index';
import { uniqueName } from '../../../../core/utils/RandomDataGenerator';
import { PLM_TEST_CONFIG } from '../../data/plm.master-data';

async function callKw(page: Page, model: string, method: string, args: unknown[], kwargs: Record<string, unknown> = {}) {
  return page.evaluate(
    async ({ model, method, args, kwargs }) => {
      const res = await fetch('/web/dataset/call_kw', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ jsonrpc: '2.0', method: 'call', params: { model, method, args, kwargs } }),
      });
      const data = await res.json();
      if (data.error) throw new Error(data.error.data?.message ?? data.error.message ?? 'RPC error');
      return data.result;
    },
    { model, method, args, kwargs },
  );
}

test.describe('PLM - How to Create New Item/Product @module:plm @step:business', () => {

  test('a new item is requested through an ECO, completed in Inventory and approved @smoke @e2e', async ({ page }, testInfo) => {
    test.setTimeout(300_000);

    const note = (description: string) => test.info().annotations.push({ type: 'note', description });

    let stepNo = 0;
    const appears = (loc: Locator, ms: number) => loc.waitFor({ state: 'visible', timeout: ms }).then(() => true, () => false);
    const shot = async (slug: string, target?: Locator) => {
      let name: string;
      if (slug.startsWith('+')) {
        name = `${String(stepNo).padStart(2, '0')}${slug.slice(1)}.png`;
      } else {
        stepNo += 1;
        name = `${String(stepNo).padStart(2, '0')}-${slug}.png`;
      }
      await page.waitForTimeout(1_000);
      let boxed: Locator | undefined;
      if (target) {
        const el = target.first();
        if (await appears(el, 3_000)) {
          await el.scrollIntoViewIfNeeded().catch(() => undefined);
          await el.evaluate((e) => {
            const h = e as HTMLElement;
            h.setAttribute('data-prev-outline', h.style.outline);
            h.style.outline = '3px solid #e11d48';
            h.style.outlineOffset = '2px';
          });
          boxed = el;
        } else {
          note(`${name}: target not visible, screenshot has no red box`);
        }
      }
      await page.screenshot({ path: testInfo.outputPath(name), fullPage: true });
      if (boxed) {
        await boxed
          .evaluate((e) => {
            const h = e as HTMLElement;
            h.style.outline = h.getAttribute('data-prev-outline') ?? '';
            h.removeAttribute('data-prev-outline');
          })
          .catch(() => undefined);
      }
    };

    const field = (name: string) => page.locator(`.o_form_view .o_field_widget[name="${name}"]`);
    const tab = (name: string) => page.locator(`a[name="${name}"]:visible`).first();
    const pickOption = async (text: string) => {
      const options = page.locator('.o-autocomplete--dropdown-item, .ui-menu-item');
      const matching = options.filter({ hasText: text });
      await matching.first().waitFor({ state: 'visible', timeout: 8_000 }).catch(() => undefined);
      await ((await matching.count()) > 0 ? matching.first() : options.first()).click();
      await page.waitForTimeout(500);
    };
    const settle = async () => {
      await page.waitForLoadState('load').catch(() => undefined);
      await page.waitForTimeout(1_200);
    };
    const homeMenu = async () => {
      const toggle = page.locator('a.o_menu_toggle:visible').first();
      if (await appears(toggle, 3_000)) {
        await shot('home-menu', toggle);
        await toggle.click();
      } else {
        await shot('home-menu');
        await page.keyboard.press('Alt+h');
      }
      await settle();
    };

    const itemName = uniqueName('Bearing 6205');
    const ecoName = itemName;
    const itemCode = `TST${Date.now()}`;
    let tmplId = 0;

    try {
      await page.goto('/web');
      await page.waitForTimeout(3_000);

      // ---------- Section A - Create the ECO ----------
      // 1. PLM app
      const plmIcon = page.locator('[data-menu-xmlid="mrp_plm.menu_mrp_plm_root"]');
      if (!(await appears(plmIcon, 4_000))) await page.locator('a.o_menu_toggle').click();
      await plmIcon.waitFor({ state: 'visible', timeout: 15_000 });
      await shot('plm-app', plmIcon);
      await plmIcon.click();
      await settle();

      // 2. Engineering Changes
      const ecButton = page.locator('.o_kanban_view button:visible', { hasText: /Engineering Changes/ }).first();
      await expect(ecButton).toBeVisible({ timeout: 15_000 });
      await shot('engineering-changes', ecButton);
      await ecButton.click();
      await settle();

      // 3. New
      const newBtn = page.locator('.o_control_panel button.btn-primary:visible', { hasText: /^\s*New\s*$/ }).first();
      await shot('new-eco', newBtn);
      await newBtn.click();
      await expect(field('name')).toBeVisible({ timeout: 15_000 });

      // ---------- Section B - Describe the request ----------
      // 4. ECO name = short description of the item
      await shot('eco-name', field('name'));
      await field('name').locator('input').fill(ecoName);
      await field('name').locator('input').press('Enter');

      // 5. Apply on: Product
      const applyOn = page.locator('.o_form_view .o_radio_item input[data-value="product"], .o_form_view input[type="radio"][data-value="product"]').first();
      await expect(applyOn).toBeVisible({ timeout: 10_000 });
      await shot('apply-on-product', applyOn.locator('xpath=ancestor::div[contains(@class,"o_radio_item")][1]'));
      await applyOn.click();
      await page.waitForTimeout(800);

      // 6. New item name (no existing product must match)
      const prodInput = field('product_tmpl_id').locator('input').first();
      await shot('item-name', field('product_tmpl_id'));
      await prodInput.fill(itemName);
      await page.waitForTimeout(1_500);
      await shot('+b-no-match');
      await prodInput.press('Enter');
      await page.waitForTimeout(1_500);
      // The "Create" quick-create option, if the autocomplete is still open
      const createOpt = page.locator('.o-autocomplete--dropdown-item:visible', { hasText: /^\s*Create\s/ }).first();
      if (await appears(createOpt, 1_500)) await createOpt.click();
      await page.waitForTimeout(1_000);

      // 7. Save
      const save = page.locator('.o_form_button_save:visible, button[data-hotkey="s"]:visible').first();
      await expect(save).toBeVisible({ timeout: 10_000 });
      await shot('save', save);
      await save.click();
      await settle();
      await page.waitForTimeout(1_500);
      await shot('+b-saved');

      // ---------- Section C - Complete the item in Inventory ----------
      // 8. Home menu
      await homeMenu();

      // 9. Inventory app
      const invIcon = page.locator('[data-menu-xmlid="stock.menu_stock_root"]');
      await invIcon.waitFor({ state: 'visible', timeout: 15_000 });
      await shot('inventory-app', invIcon);
      await invIcon.click();
      await settle();

      // 10. Products menu
      const prodMenu = page.locator('[data-menu-xmlid="stock.menu_stock_inventory_control"]');
      await prodMenu.waitFor({ state: 'visible', timeout: 15_000 });
      await shot('products-menu', prodMenu);
      await prodMenu.click();
      await page.waitForTimeout(800);

      // 11. Products (product master)
      const prodMaster = page.locator('[data-menu-xmlid="stock.menu_product_variant_config_stock"]');
      await prodMaster.waitFor({ state: 'visible', timeout: 10_000 });
      await shot('product-master', prodMaster);
      await prodMaster.click();
      await settle();

      // 12. Search the requested item
      const search = page.locator('.o_searchview_input').first();
      await expect(search).toBeVisible({ timeout: 15_000 });
      await shot('search-item', search);
      await search.fill(itemName);
      await search.press('Enter');
      await settle();

      // 13. Open the product
      const row = page.locator('.o_data_row td[name="name"]', { hasText: itemName }).first();
      const kanbanCard = page.locator('.o_kanban_record', { hasText: itemName }).first();
      const target = (await appears(row, 8_000)) ? row : kanbanCard;
      await expect(target).toBeVisible({ timeout: 10_000 });
      await shot('open-product', target);
      await target.click();
      await expect(field('default_code')).toBeVisible({ timeout: 15_000 });
      tmplId = Number(/\/(\d+)(?:\?|$)/.exec(page.url())?.[1] ?? 0);

      // 14. Internal reference
      await shot('internal-reference', field('default_code'));
      await field('default_code').locator('input').fill(itemCode);
      await field('default_code').locator('input').press('Enter');

      // 15. Barcode (same as the internal reference)
      await shot('barcode', field('barcode'));
      await field('barcode').locator('input').fill(itemCode);
      await field('barcode').locator('input').press('Enter');

      // 16. Product type
      const typeSel = field('detailed_type').locator('select');
      await shot('product-type', field('detailed_type'));
      await typeSel.selectOption({ label: 'Storable Product' }).catch(async () => typeSel.selectOption({ index: 2 }));
      await page.waitForTimeout(800);

      // 17. Product category
      const categInput = field('categ_id').locator('input').first();
      await shot('product-category', field('categ_id'));
      await categInput.click();
      await categInput.fill(PLM_TEST_CONFIG.categoryCode);
      await page.waitForTimeout(1_000);
      await shot('+b-category-search');
      await pickOption(PLM_TEST_CONFIG.categoryCode);
      await page.waitForTimeout(800);
      await shot('+c-category-chosen');

      // ---------- Section D - Approval ----------
      // 18. Request Item Approval (Studio button)
      const reqApproval = page.locator('.o_statusbar_buttons button:visible, .o_form_statusbar button:visible', { hasText: /Request Item Approval/ }).first();
      await expect(reqApproval).toBeVisible({ timeout: 10_000 });
      await shot('request-approval', reqApproval);
      await reqApproval.click();
      await settle();

      // 19. Approve Item
      const approveItem = page.locator('.o_form_statusbar button:visible', { hasText: /Approve Item/ }).first();
      await expect(approveItem).toBeVisible({ timeout: 15_000 });
      await shot('approve-item', approveItem);
      await approveItem.click();
      await settle();
      await page.waitForTimeout(1_500);
      await shot('+b-approved');

      // 20. Inventory tab (Traceability)
      const invTab = tab('inventory');
      await expect(invTab).toBeVisible({ timeout: 15_000 });
      await shot('inventory-tab', invTab);
      await invTab.click();
      await page.waitForTimeout(1_000);
      await shot('+b-traceability');

      // Verify the stored record
      tmplId = (await callKw(page, 'product.template', 'search', [[['name', '=', itemName]]]))[0];
      const [rec] = await callKw(page, 'product.template', 'read', [[tmplId], ['name', 'default_code', 'barcode', 'detailed_type']]);
      note(`product record: ${JSON.stringify(rec)}`);
      expect(rec.default_code).toBe(itemCode);
      expect(rec.detailed_type).toBe('product');

      // 21. Home menu
      await homeMenu();
    } catch (err) {
      await page.screenshot({ path: testInfo.outputPath('failure-state.png'), fullPage: true }).catch(() => undefined);
      throw err;
    } finally {
      await page.goto('/web').catch(() => undefined);
      const ecoIds: number[] = await callKw(page, 'mrp.eco', 'search', [[['name', '=', ecoName]]], { context: { active_test: false } }).catch(() => []);
      if (ecoIds.length) await callKw(page, 'mrp.eco', 'unlink', [ecoIds]).catch((e) => note(`eco cleanup: ${(e as Error).message}`));
      const tmplIds: number[] = await callKw(page, 'product.template', 'search', [[['name', '=', itemName]]], { context: { active_test: false } }).catch(() => []);
      if (tmplIds.length) await callKw(page, 'product.template', 'write', [tmplIds, { active: false }]).catch((e) => note(`product cleanup: ${(e as Error).message}`));
    }
  });
});
