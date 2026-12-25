#!/usr/bin/env python3
"""Detect the photo window in a nengajo frame template and build a
design-front overlay PNG (template with the window cut out transparent).

Method (battle-tested):
- The photo window is a large near-white, low-saturation rectangle that
  contains the gray "PHOTO SPACE" placeholder text.
- Mask pixels where min(R,G,B) > thr and (R-B) < rb. White windows use
  thr=236/rb=12; cream-tinted windows need thr=222/rb=22.
- Label connected components and pick the largest one that does NOT
  touch the image edge (outer margins and backgrounds touch the edge;
  the window never does). If nothing qualifies, retry inside a central
  crop (some cream windows merge with the outer background through the
  frame border in the full image but separate inside a crop).
- binary_fill_holes removes the placeholder text from the window mask.
- Alpha: 0 inside the window, 255 outside, feathered 1.2px so the seam
  between video and design is invisible.

Usage:
    python3 detect_window.py TEMPLATE.jpg OUT_OVERLAY.png
    # prints: window x0 y0 w h
"""
import sys
import numpy as np
from PIL import Image, ImageFilter
from scipy import ndimage


def _components(a, thr, rb, erode=0):
    mask = (a.min(axis=2) > thr) & ((a[:, :, 0] - a[:, :, 2]) < rb)
    if erode:
        mask = ndimage.binary_erosion(mask, iterations=erode)
    lab, n = ndimage.label(mask)
    if n == 0:
        return []
    sizes = ndimage.sum(mask, lab, range(1, n + 1))
    out = []
    H, W = mask.shape
    for k in np.argsort(sizes)[::-1]:
        ys, xs = np.where(lab == k + 1)
        touches = xs.min() == 0 or ys.min() == 0 or xs.max() == W - 1 or ys.max() == H - 1
        out.append((int(sizes[k]), int(xs.min()), int(xs.max()), int(ys.min()), int(ys.max()), touches, k + 1))
    return out


def _oversized(x0, x1, y0, y1, shape):
    """A real photo window always leaves design margins; a 'window' spanning
    >80% of the canvas in both dimensions is the window leaked into the
    surrounding background of the same color (e.g. distressed borders)."""
    H, W = shape[:2]
    return (x1 - x0 + 1) > 0.8 * W and (y1 - y0 + 1) > 0.8 * H


def detect_window(a):
    """a: int RGB array (H, W, 3). Returns (x0, y0, x1, y1, filled_mask)."""
    for thr, rb in ((236, 12), (222, 22), (210, 30)):
        comps = _components(a, thr, rb)
        for size, x0, x1, y0, y1, touches, label_id in comps:
            if not touches and size > 0.05 * a.shape[0] * a.shape[1] and not _oversized(x0, x1, y0, y1, a.shape):
                mask = (a.min(axis=2) > thr) & ((a[:, :, 0] - a[:, :, 2]) < rb)
                lab, _ = ndimage.label(mask)
                filled = ndimage.binary_fill_holes(lab == label_id)
                return x0, y0, x1, y1, filled
    # Erosion pass: a distressed (woodblock-style) window border has light
    # gaps, so the window leaks into same-colored margins and the component
    # becomes oversized. Eroding the mask first breaks the thin leaks;
    # dilate the winning component back before filling.
    for thr, rb in ((210, 30), (222, 22)):
        comps = _components(a, thr, rb, erode=5)
        for size, x0, x1, y0, y1, touches, label_id in comps:
            if not touches and size > 0.05 * a.shape[0] * a.shape[1] and not _oversized(x0, x1, y0, y1, a.shape):
                mask = (a.min(axis=2) > thr) & ((a[:, :, 0] - a[:, :, 2]) < rb)
                mask = ndimage.binary_erosion(mask, iterations=5)
                lab, _ = ndimage.label(mask)
                comp = ndimage.binary_dilation(lab == label_id, iterations=5)
                filled = ndimage.binary_fill_holes(comp)
                ys, xs = np.where(filled)
                return int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max()), filled
    # Fallback: search inside a central crop (cream windows that merge
    # with the outer background in the full image separate here).
    H, W = a.shape[:2]
    cx0, cy0, cx1, cy1 = int(W * 0.15), int(H * 0.2), int(W * 0.85), int(H * 0.9)
    crop = a[cy0:cy1, cx0:cx1]
    for thr, rb in ((236, 12), (222, 22), (210, 30)):
        comps = _components(crop, thr, rb)
        for size, x0, x1, y0, y1, touches, label_id in comps:
            if not touches and size > 0.05 * crop.shape[0] * crop.shape[1]:
                mask = (crop.min(axis=2) > thr) & ((crop[:, :, 0] - crop[:, :, 2]) < rb)
                lab, _ = ndimage.label(mask)
                sub = np.zeros(a.shape[:2], bool)
                sub[cy0:cy1, cx0:cx1] = (lab == label_id)
                filled = ndimage.binary_fill_holes(sub)
                ys, xs = np.where(filled)
                return int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max()), filled
    raise RuntimeError("photo window not found in template")


def build_overlay(template_path):
    """Returns (overlay PIL RGBA image, (x0, y0, w, h))."""
    im = Image.open(template_path).convert("RGB")
    a = np.asarray(im).astype(int)
    x0, y0, x1, y1, filled = detect_window(a)
    alpha = np.where(filled, 0, 255).astype(np.uint8)
    alpha = np.asarray(Image.fromarray(alpha).filter(ImageFilter.GaussianBlur(1.2)))
    overlay = Image.fromarray(np.dstack([np.asarray(im), alpha]), "RGBA")
    return overlay, (x0, y0, x1 - x0 + 1, y1 - y0 + 1)


if __name__ == "__main__":
    overlay, (x, y, w, h) = build_overlay(sys.argv[1])
    overlay.save(sys.argv[2])
    print(f"window x={x} y={y} w={w} h={h}")
