/**
 * UI helpers for walking the Sales Cash / Credit flow step by step.
 * Ported from the Step-0x specs' helpers.ts, adapted to this repo:
 * the browser session comes from the `admin` project storage state (no login here),
 * and all credentials come from the root .env (ADMIN_*, optional ODOO_APPROVER_*).
 */
import { Browser, Locator, Page, expect, test } from '@playwright/test';
import { ExpectedStopError, OdooSystemError } from './BugLog';

export const COMPANY      = process.env.FLOW_COMPANY      ?? 'Jinasena Agricultural Machinery (Pvt) Ltd.';
export const WAREHOUSE    = process.env.FLOW_WAREHOUSE    ?? 'JAM Warehouse Ekala- (JM-EK)';
export const SALES_TEAM   = process.env.FLOW_SALES_TEAM   ?? 'Colombo Sales Centre';
export const PRODUCT_CODE = process.env.FLOW_PRODUCT_CODE ?? '02BB 023';
export const PRODUCT_NAME = process.env.FLOW_PRODUCT_NAME ?? 'BALL BEARING 6202-2RS';
export const CASH_JOURNAL = process.env.FLOW_CASH_JOURNAL ?? 'Customer Receipts - Cash';

const BASE_URL = process.env.ODOO_BASE_URL ?? 'http://localhost:8069';

// ─── Odoo error detection ─────────────────────────────────────────────────────

const ERROR_TITLE = /oh snap|invalid operation|validation error|odoo (server )?error|missing required|user error|access error|warning|error/i;
const WARN_TOAST  = /missing|not allowed|permission|cannot|can't|forbidden|error|blocked/i;

/**
 * Looks for an Odoo error dialog or warning toast. When found it is closed and an
 * OdooSystemError is thrown, so the caller (BugLog.step) records it as a bug with Odoo's own wording.
 */
export async function throwIfOdooError(page: Page): Promise<void> {
  await page.waitForTimeout(700);

  const dialogs = page.locator('.modal:visible');
  const count = await dialogs.count();
  for (let i = 0; i < count; i++) {
    const dlg = dialogs.nth(i);
    const title = ((await dlg.locator('.modal-title').first().textContent().catch(() => '')) ?? '').trim();
    if (!ERROR_TITLE.test(title)) continue;
    const details = dlg.locator('a, button').filter({ hasText: /^see details$/i }).first();
    if (await details.isVisible().catch(() => false)) await details.click().catch(() => {});
    const body = ((await dlg.locator('.modal-body').first().textContent().catch(() => '')) ?? '')
      .replace(/\s+/g, ' ').trim().replace(/^(.{120}).*(.{700})$/, '$1 … $2');
    try {
      const full = ((await dlg.locator('.modal-body').first().textContent().catch(() => '')) ?? '');
      (await import('fs')).writeFileSync('test-results/odoo-error-last.txt', full);
    } catch { /* best effort */ }
    const cause =/(?:[\w.]+(?:Error|Exception)|ValidationError|UserError): [^"]{5,300}?(?= File "|The above|$)/.exec(
      ((await dlg.locator('.modal-body').first().textContent().catch(() => '')) ?? '').replace(/\s+/g, ' '))?.[0];
    const closeBtn = dlg.locator('button').filter({ hasText: /^(close|ok|stay here)$/i }).first();
    if (await closeBtn.isVisible().catch(() => false)) await closeBtn.click().catch(() => {});
    else await page.keyboard.press('Escape').catch(() => {});
    throw new OdooSystemError(title || 'Odoo error dialog', cause ? `${cause} | ${body}` : body);
  }

  const toast = page.locator('.o_notification:visible').first();
  if (await toast.isVisible().catch(() => false)) {
    const text = ((await toast.textContent().catch(() => '')) ?? '').replace(/\s+/g, ' ').trim();
    if (WARN_TOAST.test(text)) {
      await toast.locator('.o_notification_close, button').first().click().catch(() => {});
      throw new OdooSystemError('Odoo warning message', text);
    }
  }
}

// ─── Navigation ───────────────────────────────────────────────────────────────

/** Opens the Sales app from the Odoo home screen / any page (uses the logged-in admin storage state). */
async function openSalesAppImpl(page: Page): Promise<void> {
  await page.goto(`${BASE_URL.replace(/\/$/, '')}/web`, { waitUntil: 'domcontentloaded' });
  // The saved admin session is sometimes not accepted (fresh server session) → fall back to the login form.
  const state = await Promise.race([
    page.locator('.o_main_navbar').waitFor({ state: 'visible', timeout: 60_000 }).then(() => 'ready' as const),
    page.getByRole('textbox', { name: 'Email' }).waitFor({ state: 'visible', timeout: 60_000 }).then(() => 'login' as const),
  ]).catch(() => 'none' as const);
  if (state === 'login') {
    await page.getByRole('textbox', { name: 'Email' }).fill(process.env.ADMIN_EMAIL ?? 'admin');
    await page.getByRole('textbox', { name: 'Password' }).fill(process.env.ADMIN_PASSWORD ?? 'admin');
    await page.getByRole('button', { name: 'Log in' }).click();
    await page.locator('.o_main_navbar').waitFor({ state: 'visible', timeout: 90_000 });
  } else if (state === 'none') {
    throw new Error('Odoo did not load (neither the navbar nor the login form appeared). Check ODOO_BASE_URL.');
  }
  const ordersAlready = await page.locator('.o_menu_sections').getByText('Orders').first()
    .isVisible({ timeout: 2_000 }).catch(() => false);
  if (!ordersAlready) {
    const tile = page.getByRole('option', { name: 'Sales', exact: true });
    if (!(await tile.isVisible({ timeout: 3_000 }).catch(() => false))) {
      await page.getByRole('link', { name: 'Home menu' }).click();
    }
    await tile.click();
  }
  await expect(page.locator('.o_menu_sections').getByText('Orders').first()).toBeVisible({ timeout: 30_000 });
}

