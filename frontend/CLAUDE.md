@AGENTS.md

## Frontend conventions

- **Page headers**: every dashboard page uses the compact
  `<PageHeader title actions>`. Long descriptions go behind the ⓘ `InfoHint`,
  never inline. Detail pages keep the entity name as the heading.
- **Confirmations**: never `window.confirm/alert/prompt` — use
  `components/ui/confirm-dialog.tsx`. This is lint-enforced.
- **Bulk actions**: explicit row selection (checkboxes) via `use-row-selection`
  plus the shared selection bar. Never offer a blind "delete by date" style bulk
  action — the user picks the set and the target.
- **Every route needs its boundaries.** `app/(dashboard)/error.tsx` and
  `loading.tsx` cover the group; add a route-level one only when a section needs
  a different shape.
- **Polymorphic components** use Base UI's `render` prop:
  `<Button render={<Link href="/x" />}>Label</Button>`.

## Lint baseline

`frontend/eslint.config.mjs` demotes three rules (`no-explicit-any`,
`set-state-in-effect`, `static-components`) to warnings with a documented
pre-existing count, and `lint:ci` caps the total with `--max-warnings`. **The cap
only moves down.** Fixing violations means lowering the number in
`package.json` in the same PR. Do not raise it to make a build pass.

Most of the `any` count is untyped API payloads and will fall out naturally once
a typed client is generated from `openapi.json`.
