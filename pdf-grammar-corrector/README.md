# PDF Grammar Corrector

A local web app that checks selectable English text in PDF files, applies only unambiguous grammar and spelling corrections, and creates a clean, simple-layout PDF. The original PDF is never sent to an external service. Ambiguous or overlapping suggestions are reported and left unchanged.

## Requirements

- Python 3.10 or newer
- Java 17 or newer for the local LanguageTool grammar engine
- Internet access the first time LanguageTool starts so it can download its local engine

Scanned/image-only PDFs, password-protected PDFs, and non-English text are not supported. Use OCR first for scanned documents. Files are limited to 12 MB, 100 pages, and 250,000 extracted characters.

## Run

From this directory, create and activate a virtual environment, then install dependencies:

```powershell
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python app.py
```

Open [http://127.0.0.1:5000](http://127.0.0.1:5000). The first correction can take longer while the local grammar engine is initialized.

## Tests

```powershell
python -m unittest discover -s tests
```

The generated PDF uses a straightforward, reflowed text layout rather than preserving the source page design.
