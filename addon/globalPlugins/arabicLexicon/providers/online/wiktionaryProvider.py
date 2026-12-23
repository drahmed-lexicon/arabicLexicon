# -*- coding: utf-8 -*-
"""Arabic Wiktionary (ar.wiktionary.org) official MediaWiki JSON API provider."""

from __future__ import annotations

import re
import urllib.error
import urllib.parse

from ...normalizer import extractRoot, normalizeArabic, stripDiacritics
from ..base import BaseProvider, LexiconEntry
from .httpClient import fetchJson, logNetworkWarning

DEFAULT_TIMEOUT_SECONDS = 6.0
WIKTIONARY_API_URL = "https://ar.wiktionary.org/w/api.php"
WIKTIONARY_WIKI_URL = "https://ar.wiktionary.org/wiki/"

_ARABIC_TEXT_RE = re.compile(r"[\u0621-\u064A]")
_ROOT_EXTRACT_RE = re.compile(r"الجذر\s*[:\-]?\s*\(?([\u0621-\u064A\s]{3,7})\)?")
_NON_ARABIC_HEADER_RE = re.compile(r"^==\s*([^=]+?)\s*==$")


class WiktionaryProvider(BaseProvider):
	"""Queries Arabic Wiktionary via official MediaWiki JSON API with search fallback."""

	name = "wiktionary"
	providerId = "wiktionary"
	displayName = "ويكاموس العربي"
	isOnline = True
	enabledByDefault = True

	def __init__(self, timeout: float = DEFAULT_TIMEOUT_SECONDS) -> None:
		self.timeout = timeout

	def _fetchExtracts(self, titles: list[str]) -> list[dict[str, str]]:
		if not titles:
			return []
		params = urllib.parse.urlencode(
			{
				"action": "query",
				"format": "json",
				"prop": "extracts",
				"explaintext": "1",
				"redirects": "1",
				"titles": "|".join(titles),
			}
		)
		data = fetchJson(f"{WIKTIONARY_API_URL}?{params}", timeout=self.timeout)
		if not isinstance(data, dict):
			return []
		pages = data.get("query", {}).get("pages", {})
		if not isinstance(pages, dict):
			return []

		out: list[dict[str, str]] = []
		for pageId, page in pages.items():
			if str(pageId) == "-1" or not isinstance(page, dict):
				continue
			title = str(page.get("title") or "").strip()
			extract = str(page.get("extract") or "").strip()
			if title and extract and _ARABIC_TEXT_RE.search(extract):
				out.append({"title": title, "extract": extract})
		return out

	def _searchMatchingTitles(self, word: str, mode: str) -> list[str]:
		normQuery = normalizeArabic(word)
		queryRoot = extractRoot(word)
		params = urllib.parse.urlencode(
			{
				"action": "query",
				"format": "json",
				"list": "search",
				"srsearch": word,
				"srlimit": "8",
			}
		)
		data = fetchJson(f"{WIKTIONARY_API_URL}?{params}", timeout=self.timeout)
		if not isinstance(data, dict):
			return []
		hits = data.get("query", {}).get("search", [])
		if not isinstance(hits, list):
			return []

		matched: list[str] = []
		for hit in hits:
			if not isinstance(hit, dict):
				continue
			title = str(hit.get("title") or "").strip()
			if not title or not _ARABIC_TEXT_RE.search(title):
				continue
			normTitle = normalizeArabic(title)
			if mode == "root":
				if queryRoot and extractRoot(title) == queryRoot:
					matched.append(title)
			else:
				if normTitle == normQuery:
					matched.append(title)
			if len(matched) >= 3:
				break
		return matched

	def _parseArabicMeanings(self, extract: str) -> tuple[str, list[str]]:
		"""Extract Arabic section lines and optional root mention from MediaWiki extract."""
		lines: list[str] = []
		foundRoot = ""
		inOtherLanguage = False

		for rawLine in extract.splitlines():
			line = re.sub(r"\s+", " ", rawLine).strip()
			if not line:
				continue

			headerMatch = _NON_ARABIC_HEADER_RE.match(line)
			if headerMatch:
				sectionName = headerMatch.group(1).strip()
				if "العربية" in sectionName or "عربي" in sectionName:
					inOtherLanguage = False
				elif not _ARABIC_TEXT_RE.search(sectionName):
					inOtherLanguage = True
				else:
					# Non-Arabic language section written in Arabic (e.g. "الإنجليزية", "الفارسية").
					if any(
						lang in sectionName
						for lang in ("الإنجليزية", "الفرنسية", "الفارسية", "الألمانية", "التركية", "الأردية")
					):
						inOtherLanguage = True
				continue

			if line.startswith("=") or inOtherLanguage:
				continue

			if not foundRoot:
				rMatch = _ROOT_EXTRACT_RE.search(line)
				if rMatch:
					foundRoot = re.sub(r"\s+", " ", rMatch.group(1)).strip()

			# Skip boilerplate pronunciation/transliteration lines if we already have meanings.
			if any(skip in line for skip in ("النطق:", "الوزن:", "المصدر:") ) and len(line) < 25:
				continue

			if _ARABIC_TEXT_RE.search(line) and len(line) >= 4:
				lines.append(line)
			if len(lines) >= 6:
				break

		return foundRoot, lines

	def search(self, query: str, mode: str = "entry", limit: int = 20) -> list[LexiconEntry]:
		lookupWord = stripDiacritics(query or "").strip()
		if not lookupWord:
			return []

		try:
			pages = self._fetchExtracts([lookupWord])
			if not pages:
				# Fallback to MediaWiki search to catch vocalized titles (e.g., شَغَفَ / شَغِفَ).
				candidateTitles = self._searchMatchingTitles(lookupWord, mode=mode)
				if candidateTitles:
					pages = self._fetchExtracts(candidateTitles)
		except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, OSError, ValueError) as exc:
			logNetworkWarning(f"arabicLexicon WiktionaryProvider error for '{lookupWord}': {exc}")
			return []

		entries: list[LexiconEntry] = []
		for page in pages:
			title = page["title"]
			foundRoot, meanings = self._parseArabicMeanings(page["extract"])
			if not meanings:
				continue
			rootValue = foundRoot or extractRoot(title)
			spacedRoot = " ".join(rootValue) if len(rootValue) in (3, 4) and " " not in rootValue else rootValue
			url = f"{WIKTIONARY_WIKI_URL}{urllib.parse.quote(title)}"
			entries.append(
				LexiconEntry(
					source=self.displayName,
					headword=title,
					headwordNormalized=normalizeArabic(title),
					root=spacedRoot,
					pattern="بحث بالجذر" if mode == "root" else "معجم ويكاموس (أونلاين)",
					meanings=meanings,
					examples=[],
					reference=f"{self.displayName}، مادة ({title}) — {url}",
					provider="online",
					matchType="root" if mode == "root" else "online",
					shortSummary=meanings[0],
					providerId=self.providerId,
				)
			)
			if len(entries) >= limit:
				break

		return entries
