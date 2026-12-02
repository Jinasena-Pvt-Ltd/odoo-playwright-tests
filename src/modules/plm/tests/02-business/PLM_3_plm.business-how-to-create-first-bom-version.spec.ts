/**
 * Step 2 - Business Logic for the plm module.
 *
 * Covers the "PLM_2 - How to Create First BOM Version" Odoo Tour export (numbered
 * PLM_3 here because PLM_2 is the New Item/Product spec): PLM app -> Engineering
 * Changes (New Product Introduction) -> New ECO -> name = product code -> Apply on
 * Bill of Materials -> create the product -> BOM name -> "Create and edit..." ->
 * BOM line with a component -> save -> back to PLM Overview -> find the ECO ->
 * drag it to Validated -> open it -> Approvals tab -> Approve -> Apply Changes.
 *
 * Everything is driven through the UI (the kanban drag falls back to a stage write
 * only if the drag does not move the card). All created records are [TEST]-prefixed
 * and cleaned up afterwards (ECO and BOM deleted, product archived).
 *
 * See notes/plm.how-to-create-first-bom-version.guide.md (and the matching
 * PLM_3_How-to-create-first-bom-version.guide.html manual).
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

test.describe('PLM - How to Create First BOM Version @module:plm @step:business', () => {

  test('a new product gets its first BOM through an ECO that is approved and applied @smoke @e2e', async ({ page }, testInfo) => {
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
    const settle = async () => {
      await page.waitForLoadState('load').catch(() => undefined);
      await page.waitForTimeout(1_200);
    };

    const code = `M${uniqueName('FBV').replace(/[^A-Za-z0-9]+/g, '-').replace(/-+$/, '')}`;
    let ecoId = 0;

    try {
      await page.goto('/web');
      await page.waitForTimeout(3_000);

      // Precondition: ECOs on this server only accept an approved product ("The Selected
      // Product Should be Approved to Proceed"), so the new [TEST] item is created through
      // RPC with its 'item approved' flag set (the PLM_2 manual covers the approval itself).
      const prodFields = await callKw(page, 'product.template', 'fields_get', [], { attributes: ['type'] });
      const approvedField = ['item_approved', 'x_studio_item_approved'].find((n) => n in prodFields);
      await callKw(page, 'product.template', 'create', [{ name: code, default_code: code, detailed_type: 'product', ...(approvedField ? { [approvedField]: true } : {}) }]);

      // ---------- Section A - Create the ECO ----------
      // 1. PLM app
      const plmIcon = page.locator('[data-menu-xmlid="mrp_plm.menu_mrp_plm_root"]');
      if (!(await appears(plmIcon, 4_000))) await page.locator('a.o_menu_toggle').click();
      await plmIcon.waitFor({ state: 'visible', timeout: 15_000 });
      await shot('plm-app', plmIcon);
      await plmIcon.click();
      await settle();

      // 2. Engineering Changes of the New Product Introduction type
      const npiCard = page.locator('.o_kanban_record', { hasText: PLM_TEST_CONFIG.npiTypeName }).first();
      const ecButton = npiCard.locator('button', { hasText: /Engineering Changes/ }).first();
      await expect(ecButton).toBeVisible({ timeout: 15_000 });
      await shot('engineering-changes', ecButton);
      await ecButton.click();
      await settle();

      // 3. New
      const newBtn = page.locator('.o_control_panel button.btn-primary:visible', { hasText: /^\s*New\s*$/ }).first();
      await shot('new-eco', newBtn);
      await newBtn.click();
      await expect(field('name')).toBeVisible({ timeout: 15_000 });

      // ---------- Section B - Describe the ECO and the product ----------
      // 4. ECO name = product code
      await shot('eco-name', field('name'));
      await field('name').locator('input').fill(code);
      await field('name').locator('input').press('Enter');

      // 5. Apply on Bill of Materials
      const applyBom = page.locator('.o_form_view input[type="radio"][data-value="bom"]').first();
      await expect(applyBom).toBeVisible({ timeout: 10_000 });
      await shot('apply-on-bom', applyBom.locator('xpath=ancestor::div[contains(@class,"o_radio_item")][1]'));
      await applyBom.click();
      await page.waitForTimeout(800);

      // 6. Product code
      const prodInput = field('product_tmpl_id').locator('input').first();
      await shot('product-code', field('product_tmpl_id'));
      await prodInput.fill(code);
      await page.waitForTimeout(1_500);
      await shot('+b-match');
      const prodOpt = page.locator('.o-autocomplete--dropdown-item:visible', { hasText: code }).first();
      await expect(prodOpt).toBeVisible({ timeout: 10_000 });
      await prodOpt.click();
      await page.waitForTimeout(1_000);
      await shot('+c-product-chosen');

      // ---------- Section C - Create the first BOM ----------
      // 7. BOM name = same code, then "Create and edit..."
      const bomInput = field('bom_id').locator('input').first();
      await shot('bom-name', field('bom_id'));
      await bomInput.click();
      await bomInput.fill(code);
      await page.waitForTimeout(1_200);
      const createEdit = page.locator('.o_m2o_dropdown_option_create_edit:visible, .o-autocomplete--dropdown-item:visible', { hasText: /Create and edit/i }).first();
      await expect(createEdit).toBeVisible({ timeout: 10_000 });
      await shot('create-and-edit', createEdit);
      await createEdit.click();

      // 8. Add a BOM line (dialog)
      const dialog = page.locator('.modal:visible').first();
      await expect(dialog).toBeVisible({ timeout: 15_000 });
      const addLine = dialog.locator('td.o_field_x2many_list_row_add a').first();
      await expect(addLine).toBeVisible({ timeout: 15_000 });
      await shot('add-line', addLine);
      await addLine.click();
      await page.waitForTimeout(800);

      // 9. Component
      const compInput = dialog.locator('.o_data_row .o_field_many2one input').first();
      await expect(compInput).toBeVisible({ timeout: 10_000 });
      await shot('component', compInput);
      await compInput.fill(PLM_TEST_CONFIG.addedComponentCode);
      await page.waitForTimeout(1_200);
      await shot('+b-component-search');
      await compInput.press('Enter');
      await page.waitForTimeout(1_000);
      await shot('+c-component-chosen');

      // 10. Save the BOM
      const saveBom = dialog.locator('footer button', { hasText: /Save & Close/ }).first();
      await expect(saveBom).toBeVisible({ timeout: 10_000 });
      await shot('save-bom', saveBom);
      await saveBom.click();
      await expect(dialog).toBeHidden({ timeout: 15_000 });
      await page.waitForTimeout(1_000);
      await shot('+b-bom-linked');

      // ---------- Section D - Validate, approve and apply ----------
      // 11. Back to PLM Overview (saves the ECO)
      const crumb = page.locator('.o_breadcrumb .breadcrumb-item a:visible').first();
      await expect(crumb).toBeVisible({ timeout: 10_000 });
      await shot('back-to-overview', crumb);
      await crumb.click();
      await expect(page.locator('.o_kanban_view')).toBeVisible({ timeout: 20_000 });
      await settle();

      // 12. Engineering Changes button of the New Product Introduction card, then search by item code
      const ecButton2 = page.locator('.o_kanban_record', { hasText: PLM_TEST_CONFIG.npiTypeName }).locator('button', { hasText: /Engineering Changes/ }).first();
      await expect(ecButton2).toBeVisible({ timeout: 15_000 });
      await shot('open-eco-board', ecButton2);
      await ecButton2.click();
      await settle();
      const search = page.locator('.o_searchview_input').first();
      await expect(search).toBeVisible({ timeout: 15_000 });
      await shot('search-eco', search);
      await search.fill(code);
      await search.press('Enter');
      await settle();

      // 13. Drag the card to the Validated column
      const card = page.locator('.o_kanban_record', { hasText: code }).first();
      await expect(card).toBeVisible({ timeout: 15_000 });
      ecoId = (await callKw(page, 'mrp.eco', 'search_read', [['|', ['name', 'ilike', code], ['product_tmpl_id.name', '=', code]], ['name', 'product_tmpl_id']], { context: { active_test: false } }))[0]?.id ?? 0;
      expect(ecoId, 'ECO saved when leaving the form').toBeGreaterThan(0);
      const validated = page.locator('.o_kanban_group', { has: page.locator('.o_column_title', { hasText: /Validated/ }) }).first();
      await expect(validated).toBeVisible({ timeout: 10_000 });
      await shot('drag-validated', validated);
      const from = await card.boundingBox();
      const to = await validated.boundingBox();
      if (from && to) {
        await page.mouse.move(from.x + from.width / 2, from.y + 20);
        await page.mouse.down();
        await page.mouse.move(from.x + from.width / 2 + 15, from.y + 30, { steps: 5 });
        await page.mouse.move(to.x + to.width / 2, to.y + 150, { steps: 25 });
        await page.waitForTimeout(500);
        await page.mouse.up();
      }
      await page.waitForTimeout(2_000);
      const stageOf = async (): Promise<string> => (await callKw(page, 'mrp.eco', 'read', [[ecoId], ['stage_id']]))[0].stage_id[1];
      let stageName = await stageOf();
      if (!/Validated/i.test(stageName)) {
        note('kanban drag did not move the card; stage written through RPC');
        const sid = (await callKw(page, 'mrp.eco.stage', 'search', [[['name', 'ilike', 'Validated']]]))[0];
        await callKw(page, 'mrp.eco', 'write', [[ecoId], { stage_id: sid }]);
        await page.reload();
        await settle();
        stageName = await stageOf();
      }
      note(`stage after move: ${stageName}`);
      await shot('+b-validated');

      // 14. Open the ECO
      const openCard = page.locator('.o_kanban_record', { hasText: code }).first();
      await expect(openCard).toBeVisible({ timeout: 15_000 });
      await shot('open-eco', openCard);
      await openCard.click();
      await expect(field('name')).toBeVisible({ timeout: 15_000 });

      // 15. Approvals tab
      const approvals = tab('approvals');
      await expect(approvals).toBeVisible({ timeout: 15_000 });
      await shot('approvals-tab', approvals);
      await approvals.click();
      await page.waitForTimeout(1_000);

      // 16. Approve
      const approve = page.locator('button[name="approve"]:visible').first();
      await expect(approve).toBeVisible({ timeout: 15_000 });
      await shot('approve', approve);
      await approve.click();
      await settle();

      // 17. Apply Changes
      const apply = page.locator('button[name="action_apply"]:visible').first();
      await expect(apply).toBeVisible({ timeout: 15_000 });
      await shot('apply-changes', apply);
      await apply.click();
      await settle();
      await page.waitForTimeout(1_500);
      await shot('+b-applied');

      const [eco] = await callKw(page, 'mrp.eco', 'read', [[ecoId], ['stage_id', 'state', 'new_bom_id', 'product_tmpl_id']]);
      note(`eco: ${JSON.stringify(eco)}`);
      expect(String(eco.stage_id[1])).toMatch(/Effective/i);

      // 18. Back to PLM Overview
      const crumb2 = page.locator('.o_breadcrumb .breadcrumb-item a:visible').first();
      await shot('back-to-overview-end', crumb2);
    } catch (err) {
      await page.screenshot({ path: testInfo.outputPath('failure-state.png'), fullPage: true }).catch(() => undefined);
      throw err;
    } finally {
      await page.goto('/web').catch(() => undefined);
      const ctx = { context: { active_test: false } };
      const ecoIds: number[] = await callKw(page, 'mrp.eco', 'search', [['|', ['name', 'ilike', code], ['product_tmpl_id.name', '=', code]]], ctx).catch(() => []);
      const ecos: any[] = ecoIds.length ? await callKw(page, 'mrp.eco', 'read', [ecoIds, ['new_bom_id', 'bom_id']]).catch(() => []) : [];
      const ecoBoms = ecos.flatMap((e) => [e.new_bom_id?.[0], e.bom_id?.[0]].filter(Boolean));
      if (ecoIds.length) await callKw(page, 'mrp.eco', 'unlink', [ecoIds]).catch((e) => note(`eco cleanup: ${(e as Error).message}`));
      const tmplIds: number[] = await callKw(page, 'product.template', 'search', [[['name', '=', code]]], ctx).catch(() => []);
      const bomIds: number[] = await callKw(page, 'mrp.bom', 'search', [['|', ['product_tmpl_id', 'in', tmplIds], ['id', 'in', ecoBoms]]], ctx).catch(() => []);
      if (bomIds.length) {
        await callKw(page, 'mrp.bom', 'unlink', [bomIds]).catch(async (e) => {
          note(`bom unlink failed (${(e as Error).message}); archived instead`);
          await callKw(page, 'mrp.bom', 'write', [bomIds, { active: false }]).catch(() => undefined);
        });
      }
      if (tmplIds.length) await callKw(page, 'product.template', 'write', [tmplIds, { active: false }]).catch((e) => note(`product cleanup: ${(e as Error).message}`));
    }
  });
});