/** Switches the active company if it is not the selected one already. */
async function switchCompanyImpl(page: Page, company: string): Promise<void> {
  const switcher = page.locator('.o_switch_company_menu');
  if (!(await switcher.isVisible({ timeout: 5_000 }).catch(() => false))) return; // single-company user
  await switcher.locator('.dropdown-toggle').click();
  const item = switcher.locator('.dropdown-menu').getByRole('menuitem').filter({ hasText: company }).first();
  await expect(item).toBeVisible({ timeout: 5_000 });
  const selected = await item.locator('.fa-check-square, .fa-check').isVisible().catch(() => false);
  if (!selected) {
    await item.click();
    await page.waitForLoadState('load');
    await expect(page.locator('.o_menu_sections').getByText('Orders').first()).toBeVisible({ timeout: 30_000 })
      .catch(async () => { await openSalesApp(page); });
  } else {
    await page.keyboard.press('Escape');
  }
}

async function navigateToQuotationsImpl(page: Page): Promise<void> {
  const orders = page.locator('.o_menu_sections').getByText('Orders').first();
  await expect(orders).toBeVisible({ timeout: 10_000 });
  await orders.click();
  const item = page.locator('.o_menu_sections .dropdown-menu').getByText('Quotations').first();
  await expect(item).toBeVisible({ timeout: 5_000 });
  await item.click();
  await expect(page.locator('.o_list_view, .o_kanban_view').first()).toBeVisible({ timeout: 30_000 });
}

// ─── Form helpers ─────────────────────────────────────────────────────────────

export async function selectMany2one(page: Page, fieldName: string, value: string, scope?: Locator): Promise<void> {
  const root = scope ?? page;
  const input = root.locator(`[name="${fieldName}"] input`).first();
  await expect(input).toBeVisible({ timeout: 10_000 });
  await input.click();
  await input.fill('');
  await input.pressSequentially(value, { delay: 40 });
  const drop = page.locator('.o-autocomplete--dropdown-menu');
  await expect(drop).toBeVisible({ timeout: 30_000 });
  const items = drop.locator('li, .o-autocomplete--dropdown-item');
  // Prefer the option whose text is exactly the value ("Cash" must not pick "BOC - Cash Receipts"), else the first containing it.
  const exact = items.filter({ hasText: new RegExp(`^\s*${escRx(value)}\s*$`) }).first();
  const option = (await exact.waitFor({ state: 'visible', timeout: 4_000 }).then(() => true).catch(() => false))
    ? exact
    : items.filter({ hasText: value }).first();
  // The dropdown first shows the default list and refreshes after Odoo's search debounce — wait for the match.
  if (!(await option.waitFor({ state: 'visible', timeout: 15_000 }).then(() => true).catch(() => false))) {
    const offered = (await drop.locator('li, .o-autocomplete--dropdown-item').allTextContents().catch(() => []))
      .map(t => t.trim()).filter(Boolean).slice(0, 8).join(' | ');
    throw new Error(`"${value}" was not offered in the ${fieldName} dropdown. Offered: ${offered || '(nothing)'}`);
  }
  await option.click({ force: true });
}

async function many2oneIsEmpty(page: Page, fieldName: string): Promise<boolean> {
  const input = page.locator(`[name="${fieldName}"] input`).first();
  return (await input.inputValue().catch(() => '')) === '';
}

export async function clickTab(page: Page, label: RegExp): Promise<void> {
  const tab = page.locator('.o_notebook .nav-link, .o_notebook .nav-item a').filter({ hasText: label }).first();
  await expect(tab).toBeVisible({ timeout: 10_000 });
  await tab.click();
}

/** Clicks a form/header button by its visible text and then checks for an Odoo error. */
export async function clickButton(page: Page, name: RegExp, timeout = 15_000): Promise<void> {
  const btn = page.locator('.o_form_statusbar, .o_statusbar_buttons, .o_cp_buttons, .o_control_panel')
    .getByRole('button', { name }).first();
  await expect(btn, `Button ${name} not visible`).toBeVisible({ timeout });
  await expect(btn, `Button ${name} is disabled`).toBeEnabled({ timeout: 5_000 });
  await btn.click();
  await throwIfOdooError(page);
}

export interface HeaderButton { text: string; enabled: boolean; waiting: boolean }

/** Visible header buttons with enabled state; `waiting` = the tooltip says it is waiting for another user's approval. */
export async function headerButtons(page: Page): Promise<HeaderButton[]> {
  const raw = await page.locator('.o_form_statusbar button, .o_statusbar_buttons button')
    .evaluateAll(els => els.filter(e => (e as HTMLElement).offsetParent !== null).map(e => {
      const el = e as HTMLButtonElement;
      const tip = [el.getAttribute('title'), el.getAttribute('data-tooltip'), el.getAttribute('aria-label'),
        ...Array.from(el.querySelectorAll('img,[title],[data-tooltip]')).map(n =>
          n.getAttribute('title') || n.getAttribute('data-tooltip') || n.getAttribute('alt') || '')]
        .filter(Boolean).join(' | ');
      return { text: (el.textContent ?? '').replace(/\s+/g, ' ').trim(), enabled: !el.disabled, tip };
    })).catch(() => [] as { text: string; enabled: boolean; tip: string }[]);
  const seen = new Set<string>();
  return raw.filter(b => b.text && !seen.has(b.text) && seen.add(b.text))
    .map(b => ({ text: b.text, enabled: b.enabled, waiting: /waiting for approval/i.test(b.tip) }));
}

export async function visibleHeaderButtons(page: Page): Promise<string[]> {
  return (await headerButtons(page)).map(b => b.text);
}

async function approverNameOnPage(page: Page): Promise<string> {
  const t = ((await page.locator('.o-mail-Activity, .o_mail_activity').first().textContent({ timeout: 3_000 }).catch(() => '')) ?? '')
    .replace(/\s+/g, ' ').trim();
  return (t.match(/for\s+(.+?)\s*(?:Mark Done|Edit|Cancel|$)/i) || [])[1]?.trim() || 'another user';
}

const escRx = (t: string): string => t.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');

export async function saveRecord(page: Page): Promise<void> {
  const save = page.locator('.o_form_button_save').first();
  if (await save.isVisible({ timeout: 3_000 }).catch(() => false)) {
    await save.click();
    await throwIfOdooError(page);
    await save.waitFor({ state: 'hidden', timeout: 20_000 }).catch(() => {});
    await throwIfOdooError(page);
  }
}

