# -*- coding: utf-8 -*-
"""Independent streaming search for Quranic, Hadith, poetic, and proverb citations.

Does NOT modify normal strict dictionary lookup (`S`, `D`, `R`).
Streams `.jsonl` pack files line by line in a background thread so memory stays
minimal and response stays fast (< 1.5 s).
"""

from __future__ import annotations

from dataclasses import dataclass
import html
import json
import os
import re
from typing import Iterable, Optional

from .normalizer import extractRoot, normalizeArabic, normalizeRoot, stripDiacritics
from .providers.packManager import PackInfo

CATEGORY_QURAN = "شواهد قرآنية"
CATEGORY_HADITH = "شواهد حديثية"
CATEGORY_POETRY = "شواهد شعرية"
CATEGORY_PROVERB = "أقوال وأمثال"

CATEGORY_ORDER: tuple[str, ...] = (
	CATEGORY_QURAN,
	CATEGORY_HADITH,
	CATEGORY_POETRY,
	CATEGORY_PROVERB,
)

_QURAN_MARKERS = (
	"﴿",
	"﴾",
	"قال الله تعالى",
	"قوله تعالى",
	"قوله عز وجل",
	"وفي التنزيل",
	"في القرآن",
)
_HADITH_MARKERS = (
	"وفي الحديث",
	"قال صلى الله عليه وسلم",
	"في حديث",
	"صلى الله عليه وسلم",
)
_POETRY_MARKERS = (
	"قال الشاعر",
	"أنشد",
	"قال الراجز",
	"قول الشاعر",
	"قال النابغة",
	"قال امرؤ القيس",
	"قال زهير",
	"قال لبيد",
	"قال جرير",
	"قال الفرزدق",
	"قال الأعشى",
	"قال أبو تمام",
	"قال المتنبي",
)
_PROVERB_MARKERS = (
	"وفي المثل",
	"يقال في المثل",
	"في أمثالهم",
	"في المثل",
)

_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!؟؛\n])\s+")


@dataclass
class CitationResult:
	"""Single classified citation extracted from a dictionary pack."""

	category: str
	snippet: str
	sourceName: str
	headword: str
	root: str = ""


def _classifySentence(sentence: str) -> Optional[str]:
	plain = stripDiacritics(sentence)
	# Preserve Quranic brackets check on raw sentence as well.
	if any(m in sentence for m in ("﴿", "﴾")) or any(m in plain for m in _QURAN_MARKERS):
		return CATEGORY_QURAN
	if any(m in plain for m in _HADITH_MARKERS):
		return CATEGORY_HADITH
	if any(m in plain for m in _POETRY_MARKERS):
		return CATEGORY_POETRY
	if any(m in plain for m in _PROVERB_MARKERS):
		return CATEGORY_PROVERB
	return None


def _matchesQuery(sentenceNorm: str, normQuery: str, queryRoot: str) -> bool:
	if not sentenceNorm:
		return False
	if normQuery and normQuery in sentenceNorm:
		return True
	if queryRoot and len(queryRoot) >= 3 and queryRoot in sentenceNorm:
		return True
	return False


def _trimSnippet(text: str, normQuery: str, maxLen: int = 320) -> str:
	compact = re.sub(r"\s+", " ", text).strip()
	if len(compact) <= maxLen:
		return compact
	plain = normalizeArabic(compact)
	pos = plain.find(normQuery) if normQuery else -1
	if pos == -1:
		return compact[: maxLen - 1].rstrip() + "…"
	start = max(0, pos - 90)
	end = min(len(compact), pos + maxLen - 90)
	prefix = "…" if start > 0 else ""
	suffix = "…" if end < len(compact) else ""
	return f"{prefix}{compact[start:end].strip()}{suffix}"


def _resolveJsonlPath(pack: PackInfo) -> str:
	if pack.path.lower().endswith(".idx.json"):
		base = pack.path[: -len(".idx.json")]
	else:
		base = os.path.splitext(pack.path)[0]
	return f"{base}.jsonl"


