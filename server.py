#!/usr/bin/env python3
"""Serve invoice app + generate PDFs identical to to_share.pdf layout."""
from __future__ import annotations

import json
import os
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

import fitz

ROOT = os.path.dirname(os.path.abspath(__file__))
TEMPLATE = os.path.join(ROOT, "template.pdf")
REFERENCE = os.path.join(ROOT, "reference.pdf")
PAGE_H = 864.0
FONT_SIZE = 7.5
ITEM_NAME_LEN = 19
INK = (26 / 255, 26 / 255, 26 / 255)  # charcoal toner, not rich black


def split_item_name(name: str, max_len: int = ITEM_NAME_LEN) -> tuple[str, str]:
    parts = name.split("\n")
    first = parts[0].strip()
    rest = "\n".join(parts[1:]).strip()
    if len(first) <= max_len:
        return first, rest
    line1 = first[:max_len]
    remainder = first[max_len:].strip()
    line2 = " ".join(x for x in [remainder, rest] if x)
    return line1, line2

# Exact positions from to_share.pdf (top-origin y + pdf-lib bottom-origin pdfY)
POS = {
    "date": (150.4453125, 640.27880859375),
    "inv": (129.17578125, 615.52880859375),
    "cust": (129.17578125, 602.02880859375),
    "tax": (129.17578125, 587.77880859375),
    "sm": (189.17578125, 575.45),
    "sl": 42.75,
    "desc": 73.04296875,
    "qty": 171.4921875,
    "rate": 218.2734375,
    "vat": 248.8359375,
    "total": 289.98046875,
    "item_pdfY1": 534.52880859375,
    "item_sub_dy": 11.25,
    "item_step": 24.75,
    "sub_total": (289.98046875, 369.52880859375),
    "vat_total": (294.1875, 356.02880859375),
    "net_total": (289.98046875, 342.52880859375),
    "round_off": (313.03125, 329.02880859375),
}

STATIC = {
    "Grand Fresh Poultry LLC",
    "P.O.Box:92081,Shabiya Khalifa ME12,Mussaffah,Abudhabi,UAE",
    "Mobile: +971528280767, +97125620332",
    "Email:grandpoultry@gmail.com",
    "TRN: 100316235900003",
    "Tax Invoice",
    "Invoice No:",
    "Customer Name:",
    "Tax Number:",
    "Phone:",
    "SL NO",
    "DESCRIPTION",
    "QTY",
    "RATE",
    "VAT",
    "TOTAL",
    "Sub Total",
    "VAT (5%)",
    "Net Total",
    "Round Off",
    "Salesman Signature:",
    "Receiver Signature",
}


def ensure_template() -> None:
    ref = REFERENCE if os.path.isfile(REFERENCE) else None
    if not ref:
        alt = os.path.expanduser("~/Downloads/to_share.pdf")
        if os.path.isfile(alt):
            ref = alt
    if not ref:
        return
    if not os.path.isfile(REFERENCE):
        with open(ref, "rb") as src, open(REFERENCE, "wb") as dst:
            dst.write(src.read())
    doc = fitz.open(ref)
    page = doc[0]
    for block in page.get_text("dict")["blocks"]:
        if block.get("type") != 0:
            continue
        for line in block["lines"]:
            text = "".join(span["text"] for span in line["spans"]).strip()
            if not text or text in STATIC:
                continue
            if text.startswith("Date:") or text.startswith("SM:"):
                page.add_redact_annot(fitz.Rect(line["bbox"]), fill=(1, 1, 1))
                continue
            page.add_redact_annot(fitz.Rect(line["bbox"]), fill=(1, 1, 1))
    page.apply_redactions(images=fitz.PDF_REDACT_IMAGE_NONE)
    doc.save(TEMPLATE, garbage=4, deflate=True)
    doc.close()


def money(n) -> str:
    return f"{float(n):.2f}"


