import unittest

from utils.retriever import TfidfRetriever
from utils.text_chunker import chunk_documents


class ChunkDocumentsTests(unittest.TestCase):
    def test_chunks_preserve_pages_and_overlap_words(self) -> None:
        document = {
            "id": "doc-1",
            "name": "guide.pdf",
            "pages": [
                {"page_number": 4, "text": "one two three four five six"},
                {"page_number": 9, "text": "separate page text"},
            ],
        }

        chunks = chunk_documents([document], chunk_words=4, overlap_words=1)

        self.assertEqual(
            [(chunk["page_number"], chunk["text"]) for chunk in chunks],
            [
                (4, "one two three four"),
                (4, "four five six"),
                (9, "separate page text"),
            ],
        )
        self.assertEqual([chunk["chunk_index"] for chunk in chunks], [0, 1, 0])

    def test_rejects_invalid_chunk_sizes(self) -> None:
        with self.assertRaises(ValueError):
            chunk_documents([], chunk_words=0)
        with self.assertRaises(ValueError):
            chunk_documents([], chunk_words=4, overlap_words=4)

    def test_chunks_preserve_word_paragraph_references(self) -> None:
        chunks = chunk_documents(
            [
                {
                    "id": "word-1",
                    "name": "corrected-notes.docx",
                    "source_label": "Paragraph",
                    "pages": [
                        {
                            "page_number": 3,
                            "source_label": "Paragraph",
                            "recognition_status": "direct_text",
                            "text": "Corrected study notes are searchable.",
                        }
                    ],
                    "document_type": "word",
                }
            ]
        )

        self.assertEqual(chunks[0]["source_label"], "Paragraph")
        self.assertEqual(chunks[0]["page_number"], 3)
        self.assertEqual(chunks[0]["document_type"], "word")
        self.assertEqual(chunks[0]["recognition_status"], "direct_text")


class TfidfRetrieverTests(unittest.TestCase):
    def setUp(self) -> None:
        self.chunks = [
            {
                "document_id": "doc-1",
                "document_name": "biology.pdf",
                "page_number": 2,
                "chunk_index": 0,
                "recognition_status": "direct_text",
                "text": "Mitochondria generate cellular energy through respiration.",
            },
            {
                "document_id": "doc-2",
                "document_name": "finance.pdf",
                "page_number": 7,
                "chunk_index": 0,
                "text": "Quarterly revenue increased after operating expenses fell.",
            },
        ]
        self.retriever = TfidfRetriever(self.chunks)

    def test_returns_relevant_chunks_with_source_and_score(self) -> None:
        results = self.retriever.retrieve("How do mitochondria generate energy?")

        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["document_name"], "biology.pdf")
        self.assertEqual(results[0]["page_number"], 2)
        self.assertEqual(results[0]["chunk_index"], 0)
        self.assertNotEqual(
            results[0]["page_number"],
            results[0]["chunk_index"],
        )
        self.assertEqual(results[0]["recognition_status"], "direct_text")
        self.assertGreater(results[0]["score"], 0)

    def test_recovers_partial_and_misspelled_search_terms(self) -> None:
        partial_results = self.retriever.retrieve("mitochond")
        misspelled_results = self.retriever.retrieve("mitochodria")

        self.assertEqual(partial_results[0]["document_name"], "biology.pdf")
        self.assertEqual(misspelled_results[0]["document_name"], "biology.pdf")

    def test_returns_no_results_for_blank_or_unmatched_queries(self) -> None:
        self.assertEqual(self.retriever.retrieve(""), [])
        self.assertEqual(self.retriever.retrieve("volcanoes and magma"), [])

    def test_handles_chunks_with_no_indexable_terms(self) -> None:
        retriever = TfidfRetriever(
            [{"text": "the is and", "document_name": "empty.pdf"}]
        )

        self.assertEqual(retriever.retrieve("the"), [])

    def test_study_focus_suggests_passages_with_key_terms_and_sources(self) -> None:
        suggestions = self.retriever.study_focus(top_k=1)

        self.assertEqual(len(suggestions), 1)
        self.assertIn(suggestions[0]["document_name"], {"biology.pdf", "finance.pdf"})
        self.assertIn(suggestions[0]["page_number"], {2, 7})
        self.assertTrue(suggestions[0]["key_terms"])
        self.assertGreater(suggestions[0]["score"], 0)


if __name__ == "__main__":
    unittest.main()
