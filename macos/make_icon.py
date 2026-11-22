"""Draws the CH Fishing app icon -> macos/icon/AppIcon.png (1024) and AppIcon.icns, plus web/icon.svg."""
import math
import os
from PIL import Image, ImageDraw, ImageFont, ImageFilter

S = 1024
HERE = os.path.dirname(os.path.abspath(__file__))
FONT = "/usr/share/fonts/truetype/google-fonts/Poppins-Bold.ttf"


def draw():
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    bg = Image.new("RGBA", (S, S))
    d = ImageDraw.Draw(bg)
    for y in range(S):                                   # dusk sky -> deep sea
        t = y / S
        if t < 0.52:
            c = (int(30 + 60 * t), int(40 + 40 * t), int(80 + 30 * t))
        else:
            u = (t - 0.52) / 0.48
            c = (int(18 + 10 * (1 - u)), int(70 - 30 * u), int(120 - 40 * u))
        d.line([(0, y), (S, y)], fill=c + (255,))
    glow = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    ImageDraw.Draw(glow).ellipse([S * 0.30, S * 0.28, S * 0.70, S * 0.62], fill=(255, 170, 70, 140))
    bg = Image.alpha_composite(bg, glow.filter(ImageFilter.GaussianBlur(60)))
    d = ImageDraw.Draw(bg)
    for i, y in enumerate((0.60, 0.70, 0.80, 0.90)):     # wave lines
        pts = [(x, S * y + math.sin(x / S * 9 + i) * 10) for x in range(0, S + 8, 8)]
        d.line(pts, fill=(120, 180, 230, 90), width=6)
    # fishing line from the top right, with a hook
    d.line([(S * 0.80, S * 0.08), (S * 0.62, S * 0.40)], fill=(235, 235, 235, 255), width=7)
    d.arc([S * 0.54, S * 0.36, S * 0.66, S * 0.50], 0, 200, fill=(235, 235, 235, 255), width=12)
    # leaping fish (orange, like the app's accent)
    fish = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    fd = ImageDraw.Draw(fish)
    fd.ellipse([S * 0.24, S * 0.44, S * 0.66, S * 0.66], fill=(247, 183, 99, 255))
    fd.polygon([(S * 0.25, S * 0.55), (S * 0.12, S * 0.44), (S * 0.14, S * 0.66)], fill=(240, 150, 60, 255))
    fd.polygon([(S * 0.44, S * 0.45), (S * 0.52, S * 0.36), (S * 0.56, S * 0.46)], fill=(240, 150, 60, 255))
    fd.ellipse([S * 0.56, S * 0.50, S * 0.60, S * 0.54], fill=(30, 30, 40, 255))
    fd.arc([S * 0.46, S * 0.47, S * 0.56, S * 0.63], 300, 60, fill=(220, 130, 50, 255), width=8)
    fish = fish.rotate(-14, center=(S * 0.45, S * 0.55), resample=Image.BICUBIC)
    bg = Image.alpha_composite(bg, fish)
    d = ImageDraw.Draw(bg)
    f = ImageFont.truetype(FONT, int(S * 0.15))
    d.text((S * 0.5, S * 0.80), "CH", font=f, anchor="mm", fill=(255, 255, 255, 235))
    mask = Image.new("L", (S, S), 0)
    ImageDraw.Draw(mask).rounded_rectangle([S * 0.06, S * 0.06, S * 0.94, S * 0.94], int(S * 0.2), fill=255)
    img.paste(bg, (0, 0), mask)
    return img


SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">
<defs><linearGradient id="g" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#1e2850"/>
<stop offset=".55" stop-color="#2a4a78"/><stop offset="1" stop-color="#123a5a"/></linearGradient></defs>
<rect x="2" y="2" width="60" height="60" rx="14" fill="url(#g)"/>
<path d="M8 44c6-3 10 3 16 0s10 3 16 0 10 3 16 0" stroke="#78b4e6" stroke-width="2" fill="none" opacity=".6"/>
<path d="M51 6 40 25" stroke="#eee" stroke-width="1.6"/><path d="M36 25a4 4 0 0 0 7 1" stroke="#eee" stroke-width="2" fill="none"/>
<g transform="rotate(-14 29 35)"><ellipse cx="29" cy="35" rx="13" ry="7" fill="#f7b763"/>
<path d="M16 35 8 28v14z" fill="#f0963c"/><circle cx="37" cy="33.5" r="1.4" fill="#1e1e28"/></g>
</svg>
"""

if __name__ == "__main__":
    os.makedirs(os.path.join(HERE, "icon"), exist_ok=True)
    im = draw()
    im.save(os.path.join(HERE, "icon", "AppIcon.png"))
    im.save(os.path.join(HERE, "icon", "AppIcon.icns"), sizes=[(16, 16), (32, 32), (64, 64), (128, 128),
                                                              (256, 256), (512, 512), (1024, 1024)])
    with open(os.path.join(HERE, "..", "web", "icon.svg"), "w") as fh:
        fh.write(SVG)
    print("icons written")