/**
 * The document number shown in the form title (delivery "…/OUT/…", invoice "…/2026/…"). Read from the title block,
 * because the first [name="name"] on a delivery / invoice form can be a product line instead of the document.
 */
export async function recordNumber(page: Page): Promise<string> {
  const clean = (t: string | null | undefined): string => (t ?? '').replace(/\s+/g, ' ').trim();
  // the number field inside the title block, then the title heading
  const field = clean(await page.locator('.o_form_view .oe_title [name="name"]').first().textContent().catch(() => ''));
  if (field && field !== '/') return field;
  const title = clean(await page.locator('.o_form_view .oe_title').first().textContent().catch(() => ''));
  // "Customer InvoiceFTI/2026/00002": the label and number run together, so start at the number's capital prefix
  const doc = title.match(/[A-Z][A-Z0-9]*(?:\/[A-Za-z0-9.-]+)+/);
  if (doc) return doc[0];
  if (title) return title;
  return clean(await page.locator('.o_form_view [name="name"]').first().textContent().catch(() => ''));
}

// ─── Quotation ────────────────────────────────────────────────────────────────

export interface OrderInput {
  customer: string;
  paymentType: 'Cash' | 'Credit';
  quantity?: number;
  /** Override the unit price of the line (e.g. 0 for the zero-price check). */
  unitPrice?: number;
  /** false = leave the form unsaved (used by the blank-field validation checks). Default true. */
  save?: boolean;
  /** Product to sell; defaults to PRODUCT_CODE / PRODUCT_NAME. */
  productCode?: string;
  productName?: string;
  /** Payment Terms to select on the Other Info tab (e.g. '14 Days'); when omitted Odoo's default from the customer is kept. */
  paymentTerm?: string;
  /** Discount % to type on the order line (e.g. 25 for a high-value discount that needs approval). */
  discount?: number;
}

/** Creates and saves a quotation with one product line. Returns the order number (e.g. S02250). */
async function createQuotationImpl(page: Page, input: OrderInput): Promise<string> {
  await openSalesApp(page); // fresh start: a previous failed flow may have left an unsaved form / dialog open
  await navigateToQuotations(page);
  const newBtn = page.locator('.o_control_panel').getByRole('button', { name: 'New' });
  await expect(newBtn).toBeVisible({ timeout: 10_000 });
  await newBtn.click();
  await expect(page.locator('.o_form_view')).toBeVisible({ timeout: 30_000 });

  await test.step(`Select customer "${input.customer}"`, async () => {
    await selectMany2one(page, 'partner_id', input.customer);
    await throwIfOdooError(page); // customer warnings / onchange errors
  });

  await test.step(`Set Order Payment Type = ${input.paymentType}, Quotation Type = Sales`, async () => {
    const payType = page.locator('[name="x_studio_order_payment_method"] select, [name="order_payment_method"] select').first();
    await expect(payType).toBeVisible({ timeout: 10_000 });
    await payType.selectOption({ label: input.paymentType });

    const qType = page.locator('[name="x_studio_quotation_type"] select, [name="quotation_type"] select').first();
    if (await qType.isVisible({ timeout: 3_000 }).catch(() => false)) await qType.selectOption({ label: 'Sales' });
  });

  // Other Info: payment terms / team / warehouse are normally auto-filled — only fill what is empty.
  await test.step(`Other Info tab: Sales Team, Warehouse, Payment Terms${input.paymentTerm ? ` = ${input.paymentTerm}` : ''}`, async () => {
    await clickTab(page, /other\s*info/i);
    await expect(page.locator('[name="team_id"]')).toBeVisible({ timeout: 10_000 });
    if (await many2oneIsEmpty(page, 'team_id')) await selectMany2one(page, 'team_id', SALES_TEAM);
    if (await many2oneIsEmpty(page, 'warehouse_id')) await selectMany2one(page, 'warehouse_id', WAREHOUSE);
    if (input.paymentType === 'Cash' && (await many2oneIsEmpty(page, 'payment_term_id') ||
        !/immediate/i.test(await page.locator('[name="payment_term_id"] input').first().inputValue().catch(() => '')))) {
      await selectMany2one(page, 'payment_term_id', 'Immediate Payment');
    }
    if (input.paymentTerm) await selectMany2one(page, 'payment_term_id', input.paymentTerm);
  });

  // Product line
  await test.step(`Add product line ${input.productCode ?? PRODUCT_CODE}${input.quantity !== undefined ? `, quantity ${input.quantity}` : ''}${input.unitPrice !== undefined ? `, unit price ${input.unitPrice}` : ''}`, async () => {
  await clickTab(page, /order\s*lines/i);
  const addLink = page.locator('.o_field_x2many_list_row_add a').filter({ hasText: /add a product/i }).first();
  await expect(addLink).toBeVisible({ timeout: 10_000 });
  await addLink.click();
  const row = page.locator('.o_data_row.o_selected_row').first();
  const pInput = row.locator('[name="product_id"] input').first();
  await expect(pInput).toBeVisible({ timeout: 8_000 });
  await pInput.pressSequentially(input.productCode ?? PRODUCT_CODE, { delay: 50 });
  const drop = page.locator('.o-autocomplete--dropdown-menu');
  await expect(drop).toBeVisible({ timeout: 30_000 });
  await drop.locator('li, .o-autocomplete--dropdown-item').filter({ hasText: input.productName ?? PRODUCT_NAME }).first().click({ force: true });
  if (input.quantity !== undefined && input.quantity !== 1) {
    const qty = row.locator('[name="product_uom_qty"] input').first();
    await qty.click(); await qty.selectText(); await qty.fill(String(input.quantity)); await qty.press('Tab');
  }
  if (input.unitPrice !== undefined) {
    // Odoo's pricelist onchange can put the list price back a moment after it is typed, so type it, wait, and check
    // the value stayed; otherwise a "zero price" test would silently run with the normal price.
    const wanted = input.unitPrice;
    const shownPrice = async (): Promise<number> => {
      const cell = page.locator('.o_data_row [name="price_unit"]').first();
      const v = await cell.locator('input').first().inputValue({ timeout: 1_500 }).catch(async () => (await cell.textContent().catch(() => '')) ?? '');
      return parseFloat(String(v).replace(/[^0-9.-]/g, '')) || 0;
    };
    for (let attempt = 0; attempt < 4; attempt++) {
      const price = page.locator('.o_data_row [name="price_unit"] input').first();
      if (!(await price.isVisible({ timeout: 1_500 }).catch(() => false))) await page.locator('.o_data_row [name="price_unit"]').first().click();
      await price.click(); await price.selectText(); await price.fill(String(wanted)); await price.press('Tab');
      await page.waitForTimeout(1_500);
      if ((await shownPrice()) === wanted) break;
    }
  }
  if (input.discount !== undefined) {
    // The tour clicks the Disc.% cell, types the percentage and presses Enter
    const disc = page.locator('.o_data_row [name="discount"] input').first();
    if (!(await disc.isVisible({ timeout: 1_500 }).catch(() => false))) await page.locator('.o_data_row [name="discount"]').first().click();
    await expect(disc).toBeVisible({ timeout: 8_000 });
    await disc.click(); await disc.selectText(); await disc.fill(String(input.discount)); await disc.press('Tab');
    await page.waitForTimeout(1_000);
  }
  await throwIfOdooError(page);
  });

  if (input.save === false) return '';
  return test.step('Save the quotation', async () => {
    await saveRecord(page);
    const name = ((await page.locator('.o_form_view [name="name"]').first().textContent().catch(() => '')) ?? '').trim();
    if (!/^S\d+/.test(name)) throw new Error(`Quotation was not saved (title shows "${name || 'New'}").`);
    return name;
  });
}

