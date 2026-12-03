# ATLAS Design System (`DESIGN.md`)

**A**natomical **T**racking **L**ayered **A**nalysis **S**ystem — Warm-White Minimalist Studio Architecture.

---

## 1. Visual Philosophy & Surface Hierarchy

ATLAS pairs a museum-grade anatomical specimen aesthetic with quiet, tactile studio controls:
- **Zero visual clash between loader and workspace**: the `#F8F6F2 -> #F5F3EF -> #ECE8E0` warm alabaster palette of the analysis overlay carries seamlessly into the entire web application.
- **3D model as hero**: the left Reference Image panel starts collapsed until an image is uploaded (or toggled open), letting the 3D viewport occupy maximum horizontal space without boxed headers.
- **Warm Paper vs. Frosted Studio Glass**: static chrome uses pure paper (`#FFFFFF`) with crisp `1px` warm borders; viewport controls float as translucent alabaster glass pills.

---

## 2. Color Tokens

| Token | Value | Role |
|---|---|---|
| `--bg-canvas` | `#f5f3ef` | App outer warm alabaster ground |
| `--surface-primary` | `#ffffff` | Header, sidebar, solid cards |
| `--surface-subtle` | `#efece6` | Segmented tracks, hover fills, secondary wells |
| `--surface-muted` | `#e6e1d8` | Hover states on subtle wells |
| `--border-subtle` | `rgba(26, 27, 32, 0.08)` | Hairline dividers & card borders |
| `--border-strong` | `rgba(26, 27, 32, 0.14)` | Inputs, floating cards, active focus borders |
| `--text-primary` | `#1a1b20` | Ink headings, active tabs, control values |
| `--text-secondary` | `#525560` | Control labels, secondary icons |
| `--text-muted` | `#858894` | Subtitles, section kickers, helper copy |
| `--accent` | `#d96b52` | Primary CTA, active slider fill, muscle accent (matches `#d15c54` muscle belly) |
| `--accent-hover` | `#c55a42` | Primary hover state |
| `--accent-soft` | `rgba(217, 107, 82, 0.12)` | Active preset tint & soft selection fill |
| `--dot-skeleton` | `#d4c3a3` | Skeleton indicator dot |
| `--dot-muscle` | `#d96b52` | Muscle layer indicator dot |
| `--dot-connective` | `#5b7fa6` | Connective tissue indicator dot |

### Dual 3D Viewport Backdrop (Option A)
- **Warm Studio (Default)**: `radial-gradient(circle at 50% 42%, #f4efe6 0%, #ebe5da 58%, #ded6c8 100%)` with warm key lighting, cool sculptural rim separation, soft ground shadow (`0.16`), and subtle warm grid (`0xbab2a6` / `0xdcd6cc`).
- **Dark Charcoal (Toggle `#btnToggleCanvasTheme`)**: `radial-gradient(circle at 50% 42%, #22252e 0%, #16181f 62%, #0f1116 100%)`; floating glass docks, inspector card, and toast automatically adapt to dark frosted glass (`rgba(22, 24, 31, 0.86)`).

---

## 3. Typography

- **UI Sans**: `"Plus Jakarta Sans"`, `-apple-system`, `BlinkMacSystemFont`, `"Segoe UI"`, sans-serif
- **Numeric Values**: `"JetBrains Mono"`, monospace + `font-variant-numeric: tabular-nums` on every degree readout, percentage, ratio, and structure counter (`363 / 363`, `44 / 44`) to prevent horizontal jitter during dragging.
- **Scale**:
  - Brand Wordmark: `15px`, weight `700`, letter-spacing `0.24em`
  - Section Kicker: `10.5px`, uppercase, weight `700`, letter-spacing `0.08em`
  - Card Title / Primary Label: `12.5px`, weight `600`
  - Control Label / Readout: `11.5px`, weight `500`

---

## 4. Iconography & Micro-Interactions

- **Icons**: Inline Lucide-style SVGs only (`15px–16px`, `stroke-width: 1.75`, `stroke-linecap: round`, `stroke-linejoin: round`). Zero system emojis in UI chrome.
- **Easing Curve**: `cubic-bezier(0.22, 1, 0.36, 1)` (`140ms` for buttons/pills, `180ms` for tabs/tooltips, `260ms` for panel collapse/expand).
- **Sliders**: Custom `4px` rounded track with dynamic terracotta progress fill (`--range-pct`), `14px` white thumb with subtle shadow and terracotta border scaling `1.14x` on hover/drag.
- **Toast Feedback**: Bottom-center frosted capsule (`bottom: 72px`) with terracotta indicator dot and inline `Undo` button when hiding anatomical structures or applying presets.
