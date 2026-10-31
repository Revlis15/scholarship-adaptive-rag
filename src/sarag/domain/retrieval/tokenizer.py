"""Versioned lexical analyzer for Vietnamese and English text (BM25 leg).

``sarag-vi-syllable-bigram@1`` rules, applied in order:

1. Unicode NFC, ``casefold``, NFC again: NFD input (combining tone marks) and NFC input
   give the same terms; diacritics are kept, because Vietnamese tones change meaning.
2. Tokens: decimal numbers (``3,2`` and ``3.2`` both become ``3.2``) or runs of Unicode
   letters/digits. Punctuation, symbols and ``_`` separate tokens.
3. Terms: every token, plus a bigram ``a_b`` for each two tokens separated only by
   whitespace. Vietnamese writes multi-syllable words as space-separated syllables
   (``học bổng``), so bigrams index those words without a dictionary segmenter.
   Punctuation (``SYN-07``, ``01/03``) breaks bigrams.
4. No stopwords, stemming or accent folding.

Any change to these rules is a new version, and so a new build config hash.
"""

from __future__ import annotations

import re
import unicodedata
from itertools import pairwise

_TOKEN = re.compile(r"\d+(?:[.,]\d+)+|[^\W_]+")


class VietnameseTokenizer:
    name = "sarag-vi-syllable-bigram"
    version = "1"

    @property
    def tokenizer_id(self) -> str:
        return f"{self.name}@{self.version}"

    @staticmethod
    def normalize(text: str) -> str:
        return unicodedata.normalize("NFC", unicodedata.normalize("NFC", text).casefold())

    def terms(self, text: str) -> list[str]:
        """Unigram terms in text order, then the whitespace-adjacent bigrams in text order."""
        norm = self.normalize(text)
        matches = list(_TOKEN.finditer(norm))
        tokens = [_term(m.group()) for m in matches]
        bigrams = [
            f"{tokens[i]}_{tokens[i + 1]}"
            for i, (a, b) in enumerate(pairwise(matches))
            if norm[a.end() : b.start()].isspace()
        ]
        return tokens + bigrams


def _term(token: str) -> str:
    return token.replace(",", ".") if token[0].isdigit() else token
