import unittest
from unittest.mock import patch

import pymupdf

from utils.pdf_processor import (
    PDFProcessingCancelledError,
    PDFProcessingError,
    PDFProcessingTimeoutError,
    extract_pdf,
)


def make_pdf(page_texts: list[str]) -> bytes:
    pdf = pymupdf.open()
    for text in page_texts:
        page = pdf.new_page()
        if text:
            page.insert_text((72, 72), text)
    content = pdf.tobytes()
    pdf.close()
    return content


class ExtractPDFTests(unittest.TestCase):
    def test_extracts_selectable_text_with_one_based_page_numbers(self) -> None:
        document = extract_pdf(
            "research.pdf",
            make_pdf(["First page text", "Second page text"]),
        )

        self.assertEqual(document["name"], "research.pdf")
        self.assertEqual(document["page_count"], 2)
        self.assertEqual(document["document_type"], "digital")
        self.assertEqual(
            [
                (page["page_number"], page["text"], page["recognition_status"])
                for page in document["pages"]
            ],
            [
                (1, "First page text", "direct_text"),
                (2, "Second page text", "direct_text"),
            ],
        )
        self.assertEqual(document["source_label"], "Page")

    def test_skips_image_only_pages_and_reports_their_numbers(self) -> None:
        progress = []
        document = extract_pdf(
            "mixed.pdf",
            make_pdf(["Selectable text", ""]),
            progress_callback=progress.append,
        )

        self.assertEqual(document["unreadable_page_numbers"], [2])
        self.assertEqual(
            document["pages"][1]["recognition_status"],
            "no_selectable_text",
        )
        self.assertEqual(progress[-1].page_number, 2)
        self.assertEqual(progress[-1].percent, 100)

    def test_rejects_scanned_document_without_selectable_text(self) -> None:
        with self.assertRaisesRegex(PDFProcessingError, "no selectable text"):
            extract_pdf("scan.pdf", make_pdf(["", ""]))

    def test_rejects_non_pdf_extension_and_invalid_content(self) -> None:
        with self.assertRaisesRegex(PDFProcessingError, ".pdf extension"):
            extract_pdf("notes.txt", make_pdf(["Text"]))
        with self.assertRaisesRegex(PDFProcessingError, "valid PDF signature"):
            extract_pdf("broken.pdf", b"not a PDF")

    def test_rejects_file_size_and_page_count_limits(self) -> None:
        pdf_bytes = make_pdf(["Text"])
        with patch("utils.pdf_processor.MAX_FILE_SIZE_BYTES", 1):
            with self.assertRaisesRegex(PDFProcessingError, "per-file limit"):
                extract_pdf("large.pdf", pdf_bytes)

        with patch("utils.pdf_processor.MAX_PDF_PAGES", 1):
            with self.assertRaisesRegex(PDFProcessingError, "has 2 pages"):
                extract_pdf("many-pages.pdf", make_pdf(["One", "Two"]))

    def test_supports_cancellation_and_processing_timeout(self) -> None:
        with self.assertRaises(PDFProcessingCancelledError):
            extract_pdf(
                "cancel.pdf",
                make_pdf(["Text"]),
                cancel_check=lambda: True,
            )

        clock = [0.0]

        def advance_clock() -> float:
            clock[0] += 0.6
            return clock[0]

        with patch("utils.pdf_processor.time.monotonic", side_effect=advance_clock):
            with self.assertRaises(PDFProcessingTimeoutError):
                extract_pdf(
                    "timeout.pdf",
                    make_pdf(["Text"]),
                    timeout_seconds=1,
                )


if __name__ == "__main__":
    unittest.main()
