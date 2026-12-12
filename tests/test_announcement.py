from pathlib import Path
import unittest

from streamlit.testing.v1 import AppTest


APP_PATH = Path(__file__).resolve().parents[1] / "app.py"


def run_app() -> AppTest:
    return AppTest.from_file(APP_PATH).run(timeout=15)


class DocumentNoticeTests(unittest.TestCase):
    def test_free_use_bar_is_visible_before_the_document_notice(self) -> None:
        app = run_app()
        rendered_text = "\n".join(item.value for item in app.markdown)

        self.assertFalse(app.exception)
        self.assertIn(
            "FREE TO USE &bull; NO SIGN-UP &bull; NO LOGIN REQUIRED",
            rendered_text,
        )
        self.assertLess(
            rendered_text.index("FREE TO USE"),
            rendered_text.index("Important Notice:"),
        )

    def test_notice_is_dismissible_without_clearing_session_state(self) -> None:
        app = run_app()
        self.assertFalse(app.exception)
        self.assertFalse(app.session_state["document_notice_dismissed"])

        app.session_state.questions_asked = 4
        app.session_state.documents = []
        dismiss_button = next(
            button
            for button in app.button
            if button.key == "dismiss_document_notice"
        )
        dismiss_button.click().run(timeout=15)

        self.assertFalse(app.exception)
        self.assertTrue(app.session_state["document_notice_dismissed"])
        self.assertEqual(app.session_state["questions_asked"], 4)
        self.assertEqual(app.session_state["documents"], [])
        self.assertEqual(app.session_state["current_page"], "Dashboard")
        self.assertIn(
            "Read smarter.",
            "\n".join(item.value for item in app.markdown),
        )
        self.assertNotIn(
            "Important Notice:",
            "\n".join(item.value for item in app.markdown),
        )

    def test_notice_links_to_external_handwriting_converter(self) -> None:
        app = run_app()
        convert_link = next(
            link for link in app.link_button
            if link.key == "convert_notes_from_notice"
        )

        self.assertFalse(app.exception)
        self.assertEqual(convert_link.url, "https://handwritingtoword.com")

    def test_notice_is_visible_in_a_new_session(self) -> None:
        app = run_app()

        self.assertFalse(app.exception)
        self.assertIn(
            "Important Notice:",
            "\n".join(item.value for item in app.markdown),
        )
        self.assertIn(
            "Handwritten notes and scanned PDFs are not supported.",
            "\n".join(item.value for item in app.markdown),
        )

    def test_upload_page_has_no_internal_handwriting_converter_or_insights_nav(self) -> None:
        app = AppTest.from_file(APP_PATH)
        app.session_state.current_page = "Upload documents"
        app.run(timeout=15)

        self.assertFalse(app.exception)
        rendered_text = "\n".join(item.value for item in app.markdown)
        self.assertNotIn("Handwritten Notes Converter", rendered_text)
        self.assertNotIn("Notes to Word", rendered_text)
        self.assertTrue(
            any(
                uploader.label == "Choose readable PDF or Word files"
                for uploader in app.file_uploader
            )
        )
        self.assertFalse(
            any("Key insights" in button.label for button in app.button)
        )


if __name__ == "__main__":
    unittest.main()
