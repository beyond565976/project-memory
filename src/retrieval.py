#!/usr/bin/env python3
"""Fast, zero-dependency lexical retrieval for project-local engineering memory."""

from __future__ import annotations

import difflib
import math
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass


CANDIDATE_LIMIT = 10
MIN_SCORE = 0.15
BM25_K1 = 1.2
BM25_B = 0.75
TITLE_REPEAT = 2
KEYWORD_REPEAT = 1
IDENTIFIER_EXACT_BOOST = 12.0
IDENTIFIER_FUZZY_BOOST = 5.0
IDENTIFIER_FUZZY_THRESHOLD = 0.82

SECTION_RE = re.compile(r"^##\s+(.+?)\s*$", re.MULTILINE)
STATUS_RE = re.compile(r"(?im)^Status:\s*(Active|Superseded)\s*$")
KEYWORDS_RE = re.compile(r"(?ims)^Keywords:\s*(.*?)(?=^###?\s|^Status:|^Superseded-By:|\Z)")
ASCII_TOKEN_RE = re.compile(r"[A-Za-z][A-Za-z0-9_.:/-]*")
CJK_RUN_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff]+")
FENCE_RE = re.compile(r"^[ \t]{0,3}(`{3,}|~{3,})")
LOW_INFORMATION_TOKENS = {"api", "app", "bug", "fix", "run", "view"}


@dataclass(frozen=True)
class MemorySection:
    title: str
    text: str
    status: str
    keywords: str


@dataclass(frozen=True)
class Match:
    section: MemorySection
    score: float
    reasons: tuple[str, ...] = ()


@dataclass(frozen=True)
class _IndexedSection:
    section: MemorySection
    terms: tuple[str, ...]
    term_counts: Counter[str]
    identifiers: frozenset[str]


def normalized(text: str) -> str:
    return unicodedata.normalize("NFKC", text).casefold()


def split_identifier(value: str) -> list[str]:
    value = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", value)
    return [part.casefold() for part in re.split(r"[^A-Za-z0-9]+", value) if len(part) >= 2]


def _cjk_terms(run: str) -> list[str]:
    if len(run) <= 1:
        return [run]
    terms: list[str] = []
    for size in (2, 3):
        if len(run) >= size:
            terms.extend(run[index : index + size] for index in range(len(run) - size + 1))
    return terms


def tokenize(text: str) -> list[str]:
    """Tokenize mixed coding text without loading any external segmenter."""
    result: list[str] = []
    for raw in ASCII_TOKEN_RE.findall(text):
        low = raw.casefold()
        if len(low) >= 2 and low not in LOW_INFORMATION_TOKENS:
            result.append(low)
        for part in split_identifier(raw):
            if part not in LOW_INFORMATION_TOKENS:
                result.append(part)
    for run in CJK_RUN_RE.findall(text):
        result.extend(_cjk_terms(run))
    return result


def heading_matches(content: str) -> list[re.Match[str]]:
    matches: list[re.Match[str]] = []
    offset = 0
    fence_char: str | None = None
    fence_size = 0
    for line in content.splitlines(keepends=True):
        fence = FENCE_RE.match(line)
        if fence:
            marker = fence.group(1)
            if fence_char is None:
                fence_char = marker[0]
                fence_size = len(marker)
            elif marker[0] == fence_char and len(marker) >= fence_size:
                fence_char = None
                fence_size = 0
        elif fence_char is None:
            heading = SECTION_RE.match(content, offset)
            if heading:
                matches.append(heading)
        offset += len(line)
    return matches


def identifiers(text: str) -> set[str]:
    return {
        value.casefold()
        for value in ASCII_TOKEN_RE.findall(text)
        if len(value) >= 3
        and value.casefold() not in LOW_INFORMATION_TOKENS
        and (any(char.isupper() for char in value) or any(char in "_./:" for char in value))
    }


def parse_sections(content: str) -> list[MemorySection]:
    headings = heading_matches(content)
    sections: list[MemorySection] = []
    for index, heading in enumerate(headings):
        end = headings[index + 1].start() if index + 1 < len(headings) else len(content)
        text = content[heading.start() : end].strip()
        status = STATUS_RE.search(text)
        keywords = KEYWORDS_RE.search(text)
        sections.append(
            MemorySection(
                title=heading.group(1).strip(),
                text=text,
                status=status.group(1).title() if status else "Active",
                keywords=keywords.group(1).strip() if keywords else "",
            )
        )
    return sections


