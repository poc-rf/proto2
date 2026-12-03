"""Summarize the words in plain text."""

from typing import Dict, List

from proto2.pipeline import Pipeline


def tokenize(text: str) -> List[str]:
    return text.lower().split()


def require_words(words: List[str]) -> List[str]:
    if not words:
        raise ValueError("text must contain at least one word")
    return words


def summarize(words: List[str]) -> Dict[str, int]:
    return {"words": len(words), "unique_words": len(set(words))}


text_summary = (
    Pipeline.start("tokenize", tokenize)
    .then("require_words", require_words)
    .then("summarize", summarize)
)
