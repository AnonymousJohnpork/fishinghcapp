"""Draws the CH Trucking app icon -> macos/icon/AppIcon.png (1024) and AppIcon.icns."""
import os
from PIL import Image, ImageDraw, ImageFont, ImageFilter

S = 1024
HERE = os.path.dirname(os.path.abspath(__file__))
FONT = "/usr/share/fonts/truetype/google-fonts/Poppins-Bold.ttf"


def draw():
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    # macOS-style rounded square with a dusk sky gradient
    sky = Image.new("RGBA", (S, S))
    sd = ImageDraw.Draw(sky)
    for y in range(S):
        t = y / S
        sd.line([(0, y), (S, y)], fill=(int(24 + 40 * t), int(32 + 30 * t), int(64 + 20 * t), 255))
    # low sun glow
    glow = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    ImageDraw.Draw(glow).ellipse([S * 0.25, S * 0.28, S * 0.75, S * 0.62], fill=(255, 150, 60, 120))
    sky = Image.alpha_composite(sky, glow.filter(ImageFilter.GaussianBlur(70)))
    d = ImageDraw.Draw(sky)
    horizon = int(S * 0.50)
    d.rectangle([0, horizon, S, S], fill=(46, 70, 44, 255))                     # fields
    # road in perspective
    d.polygon([(S * 0.47, horizon), (S * 0.53, horizon), (S * 0.98, S), (S * 0.02, S)], fill=(70, 72, 76, 255))
    d.polygon([(S * 0.475, horizon), (S * 0.485, horizon), (S * 0.20, S), (S * 0.13, S)], fill=(235, 235, 235, 255))
    d.polygon([(S * 0.515, horizon), (S * 0.525, horizon), (S * 0.87, S), (S * 0.80, S)], fill=(235, 235, 235, 255))
    # yellow centre dashes, longer as they come closer
    for a, b in ((0.52, 0.56), (0.60, 0.67), (0.73, 0.84), (0.90, 1.0)):
        def x(t, off):
            return S * 0.5 + off * (t - 0.5) / 0.5 * S * 0.5
        y0, y1 = S * a, S * b
        w0, w1 = 0.006 + (a - 0.5) * 0.05, 0.006 + (b - 0.5) * 0.05
        d.polygon([(S * (0.5 - w0), y0), (S * (0.5 + w0), y0), (S * (0.5 + w1), y1), (S * (0.5 - w1), y1)],
                  fill=(250, 196, 40, 255))
    # truck from behind: trailer box + cab peeking above
    tx0, tx1, ty0, ty1 = S * 0.30, S * 0.70, S * 0.40, S * 0.80
    d.rounded_rectangle([S * 0.40, S * 0.33, S * 0.60, S * 0.42], 18, fill=(196, 40, 40, 255))   # cab
    d.rounded_rectangle([tx0, ty0, tx1, ty1], 22, fill=(238, 240, 244, 255))                    # trailer
    d.rectangle([tx0 + 14, ty0 + 14, tx1 - 14, ty0 + 22], fill=(200, 205, 214, 255))
    for cx in (tx0 + 40, tx1 - 40):                                                              # tail lights
        d.rounded_rectangle([cx - 24, ty1 - 62, cx + 24, ty1 - 36], 8, fill=(255, 70, 60, 255))
    d.rectangle([tx0 + 10, ty1, tx0 + 80, ty1 + 34], fill=(25, 25, 28, 255))                     # wheels
    d.rectangle([tx1 - 80, ty1, tx1 - 10, ty1 + 34], fill=(25, 25, 28, 255))
    f = ImageFont.truetype(FONT, int(S * 0.15))
    d.text((S * 0.5, S * 0.60), "CH", font=f, anchor="mm", fill=(32, 40, 70, 255))
    mask = Image.new("L", (S, S), 0)
    ImageDraw.Draw(mask).rounded_rectangle([S * 0.06, S * 0.06, S * 0.94, S * 0.94], int(S * 0.2), fill=255)
    img.paste(sky, (0, 0), mask)
    return img


if __name__ == "__main__":
    os.makedirs(os.path.join(HERE, "icon"), exist_ok=True)
    im = draw()
    im.save(os.path.join(HERE, "icon", "AppIcon.png"))
    im.save(os.path.join(HERE, "icon", "AppIcon.icns"), sizes=[(16, 16), (32, 32), (64, 64), (128, 128),
                                                              (256, 256), (512, 512), (1024, 1024)])
    print("icon written")
