# Sphere Select

## Overview

Sphere Select adds a **surface-snapped 3D selection brush** to the Blender viewport.

Unlike Circle Select, which selects using a screen-space region, Sphere Select uses a finite sphere positioned directly on the visible surface. This makes the affected area easy to understand in 3D and prevents unintended selection of geometry outside the brush volume.

Sphere Select is designed for fast interaction with **dense geometry**. On high-poly meshes, it can provide lighter and more responsive selection than Circle Select, making it particularly useful for cleaning up **3D scans, photogrammetry meshes, and other high-density geometry**.

It integrates alongside Blender's standard selection tools and supports **Object Mode, Mesh Edit Mode, and Point Cloud Edit Mode**.

## Features

- True **3D spherical volume selection**
- Surface-snapped brush for intuitive positioning
- **Surface Lock** to reduce unexpected jumps across gaps and disconnected surfaces
- Optimized selection for dense and high-poly geometry
- Object selection based on intersection with the 3D brush volume
- Vertex, Edge, and Face selection in Mesh Edit Mode
- Native point selection in Point Cloud Edit Mode
- Visual preview of the 3D selection volume and affected geometry
- Set, Extend, and Subtract selection modes
- No external dependencies

---

## Where to Find It

- **3D Viewport Toolbar:** Open the selection flyout and choose `Select Sphere`.
- **Select Menu:** `Header > Select > Sphere Select`

## Controls

Sphere Select uses familiar Circle Select controls. The shortcuts for a Select-menu session can be customized under **Preferences → Keymap → 3D View**.

### Toolbar

Like `Select Circle`, the toolbar tool remains active for repeated selection strokes.

Choose **Set**, **Extend**, or **Subtract** in the tool settings. The same settings include **Radius** and **Surface Lock**.

- **Shift** — Temporarily Extend
- **Ctrl** — Temporarily Subtract

Drag across the surface to paint a 3D selection. The selection is committed when the mouse button is released.

### Select Menu

Like `Circle Select` launched from the Select menu, Sphere Select starts a continuous selection session. The current toolbar tool stays selected.

> To assign a launch shortcut, right-click **Sphere Select** in the **Select** menu and choose **Assign Shortcut**.

- **Left-drag** — Extend selection
- **Shift + left-drag** or **middle-drag** — Subtract selection
- **Mouse Wheel** — Adjust brush radius
- **L** — Toggle Surface Lock
- **Right Mouse / Esc** — Finish

Each mouse release commits one selection stroke. The viewport shows the current radius and Surface Lock state. The status bar shows the session controls.

### Surface Lock

During a drag, Surface Lock limits sudden depth changes and breaks the stroke at gaps. When foreground geometry overlaps the brush, it can keep following the original mesh surface or point-cloud depth. Points on different layers can still be selected when they fall inside the brush sphere.

---
## Supported Modes

**Blender 4.2 or later.** Native Point Cloud Edit Mode is available in Blender versions that provide it.

### Object Mode

Objects are selected when their geometry intersects the brush sphere. Object types without suitable geometry use a display proxy or their origin.

### Mesh Edit Mode

Works with Blender's Vertex, Edge, and Face selection modes. For point clouds imported as vertex-only meshes, including in Blender 4.2 and 4.3, use Vertex Select.

### Point Cloud Edit Mode

Selects points directly using Blender's native point selection. Hover and drag highlights also support Blender 5.3's Gaussian splat display.

## Notes

- **Scene Scale:** Sphere Select uses a world-space radius, so its apparent size depends on the scene scale. If the brush appears too small or invisible, increase the brush radius before starting the selection.

- **High-Poly Meshes:** When working with high-poly meshes, Sphere Select may take a moment to prepare selection data when first used. Once prepared, the data is cached for faster subsequent interaction.

- **Highlight Preview** — Candidates appear red, or green when subtracting, during hover and drag. Mesh vertex and edge highlights scale with Blender's theme settings. Occluded mesh vertices, edges, and point-cloud candidates appear translucent.

- **Dense Previews** — Point-cloud drag previews can display up to 1 million points. Dense mesh previews may simplify the overlay to keep the viewport responsive. The full selection is applied on release.
