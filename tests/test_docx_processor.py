from io import BytesIO
import unittest

from docx import Document

from utils.docx_processor import DOCXProcessingError, extract_docx


def make_docx() -> bytes:
    document = Document()
    document.add_heading("Project overview", level=1)
    document.add_paragraph("This is an editable paragraph.")
    table = document.add_table(rows=1, cols=2)
    table.rows[0].cells[0].text = "Owner"
    table.rows[0].cells[1].text = "Nandini"
    output = BytesIO()
    document.save(output)
    return output.getvalue()


class ExtractDOCXTests(unittest.TestCase):
    def test_extracts_paragraphs_and_table_rows_for_search(self) -> None:
        word_document = extract_docx("project-notes.docx", make_docx())

        self.assertEqual(word_document["name"], "project-notes.docx")
        self.assertEqual(word_document["document_type"], "word")
        self.assertEqual(word_document["source_label"], "Paragraph")
        self.assertEqual(
            [block["text"] for block in word_document["pages"]],
            [
                "Project overview",
                "This is an editable paragraph.",
                "Owner | Nandini",
            ],
        )
        self.assertEqual(
            [block["source_label"] for block in word_document["pages"]],
            ["Paragraph", "Paragraph", "Table row"],
        )
        self.assertTrue(
            all(
                block["recognition_status"] == "direct_text"
                for block in word_document["pages"]
            )
        )

    def test_rejects_bad_docx_content(self) -> None:
        with self.assertRaisesRegex(DOCXProcessingError, "valid .docx"):
            extract_docx("broken.docx", b"not a zip file")

    def test_rejects_non_docx_extension(self) -> None:
        with self.assertRaisesRegex(DOCXProcessingError, ".docx"):
            extract_docx("notes.pdf", make_docx())


if __name__ == "__main__":
    unittest.main()