// ─── Approvals & confirm ──────────────────────────────────────────────────────

export interface ApprovalOutcome { taken: string[]; buttonsSeen: string[]; }

/** Logs in as a separate approver and clicks an Approve button on the given record URL. */
async function approveAsApprover(browser: Browser, recordUrl: string, approveName: string): Promise<void> {
  const email = process.env.ODOO_APPROVER_EMAIL ?? '';
  const password = process.env.ODOO_APPROVER_PASSWORD ?? '';
  if (!email || !password) throw new Error('ODOO_APPROVER_EMAIL / ODOO_APPROVER_PASSWORD are not set in .env.');
  const ctx = await browser.newContext({ locale: 'en-US' });
  try {
    const ap = await ctx.newPage();
    await ap.goto(`${BASE_URL.replace(/\/$/, '')}/web/login`);
    await ap.locator('input[name="login"]').fill(email);
    await ap.locator('input[name="password"]').fill(password);
    await ap.getByRole('button', { name: 'Log in' }).click();
    await expect(ap.locator('.o_main_navbar')).toBeVisible({ timeout: 90_000 });
    await ap.goto(recordUrl);
    await expect(ap.locator('.o_form_view')).toBeVisible({ timeout: 60_000 });
    await clickButton(ap, new RegExp(`^${approveName}$`, 'i'), 30_000);
  } finally {
    await ctx.close().catch(() => {});
  }
}

/**
 * Walks every "Request … Approval" / "Approve …" button until Confirm is available, then confirms.
 * Throws OdooSystemError / Error when the flow gets stuck, with the visible buttons as evidence.
 */
async function approveAndConfirmImpl(page: Page, browser: Browser): Promise<ApprovalOutcome> {
  const out: ApprovalOutcome = { taken: [], buttonsSeen: [] };
  const recordUrl = page.url();
  const requested = new Set<string>();

  for (let i = 0; i < 12; i++) {
    await page.evaluate(() => window.scrollTo(0, 0));
    const buttons = await headerButtons(page);
    out.buttonsSeen = buttons.map(b => b.text + (b.enabled ? '' : ' (disabled)') + (b.waiting ? ' (waiting for approval)' : ''));

    if (buttons.some(b => /^confirm$/i.test(b.text) && b.enabled)) {
      await clickButton(page, /^confirm$/i);
      await expect(page.locator('.o_form_statusbar .o_arrow_button_current')).toContainText(/sales order/i, { timeout: 60_000 });
      return out;
    }

    const req = buttons.find(b => /^request .*approval$/i.test(b.text) && b.enabled && !requested.has(b.text));
    if (req) {
      await clickButton(page, new RegExp(`^${escRx(req.text)}$`, 'i'));
      requested.add(req.text);
      out.taken.push(req.text);
      await page.waitForTimeout(1_500);
      await page.reload({ waitUntil: 'domcontentloaded' });
      await expect(page.locator('.o_form_view')).toBeVisible({ timeout: 60_000 });
      continue;
    }

    const appr = buttons.find(b => /^approve\b/i.test(b.text));
    if (appr) {
      // Members of the approver group can often approve even when the activity names someone else:
      // try the button as the current user once before falling back to a separate approver login.
      const tried = requested.has(`approve:${appr.text}`);
      if (appr.enabled && !tried) {
        requested.add(`approve:${appr.text}`);
        await clickButton(page, new RegExp(`^${escRx(appr.text)}`, 'i'), 10_000);
        out.taken.push(`${appr.text} (as ${process.env.ADMIN_EMAIL ?? 'admin'})`);
        await page.waitForTimeout(1_500);
        await throwIfOdooError(page);
        await page.reload({ waitUntil: 'domcontentloaded' });
        await expect(page.locator('.o_form_view')).toBeVisible({ timeout: 60_000 });
        continue;
      }
      if (appr.waiting || !appr.enabled || tried) {
        // The approval is assigned to another user — the requester cannot approve it.
        const who = await approverNameOnPage(page);
        if (!process.env.ODOO_APPROVER_EMAIL || !process.env.ODOO_APPROVER_PASSWORD) {
          throw new ExpectedStopError(
            `Approval requested (${out.taken.join(', ') || appr.text}). "${appr.text}" is now waiting for ${who} — ` +
            `normal behaviour, the requester cannot approve it. Add ODOO_APPROVER_EMAIL / ODOO_APPROVER_PASSWORD ` +
            `to .env to let the test continue with confirm, delivery and invoice.`);
        }
        await approveAsApprover(browser, recordUrl, appr.text);
        out.taken.push(`${appr.text} (as ${process.env.ODOO_APPROVER_EMAIL})`);
        await page.reload({ waitUntil: 'domcontentloaded' });
        await expect(page.locator('.o_form_view')).toBeVisible({ timeout: 60_000 });
      } else {
        await clickButton(page, new RegExp(`^${escRx(appr.text)}$`, 'i'), 10_000);
        out.taken.push(`${appr.text} (as ${process.env.ADMIN_EMAIL ?? 'admin'})`);
        await page.waitForTimeout(1_000);
      }
      continue;
    }

    throw new Error(
      `Stuck before Confirm: no Confirm / Request / Approve button usable.\nVisible header buttons: ${out.buttonsSeen.join(' | ') || '(none)'}`,
    );
  }
  throw new Error(`Approval loop did not reach Confirm after 12 rounds. Taken: ${out.taken.join(', ')}`);
}

