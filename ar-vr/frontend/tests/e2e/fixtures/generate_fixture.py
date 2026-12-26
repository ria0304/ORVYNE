#!/usr/bin/env python3
"""Generate a licence-clean synthetic full-body portrait fixture for tests.

Run from repo root: python3 ar-vr/frontend/tests/e2e/fixtures/generate_fixture.py
"""
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter


def generate(width: int = 480, height: int = 1024) -> Image.Image:
    rng = np.random.default_rng(20261217)
    bg = np.full((height, width, 3), (228, 230, 232), dtype=np.uint8)
    img = Image.fromarray(bg)
    draw = ImageDraw.Draw(img)

    cx = width // 2
    skin = (205, 156, 124)
    hair = (52, 38, 30)
    top = (44, 84, 150)
    bottom = (58, 62, 78)
    shoes = (32, 32, 38)

    # legs / shoes / torso / arms / neck / head / hair (fully in frame, head to feet)
    draw.rounded_rectangle([cx - 92, 500, cx - 12, 862], radius=34, fill=bottom)
    draw.rounded_rectangle([cx + 12, 500, cx + 92, 862], radius=34, fill=bottom)
    draw.rounded_rectangle([cx - 96, 862, cx - 8, 918], radius=20, fill=shoes)
    draw.rounded_rectangle([cx + 8, 862, cx + 96, 918], radius=20, fill=shoes)
    draw.rounded_rectangle([cx - 122, 262, cx + 122, 540], radius=64, fill=top)
    draw.rounded_rectangle([cx - 152, 286, cx - 108, 540], radius=22, fill=top)
    draw.rounded_rectangle([cx + 108, 286, cx + 152, 540], radius=22, fill=top)
    draw.ellipse([cx - 150, 520, cx - 108, 572], fill=skin)
    draw.ellipse([cx + 108, 520, cx + 150, 572], fill=skin)
    draw.rounded_rectangle([cx - 28, 208, cx + 28, 284], radius=20, fill=skin)
    draw.ellipse([cx - 66, 86, cx + 66, 238], fill=skin)
    draw.pieslice([cx - 74, 70, cx + 74, 210], 180, 360, fill=hair)
    draw.rectangle([cx - 74, 120, cx - 54, 190], fill=hair)
    draw.rectangle([cx + 54, 120, cx + 74, 190], fill=hair)
    draw.ellipse([cx - 34, 142, cx - 18, 156], fill=(42, 32, 28))
    draw.ellipse([cx + 18, 142, cx + 34, 156], fill=(42, 32, 28))
    draw.arc([cx - 22, 164, cx + 22, 196], 15, 165, fill=(148, 66, 62), width=4)

    # fine cloth texture so the photo is sharp and not flat-filled
    stripe = Image.new("L", (width, height), 0)
    sd = ImageDraw.Draw(stripe)
    for y in range(0, height, 4):
        sd.line([(0, y), (width, y)], fill=255 if y % 8 else 0, width=1)
    stripe_mask = np.array(stripe) > 0
    arr = np.array(img).astype(np.float32)
    arr[stripe_mask] -= 10.0
    arr += rng.normal(0.0, 2.2, arr.shape)
    img = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8))
    img = img.filter(ImageFilter.GaussianBlur(0.4))
    return img


def main() -> None:
    out = Path(__file__).with_name("fullbody.png")
    generate().save(out, format="PNG", optimize=True)
    print(out)


if __name__ == "__main__":
    main()
