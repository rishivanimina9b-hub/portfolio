import io
import logging
import re
from html import escape
from threading import Lock

import fitz
from flask import Flask, jsonify, render_template, request, send_file
from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer


MAX_UPLOAD_BYTES = 12 * 1024 * 1024
MAX_PAGES = 100
MAX_EXTRACTED_CHARACTERS = 250_000

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = MAX_UPLOAD_BYTES

_grammar_tool = None
_grammar_tool_lock = Lock()


class DocumentError(ValueError):
    """An uploaded PDF cannot be processed safely."""


class GrammarEngineError(RuntimeError):
    """The local grammar engine could not be started or used."""


def get_grammar_tool():
    global _grammar_tool
    with _grammar_tool_lock:
        if _grammar_tool is None:
            try:
                import language_tool_python

                _grammar_tool = language_tool_python.LanguageTool("en-US")
            except Exception as error:
                app.logger.exception("Unable to start the local LanguageTool engine")
                raise GrammarEngineError(
                    "The local grammar engine could not start. Install Java 17 or newer, "
                    "ensure this computer has internet access for LanguageTool's first "
                    "download, and restart the app."
                ) from error
        return _grammar_tool


def replacement_value(replacement):
    if isinstance(replacement, str):
        return replacement
    if isinstance(replacement, dict):
        value = replacement.get("value")
        return value if isinstance(value, str) else None
    return None


def utf16_offset_to_index(text, offset):
    units = 0
    for index, character in enumerate(text):
        if units == offset:
            return index
        units += 2 if ord(character) > 0xFFFF else 1
        if units > offset:
            return None
    return len(text) if units == offset else None


def apply_unambiguous_corrections(text, matches):
    candidates = []
    skipped = 0

    for match in matches:
        replacements = getattr(match, "replacements", None) or []
        if len(replacements) != 1:
            skipped += 1
            continue

        replacement = replacement_value(replacements[0])
        match_start = getattr(match, "offset", -1)
        match_length = getattr(match, "errorLength", 0)
        if replacement is None or match_start < 0 or match_length <= 0:
            skipped += 1
            continue

        start = utf16_offset_to_index(text, match_start)
        end = utf16_offset_to_index(text, match_start + match_length)
        if start is None or end is None or end <= start:
            skipped += 1
            continue
        candidates.append((start, end, replacement))

    candidates.sort(key=lambda candidate: (candidate[0], candidate[1]))
    accepted = []
    previous_end = -1
    for candidate in candidates:
        start, end, _ = candidate
        if start < previous_end:
            skipped += 1
            continue
        accepted.append(candidate)
        previous_end = end

    corrected = text
    for start, end, replacement in reversed(accepted):
        corrected = corrected[:start] + replacement + corrected[end:]

    return corrected, len(accepted), skipped


def extract_pdf_pages(pdf_bytes):
    try:
        document = fitz.open(stream=pdf_bytes, filetype="pdf")
    except (fitz.FileDataError, fitz.EmptyFileError, RuntimeError) as error:
        raise DocumentError("That file could not be opened as a PDF.") from error

    with document:
        if document.is_encrypted:
            raise DocumentError("Password-protected PDFs are not supported.")
        if document.page_count > MAX_PAGES:
            raise DocumentError(f"PDFs must contain {MAX_PAGES} pages or fewer.")

        pages = []
        extracted_characters = 0
        for page in document:
            page_text = page.get_text("text", sort=True)
            extracted_characters += len(page_text)
            if extracted_characters > MAX_EXTRACTED_CHARACTERS:
                raise DocumentError("This PDF contains too much text to process.")
            pages.append(page_text)

    if not any(page.strip() for page in pages):
        raise DocumentError(
            "No selectable text was found. Scanned or image-only PDFs need OCR before "
            "they can be checked."
        )
    return pages


def build_corrected_pdf(pages):
    output = io.BytesIO()
    document = SimpleDocTemplate(
        output,
        pagesize=A4,
        rightMargin=22 * mm,
        leftMargin=22 * mm,
        topMargin=24 * mm,
        bottomMargin=22 * mm,
        title="Corrected document",
        author="PDF Grammar Corrector",
    )
    styles = getSampleStyleSheet()
    body_style = ParagraphStyle(
        "DocumentBody",
        parent=styles["BodyText"],
        fontName="Helvetica",
        fontSize=10.5,
        leading=16,
        alignment=TA_LEFT,
        textColor=colors.HexColor("#202938"),
        spaceAfter=9,
        splitLongWords=True,
    )

    story = []
    for page_text in pages:
        for block in re.split(r"\n\s*\n", page_text.strip()):
            block = block.strip()
            if block:
                safe_text = escape(block).replace("\n", "<br/>")
                story.append(Paragraph(safe_text, body_style))
                story.append(Spacer(1, 2))

    def draw_page_number(canvas, doc):
        canvas.saveState()
        canvas.setFont("Helvetica", 8)
        canvas.setFillColor(colors.HexColor("#657080"))
        canvas.drawString(22 * mm, 13 * mm, "Corrected with PDF Grammar Corrector")
        canvas.drawRightString(A4[0] - 22 * mm, 13 * mm, f"Page {doc.page}")
        canvas.restoreState()

    document.build(story, onFirstPage=draw_page_number, onLaterPages=draw_page_number)
    return output.getvalue()


@app.get("/")
def home():
    return render_template("index.html")


@app.post("/api/correct")
def correct_pdf():
    upload = request.files.get("pdf")
    if upload is None:
        return jsonify(error="Choose a PDF file to continue."), 400

    pdf_bytes = upload.read(MAX_UPLOAD_BYTES + 1)
    if not pdf_bytes:
        return jsonify(error="The selected file is empty."), 400
    if len(pdf_bytes) > MAX_UPLOAD_BYTES:
        return jsonify(error="The PDF must be 12 MB or smaller."), 413

    try:
        pages = extract_pdf_pages(pdf_bytes)
        grammar_tool = get_grammar_tool()
        corrected_pages = []
        applied = 0
        skipped = 0

        for page_text in pages:
            matches = grammar_tool.check(page_text)
            corrected_text, page_applied, page_skipped = apply_unambiguous_corrections(
                page_text, matches
            )
            corrected_pages.append(corrected_text)
            applied += page_applied
            skipped += page_skipped

        corrected_pdf = build_corrected_pdf(corrected_pages)
    except DocumentError as error:
        return jsonify(error=str(error)), 400
    except GrammarEngineError as error:
        return jsonify(error=str(error)), 503
    except Exception:
        app.logger.exception("Failed to correct the uploaded PDF")
        return jsonify(error="The PDF could not be corrected. Please try another file."), 500

    response = send_file(
        io.BytesIO(corrected_pdf),
        mimetype="application/pdf",
        as_attachment=True,
        download_name="corrected-document.pdf",
    )
    response.headers["X-Corrections-Applied"] = str(applied)
    response.headers["X-Corrections-Skipped"] = str(skipped)
    response.headers["X-Pages-Processed"] = str(len(pages))
    response.headers["Cache-Control"] = "no-store"
    response.headers["Access-Control-Expose-Headers"] = (
        "X-Corrections-Applied, X-Corrections-Skipped, X-Pages-Processed"
    )
    return response


@app.errorhandler(413)
def request_too_large(_error):
    return jsonify(error="The PDF must be 12 MB or smaller."), 413


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    app.run(host="127.0.0.1", port=5000, debug=False)
