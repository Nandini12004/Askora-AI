from collections.abc import Iterable


def chunk_documents(
    documents: Iterable[dict],
    chunk_words: int = 220,
    overlap_words: int = 40,
) -> list[dict]:
    """Split page text into overlapping word windows with source metadata."""
    if chunk_words <= 0:
        raise ValueError("chunk_words must be greater than zero.")
    if overlap_words < 0 or overlap_words >= chunk_words:
        raise ValueError("overlap_words must be between zero and chunk_words - 1.")

    chunks = []
    for document in documents:
        for page in document["pages"]:
            words = page["text"].split()
            step = chunk_words - overlap_words
            start = 0
            chunk_index = 0
            while start < len(words):
                end = min(start + chunk_words, len(words))
                chunks.append(
                    {
                        "document_id": document["id"],
                        "document_name": document["name"],
                        "document_type": document.get("document_type", "pdf"),
                        "page_number": page["page_number"],
                        "source_label": page.get(
                            "source_label",
                            document.get("source_label", "Page"),
                        ),
                        "recognition_status": page.get(
                            "recognition_status",
                            "direct_text",
                        ),
                        "chunk_index": chunk_index,
                        "text": " ".join(words[start:end]),
                    }
                )
                if end == len(words):
                    break
                start += step
                chunk_index += 1

    return chunks
