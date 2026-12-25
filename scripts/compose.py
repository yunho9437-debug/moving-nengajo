#!/usr/bin/env python3
"""Compose an animated video into a nengajo frame template.

Layer order (the core rule of this skill):
    bottom : the template image itself (static background)
    middle : the video, fitted into the template's photo window
    top    : the template with the window cut out (design-front overlay)

So wherever the design overlaps the photo window (pine branches,
bamboo leaves, fan corners...), the design renders IN FRONT of the
video, exactly as the designer intended. Where the video does not
fully cover the window (pillarbox fit), the uncovered strips show the
template's own white window from the bottom layer.

Fit rule:
- window aspect <= video aspect * 1.28  -> crop-fill (scale to cover,
  crop; vertical crop offset keeps 40% of the excess at the top so
  heads are not cut)
- otherwise -> pillarbox (fit by height, centered) so nobody's head
  or feet are cropped away on very wide windows.

Usage:
    python3 compose.py TEMPLATE.jpg VIDEO.mp4 OUTPUT.mp4
    # also writes OUTPUT_start.jpg / OUTPUT_end.jpg check thumbnails
"""
import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from detect_window import build_overlay  # noqa: E402
from PIL import Image  # noqa: E402


def probe(path):
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0",
         "-show_entries", "stream=width,height", "-show_entries", "format=duration",
         "-of", "json", str(path)],
        capture_output=True, text=True, check=True).stdout
    info = json.loads(out)
    s = info["streams"][0]
    return int(s["width"]), int(s["height"]), float(info["format"]["duration"])


def even(n):
    return int(round(n)) // 2 * 2


def main():
    template, video, output = sys.argv[1], sys.argv[2], sys.argv[3]
    output = Path(output)
    W, H = Image.open(template).size
    vw, vh, dur = probe(video)

    overlay, (x, y, w, h) = build_overlay(template)
    overlay_path = output.with_suffix(".overlay.png")
    overlay.save(overlay_path)
    print(f"window: x={x} y={y} w={w} h={h} (canvas {W}x{H})")

    av, aw = vw / vh, w / h
    if aw <= av * 1.28:
        # crop-fill
        scale = max(w / vw, h / vh)
        sw, sh = even(vw * scale), even(vh * scale)
        cx = max(0, (sw - w) // 2)
        cy = max(0, int((sh - h) * 0.4))
        vfilter = f"scale={sw}:{sh},crop={w}:{h}:{cx}:{cy}"
        ox, oy = x, y
        print(f"fit: crop-fill scale={sw}x{sh} crop=({cx},{cy})")
    else:
        # pillarbox: fit by height
        pw = even(h * av)
        vfilter = f"scale={pw}:{h}"
        ox, oy = x + (w - pw) // 2, y
        print(f"fit: pillarbox scale={pw}x{h} at x={ox}")

    fc = (
        f"[1:v]scale={W}:{H}[bg];"
        f"[0:v]{vfilter}[vv];"
        f"[bg][vv]overlay=x={ox}:y={oy}[b];"
        f"[b][2:v]overlay=x=0:y=0:shortest=1[vout]"
    )
    cmd = [
        "ffmpeg", "-y", "-loglevel", "error",
        "-i", str(video),
        "-loop", "1", "-i", str(template),
        "-loop", "1", "-i", str(overlay_path),
        "-filter_complex", fc,
        "-map", "[vout]", "-map", "0:a?",
        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "copy",
        "-t", f"{dur:.3f}", str(output),
    ]
    subprocess.run(cmd, check=True)
    print(f"wrote {output}")

    for tag, ss in (("start", 0.1), ("end", max(0.1, dur * 0.95))):
        thumb = output.with_name(output.stem + f"_{tag}.jpg")
        subprocess.run(
            ["ffmpeg", "-y", "-loglevel", "error", "-ss", str(ss),
             "-i", str(output), "-frames:v", "1", str(thumb)], check=True)
        print(f"check thumbnail: {thumb}")


if __name__ == "__main__":
    main()