// ─── Delivery / invoice / payment ─────────────────────────────────────────────

async function pressThroughDialogs(page: Page): Promise<void> {
  for (let i = 0; i < 4; i++) {
    await page.waitForTimeout(800);
    await throwIfOdooError(page);
    const dlg = page.locator('.modal:visible').first();
    if (!(await dlg.isVisible().catch(() => false))) return;
    const btn = dlg.locator('footer button').filter({ hasText: /^(apply|validate|create backorder|confirm|ok|process)$/i }).first();
    if (!(await btn.isVisible().catch(() => false))) return;
    await btn.click();
  }
}

/**
 * Puts 1 unit of a freshly created serial into stock (inventory adjustment through the session's RPC),
 * because Odoo refuses to deliver a serial that has no stock (negative stock not allowed).
 */
async function receiveSerialIntoStockImpl(page: Page, serial: string): Promise<void> {
  const err = await page.evaluate(async ([name, productCode]) => {
    const call = async (model: string, method: string, args: unknown[], kwargs: Record<string, unknown> = {}) => {
      const r = await fetch('/web/dataset/call_kw', {
        method: 'POST', headers: { 'content-type': 'application/json' },
        body: JSON.stringify({ jsonrpc: '2.0', method: 'call', params: { model, method, args, kwargs } }),
      });
      const j = await r.json();
      if (j.error) throw new Error(j.error.data?.message ?? j.error.message);
      return j.result;
    };
    try {
      // Search every company the user can access: lots are company-specific and the session default may differ.
      const info = await (await fetch('/web/session/get_session_info', {
        method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ jsonrpc: '2.0', method: 'call', params: {} }),
      })).json();
      const companyIds: number[] = Object.keys(info.result?.user_companies?.allowed_companies ?? {}).map(Number);
      // The serial is saved by the popup just before; give the server a moment to commit it.
      let lots: { id: number; product_id: [number, string]; company_id: [number, string] | false }[] = [];
      for (let i = 0; i < 10 && !lots.length; i++) {
        lots = await call('stock.lot', 'search_read', [[['name', '=', name]], ['id', 'product_id', 'company_id']],
          { context: { allowed_company_ids: companyIds } });
        if (!lots.length) await new Promise(r => setTimeout(r, 1000));
      }
      if (!lots.length) return `Serial ${name} was not created`;
      const loc = await call('stock.location', 'search_read', [[['complete_name', 'ilike', 'JM-EK/Stock'], ['usage', '=', 'internal']], ['id']], { limit: 1 });
      const ctx = { inventory_mode: true, allowed_company_ids: lots[0].company_id ? [lots[0].company_id[0]] : companyIds };
      const q = await call('stock.quant', 'create', [{
        product_id: lots[0].product_id[0], location_id: loc[0].id, lot_id: lots[0].id, inventory_quantity: 1,
      }], { context: ctx });
      await call('stock.quant', 'action_apply_inventory', [[q]], { context: ctx });
      return '';
    } catch (e) { return e instanceof Error ? e.message : String(e); }
  }, [serial, PRODUCT_CODE]);
  if (err) throw new Error(`Could not receive serial ${serial} into stock: ${err}`);
}

/**
 * Serial-tracked products: Odoo cannot validate until each unit has a serial number.
 * When the delivery is not Ready, opens Detailed Operations and creates a NEW serial number for each unit
 * (adds a line when nothing was reserved). Returns the serials created.
 */