def put(page: fitz.Page, x: float, pdf_y: float, text: str, size: float = FONT_SIZE) -> None:
    if not text:
        return
    page.insert_text((x, PAGE_H - pdf_y), text, fontsize=size, fontname="helv", color=INK)


def generate_pdf(data: dict) -> bytes:
    doc = fitz.open(TEMPLATE)
    page = doc[0]

    inv_no = str(data.get("invNo", ""))
    tag = data.get("tag", "")
    inv_label = f"{inv_no}, {tag}" if tag else inv_no

    put(page, POS["date"][0], POS["date"][1], f"Date:{data.get('date', '')}")
    put(page, POS["inv"][0], POS["inv"][1], inv_label)
    put(page, POS["cust"][0], POS["cust"][1], data.get("custName", ""))
    put(page, POS["tax"][0], POS["tax"][1], data.get("taxNo", ""))
    sm = (data.get("salesman") or data.get("custPhone") or "").strip()
    if sm:
        if not sm.startswith("SM:"):
            sm = f"SM: \u00a0{sm}"
        put(page, POS["sm"][0], POS["sm"][1], sm)

    pdf_y = POS["item_pdfY1"]
    for i, item in enumerate(data.get("cart", [])):
        name = str(item.get("name", ""))
        line1, sub = split_item_name(name)
        qty = item.get("qty", 0)
        unit = item.get("unit") or "CARTON"
        rate = float(item.get("rate", 0))
        vat_rate = float(data.get("vatRate", 5))
        net = rate * qty
        vat = net * vat_rate / 100
        line_y = pdf_y - i * POS["item_step"]
        put(page, POS["sl"], line_y, str(i + 1))
        put(page, POS["desc"], line_y, line1)
        put(page, POS["qty"], line_y, f"{qty} {unit}")
        put(page, POS["rate"], line_y, money(rate))
        put(page, POS["vat"], line_y, money(vat))
        put(page, POS["total"], line_y, money(net + vat))
        if sub:
            put(page, POS["desc"], line_y - POS["item_sub_dy"], sub)

    totals = data.get("totals", {})
    put(page, POS["sub_total"][0], POS["sub_total"][1], money(totals.get("sub", 0)))
    vat_pct = data.get("vatRate", 5)
    put(page, POS["vat_total"][0], POS["vat_total"][1], money(totals.get("vat", 0)))
    put(page, POS["net_total"][0], POS["net_total"][1], money(totals.get("net", 0)))
    ro = totals.get("roundOff", 0)
    put(page, POS["round_off"][0], POS["round_off"][1], "0" if ro == 0 else money(ro))

    out = doc.tobytes(deflate=True, garbage=4)
    doc.close()

    from pdf_authentic import apply_physical_authenticity

    return apply_physical_authenticity(out)


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=ROOT, **kwargs)

    def do_POST(self) -> None:
        if urlparse(self.path).path != "/api/pdf":
            self.send_error(404)
            return
        try:
            length = int(self.headers.get("Content-Length", 0))
            payload = json.loads(self.rfile.read(length) or b"{}")
            pdf = generate_pdf(payload)
            self.send_response(200)
            self.send_header("Content-Type", "application/pdf")
            self.send_header("Content-Length", str(len(pdf)))
            self.end_headers()
            self.wfile.write(pdf)
        except Exception as exc:
            msg = json.dumps({"error": str(exc)}).encode()
            self.send_response(500)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(msg)))
            self.end_headers()
            self.wfile.write(msg)

    def log_message(self, fmt: str, *args) -> None:
        if "/api/pdf" in str(args[0]):
            super().log_message(fmt, *args)


if __name__ == "__main__":
    ensure_template()
    port = int(os.environ.get("PORT", 8080))
    print(f"Invoice app: http://localhost:{port}")
    print("PDF uses exact to_share.pdf template (360×864 pt)")
    ThreadingHTTPServer(("0.0.0.0", port), Handler).serve_forever()
