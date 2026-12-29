/**
 * Replay of the "Cash Sales Order - Serial" tour (tour/cash-sales-order-serial.json): a Cash order for the
 * serial-tracked product JMC6, delivery with the serial number Odoo reserves, invoice and cash payment.
 * Each screenshot outlines the element the step acts on and is numbered by the tour sequence.
 *
 * Creates REAL records and uses up one in-stock serial number, so it only runs with CONFIRM_REAL_RECORDS=true.
 */
import { test, expect, Page, Locator } from '@playwright/test';
import * as fs from 'fs';
import * as path from 'path';
import { openOdooApp } from '../../../../src/modules/sales/pages/openOdooApp';

const SCREENSHOT_DIR = path.resolve(__dirname, '../screenshots/cash-sales-order-serial');
fs.mkdirSync(SCREENSHOT_DIR, { recursive: true });

async function shot(page: Page, sequence: number, label: string, target?: Locator): Promise<void> {
  if (target) {
    await target.scrollIntoViewIfNeeded().catch(() => {});
    await target
      .evaluate((el) => {
        const e = el as HTMLElement;
        e.dataset.prevStyle = e.getAttribute('style') ?? '';
        e.style.outline = '4px solid #e53935';
        e.style.outlineOffset = '2px';
        e.style.boxShadow = '0 0 0 8px rgba(229,57,53,0.30)';
        e.style.zIndex = '9999';
      })
      .catch(() => {});
  }
  await page.waitForTimeout(500);
  const file = path.join(SCREENSHOT_DIR, `step-${String(sequence).padStart(3, '0')}.png`);
  await page.screenshot({ path: file });
  await test.info().attach(`step-${sequence}-${label}`, { path: file, contentType: 'image/png' });
  if (target) {
    await target
      .evaluate((el) => {
        const e = el as HTMLElement;
        e.setAttribute('style', e.dataset.prevStyle ?? '');
        delete e.dataset.prevStyle;
      })
      .catch(() => {});
  }
}

async function shotThenClick(page: Page, sequence: number, label: string, target: Locator): Promise<void> {
  await target.waitFor({ state: 'visible', timeout: 15_000 });
  await shot(page, sequence, label, target);
  await target.click({ timeout: 20_000 });
}

const MENU = '.o-dropdown--menu, .ui-autocomplete, .o-autocomplete--dropdown-menu';
const topModal = (page: Page) => page.locator('.modal:visible').last();

function option(page: Page, text: string): Locator {
  return page
    .locator('.o-dropdown--menu .o_menu_item, .ui-autocomplete .ui-menu-item, .o-autocomplete--dropdown-item')
    .filter({ hasText: text })
    .first();
}

async function openMany2one(page: Page, fieldName: string): Promise<Locator> {
  const input = page.locator(`.o_field_widget[name="${fieldName}"] input`).first();
  await input.scrollIntoViewIfNeeded();
  await input.click();
  const menu = page.locator(MENU).first();
  if (!(await menu.isVisible({ timeout: 3_000 }).catch(() => false))) await input.click();
  await menu.waitFor({ state: 'visible', timeout: 8_000 });
  return input;
}

function listRow(page: Page, text: string): Locator {
  return page.locator('.modal .o_data_row, .o_list_table .o_data_row').filter({ hasText: text }).first();
}

/** Press through any confirmation dialog Odoo shows after a click (Apply / Validate / Confirm / OK). */
async function acceptDialogs(page: Page): Promise<void> {
  for (let i = 0; i < 4; i++) {
    await page.waitForTimeout(1200);
    const dlg = page.locator('.modal:visible').last();
    if (!(await dlg.isVisible().catch(() => false))) return;
    const btn = dlg.locator('footer button').filter({ hasText: /^(apply|validate|confirm|ok|process|create draft invoice|create invoice)$/i }).first();
    if (!(await btn.isVisible().catch(() => false))) return;
    await btn.click();
  }
}