async function assignSerialsImpl(page: Page): Promise<string[]> {
  const used: string[] = [];
  await page.waitForTimeout(2_500); // let Check Availability finish updating the status
  const ready = await page.locator('.o_form_statusbar .o_arrow_button_current').first().textContent().catch(() => '');
  if (/ready|done/i.test(ready ?? '')) return used;
  // The button at the right end of the product line in the Operations tab opens the line's Detailed Operations popup.
  const productRow = page.locator('.o_form_view [name="move_ids_without_package"] .o_data_row').first();
  await expect(productRow, 'No product line on the delivery').toBeVisible({ timeout: 10_000 });

  // Serial numbers are only created for a product that is really serial-tracked. Any other product just gets its quantity encoded.
  const tracking = await page.evaluate(async () => {
    const id = Number((location.pathname.match(/(\d+)\/?$/) ?? location.hash.match(/id=(\d+)/) ?? [])[1]);
    const call = async (model: string, method: string, args: unknown[], kwargs: Record<string, unknown> = {}) => {
      const r = await fetch('/web/dataset/call_kw', {
        method: 'POST', headers: { 'content-type': 'application/json' },
        body: JSON.stringify({ jsonrpc: '2.0', params: { model, method, args, kwargs } }),
      });
      return (await r.json()).result;
    };
    if (!id) return 'unknown';
    const moves: Array<{ product_id: [number, string] }> = await call('stock.move', 'search_read', [[['picking_id', '=', id]]], { fields: ['product_id'] });
    const prods: Array<{ tracking: string }> = await call('product.product', 'read', [moves.map(m => m.product_id[0]), ['tracking']]);
    return prods.some(p => p.tracking === 'serial') ? 'serial' : 'none';
  });
  if (tracking === 'none') {
    test.info().annotations.push({ type: 'serial', description: 'Product is not serial-tracked: no serial number created, quantity encoded instead' });
    const demand = ((await productRow.locator('[name="product_uom_qty"]').first().textContent().catch(() => '')) ?? '').replace(/[^0-9.]/g, '') || '1';
    const qty = productRow.locator('[name="quantity"]').first();
    await qty.click();
    const input = qty.locator('input').first();
    if (await input.isVisible({ timeout: 3_000 }).catch(() => false)) {
      await input.fill(demand);
      await input.press('Tab');
    }
    const save = page.locator('.o_form_status_indicator .o_form_button_save, button.o_form_button_save').first();
    if (await save.isVisible({ timeout: 3_000 }).catch(() => false)) {
      await save.click();
      await throwIfOdooError(page);
      await expect(save).toBeHidden({ timeout: 15_000 });
    }
    return used;
  }
  // List icon at the right end of the product line ("Open Move") -> "Open: Stock move" popup.
  const move = page.locator('.modal:visible').first();
  await expect(async () => {
    await productRow.hover();
    await productRow.locator('button[name="Open Move"]').click({ timeout: 4_000 });
    await expect(move).toBeVisible({ timeout: 4_000 });
  }, 'Open Move button on the product line could not be clicked').toPass({ timeout: 30_000 });
  await expect(move, 'Open: Stock move popup did not open').toBeVisible({ timeout: 10_000 });

  // Add a line -> "Create Move Line" popup with the Lot/Serial Number field.
  await move.locator('.o_field_x2many_list_row_add a').filter({ hasText: /add a line/i }).first().click();
  // Odoo first lists existing in-stock serials; "New" opens the Create Move Line form for a brand-new serial.
  const pick = page.locator('.modal:visible').filter({ hasText: /add line/i }).last();
  await pick.locator('footer button').filter({ hasText: /^new$/i }).first().click({ timeout: 10_000 });
  const line = page.locator('.modal:visible').filter({ hasText: /create move line/i }).last();
  await expect(line, 'Create Move Line popup did not open').toBeVisible({ timeout: 10_000 });
  const lot = line.locator('[name="lot_id"] input, [name="lot_name"] input, .o_field_widget input').first();
  await expect(lot, 'No Lot/Serial Number field on the new move line').toBeVisible({ timeout: 10_000 });
  const serial = `TSN${Date.now()}`; // digits only: a different format from the earlier SN<base36> serials
  // Type the new name and pick "Create" from the dropdown; retry until the field really holds the serial.
  let committed = false;
  let everClicked = false; // a Create/pick click already happened in an earlier attempt
  let seen = '';
  for (let attempt = 0; attempt < 4 && !committed; attempt++) {
    await lot.click();
    // Let the first (empty) search list arrive before typing, otherwise its late reply overwrites the typed text's results.
    await page.locator('.o-autocomplete--dropdown-item:visible').first().waitFor({ timeout: 10_000 }).catch(() => undefined);
    await page.waitForTimeout(600);
    await lot.fill('');
    await lot.pressSequentially(serial, { delay: 90 });
    const create = page.locator('.o-autocomplete--dropdown-item:visible')
      .filter({ hasText: /create/i }).filter({ hasText: serial }).first();
    // After a slow first "Create" the serial already exists, so Odoo lists it instead of offering Create: pick it.
    const existing = page.locator('.o-autocomplete--dropdown-item:visible').filter({ hasText: serial })
      .filter({ hasNotText: /create/i }).first();
    let clicked = false;
    if (await create.isVisible({ timeout: 15_000 }).catch(() => false)) {
      await create.click();
      clicked = true;
      await page.waitForTimeout(800);
    } else if (await existing.isVisible({ timeout: 2_000 }).catch(() => false)) {
      await existing.click();
      clicked = true;
      await page.waitForTimeout(800);
    } else {
      seen = (await page.locator('.o-autocomplete--dropdown-item:visible').allTextContents()).join(' | ');
    }
    const shown = await lot.inputValue().catch(() => '');
    // only counts when the Create option was really used (plain typed text creates no serial)
    everClicked = everClicked || clicked;
    committed = (clicked || everClicked) && shown === serial;
  }
  if (!committed) throw new Error(`Could not create serial ${serial} in the Create Move Line popup (Create option never accepted; dropdown showed: ${seen || 'nothing'})`);
  used.push(serial);
  const dbg = (n: string) => process.env.FLOW_DEBUG ? page.screenshot({ path: `test-results/dbg-${n}.png` }) : Promise.resolve();
  // Give Odoo time to link the freshly created lot to the line before the popup is saved (saving at once left lot empty, qty 0).
  await page.waitForTimeout(2_500);
  await dbg('1-before-saveclose');
  await line.locator('footer button').filter({ hasText: /save & close|save/i }).first().click();
  await throwIfOdooError(page);
  await page.waitForTimeout(800);
  await dbg('2-after-saveclose');
  await move.locator('footer button').filter({ hasText: /^save$/i }).first().click();
  await throwIfOdooError(page);
  await page.waitForTimeout(800);
  await dbg('3-after-move-save');
  // The serial is only created when the delivery itself is saved.
  const saveDelivery = page.locator('.o_form_status_indicator .o_form_button_save, button.o_form_button_save').first();
  if (await saveDelivery.isVisible({ timeout: 3_000 }).catch(() => false)) {
    await saveDelivery.click();
    await throwIfOdooError(page);
    await expect(saveDelivery).toBeHidden({ timeout: 15_000 });
  }
  await receiveSerialIntoStock(page, serial);
  return used;
}

/** Opens the delivery from the order, validates it, comes back to the order. */
async function validateDeliveryImpl(page: Page): Promise<string> {
  const orderUrl = page.url();
  const smart = page.locator('button[name="action_view_delivery"]').first();
  await expect(smart, 'Delivery smart button missing on the confirmed order').toBeVisible({ timeout: 20_000 });
  await smart.click();
  if (await page.locator('.o_list_view').isVisible({ timeout: 3_000 }).catch(() => false)) {
    await page.locator('.o_list_view .o_data_row').first().click();
  }
  await expect(page.locator('.o_form_view')).toBeVisible({ timeout: 20_000 });
  const ref = await recordNumber(page);

  const check = page.locator('.o_form_statusbar').getByRole('button', { name: /check availability/i });
  if (await check.isVisible({ timeout: 2_000 }).catch(() => false)) await check.click();

  await assignSerials(page);
  await clickButton(page, /^validate$/i, 20_000);
  await pressThroughDialogs(page);
  await expect(page.locator('.o_form_statusbar .o_arrow_button_current'))
    .toContainText(/done/i, { timeout: 30_000 })
    .catch(() => { throw new Error(`Delivery ${ref} did not reach Done. Header buttons: ${'(see screenshot)'}`); });

  await page.goto(orderUrl, { waitUntil: 'domcontentloaded' });
  await expect(page.locator('.o_form_view')).toBeVisible({ timeout: 30_000 });
  return ref;
}