def _index_section(section: MemorySection) -> _IndexedSection:
    # Title and Keywords stay higher-signal while BM25 handles corpus frequency/length.
    base_terms = tokenize(section.text)
    terms = (
        base_terms
        + tokenize(section.title) * TITLE_REPEAT
        + tokenize(section.keywords) * KEYWORD_REPEAT
    )
    return _IndexedSection(
        section=section,
        terms=tuple(terms),
        term_counts=Counter(terms),
        identifiers=frozenset(identifiers(section.text)),
    )


def _bm25_scores(query_terms: list[str], docs: list[_IndexedSection]) -> list[float]:
    if not query_terms or not docs:
        return [0.0] * len(docs)

    n_docs = len(docs)
    avg_doc_len = sum(len(doc.terms) for doc in docs) / n_docs
    if avg_doc_len <= 0:
        return [0.0] * len(docs)

    # AgentMemory also deduplicates query terms; repeated prompt boilerplate should not amplify score.
    unique_query_terms = tuple(dict.fromkeys(query_terms))
    document_frequency: Counter[str] = Counter()
    for doc in docs:
        for term in set(doc.term_counts):
            document_frequency[term] += 1

    scores = [0.0] * len(docs)
    for term in unique_query_terms:
        df = document_frequency.get(term, 0)
        if not df:
            continue
        idf = math.log((n_docs - df + 0.5) / (df + 0.5) + 1.0)
        for index, doc in enumerate(docs):
            tf = doc.term_counts.get(term, 0)
            if not tf:
                continue
            doc_len = len(doc.terms)
            numerator = tf * (BM25_K1 + 1.0)
            denominator = tf + BM25_K1 * (
                1.0 - BM25_B + BM25_B * (doc_len / avg_doc_len)
            )
            scores[index] += idf * (numerator / denominator)
    return scores


def _identifier_boost(
    query_ids: set[str],
    section_ids: frozenset[str],
) -> tuple[float, list[str]]:
    score = 0.0
    reasons: list[str] = []
    exact = sorted(query_ids & section_ids)
    if exact:
        score += IDENTIFIER_EXACT_BOOST * len(exact)
        reasons.append(f"identifier_exact:{','.join(exact[:3])}")

    remaining = query_ids - section_ids
    if remaining and section_ids:
        fuzzy_hits: list[str] = []
        for query_id in remaining:
            best = max(
                ((difflib.SequenceMatcher(None, query_id, candidate).ratio(), candidate)
                 for candidate in section_ids),
                default=(0.0, ""),
            )
            if best[0] >= IDENTIFIER_FUZZY_THRESHOLD:
                score += IDENTIFIER_FUZZY_BOOST
                fuzzy_hits.append(f"{query_id}~{best[1]}")
        if fuzzy_hits:
            reasons.append(f"identifier_fuzzy:{','.join(sorted(fuzzy_hits)[:3])}")
    return score, reasons


def search(
    query: str,
    content: str,
    include_superseded: bool = False,
    limit: int = CANDIDATE_LIMIT,
) -> list[Match]:
    """Return ranked candidates only. Injection count and context size belong to the budget layer."""
    sections = [
        section
        for section in parse_sections(content)
        if include_superseded or section.status != "Superseded"
    ]
    docs = [_index_section(section) for section in sections]
    query_terms = tokenize(query)
    query_ids = identifiers(query)
    bm25_scores = _bm25_scores(query_terms, docs)

    matches: list[Match] = []
    for doc, bm25_score in zip(docs, bm25_scores):
        identifier_score, identifier_reasons = _identifier_boost(query_ids, doc.identifiers)
        score = bm25_score + identifier_score
        if score < MIN_SCORE:
            continue
        reasons = []
        if bm25_score > 0:
            reasons.append(f"bm25:{bm25_score:.3f}")
        reasons.extend(identifier_reasons)
        matches.append(
            Match(
                section=doc.section,
                score=round(score, 3),
                reasons=tuple(reasons),
            )
        )

    return sorted(
        matches,
        key=lambda item: (-item.score, item.section.title.casefold()),
    )[: max(0, limit)]
