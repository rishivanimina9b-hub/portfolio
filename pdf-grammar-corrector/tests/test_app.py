from io import BytesIO
import unittest
from types import SimpleNamespace

import fitz

from app import apply_unambiguous_corrections, app, build_corrected_pdf


class CorrectionTests(unittest.TestCase):
    def test_applies_unique_replacements_and_skips_ambiguous_matches(self):
        text = "She go home."
        matches = [
            SimpleNamespace(offset=4, errorLength=2, replacements=["goes"]),
            SimpleNamespace(offset=0, errorLength=3, replacements=["They", "He"]),
        ]

        corrected, applied, skipped = apply_unambiguous_corrections(text, matches)

        self.assertEqual(corrected, "She goes home.")
        self.assertEqual(applied, 1)
        self.assertEqual(skipped, 1)

    def test_skips_overlapping_suggestions(self):
        text = "abcdef"
        matches = [
            SimpleNamespace(offset=1, errorLength=3, replacements=["XYZ"]),
            SimpleNamespace(offset=2, errorLength=2, replacements=["Q"]),
        ]

        corrected, applied, skipped = apply_unambiguous_corrections(text, matches)

        self.assertEqual(corrected, "aXYZef")
        self.assertEqual(applied, 1)
        self.assertEqual(skipped, 1)

    def test_handles_utf16_offsets_after_emoji(self):
        text = "😀 he go"
        matches = [
            SimpleNamespace(offset=6, errorLength=2, replacements=["goes"]),
        ]

        corrected, applied, skipped = apply_unambiguous_corrections(text, matches)

        self.assertEqual(corrected, "😀 he goes")
        self.assertEqual(applied, 1)
        self.assertEqual(skipped, 0)

    def test_missing_upload_returns_clear_error(self):
        response = app.test_client().post("/api/correct")

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.get_json()["error"], "Choose a PDF file to continue.")

    def test_builds_a_readable_pdf_with_corrected_text(self):
        output = build_corrected_pdf(["A corrected sentence.\n\nA second paragraph."])

        self.assertTrue(output.startswith(b"%PDF-"))
        with fitz.open(stream=output, filetype="pdf") as document:
            extracted = "\n".join(page.get_text() for page in document)
        self.assertIn("A corrected sentence.", extracted)
        self.assertIn("A second paragraph.", extracted)

    def test_rejects_non_pdf_upload(self):
        response = app.test_client().post(
            "/api/correct",
            data={"pdf": (BytesIO(b"not a pdf"), "document.pdf")},
            content_type="multipart/form-data",
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.get_json()["error"], "That file could not be opened as a PDF.")

if __name__ == "__main__":
    unittest.main()
