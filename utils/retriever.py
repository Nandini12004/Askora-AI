import re

import numpy as np
from sklearn.feature_extraction.text import ENGLISH_STOP_WORDS, TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity


class TfidfRetriever:
    """Rank document chunks by TF-IDF cosine similarity to a search query."""

    def __init__(self, chunks: list[dict]) -> None:
        self.chunks = [chunk for chunk in chunks if chunk["text"].strip()]
        self.vectorizer = TfidfVectorizer(
            stop_words="english",
            ngram_range=(1, 2),
            max_features=50_000,
            strip_accents="unicode",
        )
        self.char_vectorizer = TfidfVectorizer(
            analyzer="char_wb",
            ngram_range=(3, 5),
            max_features=100_000,
            strip_accents="unicode",
        )
        self.matrix = None
        self.char_matrix = None
        if self.chunks:
            try:
                self.matrix = self.vectorizer.fit_transform(
                    chunk["text"] for chunk in self.chunks
                )
            except ValueError as error:
                if "empty vocabulary" not in str(error).lower():
                    raise
            try:
                self.char_matrix = self.char_vectorizer.fit_transform(
                    chunk["text"] for chunk in self.chunks
                )
            except ValueError as error:
                if "empty vocabulary" not in str(error).lower():
                    raise

    def retrieve(self, query: str, top_k: int = 5) -> list[dict]:
        """Return the highest-scoring matching chunks with source metadata."""
        if top_k <= 0:
            raise ValueError("top_k must be greater than zero.")
        if not query.strip() or not self.chunks:
            return []

        query_terms = re.findall(r"(?u)\b[\w'-]+\b", query.casefold())
        content_terms = [
            term for term in query_terms if term not in ENGLISH_STOP_WORDS
        ]
        if not content_terms:
            return []

        normalized_query = " ".join(content_terms)
        word_scores = np.zeros(len(self.chunks))
        if self.matrix is not None:
            query_vector = self.vectorizer.transform([normalized_query])
            if query_vector.nnz:
                word_scores = cosine_similarity(
                    query_vector,
                    self.matrix,
                ).ravel()

        char_scores = np.zeros(len(self.chunks))
        if self.char_matrix is not None:
            char_query_vector = self.char_vectorizer.transform([normalized_query])
            if char_query_vector.nnz:
                char_scores = cosine_similarity(
                    char_query_vector,
                    self.char_matrix,
                ).ravel()

        scores = np.maximum(word_scores, char_scores * 0.75)
        matching_indices = np.flatnonzero(
            (word_scores > 0.01) | (char_scores >= 0.16)
        )
        ranked_indices = matching_indices[
            np.argsort(scores[matching_indices])[::-1][:top_k]
        ]
        return [
            {**self.chunks[index], "score": float(scores[index])}
            for index in ranked_indices
        ]

    def study_focus(self, top_k: int = 5, terms_per_chunk: int = 3) -> list[dict]:
        """Suggest information-dense passages and their distinctive terms."""
        if top_k <= 0 or terms_per_chunk <= 0:
            raise ValueError("top_k and terms_per_chunk must be greater than zero.")
        if self.matrix is None:
            return []

        importance_scores = np.asarray(
            self.matrix @ self.vectorizer.idf_
        ).ravel()
        ranked_indices = np.argsort(importance_scores)[::-1][:top_k]
        feature_names = self.vectorizer.get_feature_names_out()
        suggestions = []
        for index in ranked_indices:
            row = self.matrix[index].toarray().ravel()
            term_indices = np.argsort(row)[::-1]
            key_terms = [
                feature_names[term_index]
                for term_index in term_indices
                if row[term_index] > 0
            ][:terms_per_chunk]
            suggestions.append(
                {
                    **self.chunks[index],
                    "score": float(importance_scores[index]),
                    "key_terms": key_terms,
                }
            )
        return suggestions