test('Cash Sales Order - Serial tour replay', async ({ page }) => {
  test.setTimeout(600_000);
  // Creates a real order, delivery, invoice and payment.
  test.skip(process.env.CONFIRM_REAL_RECORDS !== 'true', 'Set CONFIRM_REAL_RECORDS=true to run');
  await page.setViewportSize({ width: 1366, height: 768 });

  const go = (n: number, target: Locator) => shotThenClick(page, n, `step-${n}`, target);
  const field = (name: string) => page.locator(`.o_field_widget[name="${name}"]`).first();
  const header = (name: string) => page.locator(`.o_statusbar_buttons button[name="${name}"]:visible, .o_form_statusbar button[name="${name}"]:visible`).first();
  const status = page.locator('.o_form_statusbar .o_arrow_button_current');

  await openOdooApp(page, 'Sales');
  await page.getByRole('link', { name: 'Home menu' }).click();
  await go(10, page.getByRole('option', { name: 'Sales', exact: true }));
  await go(20, page.locator('[data-menu-xmlid="sale.sale_order_menu"]'));
  await go(30, page.locator('[data-menu-xmlid="sale.menu_sale_quotations"]'));
  await go(40, page.locator('.o_control_panel').getByRole('button', { name: 'New' }));

  const customer = field('partner_id').locator('input');
  await go(50, customer);
  await customer.fill('abc');
  await option(page, 'abc').waitFor();
  await shot(page, 60, 'type-customer', customer);
  await go(61, option(page, 'abc'));

  const payType = page.locator('.o_field_widget[name$="order_payment_method"] select').first();
  await payType.selectOption({ label: 'Cash' });
  await shot(page, 62, 'payment-type', payType);
  const quoteType = page.locator('.o_field_widget[name$="quotation_type"] select').first();
  await quoteType.selectOption({ label: 'Sales' });
  await shot(page, 63, 'quotation-type', quoteType);

  await go(64, page.locator('td.o_field_x2many_list_row_add > a').first());
  const product = page.locator('.o_field_widget[name="product_id"] input').last();
  await go(65, product);
  await product.fill('JMC6');
  await go(66, option(page, 'JMC6'));
  await page.waitForTimeout(2000);
  await go(67, page.locator('.o_data_row td[name="discount"]').first());

  await go(68, page.locator('a[name="other_information"]'));
  const term = field('payment_term_id').locator('input');
  await go(69, term);
  await term.fill('Immediate');
  await go(70, option(page, 'Immediate Payment'));

  await page.waitForTimeout(1000);
  await go(74, header('action_confirm'));
  await expect(status).toContainText(/sales order/i, { timeout: 45_000 });
  const orderNumber = (await page.locator('.oe_title h1').first().innerText()).trim();
  console.log('ORDER', orderNumber);

  await go(75, page.locator('button[name="action_view_delivery"]'));
  await go(76, page.locator('.o_data_row button[name="Open Move"], .o_data_row button[name="action_show_details"]').first());

  // Odoo has already reserved an in-stock serial number on the move: check it, then save.
  await topModal(page).waitFor();
  const line = topModal(page).locator('.o_data_row').first();
  await expect(line).toContainText(/1\.0/);
  console.log('SERIAL', (await line.innerText()).replace(/\s+/g, ' '));
  await go(77, topModal(page).locator('footer button.btn-primary:visible').first());
  await expect(page.locator('.modal:visible')).toHaveCount(0);

  await go(78, page.locator('button[name="button_validate"]:visible').first());
  await acceptDialogs(page);
  await expect(status).toContainText(/done/i, { timeout: 45_000 });

  await go(79, page.locator('.o_control_panel .breadcrumb-item a, .o_control_panel .o_back_button a').filter({ hasText: orderNumber }).first());
  await go(80, page.locator('.o_form_statusbar button:visible, .o_statusbar_buttons button:visible').filter({ hasText: /create invoice/i }).first());
  await acceptDialogs(page);
  await expect(status).toContainText(/draft/i, { timeout: 45_000 });
  await go(81, header('action_post'));
  await expect(status).toContainText(/posted/i, { timeout: 45_000 });
  await go(82, page.locator('button:visible').filter({ hasText: /register payment/i }).first());

  const journal = topModal(page).locator('.o_field_widget[name="journal_id"] input').first();
  await journal.waitFor();
  await page.waitForTimeout(1000);
  await go(83, journal);
  await journal.fill('Cash');
  const cash = option(page, 'Cash');
  await cash.waitFor();
  console.log('JOURNAL', await cash.innerText());
  await go(84, cash);
  await page.waitForTimeout(1500);
  await go(85, topModal(page).locator('button[name="action_create_payments"]'));
  await expect(page.locator('.o_form_view .ribbon').first()).toBeVisible({ timeout: 45_000 });
  await go(86, page.locator('button[name="action_view_source_sale_orders"]'));
  await go(87, page.locator('button[name="action_view_invoice"]'));
  await expect(page.locator('.o_form_view .ribbon').first()).toBeVisible({ timeout: 45_000 });
  await shot(page, 88, 'result', page.locator('.o_form_view .ribbon').first());
});
