from pathlib import Path
import unittest

from streamlit.testing.v1 import AppTest


APP_PATH = Path(__file__).resolve().parents[1] / "app.py"


class SummaryUITests(unittest.TestCase):
    def test_detailed_mode_opens_page_summary_with_source_number(self) -> None:
        app = AppTest.from_file(APP_PATH)
        app.session_state.current_page = "Summarize"
        app.session_state.documents = [
            {
                "id": "study-document",
                "name": "biology.pdf",
                "page_count": 2,
                "document_type": "digital",
                "source_label": "Page",
                "pages": [
                    {
                        "page_number": 3,
                        "text": (
                            "CELL RESPIRATION\n"
                            "Cell respiration is defined as the process cells "
                            "use to release energy and support healthy body "
                            "functions throughout everyday activity."
                        ),
                        "recognition_status": "direct_text",
                    },
                    {
                        "page_number": 7,
                        "text": "Cell respiration produces usable cellular energy.",
                        "recognition_status": "direct_text",
                    },
                ],
            }
        ]
        app.run(timeout=15)

        self.assertFalse(app.exception)
        self.assertIn("study-document", app.session_state.study_analysis_cache)
        self.assertEqual(
            app.session_state.study_analysis_cache["study-document"]["overview"][0][
                "page_number"
            ],
            3,
        )
        self.assertTrue(
            app.session_state.study_analysis_cache["study-document"][
                "page_summaries"
            ][0]["summary"]
        )
        rendered_summary = "\n".join(item.value for item in app.markdown)
        self.assertIn("Topic-wise highlights", rendered_summary)
        self.assertIn("Cell respiration is defined as", rendered_summary)
        topic_summary = next(
            item
            for item in app.session_state.study_analysis_cache["study-document"][
                "topic_summaries"
            ]
            if item["topic"].casefold() == "cell respiration"
        )
        self.assertGreaterEqual(len(topic_summary["points"]), 2)
        app.radio[0].set_value("Detailed").run(timeout=15)
        self.assertFalse(app.exception)
        self.assertTrue(
            any("Cell Respiration" in item.label for item in app.expander)
        )
        self.assertTrue(
            any("Tap to read summary of page 3" == item.label for item in app.expander)
        )


if __name__ == "__main__":
    unittest.main()
