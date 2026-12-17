# knowledge-upload

Publish generated HTML guides (the `documentation/*.html` files from `tour2playwright`) into
Odoo Knowledge over JSON-RPC. Zero dependencies, Node >= 18. Normally driven by the
`/upload-knowledge` skill, which asks the user where each guide should go.

```bash
node src/cli.mjs whoami                                   # which instance/user will be used
node src/cli.mjs tree --search "Technical"                # find a destination by name
node src/cli.mjs tree --parent 66                         # browse inside an article
node src/cli.mjs upload hr employee --parent 66           # dry run (English) — writes nothing
node src/cli.mjs upload hr employee --parent 66 --yes     # apply
node src/cli.mjs upload hr employee --lang all --parent root --yes
node src/cli.mjs upload hr employee --lang en_US --article 123 --yes   # overwrite a named article
npm test                                                  # unit tests for the HTML conversion
```

## Why RPC and not paste
Pasting HTML into the Knowledge editor makes Odoo strip every attribute from images (class, style,
width), so screenshots show at natural pixel size and look distorted. A body written over RPC keeps
its inline styles, so every screenshot is stored with `width:100%;height:auto`. Verified on Odoo
17.0+e: a 10 MB body with nine inline base64 images was stored intact and rendered at full column
width, so images do not need to be uploaded as separate attachments.

## What gets converted
`src/prepare.mjs` replaces the manual's CSS classes with inline styles, drops the `<style>` block
and the `<h1>` (the article name carries the title) and turns `<section>` into `<div>`. An unmapped
`t2p-*` class throws, so a change in `genManual.mjs` can't silently ship unstyled content.

## Safety
- `upload` is a dry run unless `--yes` is given; the plan shows the instance, the full parent path
  and `CREATE` / `UPDATE` / `OVERWRITE` per article.
- Never deletes or moves articles. Updates only articles it created (recorded per instance in
  `src/modules/<domain>/documentation/.knowledge-map.json`) or one named with `--article`.
- Destinations must be Workspace/Shared articles; other users' private articles are never listed.
- With `KNOWLEDGE_ODOO_URL` set, `KNOWLEDGE_ODOO_DB`, `_LOGIN` and `_API_KEY` are all required — credentials
  from the `ODOO_*` test-instance set are never sent to a different host.
