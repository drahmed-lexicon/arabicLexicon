# -*- coding: utf-8 -*-
"""Unit tests for the Arabic Lexicon Suite MVP (no NVDA runtime required)."""

from __future__ import annotations

import os
import sys
import tempfile
import unittest

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GLOBAL_PLUGINS_DIR = os.path.join(ROOT_DIR, "addon", "globalPlugins")
if GLOBAL_PLUGINS_DIR not in sys.path:
	sys.path.insert(0, GLOBAL_PLUGINS_DIR)

from arabicLexicon import normalizer, uiRenderer  # noqa: E402
from arabicLexicon.engine import LexiconEngine, getDefaultSampleDbPath  # noqa: E402
from arabicLexicon.providers.base import LexiconEntry  # noqa: E402
from arabicLexicon.providers.sqliteProvider import SqliteProvider  # noqa: E402


class _FakeOnlineProvider:
	"""Stub online provider for deterministic unit tests."""

	def __init__(self, entries: list[LexiconEntry] | None = None) -> None:
		self.calls = 0
		self._entries = entries or []

	def search(self, query: str, mode: str = "entry", limit: int = 20) -> list[LexiconEntry]:
		self.calls += 1
		return list(self._entries)


class TestNormalizer(unittest.TestCase):
	def test_strip_diacritics_and_tatweel(self) -> None:
		self.assertEqual(normalizer.stripDiacritics("شَـغَـفَ"), "شغف")
		self.assertEqual(normalizer.stripDiacritics("العِلْمُ"), "العلم")

	def test_normalize_arabic_variants(self) -> None:
		self.assertEqual(normalizer.normalizeArabic("إِسْلامٌ"), "اسلام")
		self.assertEqual(normalizer.normalizeArabic("أَكْتُبُ"), "اكتب")
		self.assertEqual(normalizer.normalizeArabic("آمال"), "امال")
		self.assertEqual(normalizer.normalizeArabic("مُوسَى"), "موسي")
		self.assertEqual(normalizer.normalizeArabic("مَدْرَسَةٌ"), "مدرسه")

	def test_extract_first_arabic_word(self) -> None:
		self.assertEqual(normalizer.extractFirstArabicWord('  (123) "شَغَفَ"، والعلم! '), "شَغَفَ")
		self.assertEqual(normalizer.extractFirstArabicWord("Hello 123 !"), "")

	def test_light_stemmer_candidates(self) -> None:
		self.assertIn("علم", normalizer.generateStemCandidates("والعلم"))
		self.assertIn("كتب", normalizer.generateStemCandidates("كاتب"))
		self.assertIn("كتب", normalizer.generateStemCandidates("مكتوب"))
		self.assertIn("غفر", normalizer.generateStemCandidates("غفور"))
		self.assertIn("كتب", normalizer.generateStemCandidates("الكتاب"))


class TestSqliteProvider(unittest.TestCase):
	@classmethod
	def setUpClass(cls) -> None:
		cls.dbPath = getDefaultSampleDbPath()
		if not os.path.isfile(cls.dbPath):
			raise unittest.SkipTest("sample_lexicon.sqlite has not been built yet.")
		cls.provider = SqliteProvider([cls.dbPath])

	def test_exact_entry_returns_both_lexicons(self) -> None:
		results = self.provider.search("شَغَفَ", mode="entry")
		sources = {entry.source for entry in results}
		self.assertIn("المعجم الوسيط", sources)
		self.assertIn("لسان العرب", sources)

	def test_normalized_and_stemmed_lookup(self) -> None:
		results = self.provider.search("والعلم", mode="entry")
		self.assertTrue(any(entry.headwordNormalized == "علم" for entry in results))

		participleResults = self.provider.search("مكتوب", mode="entry")
		self.assertTrue(any(entry.headwordNormalized == "كتب" for entry in participleResults))

	def test_root_mode_lookup(self) -> None:
		results = self.provider.search("غفر", mode="root")
		self.assertGreaterEqual(len(results), 2)
		self.assertTrue(all(entry.matchType == "root" for entry in results))

	def test_no_random_definition_body_matches(self) -> None:
		# "الهجائيه" only appears inside a definition body, never as headword_norm or root_norm.
		results = self.provider.search("الهجائيه", mode="entry")
		self.assertEqual(results, [])

	def test_missing_db_returns_empty(self) -> None:
		missing = SqliteProvider([os.path.join(ROOT_DIR, "nonexistent.sqlite")])
		self.assertEqual(missing.search("علم"), [])

	def test_json_fallback_when_sqlite3_unavailable(self) -> None:
		import arabicLexicon.providers.sqliteProvider as sp

		origSqlite3 = sp.sqlite3
		sp.sqlite3 = None
		try:
			results = self.provider.search("والعلم", mode="entry")
			self.assertTrue(any(entry.headwordNormalized == "علم" for entry in results))

			rootResults = self.provider.search("غفر", mode="root")
			self.assertGreaterEqual(len(rootResults), 2)
		finally:
			sp.sqlite3 = origSqlite3


