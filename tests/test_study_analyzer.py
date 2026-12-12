import unittest

from utils.study_analyzer import analyze_document


def summarize_page(text: str, page_number: int = 1) -> dict:
    analysis = analyze_document(
        {
            "name": "sample.pdf",
            "pages": [
                {
                    "page_number": page_number,
                    "text": text,
                    "recognition_status": "direct_text",
                }
            ],
        }
    )
    return analysis["page_summaries"][0]


class StudyAnalyzerTests(unittest.TestCase):
    def test_summaries_join_wrapped_pdf_lines_without_truncating_sentences(self) -> None:
        analysis = analyze_document(
            {
                "id": "wrapped-pdf",
                "name": "cloud-computing.pdf",
                "page_count": 1,
                "pages": [
                    {
                        "page_number": 1,
                        "text": (
                            "CHAPTER 1 CLOUD COMPUTING\n"
                            "Cloud computing provides on-demand access to shared "
                            "services across the\n"
                            "Internet. It lets organizations scale their computing "
                            "resources quickly.\n"
                            "These resources can reduce costs and improve flexibility "
                            "for users."
                        ),
                        "recognition_status": "direct_text",
                    }
                ],
            }
        )

        page_summary = analysis["page_summaries"][0]["summary"]
        self.assertIn(
            "Cloud computing provides on-demand access to shared services across "
            "the Internet.",
            page_summary,
        )
        self.assertNotIn("across the...", page_summary)
        self.assertGreaterEqual(len(analysis["overview"]), 2)

    def test_topic_summary_uses_section_text_not_repeated_heading(self) -> None:
        analysis = analyze_document(
            {
                "id": "cloud-sections",
                "name": "cloud.pdf",
                "page_count": 1,
                "pages": [
                    {
                        "page_number": 4,
                        "text": (
                            "DEFINITION OF CLOUD COMPUTING\n"
                            "Definition of Cloud Computing Cloud computing is the "
                            "delivery of computing services such as servers, storage, "
                            "databases, networking, software, and\n"
                            "analytics over the internet (the cloud).\n"
                            "DISASTER RECOVERY AND BACKUP\n"
                            "Disaster Recovery and Backup: Cloud computing provides "
                            "robust disaster recovery and data backup solutions."
                        ),
                        "recognition_status": "direct_text",
                    }
                ],
            }
        )

        definition = next(
            item
            for item in analysis["topic_summaries"]
            if item["topic"] == "Definition Of Cloud Computing"
        )
        self.assertIn(
            "Cloud computing is the delivery of computing services",
            definition["points"][0]["text"],
        )
        self.assertNotIn(
            "Definition of Cloud Computing Definition",
            definition["points"][0]["text"],
        )
        self.assertFalse(
            any(
                item["text"].casefold() == "definition of cloud computing"
                for item in analysis["overview"]
            )
        )

    def test_heading_prefix_does_not_remove_sentence_subject(self) -> None:
        analysis = analyze_document(
        {
            "name": "biology.pdf",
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
                }
            ],
        }
        )

        self.assertIn(
        "Cell respiration is defined as",
        analysis["definitions"][0]["text"],
        )
        self.assertIn(
        "Cell respiration is defined as",
        analysis["page_summaries"][0]["summary"],
        )

    def test_python_code_is_explained_without_echoing_source(self) -> None:
        page = summarize_page(
            "def best_move(board):\n"
            "    best = None\n"
            "    for move in board:\n"
            "        if best is None or move > best:\n"
            "            best = move\n"
            "    return best\n"
            "print(best_move([1, 3, 2]))",
            page_number=6,
        )

        self.assertEqual(page["page_number"], 6)
        self.assertIn("Python code explanation", page["summary"])
        self.assertIn("best_move", page["summary"])
        self.assertIn("loops", page["summary"])
        self.assertNotIn("for move in board", page["summary"])
        self.assertNotIn("print(", page["summary"])

    def test_java_and_cpp_code_examples_are_explained(self) -> None:
        examples = (
            (
                "Java",
                "public class Counter {\n"
                "  public static void main(String[] args) {\n"
                "    for (int i = 0; i < 3; i++) {\n"
                "      System.out.println(i);\n"
                "    }\n"
                "  }\n"
                "}",
                "System.out.println",
            ),
            (
                "C++",
                "#include <iostream>\n"
                "int main() {\n"
                "  int total = 0;\n"
                "  for (int i = 0; i < 3; i++) {\n"
                "    total += i;\n"
                "  }\n"
                "  std::cout << total;\n"
                "}",
                "std::cout",
            ),
        )
        for language, code, raw_statement in examples:
            with self.subTest(language=language):
                page = summarize_page(code)

                self.assertIn(f"{language} code explanation", page["summary"])
                self.assertNotIn(raw_statement, page["summary"])
                self.assertIn("loops", page["summary"])

    def test_sql_query_is_explained_without_repeating_the_query(self) -> None:
        page = summarize_page(
            "SELECT name, age FROM students WHERE age > 18 ORDER BY name;"
        )

        self.assertIn("SQL query", page["summary"])
        self.assertIn("students", page["summary"])
        self.assertIn("filters", page["summary"])
        self.assertNotIn("SELECT name", page["summary"])

    def test_theory_page_keeps_its_explanation(self) -> None:
        page = summarize_page(
            "A function is a reusable block of instructions that performs a "
            "specific task. Functions make programs easier to organize and test."
        )

        self.assertIn("A function is a reusable block", page["summary"])
        self.assertNotIn("code explanation", page["summary"])

    def test_mixed_page_separates_theory_from_code(self) -> None:
        page = summarize_page(
            "A loop repeats a set of instructions while a condition remains true.\n"
            "def count_items(items):\n"
            "    total = 0\n"
            "    for item in items:\n"
            "        total += 1\n"
            "    return total"
        )

        self.assertIn("Theory:", page["summary"])
        self.assertIn("A loop repeats a set of instructions", page["summary"])
        self.assertIn("Python code explanation", page["summary"])
        self.assertNotIn("for item in items", page["summary"])

    def test_incomplete_code_gets_a_clear_message_instead_of_raw_source(self) -> None:
        page = summarize_page(
            "def calculate_total(items):\n"
            "    return items["
        )

        self.assertIsNone(page["summary"])
        self.assertIn("incomplete", page["status_message"])
        self.assertIn("Raw source code is hidden", page["status_message"])

    def test_pseudocode_is_described_without_showing_steps_verbatim(self) -> None:
        page = summarize_page(
            "BEGIN\n"
            "INPUT values\n"
            "WHILE values remain DO\n"
            "OUTPUT result\n"
            "END"
        )

        self.assertIn("pseudocode", page["summary"])
        self.assertIn("repeated algorithmic process", page["summary"])
        self.assertNotIn("WHILE values remain DO", page["summary"])

    def test_extracts_topics_definitions_formulas_and_page_references(self) -> None:
        document = {
            "id": "study-doc",
            "name": "cloud-computing.pdf",
            "document_type": "digital",
            "page_count": 3,
            "pages": [
                {
                    "page_number": 2,
                    "text": (
                        "CHAPTER 1 CLOUD COMPUTING\n"
                        "Cloud computing is defined as delivery of computing "
                        "services over the internet. Cloud computing supports "
                        "shared resources and scalable access."
                    ),
                    "recognition_status": "direct_text",
                },
                {
                    "page_number": 5,
                    "text": (
                        "Cloud computing enables scalable services for users. "
                        "Cost = fixed cost + variable cost. "
                        "In contrast, local servers need on-site maintenance."
                    ),
                    "recognition_status": "direct_text",
                },
                {
                    "page_number": 8,
                    "text": "",
                    "recognition_status": "no_selectable_text",
                },
            ],
            "source_label": "Page",
        }

        analysis = analyze_document(document)

        cloud_topic = next(
            topic for topic in analysis["topics"]
            if topic["topic"] == "cloud computing"
        )
        self.assertEqual(cloud_topic["page_numbers"], [2, 5])
        self.assertIn("appears in a heading", cloud_topic["evidence"])
        self.assertTrue(
            any("is defined as" in item["text"] for item in analysis["definitions"])
        )
        self.assertTrue(
            any("Cost = fixed cost + variable cost" in item["text"]
                for item in analysis["formulas"])
        )
        self.assertEqual(analysis["comparisons"][0]["page_number"], 5)
        self.assertEqual(analysis["readable_pages"], 2)
        self.assertEqual(
            analysis["recognition_counts"]["no_selectable_text"],
            1,
        )
        self.assertTrue(analysis["overview"])
        self.assertTrue(
            all(item["page_number"] in (2, 5) for item in analysis["overview"])
        )
        self.assertEqual(
            {item["page_number"] for item in analysis["overview"]},
            {2, 5},
        )
        self.assertEqual(
            [item["page_number"] for item in analysis["page_summaries"]],
            [2, 5, 8],
        )
        self.assertTrue(analysis["page_summaries"][0]["summary"])
        self.assertIsNone(analysis["page_summaries"][2]["summary"])
        self.assertIn(
            "No readable text",
            analysis["page_summaries"][2]["status_message"],
        )
        cloud_summary = next(
            item
            for item in analysis["topic_summaries"]
            if item["topic"].casefold() == "cloud computing"
        )
        self.assertGreaterEqual(len(cloud_summary["points"]), 2)
        self.assertEqual(cloud_summary["page_numbers"], [2, 5])

    def test_preserves_word_paragraph_citation_labels(self) -> None:
        analysis = analyze_document(
            {
                "id": "word-doc",
                "name": "notes.docx",
                "document_type": "word",
                "source_label": "Paragraph",
                "pages": [
                    {
                        "page_number": 4,
                        "source_label": "Paragraph",
                        "text": "Data structures organize information efficiently.",
                    }
                ],
            }
        )

        self.assertTrue(analysis["topics"])
        self.assertEqual(analysis["overview"][0]["source_label"], "Paragraph")
        self.assertEqual(analysis["overview"][0]["page_number"], 4)

    def test_handles_documents_without_readable_content(self) -> None:
        analysis = analyze_document(
            {"id": "empty-doc", "pages": [{"page_number": 1, "text": ""}]}
        )

        self.assertEqual(analysis["overview"], [])
        self.assertEqual(analysis["topics"], [])
        self.assertEqual(analysis["readable_pages"], 0)


if __name__ == "__main__":
    unittest.main()
