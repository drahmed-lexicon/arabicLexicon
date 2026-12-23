# -*- coding: utf-8 -*-
"""Arabic Wikipedia REST Summary API provider for modern & technical terms."""

from __future__ import annotations

import re
import urllib.error
import urllib.parse

from ...normalizer import extractRoot, normalizeArabic, stripDiacritics
from ..base import BaseProvider, LexiconEntry
from .httpClient import fetchJson, logNetworkWarning

DEFAULT_TIMEOUT_SECONDS = 6.0
WIKIPEDIA_SUMMARY_BASE = "https://ar.wikipedia.org/api/rest_v1/page/summary/"
WIKIPEDIA_SEARCH_API = "https://ar.wikipedia.org/w/api.php"


class WikipediaProvider(BaseProvider):
	"""Queries Arabic Wikipedia REST Summary API as a contemporary terminology lexicon."""

	name = "wikipedia"
	providerId = "wikipedia"
	displayName = "ويكيبيديا العربية (مصطلح معاصر)"
	isOnline = True
	enabledByDefault = True

	def __init__(self, timeout: float = DEFAULT_TIMEOUT_SECONDS) -> None:
		self.timeout = timeout

	def _fetchSummary(self, title: str) -> dict | None:
		encoded = urllib.parse.quote(title)
		url = f"{WIKIPEDIA_SUMMARY_BASE}{encoded}"
		try:
			data = fetchJson(url, timeout=self.timeout)
			if isinstance(data, dict) and data.get("extract"):
				return data
		except urllib.error.HTTPError as exc:
			if exc.code != 404:
				logNetworkWarning(f"arabicLexicon WikipediaProvider HTTP {exc.code} for '{title}': {exc}")
		except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
			logNetworkWarning(f"arabicLexicon WikipediaProvider error for '{title}': {exc}")
		return None

	def _searchBestTitle(self, word: str) -> str:
		normQuery = normalizeArabic(word)
		params = urllib.parse.urlencode(
			{
				"action": "query",
				"format": "json",
				"list": "search",
				"srsearch": word,
				"srlimit": "3",
			}
		)
		try:
			data = fetchJson(f"{WIKIPEDIA_SEARCH_API}?{params}", timeout=self.timeout)
		except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, OSError, ValueError) as exc:
			logNetworkWarning(f"arabicLexicon WikipediaProvider search error for '{word}': {exc}")
			return ""

		if not isinstance(data, dict):
			return ""
		hits = data.get("query", {}).get("search", [])
		if not isinstance(hits, list):
			return ""

		for hit in hits:
			if not isinstance(hit, dict):
				continue
			title = str(hit.get("title") or "").strip()
			if normalizeArabic(title) == normQuery:
				return title
		for hit in hits:
			if not isinstance(hit, dict):
				continue
			title = str(hit.get("title") or "").strip()
			normTitle = normalizeArabic(title)
			if normQuery and (normQuery in normTitle or normTitle in normQuery):
				return title
		return ""

	def search(self, query: str, mode: str = "entry", limit: int = 20) -> list[LexiconEntry]:
		lookupWord = stripDiacritics(query or "").strip()
		if not lookupWord:
			return []

		summary = self._fetchSummary(lookupWord)
		if summary is None or summary.get("type") == "disambiguation":
			fallbackTitle = self._searchBestTitle(lookupWord)
			if fallbackTitle and fallbackTitle != lookupWord:
				fallbackSummary = self._fetchSummary(fallbackTitle)
				if fallbackSummary is not None:
					summary = fallbackSummary

		if not summary:
			return []

		extract = re.sub(r"\s+", " ", str(summary.get("extract") or "")).strip()
		if not extract:
			return []

		title = str(summary.get("title") or lookupWord).strip()
		desc = str(summary.get("description") or "").strip() or "مصطلح معاصر"
		pageUrl = (
			summary.get("content_urls", {}).get("desktop", {}).get("page")
			if isinstance(summary.get("content_urls"), dict)
			else ""
		) or f"https://ar.wikipedia.org/wiki/{urllib.parse.quote(title)}"

		shortSummary = extract[:240].rstrip() + ("…" if len(extract) > 240 else "")
		rootVal = extractRoot(title) if " " not in title and len(title) <= 12 else ""
		spacedRoot = " ".join(rootVal) if len(rootVal) in (3, 4) else ""

		return [
			LexiconEntry(
				source=self.displayName,
				headword=title,
				headwordNormalized=normalizeArabic(title),
				root=spacedRoot,
				pattern=desc,
				meanings=[extract],
				examples=[],
				reference=f"{self.displayName} — {pageUrl}",
				provider="online",
				matchType="root" if mode == "root" else "online",
				shortSummary=shortSummary,
				providerId=self.providerId,
			)
		][:limit]
