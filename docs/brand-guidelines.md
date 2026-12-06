# XoProse Brand Guidelines

> **Visual DNA:** Luxury-Technical Precision meets Warm Editorial Craft.
> Inspired by Braun, Leica, Teenage Engineering, and Apple Human Interface Guidelines.

---

## 1. Brand Mark: Precision Acoustic Monolith

The XoProse mark is a **chamfered squircle monolith** housing a recessed acoustic chamber with a 5-bar kinetic prism core.

### Scale & Usage Rules
| Variant | Size | Context | Rules |
|---------|------|---------|-------|
| **Micro Mark** | `16px–24px` | Browser `favicon.svg`, Tray | Simplified chamfered housing + high-contrast 5-bar prism. No fine inner bevels. |
| **Nav Emblem** | `32px–40px` (`size="sm"`) | `Sidebar`, `TopBar` | Interactive 3D perspective tilt, hairline specular rim, subtle idle breath. |
| **Hero / PWA** | `64px–96px` (`size="lg"`) | `MobileCompanionPage`, Splash | Full multi-plane 3D depth, live `audioLevels` waveform reactivity, metallic shimmer on processing. |

### Clear Space
- Maintain minimum clear space equal to **25% of the emblem width** around all four sides of the mark.
- Never pair the emblem with generic decorative sparkles or neon drop-shadows.

---

## 2. Colour Architecture

### Warm Editorial Light
- **Canvas:** `#f8f6f1` (Warm Alabaster)
- **Elevated Surface:** `#ffffff` with `1px` warm stone border (`#e8e3d9`) and soft ambient shadow
- **Monolith Housing:** Deep Anodized Teal (`#135d58` → `#0d3f3c`) with warm champagne rim highlight
- **Primary Ink:** `#1c1917`

### Machined Obsidian Dark
- **Canvas:** `#0d0f11` (Obsidian)
- **Elevated Surface:** `#15181c` with hairline specular top highlight (`rgba(255, 255, 255, 0.07)`)
- **Monolith Housing:** Brushed Obsidian (`#171b20` → `#0a0c0e`) with luminous Teal (`#2dd4bf`) rim & recessed glow
- **Primary Ink:** `#f4f1ea`

---

## 3. Motion & Tactility Principles

1. **Spring Physics over Linear Easing:** Interactive controls (segmented pills, sidebar indicators, logo tilt) use critically damped springs (`stiffness: 420, damping: 32`) rather than generic CSS `ease`.
2. **Tactile Press Feedback:** Pressable buttons and cards compress subtly (`scale: 0.97`, logo `scale: 0.94`) on active press.
3. **Purposeful Voice State:** Motion communicates live daemon state (`idle` breath, `recording` audio-reactive bars, `processing` shimmer sweep).
4. **Reduced Motion:** All 3D tilt, spring bounce, and shimmer animations respect `prefers-reduced-motion: reduce`.
