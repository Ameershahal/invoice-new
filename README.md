# Invoice App

Generates PDFs using the exact **Grand Fresh** invoice layout (`template.pdf`, 360×864 pt).

## Run locally

```bash
pip install pymupdf
python3 server.py
```

Open http://localhost:8080

## Deploy on Vercel

Push this repo to GitHub and import it in Vercel. Required files:

- `index.html` — app UI
- `template.pdf` — invoice background template
- `api/pdf.py` — serverless PDF API (`POST /api/pdf`)
- `requirements.txt` — PyMuPDF dependency

## Product names (two lines)

Long names wrap after 19 characters, or use a manual line break:

```
MARAI FRESH CHICKEN
1100 GM
```
