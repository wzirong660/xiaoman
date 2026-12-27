#!/usr/bin/env python3
"""生成小满 App 图标 iconset（PIL；暖纸底 + 墨色“满” + 一点琥珀）。"""
import sys
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

out = Path(sys.argv[1] if len(sys.argv) > 1 else "AppIcon.iconset")
out.mkdir(parents=True, exist_ok=True)
S = 1024
img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
d = ImageDraw.Draw(img)
d.rounded_rectangle([48, 48, S - 48, S - 48], radius=210, fill=(245, 239, 227, 255), outline=(37, 34, 30, 255), width=18)
d.ellipse([158, 158, S - 158, S - 158], outline=(224, 213, 196, 255), width=8)
d.ellipse([735, 185, 820, 270], fill=(182, 124, 22, 255))
font = ImageFont.truetype("/System/Library/Fonts/STHeiti Medium.ttc", 560)
txt = "满"
bb = d.textbbox((0, 0), txt, font=font)
w, h = bb[2] - bb[0], bb[3] - bb[1]
d.text(((S - w) / 2 - bb[0], (S - h) / 2 - bb[1] - 8), txt, font=font, fill=(37, 34, 30, 255))
sfont = ImageFont.truetype("/System/Library/Fonts/STHeiti Light.ttc", 62)
sub = "余 小 满"
sb = d.textbbox((0, 0), sub, font=sfont)
d.text(((S - (sb[2] - sb[0])) / 2 - sb[0], 790), sub, font=sfont, fill=(131, 122, 108, 255))
for s in [16, 32, 64, 128, 256, 512]:
    img.resize((s, s), Image.LANCZOS).save(out / f"icon_{s}x{s}.png")
img.resize((1024, 1024), Image.LANCZOS).save(out / "icon_512x512@2x.png")
print(out)
