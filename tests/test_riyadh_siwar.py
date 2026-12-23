# -*- coding: utf-8 -*-
"""Mock JSON unit tests for RiyadhProvider (Siwar v1 official external API)."""

from __future__ import annotations

import os
import sys
import unittest
from unittest.mock import patch
import urllib.error
import urllib.parse

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GLOBAL_PLUGINS_DIR = os.path.join(ROOT_DIR, "addon", "globalPlugins")
if GLOBAL_PLUGINS_DIR not in sys.path:
	sys.path.insert(0, GLOBAL_PLUGINS_DIR)

from arabicLexicon.providers.online import riyadhProvider as rp  # noqa: E402
from arabicLexicon.providers.online.riyadhProvider import RiyadhProvider  # noqa: E402


class TestRiyadhSiwarV1(unittest.TestCase):
	def test_lowercase_apikey_header_and_full_parsing(self) -> None:
		calls: list[tuple[str, dict[str, str] | None]] = []

		def _fakeFetchJson(url: str, headers: dict[str, str] | None = None, timeout: float = 6.0):
			calls.append((url, headers))
			if "/public/search" in url:
				return [
					{
						"lexiconName": "معجم الرياض للغة العربية المعاصرة",
						"lemma": "شَغَفٌ",
						"nonDiacriticsLemma": "شغف",
						"pos": "اسم",
						"root": "ش غ ف",
						"pattern": "فَعَلٌ",
						"senses": [
							{"definition": "حُبٌّ شَديدٌ يَبْلُغُ شَغافَ القَلْبِ."},
							"وَلَعٌ وتَعَلُّقٌ بالغٌ.",
						],
					}
				]
			if "/public/examples" in url:
				return [
					{
						"lemma": "شَغَفٌ",
						"lexiconName": "معجم الرياض للغة العربية المعاصرة",
						"examples": ["أَصابَهُ شَغَفٌ بِالمُطالَعَةِ وَالبَحْثِ."],
					}
				]
			if "/public/lexicons" in url:
				return [
					{
						"_id": "lex1",
						"name": "معجم الرياض للغة العربية المعاصرة",
						"totalEntriesCount": 120000,
					}
				]
			return []

		provider = RiyadhProvider(apiKey="DUMMY_TEST_KEY", timeout=6.0)
		with patch.object(rp, "fetchJson", side_effect=_fakeFetchJson):
			lexicons = provider.fetchPublicLexicons()
			self.assertEqual(len(lexicons), 1)

			entries = provider.search("شغف", mode="entry", limit=5)

		self.assertEqual(len(entries), 1)
		entry = entries[0]
		self.assertEqual(entry.source, "معجم الرياض للغة العربية المعاصرة")
		self.assertEqual(entry.headword, "شَغَفٌ")
		self.assertEqual(entry.headwordNormalized, "شغف")
		self.assertEqual(entry.root, "ش غ ف")
		self.assertEqual(entry.pattern, "اسم — فَعَلٌ")
		self.assertEqual(len(entry.meanings), 2)
		self.assertEqual(entry.shortSummary, "حُبٌّ شَديدٌ يَبْلُغُ شَغافَ القَلْبِ.")
		self.assertEqual(entry.examples, ["أَصابَهُ شَغَفٌ بِالمُطالَعَةِ وَالبَحْثِ."])
		self.assertEqual(
			entry.reference,
			"معجم الرياض للغة العربية المعاصرة، مدخل (شَغَفٌ)، جذر (ش غ ف)",
		)

		# Verify mandatory lowercase `apikey` and `Accept: application/json` on every call.
		self.assertGreaterEqual(len(calls), 3)
		for url, headers in calls:
			self.assertTrue(url.startswith("https://siwar.ksaa.gov.sa/api/v1/external/public/"))
			assert headers is not None
			self.assertIn("apikey", headers)
			self.assertEqual(headers["apikey"], "DUMMY_TEST_KEY")
			self.assertEqual(headers["Accept"], "application/json")

	def test_examples_failure_does_not_break_search(self) -> None:
		def _fakeFetchJson(url: str, headers: dict[str, str] | None = None, timeout: float = 6.0):
			if "/public/search" in url:
				return [
					{
						"lexiconName": "معجم الرياض للغة العربية المعاصرة",
						"lemma": "خُوارِزْمِيَّةٌ",
						"nonDiacriticsLemma": "خوارزمية",
						"pos": "اسم",
						"root": "",
						"pattern": "",
						"senses": [{"definition": "مجموعة من الخطوات الرياضية والمنطقية المتسلسلة."}],
					}
				]
			if "/public/examples" in url:
				raise TimeoutError("Examples endpoint timed out")
			return []

		provider = RiyadhProvider(apiKey="DUMMY_TEST_KEY")
		with patch.object(rp, "fetchJson", side_effect=_fakeFetchJson):
			entries = provider.search("خوارزمية", mode="detailed")

		self.assertEqual(len(entries), 1)
		self.assertEqual(entries[0].headword, "خُوارِزْمِيَّةٌ")
		self.assertEqual(entries[0].examples, [])

	def test_http_401_logs_warning_and_returns_empty(self) -> None:
		def _raise401(url: str, headers: dict[str, str] | None = None, timeout: float = 6.0):
			raise urllib.error.HTTPError(url, 401, "Unauthorized", hdrs=None, fp=None)  # type: ignore[arg-type]

		provider = RiyadhProvider(apiKey="INVALID_KEY")
		warnings: list[str] = []
		with patch.object(rp, "fetchJson", side_effect=_raise401), patch.object(
			rp, "logNetworkWarning", side_effect=warnings.append
		):
			entries = provider.search("شغف", mode="entry")

		self.assertEqual(entries, [])
		self.assertEqual(len(warnings), 1)
		self.assertIn("401", warnings[0])

	def test_root_mode_retries_with_extracted_root(self) -> None:
		queriedWords: list[str] = []

		def _fakeFetchJson(url: str, headers: dict[str, str] | None = None, timeout: float = 6.0):
			parsed = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
			q = parsed.get("query", [""])[0]
			if "/public/search" in url:
				queriedWords.append(q)
				if q == "غفر":
					return [
						{
							"lexiconName": "معجم الرياض للغة العربية المعاصرة",
							"lemma": "غَفَرَ",
							"nonDiacriticsLemma": "غفر",
							"pos": "فعل",
							"root": "غ ف ر",
							"pattern": "فَعَلَ",
							"senses": [{"definition": "سَتَرَ الذَّنْبَ وَصَفَحَ عَنْهُ."}],
						}
					]
				return []
			return []

		provider = RiyadhProvider(apiKey="DUMMY_TEST_KEY")
		with patch.object(rp, "fetchJson", side_effect=_fakeFetchJson):
			entries = provider.search("يستغفرون", mode="root")

		self.assertEqual(queriedWords, ["يستغفرون", "غفر"])
		self.assertEqual(len(entries), 1)
		self.assertEqual(entries[0].headword, "غَفَرَ")


if __name__ == "__main__":
	unittest.main(verbosity=2)