def searchCitations(
	query: str,
	packs: Iterable[PackInfo],
	maxResults: int = 40,
) -> list[CitationResult]:
	"""Stream `.jsonl` files of enabled packs and extract classified citations."""
	cleanQuery = (query or "").strip()
	normQuery = normalizeArabic(cleanQuery)
	if not normQuery:
		return []
	queryRoot = normalizeRoot(extractRoot(cleanQuery))

	results: list[CitationResult] = []
	seenSnippets: set[tuple[str, str]] = set()

	for pack in packs:
		if len(results) >= maxResults:
			break
		jsonlPath = _resolveJsonlPath(pack)
		if not os.path.isfile(jsonlPath):
			continue

		try:
			with open(jsonlPath, "r", encoding="utf-8") as fh:
				for rawLine in fh:
					if len(results) >= maxResults:
						break
					if not rawLine.strip():
						continue
					# Fast pre-filter before parsing JSON to stay under 1.5 s on full packs.
					lineNorm = normalizeArabic(rawLine)
					if normQuery not in lineNorm and (not queryRoot or queryRoot not in lineNorm):
						continue
					try:
						item = json.loads(rawLine)
					except (json.JSONDecodeError, TypeError):
						continue

					defs = item.get("definitions_json") or item.get("meanings") or []
					if not isinstance(defs, list):
						continue
					headword = str(item.get("headword") or "").strip()
					root = str(item.get("root") or "").strip()

					for block in defs:
						if len(results) >= maxResults:
							break
						blockText = str(block or "").strip()
						if not blockText:
							continue
						# Check sentence-level chunks first for crisp citation context.
						chunks = _SENTENCE_SPLIT_RE.split(blockText) if len(blockText) > 220 else [blockText]
						for chunk in chunks:
							chunk = chunk.strip()
							if len(chunk) < 12:
								continue
							category = _classifySentence(chunk)
							if not category:
								continue
							chunkNorm = normalizeArabic(chunk)
							if not _matchesQuery(chunkNorm, normQuery, queryRoot):
								continue
							snippet = _trimSnippet(chunk, normQuery)
							dedupeKey = (pack.nameAr, snippet[:80])
							if dedupeKey in seenSnippets:
								continue
							seenSnippets.add(dedupeKey)
							results.append(
								CitationResult(
									category=category,
									snippet=snippet,
									sourceName=pack.nameAr,
									headword=headword,
									root=root,
								)
							)
							if len(results) >= maxResults:
								break
		except OSError:
			continue

	# Sort consistently by category order.
	rank = {cat: idx for idx, cat in enumerate(CATEGORY_ORDER)}
	results.sort(key=lambda r: (rank.get(r.category, 99), r.sourceName, r.headword))
	return results


def renderCitationsHtml(query: str, results: list[CitationResult]) -> str:
	"""Render extracted citations as accessible RTL semantic HTML."""
	escapedQuery = html.escape(query.strip())
	lines = [
		'<div dir="rtl" lang="ar">',
		f"<p><strong>البحث في الشواهد عن:</strong> {escapedQuery} ({len(results)} شاهد)</p>",
	]
	if not results:
		lines.append("<p>لم يُعثر على شواهد قرآنية أو حديثية أو شعرية أو أمثال مطابقة في المعاجم المحلية.</p>")
		lines.append("</div>")
		return "\n".join(lines)

	grouped: dict[str, list[CitationResult]] = {}
	for res in results:
		grouped.setdefault(res.category, []).append(res)

	for category in CATEGORY_ORDER:
		items = grouped.get(category)
		if not items:
			continue
		lines.append(f"<h1>{html.escape(category)} ({len(items)})</h1>")
		for item in items:
			matter = item.root or item.headword
			heading = f"{item.sourceName} — مادة {matter}" if matter else item.sourceName
			lines.append(f"<h2>{html.escape(heading)}</h2>")
			lines.append(f"<p>{html.escape(item.snippet)}</p>")

	lines.append("</div>")
	return "\n".join(lines)