/** Unlocks the sales order (known workaround when delivery validation hits the locked-order analytic error). */
export async function unlockOrder(page: Page): Promise<boolean> {
  const unlock = page.locator('.o_form_statusbar').getByRole('button', { name: /^unlock$/i }).first();
  if (!(await unlock.isVisible({ timeout: 3_000 }).catch(() => false))) return false;
  await unlock.click();
  await page.waitForTimeout(1_000);
  return true;
}

/** Creates and posts the invoice from the sales order. Leaves the page on the invoice form. */
async function createInvoiceImpl(page: Page): Promise<string> {
  await clickButton(page, /^create invoice$/i, 20_000);
  // Some configurations open a "Create invoices" wizard, others create the draft invoice straight away.
  const dlg = page.locator('.modal:visible').first();
  if (await dlg.isVisible({ timeout: 4_000 }).catch(() => false)) {
    await dlg.locator('footer button').filter({ hasText: /create (draft )?invoice/i }).first().click();
    await throwIfOdooError(page);
  }
  await expect(page.locator('.o_form_view [name="partner_id"]')).toBeVisible({ timeout: 30_000 });
  await expect(page.locator('.o_form_statusbar .o_arrow_button_current')).toContainText(/draft|posted/i, { timeout: 30_000 });
  const confirm = page.locator('.o_form_statusbar').getByRole('button', { name: /^confirm$/i }).first();
  const bgNotify = page.locator('.o_form_statusbar').getByRole('button', { name: /send bank guarantee validity notification/i }).first();
  if (!(await confirm.isVisible({ timeout: 3_000 }).catch(() => false)) && await bgNotify.isVisible({ timeout: 2_000 }).catch(() => false)) {
    // Dealer/Distributor invoices must send the Bank Guarantee Validity Notification before Confirm appears.
    await bgNotify.click();
    await throwIfOdooError(page);
  }
  if (await confirm.isVisible({ timeout: 5_000 }).catch(() => false)) {
    await confirm.click();
    await throwIfOdooError(page);
  }
  const stage = page.locator('.o_form_statusbar .o_arrow_button_current');
  if (!/posted/i.test((await stage.first().textContent({ timeout: 30_000 }).catch(() => '')) ?? '')) {
    await expect(stage, `The invoice stayed in Draft: Confirm was not available. Header buttons: ${(await visibleHeaderButtons(page)).join(' | ') || '(none)'}. ` +
      'A "View Bank Guarantee Validity" button means the customer has a mandatory Bank Guarantee that is not valid.').toContainText(/posted/i, { timeout: 10_000 });
  }
  return recordNumber(page);
}

/** Registers the cash payment on the posted invoice and checks the paid ribbon. */
async function registerCashPaymentImpl(page: Page): Promise<void> {
  await clickButton(page, /^register payment$/i, 20_000);
  const dlg = page.locator('.modal:visible').first();
  await expect(dlg).toBeVisible({ timeout: 15_000 });
  // "Customer Receipts - Cash" does not exist in this company: fall back to the cash receipts journals that do.
  let paidWith = '';
  for (const name of [CASH_JOURNAL, 'Commercial - Cash Receipts', 'BOC - Cash Receipts']) {
    try { await selectMany2one(page, 'journal_id', name, dlg); paidWith = name; break; } catch { /* try the next journal */ }
  }
  if (!paidWith) throw new Error('No cash receipts journal could be selected in the Register Payment window.');
  if (paidWith !== CASH_JOURNAL) test.info().annotations.push({ type: 'note', description: `"${CASH_JOURNAL}" not found in this company; paid with the "${paidWith}" journal` });
  await dlg.locator('footer button').filter({ hasText: /^create payment$/i }).first().click();
  await throwIfOdooError(page);
  await expect(page.locator('.o_form_view .o_widget_web_ribbon, .o_form_view .ribbon').first())
    .toContainText(/paid|in payment/i, { timeout: 30_000 });
}

// ─── Validation checks (does Odoo stop a bad quotation?) ──────────────────────

export interface BlankField {
  label: string;
  name: string;
  kind: 'many2one' | 'select';
  tab?: RegExp; // notebook tab the field lives on
}

export const BLANK_FIELDS: BlankField[] = [
  { label: 'Customer', name: 'partner_id', kind: 'many2one' },
  { label: 'Order Payment Type', name: 'order_payment_method', kind: 'select' },
  { label: 'Quotation Type', name: 'quotation_type', kind: 'select' },
  { label: 'Payment Terms', name: 'payment_term_id', kind: 'many2one', tab: /other\s*info/i },
  { label: 'Salesperson', name: 'user_id', kind: 'many2one', tab: /other\s*info/i },
  { label: 'Sales Team', name: 'team_id', kind: 'many2one', tab: /other\s*info/i },
  { label: 'Warehouse', name: 'warehouse_id', kind: 'many2one', tab: /other\s*info/i },
];

export type BlankResult = 'blocked' | 'saved' | 'not-blankable' | 'field-not-shown';

/**
 * On an UNSAVED, fully filled quotation: empties one header field and presses Save.
 * 'saved' means Odoo accepted the quotation with that field blank (a missing validation).
 */
