"""Post-process invoice PDF for physical print / scan authenticity."""
from __future__ import annotations

import io
import random

import fitz

CHARCOAL = (26, 26, 26)
PAPER = (247, 245, 240)
ZOOM = 2.0
ROTATION = 0.15


def _process_pixels(samples: bytearray, width: int, height: int) -> None:
    rng = random.Random(42)
    dust_rng = random.Random(7)
    logo_rng = random.Random(99)
    line_rng = random.Random(13)
    logo_h = int(height * 0.24)
    n = width * height

    for i in range(n):
        off = i * 3
        r, g, b = samples[off], samples[off + 1], samples[off + 2]
        y = i // width

        if r > 200 and g > 200 and b > 200:
            tint = 0.07
            r = int(r * (1 - tint) + PAPER[0] * tint)
            g = int(g * (1 - tint) + PAPER[1] * tint)
            b = int(b * (1 - tint) + PAPER[2] * tint)
        else:
            lum = max(r, g, b)
            if lum < 90:
                t = min(1.0, (90 - lum) / 90)
                r = int(r * (1 - t) + CHARCOAL[0] * t)
                g = int(g * (1 - t) + CHARCOAL[1] * t)
                b = int(b * (1 - t) + CHARCOAL[2] * t)

            if y < logo_h and r > g + 8 and r > b + 8:
                avg = int(r * 0.5 + g * 0.28 + b * 0.22)
                r = int(r * 0.68 + avg * 0.32)
                g = int(g * 0.88 + avg * 0.12)
                b = int(b * 0.88 + avg * 0.12)
                if logo_rng.random() < 0.35:
                    grain = logo_rng.randint(-14, 14)
                    r = max(0, min(255, r + grain))
                    g = max(0, min(255, g + grain))
                    b = max(0, min(255, b + grain))

            if rng.random() < 0.012:
                grain = rng.randint(-8, 8)
                r = max(0, min(255, r + grain))
                g = max(0, min(255, g + grain))
                b = max(0, min(255, b + grain))

        samples[off], samples[off + 1], samples[off + 2] = r, g, b

    line_rows = []
    for y in range(height):
        dark = 0
        base = y * width * 3
        for x in range(width):
            off = base + x * 3
            if max(samples[off], samples[off + 1], samples[off + 2]) < 70:
                dark += 1
        if dark > width * 0.12:
            line_rows.append(y)

    for y in line_rows:
        base = y * width * 3
        for x in range(width):
            off = base + x * 3
            if max(samples[off], samples[off + 1], samples[off + 2]) > 70:
                continue
            if line_rng.random() < 0.018:
                samples[off : off + 3] = bytes(PAPER)
            elif line_rng.random() < 0.04:
                d = line_rng.randint(0, 18)
                samples[off] = max(0, samples[off] - d)
                samples[off + 1] = max(0, samples[off + 1] - d)
                samples[off + 2] = max(0, samples[off + 2] - d)

    for _ in range(max(40, int(width * height * 0.000025))):
        x = dust_rng.randint(0, width - 1)
        y = dust_rng.randint(0, height - 1)
        off = (y * width + x) * 3
        tone = dust_rng.choice([(225, 223, 220), (175, 173, 170), (45, 44, 43)])
        samples[off : off + 3] = bytes(tone)


def _to_pdf(pix: fitz.Pixmap, rect: fitz.Rect) -> bytes:
    out_doc = fitz.open()
    out_page = out_doc.new_page(width=rect.width, height=rect.height)
    jpeg = pix.tobytes("jpeg", jpg_quality=93)
    out_page.insert_image(out_page.rect, stream=jpeg)
    result = out_doc.tobytes(deflate=True, garbage=4)
    out_doc.close()
    return result


def apply_physical_authenticity(pdf_bytes: bytes) -> bytes:
    try:
        from PIL import Image, ImageChops, ImageFilter  # noqa: F401

        has_pil = True
    except ImportError:
        has_pil = False

    src = fitz.open(stream=pdf_bytes, filetype="pdf")
    page = src[0]
    rect = page.rect
    mat = fitz.Matrix(ZOOM, ZOOM)
    if not has_pil:
        mat = mat.prerotate(ROTATION)
    pix = page.get_pixmap(matrix=mat, alpha=False)
    src.close()

    samples = bytearray(pix.samples)
    _process_pixels(samples, pix.width, pix.height)

    if has_pil:
        from PIL import Image, ImageChops, ImageFilter

        img = Image.frombytes("RGB", (pix.width, pix.height), bytes(samples))
        grain = Image.new("L", img.size)
        grain_rng = random.Random(42)
        gpx = grain.load()
        w, h = img.size
        for y in range(0, h, 2):
            for x in range(0, w, 2):
                v = grain_rng.randint(228, 255)
                gpx[x, y] = v
        grain_rgb = Image.merge("RGB", (grain, grain, grain))
        img = ImageChops.screen(
            img,
            Image.blend(Image.new("RGB", img.size, (130, 130, 130)), grain_rgb, 0.035),
        )
        img = img.filter(ImageFilter.GaussianBlur(radius=0.5))
        rotated = img.rotate(
            ROTATION,
            resample=Image.Resampling.BICUBIC,
            expand=True,
            fillcolor=PAPER,
        )
        rw, rh = rotated.size
        left, top = (rw - w) // 2, (rh - h) // 2
        img = rotated.crop((left, top, left + w, top + h))
        out_doc = fitz.open()
        out_page = out_doc.new_page(width=rect.width, height=rect.height)
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=93, optimize=True)
        buf.seek(0)
        out_page.insert_image(out_page.rect, stream=buf.read())
        result = out_doc.tobytes(deflate=True, garbage=4)
        out_doc.close()
        return result

    w, h = pix.width, pix.height
    src_bytes = bytes(samples)
    for y in range(1, h - 1):
        for x in range(1, w - 1):
            i = (y * w + x) * 3
            if max(src_bytes[i], src_bytes[i + 1], src_bytes[i + 2]) > 200:
                continue
            acc = [0, 0, 0]
            for dy in (-1, 0, 1):
                for dx in (-1, 0, 1):
                    j = ((y + dy) * w + (x + dx)) * 3
                    acc[0] += src_bytes[j]
                    acc[1] += src_bytes[j + 1]
                    acc[2] += src_bytes[j + 2]
            samples[i] = acc[0] // 9
            samples[i + 1] = acc[1] // 9
            samples[i + 2] = acc[2] // 9
    pix = fitz.Pixmap(fitz.csRGB, w, h, samples, False)
    return _to_pdf(pix, rect)
