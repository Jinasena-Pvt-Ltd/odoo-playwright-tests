# Upload Generated Guides to Odoo Knowledge

You are publishing the HTML guides in `src/modules/<domain>/documentation/` (produced by `tour2playwright`) into Odoo Knowledge, using the helper in `tools/knowledge-upload/`. **The user chooses the destination every time — never pick it for them.**

## Arguments
$ARGUMENTS

Parse as: `<domain> [slug]`. Example: `hr employee`. If `slug` is missing, ask which guide.

All commands below run from `tools/knowledge-upload/`.

## Steps

### 1. Confirm the target instance
```bash
node src/cli.mjs whoami
```
Show the user the instance URL, database, user and where the credentials came from. Ask them to confirm this is the right Knowledge instance before going further.
- `Source: ODOO_* test-instance variables` means the guide would go to the same instance the test suite runs against.
- To publish somewhere else (e.g. production), the user sets `KNOWLEDGE_ODOO_URL`, `KNOWLEDGE_ODOO_DB`, `KNOWLEDGE_ODOO_LOGIN` and `KNOWLEDGE_ODOO_API_KEY` in the repo-root `.env`. An API key is created in Odoo under *Preferences → Account Security → New API Key*.
- If login fails or "Can create Knowledge articles" says NO, stop and tell the user which variables to fix. Never search for, guess, or reuse credentials from anywhere else, and never print them.

### 2. Pick the guide and languages
List `src/modules/<domain>/documentation/<slug>.<lang>.html`. Ask which languages to upload — English (`en_US`) is the default. Each language becomes its own article named `<Tour> (<Language>)`.

### 3. Ask where it goes
Offer these ways to choose, and let the user drive:
- **Search by name:** `node src/cli.mjs tree --search "<text>"`
- **Browse:** `node src/cli.mjs tree` for the top level, then `node src/cli.mjs tree --parent <id>` to go a level deeper, repeating until they find the spot
- **Paste** an article URL or id they already have
- **Top level of Workspace:** `--parent root`

Other people's private articles are never listed or offered. Skip this step only when re-uploading a guide this tool already published — it updates that same article in place.

### 4. Dry run, then confirm
```bash
node src/cli.mjs upload <domain> <slug> --lang <en_US[,si_LK,…]|all> --parent <id|url|root>
```
Without `--yes` this writes nothing. Show the user the output: the instance, the full parent path, and each line as `CREATE`, `UPDATE` or `OVERWRITE`.
- `UPDATE` replaces the body of an article this tool published earlier.
- `OVERWRITE` (only with `--article <id|url>`) replaces an article someone else wrote. Use it only if the user named that exact article, and say clearly that its existing content will be replaced.

Ask the user to confirm the exact plan before writing.

### 5. Apply
Only after the user confirms, re-run the same command with `--yes` added. Report each article link and that the images were verified.

Tell the user that `src/modules/<domain>/documentation/.knowledge-map.json` now records which article each guide went to. Committing it lets teammates update the same articles instead of creating duplicates.

## Rules
- Never delete, move or rename articles. This tool only creates articles and updates the body of ones it created (or one the user explicitly named).
- Never add `--yes` before the user has seen and confirmed the dry run for this exact command.
- Never print or log credentials.
- Screenshots are uploaded as full-width inline images, so they don't need the "fit images" fix that pasting does.