async function blankFieldAndTrySaveImpl(page: Page, f: BlankField): Promise<BlankResult> {
  if (f.tab) await clickTab(page, f.tab).catch(() => {});
  const root = page.locator(`.o_form_view [name="${f.name}"], .o_form_view [name="x_studio_${f.name}"]`).first();
  if (!(await root.isVisible({ timeout: 3_000 }).catch(() => false))) return 'field-not-shown';

  if (f.kind === 'select') {
    const sel = root.locator('select').first();
    const emptyValue = await sel.evaluate(el => {
      const o = Array.from((el as HTMLSelectElement).options).find(x => x.value === '' || x.value === 'false' || x.text.trim() === '');
      return o ? o.value : null;
    }).catch(() => null);
    if (emptyValue === null) return 'not-blankable';
    await sel.selectOption({ value: emptyValue });
  } else {
    const input = root.locator('input').first();
    if (!(await input.isEditable({ timeout: 2_000 }).catch(() => false))) return 'not-blankable';
    await input.click();
    await input.fill('');
    await input.press('Tab');
    await page.waitForTimeout(500);
    await page.locator('.o-autocomplete--dropdown-menu').waitFor({ state: 'hidden', timeout: 3_000 }).catch(() => {});
  }

  const save = page.locator('.o_form_button_save').first();
  // No Save button = the form never became dirty, i.e. the field could not really be emptied.
  if (!(await save.isVisible({ timeout: 3_000 }).catch(() => false))) return 'not-blankable';
  const clicked = await save.click({ timeout: 8_000 }).then(() => true).catch(() => false);
  if (!clicked) return 'blocked'; // Odoo disables Save while a required field is empty

  try { await throwIfOdooError(page); } catch (e) {
    if (e instanceof OdooSystemError) return 'blocked';
    throw e;
  }
  await page.waitForTimeout(1_500);
  const invalid = await page.locator('.o_field_invalid').first().isVisible({ timeout: 1_000 }).catch(() => false);
  if (invalid) return 'blocked';
  const title = ((await page.locator('.o_form_view [name="name"]').first().textContent().catch(() => '')) ?? '').trim();
  return /^S\d+/.test(title) ? 'saved' : 'blocked';
}

/**
 * After a quotation with a bad line (zero quantity / zero price) is saved: is Confirm blocked?
 * Returns 'confirmed' when Odoo turned it into a Sales Order anyway.
 */
async function tryConfirmBadOrderImpl(page: Page): Promise<'confirm-hidden' | 'blocked' | 'confirmed'> {
  await page.evaluate(() => window.scrollTo(0, 0));
  const confirm = page.locator('.o_form_statusbar').getByRole('button', { name: /^confirm$/i }).first();
  if (!(await confirm.isVisible({ timeout: 5_000 }).catch(() => false))) return 'confirm-hidden';
  await confirm.click().catch(() => {});
  try { await throwIfOdooError(page); } catch (e) {
    if (e instanceof OdooSystemError) return 'blocked';
    throw e;
  }
  // Confirm takes a moment: wait for the stage to change (confirmed) or for Odoo to refuse (dialog), instead of
  // reading the stage right after the click, when it can still say "Quotation" for an order that is about to be confirmed.
  const stage = page.locator('.o_form_statusbar .o_arrow_button_current').first();
  const deadline = Date.now() + 15_000;
  while (Date.now() < deadline) {
    if (/sales order/i.test((await stage.textContent().catch(() => '')) ?? '')) return 'confirmed';
    try { await throwIfOdooError(page); } catch (e) {
      if (e instanceof OdooSystemError) return 'blocked';
      throw e;
    }
    await page.waitForTimeout(500);
  }
  return 'blocked';
}

// ─── Named report steps ───────────────────────────────────────────────────────
// Each flow helper is exposed as a named test.step so the run report lists what happened, step by step.
export const openSalesApp = (...args: Parameters<typeof openSalesAppImpl>): ReturnType<typeof openSalesAppImpl> =>
  test.step('Open the Sales app', () => openSalesAppImpl(...args));
export const switchCompany = (...args: Parameters<typeof switchCompanyImpl>): ReturnType<typeof switchCompanyImpl> =>
  test.step(`Switch company to "${args[1]}"`, () => switchCompanyImpl(...args));
export const navigateToQuotations = (...args: Parameters<typeof navigateToQuotationsImpl>): ReturnType<typeof navigateToQuotationsImpl> =>
  test.step('Go to Orders > Quotations', () => navigateToQuotationsImpl(...args));
export const createQuotation = (...args: Parameters<typeof createQuotationImpl>): ReturnType<typeof createQuotationImpl> =>
  test.step(`Create quotation: ${args[1].customer}, ${args[1].paymentType}${args[1].save === false ? ' (not saved)' : ''}`, () => createQuotationImpl(...args));
export const approveAndConfirm = (...args: Parameters<typeof approveAndConfirmImpl>): ReturnType<typeof approveAndConfirmImpl> =>
  test.step('Give the required approvals and confirm the order', () => approveAndConfirmImpl(...args));
const assignSerials = (...args: Parameters<typeof assignSerialsImpl>): ReturnType<typeof assignSerialsImpl> =>
  test.step('Create a new serial number on the delivery', () => assignSerialsImpl(...args));
const receiveSerialIntoStock = (...args: Parameters<typeof receiveSerialIntoStockImpl>): ReturnType<typeof receiveSerialIntoStockImpl> =>
  test.step(`Put serial ${args[1]} into stock`, () => receiveSerialIntoStockImpl(...args));
export const validateDelivery = (...args: Parameters<typeof validateDeliveryImpl>): ReturnType<typeof validateDeliveryImpl> =>
  test.step('Open the delivery and validate it', () => validateDeliveryImpl(...args));
export const createInvoice = (...args: Parameters<typeof createInvoiceImpl>): ReturnType<typeof createInvoiceImpl> =>
  test.step('Create and post the invoice', () => createInvoiceImpl(...args));
export const registerCashPayment = (...args: Parameters<typeof registerCashPaymentImpl>): ReturnType<typeof registerCashPaymentImpl> =>
  test.step('Register the payment', () => registerCashPaymentImpl(...args));
export const blankFieldAndTrySave = (...args: Parameters<typeof blankFieldAndTrySaveImpl>): ReturnType<typeof blankFieldAndTrySaveImpl> =>
  test.step(`Empty "${args[1].label}" and try to save`, () => blankFieldAndTrySaveImpl(...args));
export const tryConfirmBadOrder = (...args: Parameters<typeof tryConfirmBadOrderImpl>): ReturnType<typeof tryConfirmBadOrderImpl> =>
  test.step('Try to confirm the order', () => tryConfirmBadOrderImpl(...args));
