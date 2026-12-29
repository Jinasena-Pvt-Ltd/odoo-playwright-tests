/**
 * Field / model names differ between Odoo builds of this project:
 *   - the Studio build uses  x_studio_order_payment_method, x_customer_group, x_name, x_active, x_studio_company_id …
 *   - the modules build uses order_payment_method, customer_group, name, active, accounting_company_id …
 * The tests are written with the Studio names; these helpers make them work on both.
 */
import type { OdooRPC } from '../../../core/api/OdooRPC';

const SPECIAL: Record<string, string> = {
  x_studio_company_id: 'accounting_company_id',
  x_name: 'name',
  x_active: 'active',
};

/** The name used by the modules build for a Studio name (x_studio_foo → foo, x_customer_group → customer_group). */
export function plainName(name: string): string {
  return SPECIAL[name] ?? name.replace(/^x_studio_/, '').replace(/^x_/, '');
}

/** CSS selector matching a form field under either naming, e.g. [name="x_studio_foo"], [name="foo"]. */
export function fieldSel(name: string, suffix = ''): string {
  const plain = plainName(name);
  const names = plain === name ? [name] : [name, plain];
  return names.map(n => `[name="${n}"]${suffix}`).join(', ');
}

/** CSS selector for an input id such as #x_name_0 / #name_0. */
export function idSel(name: string, index = 0): string {
  const plain = plainName(name);
  return plain === name ? `#${name}_${index}` : `#${name}_${index}, #${plain}_${index}`;
}

let studioNames: boolean | undefined;

/** True when this database has the Studio customer-group model (x_customer_group). Checked once per worker. */
export async function usesStudioNames(rpc: OdooRPC): Promise<boolean> {
  if (studioNames === undefined) {
    const rows = await rpc.searchRead<{ id: number }>('ir.model', [['model', '=', 'x_customer_group']], ['id'], { limit: 1 });
    studioNames = rows.length > 0;
  }
  return studioNames;
}

/** Returns a function that maps a Studio name to the name this database uses (identity on the Studio build). */
export async function nameMapper(rpc: OdooRPC): Promise<(name: string) => string> {
  const studio = await usesStudioNames(rpc);
  return (name: string) => (studio ? name : plainName(name));
}

/** Maps the keys of a values object, e.g. { x_name: 'a' } → { name: 'a' } on the modules build. */
export function mapKeys<T extends Record<string, unknown>>(values: T, map: (n: string) => string): Record<string, unknown> {
  return Object.fromEntries(Object.entries(values).map(([k, v]) => [map(k), v]));
}
