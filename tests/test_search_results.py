from pathlib import Path
import unittest

from streamlit.testing.v1 import AppTest


APP_PATH = Path(__file__).resolve().parents[1] / "app.py"


class SearchResultDisplayTests(unittest.TestCase):
    def test_readable_pdf_result_opens_extracted_source_page(self) -> None:
        app = AppTest.from_file(APP_PATH)
        app.session_state.current_page = "Chat with PDF"
        app.session_state.document_notice_dismissed = True
        app.session_state.documents = [
            {
                "id": "digital-notes",
                "name": "digital-notes.pdf",
                "document_type": "digital",
                "pages": [
                    {
                        "page_number": 5,
                        "text": (
                            "Cloud architecture uses distributed services "
                            "to provide scalable computing resources."
                        ),
                        "recognition_status": "direct_text",
                    }
                ],
            }
        ]
        app.run(timeout=15)
        self.assertFalse(app.exception)

        app.text_input[0].set_value("cloud architecture")
        submit = next(
            button
            for button in app.form_submit_button
            if button.label == "Find relevant passages"
        )
        submit.click().run(timeout=15)

        self.assertFalse(app.exception)
        self.assertEqual(len(app.expander), 1)
        self.assertIn("Open extracted page 5", app.expander[0].label)
        rendered_markdown = "\n".join(item.value for item in app.markdown)
        self.assertIn("<mark", rendered_markdown)
        self.assertIn("Cloud</mark>", rendered_markdown)
        self.assertIn("architecture</mark>", rendered_markdown)
        self.assertIn("Cloud architecture uses distributed services", rendered_markdown)

    def test_chat_results_show_location_and_match_without_expandable_text(self) -> None:
        app = AppTest.from_file(APP_PATH)
        app.session_state.current_page = "Chat with PDF"
        app.session_state.document_notice_dismissed = True
        app.session_state.documents = [
            {
                "id": "notes-1",
                "name": "handwritten-notes.pdf",
                "pages": [
                    {
                        "page_number": 8,
                        "text": (
                            "Project deadline is Friday. "
                            "This recognized paragraph should stay hidden."
                        ),
                        "source_label": "Page",
                    }
                ],
                "document_type": "handwritten",
            }
        ]
        app.run(timeout=15)
        self.assertFalse(app.exception)

        app.text_input[0].set_value("project deadline")
        submit = next(
            button
            for button in app.form_submit_button
            if button.label == "Find relevant passages"
        )
        submit.click().run(timeout=15)

        self.assertFalse(app.exception)
        self.assertEqual(len(app.expander), 0)
        self.assertTrue(
            any(
                "Page 8" in caption.value and "Match" in caption.value
                for caption in app.caption
            )
        )
        rendered_markdown = "\n".join(item.value for item in app.markdown)
        self.assertIn("handwritten-notes.pdf", rendered_markdown)
        self.assertNotIn("This recognized paragraph should stay hidden.", rendered_markdown)


if __name__ == "__main__":
    unittest.main()
