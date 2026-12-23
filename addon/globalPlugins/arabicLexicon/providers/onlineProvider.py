# -*- coding: utf-8 -*-
"""Flexible online lexicon provider using Python stdlib urllib.request."""

from __future__ import annotations

import json
import re
import urllib.error
import urllib.parse
import urllib.request

from ..normalizer import normalizeArabic, stripDiacritics
from .base import BaseProvider, LexiconEntry

DEFAULT_TIMEOUT_SECONDS = 6.0
DEFAULT_API_URL = "https://ar.wiktionary.org/w/api.php"


class OnlineProvider(BaseProvider):
	"""Queries an online Arabic dictionary endpoint with strict timeout and safe errors."""

	name = "online"

	def __init__(self, apiUrl: str = DEFAULT_API_URL, timeout: float = DEFAULT_TIMEOUT_SECONDS) -> None:
		self.apiUrl = apiUrl
		self.timeout = timeout

	def _buildUrl(self, word: str) -> str:
		params = urllib.parse.urlencode(
			{
				"action": "query",
				"format": "json",
				"prop": "extracts",
				"explaintext": "1",
				"redirects": "1",
				"titles": word,
			}
		)
		return f"{self.apiUrl}?{params}"

	def _parseExtractMeanings(self, extract: str) -> list[str]:
		lines: list[str] = []
		for rawLine in extract.splitlines():
			line = re.sub(r"\s+", " ", rawLine).strip()
			if not line or line.startswith("="):
				continue
			lines.append(line)
			if len(lines) >= 6:
				break
		return lines

	def search(self, query: str, mode: str = "entry", limit: int = 20) -> list[LexiconEntry]:
		if not query or not query.strip():
			return []

		lookupWord = stripDiacritics(query).strip()
		if not lookupWord:
			return []

		url = self._buildUrl(lookupWord)
		request = urllib.request.Request(
			url,
			headers={
				"User-Agent": "ArabicLexiconNVDA/0.1.0-mvp (https://nvaccess.org)",
				"Accept": "application/json",
			},
		)

		try:
			with urllib.request.urlopen(request, timeout=self.timeout) as response:
				charset = response.headers.get_content_charset() or "utf-8"
				payload = response.read().decode(charset, errors="replace")
		except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, OSError):
			return []

		try:
			data = json.loads(payload)
		except (json.JSONDecodeError, TypeError):
			return []

		pages = data.get("query", {}).get("pages", {})
		if not isinstance(pages, dict):
			return []

		entries: list[LexiconEntry] = []
		for pageId, page in pages.items():
			if str(pageId) == "-1" or not isinstance(page, dict):
				continue
			title = str(page.get("title") or lookupWord)
			extract = str(page.get("extract") or "").strip()
			if not extract:
				continue
			meanings = self._parseExtractMeanings(extract)
			if not meanings:
				continue

			entries.append(
				LexiconEntry(
					source="ويكاموس العربي (أونلاين)",
					headword=title,
					headwordNormalized=normalizeArabic(title),
					root="",
					pattern="بحث بالجذر" if mode == "root" else "مدخل إلكتروني",
					meanings=meanings,
					examples=[],
					reference=f"ويكاموس العربي - {title} ({self.apiUrl})",
					provider=self.name,
					matchType="root" if mode == "root" else "online",
				)
			)
			if len(entries) >= limit:
				break

		return entries
