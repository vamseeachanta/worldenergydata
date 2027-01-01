# Designed report pages: layout and brand standard

This standard covers the hand-designed worldenergydata report pages: the
capability pages, atlases and index pages that declare the navy/teal brand
(`--navy` in their `:root`). Auto-generated data dumps are out of scope.
The dark marketing infographics are also out of scope (issue #922).

Tracked sources:

- Tokens: `reports/capabilities/assets/tokens.css`
- Generator that reads them: `scripts/capabilities/build_onepagers.py`
- Drift guard: `scripts/enforcement/check_brand_drift.py`, run in CI by
  `.github/workflows/brand-guard.yml`

`tests/unit/cli/test_layout_standard.py` checks that the token table below
equals `tokens.css`, and that each width below is one that brand pages already
use.

## 1. Brand tokens

| Token | Value | Use |
|---|---|---|
| `--navy` | `#0B3D91` | Headings, rules, brand mark |
| `--teal` | `#0f8a7e` | Accent: kickers, links, bullets |
| `--ink` | `#13233f` | Body text |
| `--muted` | `#5b6b86` | Secondary text, labels |
| `--line` | `#dbe4f0` | Borders and dividers |
| `--soft` | `#f4f8fc` | Card and panel fill |

A page that declares `--navy` must use these values exactly. The drift guard
fails the PR otherwise. To change the brand, edit `tokens.css` and this table
in the same PR. Page-specific tokens (data-series colours, status colours) may
stay in a page's own `:root`. A page with its own dark mode keeps its own dark
tokens.

## 2. Container width

Centre the content in one container: `.wrap{max-width:<width>;margin:0 auto}`.

| Kind | Width | For |
|---|---|---|
| Wide | `1100px` | Atlases, dashboards and consoles with charts or tables |
| Reading | `820px` | Prose-led pages and notes |

New pages use one of these two widths. Brand pages already use other widths
(760 to 1180 px). They are not changed by this standard. Move a page to the
nearest width the next time its layout is edited.

## 3. Logo links to the capabilities home

The logo or brand kicker on each page links to the capabilities home,
`/capabilities/` on the site. Use a relative path for the page's depth, for
example `<a href="../capabilities/" aria-label="Capabilities home">`.
`scripts/build_pages.py` publishes `reports/capabilities/index.html` there.
That page currently redirects to the canonical capabilities page on
aceengineer.com, so the link keeps working if the redirect changes.

New and edited screen pages carry a visible keyboard focus ring
(`:focus-visible{outline:2px solid var(--teal);outline-offset:2px}`).
The print one-pager template does not, because print has no focus.

## 4. Single-screen fit

On an interactive console, the controls and the main result must be visible
without scrolling at a 1366 x 768 window and larger. Check each layout change
with a headless browser screenshot at 1366 x 768, 1536 x 864 and 1920 x 1080.
Size chart areas from the measured free viewport height, not from fixed pixel
heights. Report and prose pages may scroll.
