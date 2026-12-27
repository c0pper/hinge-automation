# Tasks

## 1. Section IDs and shared navigation model

- [x] 1.1 Add stable section IDs to Overview components, RunDetail sections, and the seven conditional Profile Vitals groups, and add a shared navigation-model/availability helper; verify `cd web && npm run build` succeeds and each planned ID appears in the rendered source.

## 2. Responsive navigation shell

- [x] 2.1 Implement the sidebar navigation component, nested Vitals entries, header burger button, backdrop, and accessible attributes (`aria-label`, `aria-expanded`, `aria-controls`, `aria-current`), including Escape/backdrop/selection closing and focus return; verify `npm run build` succeeds and headless checks at desktop and narrow widths confirm sidebar/drawer visibility, `aria-expanded`, closing paths, and focus return.

- [x] 2.2 Add responsive layout and off-canvas drawer styles (wider app shell, sticky scrollable sidebar at `>=1024px`, fixed drawer/backdrop below, body scroll lock, section `scroll-margin-top`) plus menu/close icons; verify `npm run build` succeeds and headless layout checks confirm the sidebar is beside content on desktop and the burger/drawer layout works below `1024px`.

- [x] 2.3 Make the mobile burger a fixed floating button that stays on screen while scrolling, with footer clearance and safe-area spacing; verify build succeeds and a headless narrow-viewport scroll check confirms its viewport position stays fixed and it remains visible above the page content.

## 3. Navigation behavior and documentation

- [x] 3.1 Implement smooth section scrolling (respecting reduced motion), hash updates preserving existing query parameters, initial hash jumps after data renders, rAF-throttled scroll-spy active highlighting, and clearing/replacing incompatible hashes when switching between overview and run detail; verify headless checks cover overview click/hash, manual-scroll active state, overview and run-detail deep links (`?redact=...#...`, `?run=<id>#run-profiles`), stale-hash clearing, hidden navigation in loading/error/empty states, and omitted Vitals group entries when vitals data is empty.

- [x] 3.2 Update `README.md` to document the desktop sidebar/mobile burger drawer, menu contents, scroll-spy/active state, hash links preserving `?run=`/`?redact=`, hidden navigation states, and the requirement to rebuild/redeploy `web/dist`; verify the documented URLs and refresh/build instructions match the implementation and existing README tests still pass.

## 4. Integration verification

- [x] 4.1 Run the full Python unit test suite, `cd web && npm run build`, and `openspec validate add-dashboard-section-navigation --strict`; verify all pass without errors or warnings and record the headless browser verification results.
