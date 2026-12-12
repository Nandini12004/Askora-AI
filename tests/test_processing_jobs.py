from io import BytesIO
from queue import Queue
from threading import Event
import unittest

import pymupdf
from docx import Document

from utils.processing_jobs import _process_files


def make_pdf(text: str) -> bytes:
    pdf = pymupdf.open()
    page = pdf.new_page()
    page.insert_text((72, 72), text)
    content = pdf.tobytes()
    pdf.close()
    return content


def make_docx(text: str) -> bytes:
    document = Document()
    document.add_paragraph(text)
    buffer = BytesIO()
    document.save(buffer)
    return buffer.getvalue()


class ProcessingJobTests(unittest.TestCase):
    def test_processes_multiple_pdfs_and_reports_progress(self) -> None:
        progress_queue = Queue()
        result = _process_files(
            [
                ("first.pdf", make_pdf("First document")),
                ("second.pdf", make_pdf("Second document")),
            ],
            progress_queue,
            Event(),
        )

        self.assertEqual(
            [document["name"] for document in result["documents"]],
            ["first.pdf", "second.pdf"],
        )
        self.assertEqual(result["errors"], [])
        self.assertFalse(result["cancelled"])
        self.assertGreater(progress_queue.qsize(), 0)

    def test_stops_before_processing_when_cancelled(self) -> None:
        cancel_event = Event()
        cancel_event.set()

        result = _process_files(
            [("first.pdf", make_pdf("First document"))],
            Queue(),
            cancel_event,
        )

        self.assertEqual(result["documents"], [])
        self.assertTrue(result["cancelled"])

    def test_extracts_uploaded_word_files(self) -> None:
        result = _process_files(
            [("study-guide.docx", make_docx("Editable study guide content"))],
            Queue(),
            Event(),
        )

        self.assertEqual(result["errors"], [])
        self.assertEqual(len(result["documents"]), 1)
        self.assertEqual(result["documents"][0]["document_type"], "word")
        self.assertEqual(
            result["documents"][0]["pages"][0]["text"],
            "Editable study guide content",
        )


if __name__ == "__main__":
    unittest.main()