class TestEngineAndCache(unittest.TestCase):
	def setUp(self) -> None:
		self.tempDir = tempfile.TemporaryDirectory()
		self.cachePath = os.path.join(self.tempDir.name, "cache.sqlite")
		self.dbPath = getDefaultSampleDbPath()

	def tearDown(self) -> None:
		self.tempDir.cleanup()

	def test_offline_lookup_and_cache_clear(self) -> None:
		fakeOnline = _FakeOnlineProvider()
		engine = LexiconEngine(
			sqliteDbPaths=[self.dbPath],
			cacheDbPath=self.cachePath,
			onlineProvider=fakeOnline,  # type: ignore[arg-type]
		)

		results = engine.lookup("علم", mode="entry", enableOffline=True, enableOnline=True, enableCache=True)
		self.assertGreaterEqual(len(results), 2)
		# Phase 2 queries enabled offline and online providers in parallel.
		self.assertEqual(fakeOnline.calls, 1)

		cachedResults = engine.lookup("علم", mode="entry", enableOffline=False, enableOnline=True, enableCache=False)
		self.assertEqual(cachedResults, [])
		self.assertEqual(fakeOnline.calls, 2)

		self.assertTrue(engine.clearCache())

	def test_online_fallback_when_offline_empty(self) -> None:
		onlineEntry = LexiconEntry(
			source="ويكاموس العربي (أونلاين)",
			headword="حاسوب",
			headwordNormalized="حاسوب",
			meanings=["آلة إلكترونية لمعالجة البيانات."],
			provider="online",
			matchType="online",
		)
		fakeOnline = _FakeOnlineProvider([onlineEntry])
		engine = LexiconEngine(
			sqliteDbPaths=[],
			cacheDbPath=self.cachePath,
			onlineProvider=fakeOnline,  # type: ignore[arg-type]
		)

		first = engine.lookup("حاسوب", enableOffline=True, enableOnline=True, enableCache=True)
		self.assertEqual(len(first), 1)
		self.assertEqual(fakeOnline.calls, 1)

		# Second call should come directly from cache without hitting online provider.
		second = engine.lookup("حاسوب", enableOffline=True, enableOnline=True, enableCache=True)
		self.assertEqual(len(second), 1)
		self.assertEqual(fakeOnline.calls, 1)

	def test_json_cache_fallback_when_sqlite3_unavailable(self) -> None:
		import arabicLexicon.engine as eng
		import arabicLexicon.providers.sqliteProvider as sp

		origEngSqlite3 = eng.sqlite3
		origSpSqlite3 = sp.sqlite3
		eng.sqlite3 = None
		sp.sqlite3 = None
		try:
			fakeOnline = _FakeOnlineProvider()
			engine = LexiconEngine(
				sqliteDbPaths=[self.dbPath],
				cacheDbPath=self.cachePath,
				onlineProvider=fakeOnline,  # type: ignore[arg-type]
			)
			results = engine.lookup("علم", enableOffline=True, enableOnline=True, enableCache=True)
			self.assertGreaterEqual(len(results), 2)
			self.assertTrue(os.path.isfile(engine.cacheJsonPath))
			self.assertTrue(engine.clearCache())
			self.assertFalse(os.path.isfile(engine.cacheJsonPath))
		finally:
			eng.sqlite3 = origEngSqlite3
			sp.sqlite3 = origSpSqlite3


class TestUiRenderer(unittest.TestCase):
	def setUp(self) -> None:
		self.sampleEntries = [
			LexiconEntry(
				source="المعجم الوسيط",
				headword="شَغَفَ",
				headwordNormalized="شغف",
				root="ش غ ف",
				pattern="فَعَلَ - فعل ثلاثي",
				meanings=["شَغَفَ الحُبُّ قَلْبَهُ: أَصابَ شَغافَهُ."],
				examples=["﴿قَدْ شَغَفَهَا حُبّاً﴾ [يوسف: 30]."],
				reference="المعجم الوسيط، مادة (شغف).",
			)
		]

	def test_semantic_rtl_html_structure(self) -> None:
		htmlOut = uiRenderer.renderEntriesHtml(self.sampleEntries, "شَغَفَ", mode="entry", diacriticsMode="full")
		self.assertIn('<div dir="rtl" lang="ar">', htmlOut)
		self.assertIn('<h1 id="dict-sqlite">المعجم الوسيط</h1>', htmlOut)
		self.assertIn("<h2>شَغَفَ | الجذر: ش غ ف | الوزن/التصنيف: فَعَلَ - فعل ثلاثي</h2>", htmlOut)
		self.assertIn("<h3>الدلالات والمعاني</h3>", htmlOut)
		self.assertIn("<h3>الشواهد والأمثلة</h3>", htmlOut)
		self.assertIn("<h3>التوثيق المرجعي</h3>", htmlOut)
		self.assertIn("<ul>", htmlOut)
		self.assertIn("<li>", htmlOut)

	def test_diacritics_modes(self) -> None:
		partialHtml = uiRenderer.renderEntriesHtml(self.sampleEntries, "شَغَفَ", diacriticsMode="partial")
		self.assertIn("شَغَفَ", partialHtml)
		self.assertIn("أصاب شغافه", partialHtml)

		noneHtml = uiRenderer.renderEntriesHtml(self.sampleEntries, "شَغَفَ", diacriticsMode="none")
		self.assertNotIn("شَغَفَ", noneHtml)
		self.assertIn("شغف", noneHtml)

	def test_quick_speech_truncation(self) -> None:
		longMeaning = "معنى طويل جداً " * 40
		entry = LexiconEntry(
			source="المعجم الوسيط",
			headword="عِلْمٌ",
			headwordNormalized="علم",
			root="ع ل م",
			meanings=[longMeaning],
		)
		spoken = uiRenderer.formatQuickSpeech([entry], maxChars=100, diacriticsMode="full")
		self.assertLessEqual(len(spoken), 100)
		self.assertTrue(spoken.endswith("…"))


if __name__ == "__main__":
	unittest.main(verbosity=2)
