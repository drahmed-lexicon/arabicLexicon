# -*- coding: utf-8 -*-
"""Unit tests for Arabic Lexicon Suite Phase 2 (0.2.0)."""

from __future__ import annotations

import csv
import json
import os
import sqlite3
import sys
import tempfile
import time
import unittest

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GLOBAL_PLUGINS_DIR = os.path.join(ROOT_DIR, "addon", "globalPlugins")
SCRIPTS_DIR = os.path.join(ROOT_DIR, "scripts")
for path in (GLOBAL_PLUGINS_DIR, SCRIPTS_DIR):
	if path not in sys.path:
		sys.path.insert(0, path)

import pack_builder  # noqa: E402
from arabicLexicon import uiRenderer  # noqa: E402
from arabicLexicon.engine import LexiconEngine, ONLINE_CACHE_TTL_SECONDS  # noqa: E402
from arabicLexicon.historyStore import HistoryStore  # noqa: E402
from arabicLexicon.providers.base import BaseProvider, LexiconEntry  # noqa: E402
from arabicLexicon.providers.packManager import PackManager, inspectPackFile  # noqa: E402
from arabicLexicon.providers.sqliteProvider import SqliteProvider  # noqa: E402


class _MockOnlineProvider(BaseProvider):
	def __init__(
		self,
		providerId: str,
		displayName: str,
		entries: list[LexiconEntry] | None = None,
		shouldRaise: bool = False,
	) -> None:
		self.providerId = providerId
		self.name = providerId
		self.displayName = displayName
		self.isOnline = True
		self._entries = entries or []
		self._shouldRaise = shouldRaise
		self.calls = 0

	def search(self, query: str, mode: str = "entry", limit: int = 20) -> list[LexiconEntry]:
		self.calls += 1
		if self._shouldRaise:
			raise RuntimeError("Simulated provider failure")
		return list(self._entries)


class TestPackBuilderAndManager(unittest.TestCase):
	def setUp(self) -> None:
		self.tempDir = tempfile.TemporaryDirectory()

	def tearDown(self) -> None:
		self.tempDir.cleanup()

	def test_build_4_sample_packs_schema_v2(self) -> None:
		packsDir = os.path.join(self.tempDir.name, "packs")
		counts = pack_builder.buildSamplePacks(targetDirs=[packsDir])
		self.assertEqual(
			set(counts.keys()),
			{"mujam_alwasit", "lisan_alarab", "maqayis_allugha", "qamus_almuhit"},
		)
		for packId, count in counts.items():
			self.assertEqual(count, 15)
			sqlitePath = os.path.join(packsDir, f"{packId}.sqlite")
			jsonPath = os.path.join(packsDir, f"{packId}.json")
			self.assertTrue(os.path.isfile(sqlitePath))
			self.assertTrue(os.path.isfile(jsonPath))

			info = inspectPackFile(sqlitePath)
			self.assertIsNotNone(info)
			assert info is not None
			self.assertEqual(info.packId, packId)
			self.assertEqual(info.entryCount, 15)

			prov = SqliteProvider([sqlitePath], packInfo=info)
			results = prov.search("شغف", mode="entry")
			self.assertEqual(len(results), 1)
			self.assertEqual(results[0].providerId, packId)
			self.assertEqual(results[0].source, info.nameAr)

	def test_convert_csv_and_jsonl_to_v2_pack(self) -> None:
		csvPath = os.path.join(self.tempDir.name, "mini.csv")
		with open(csvPath, "w", encoding="utf-8", newline="") as fh:
			writer = csv.DictWriter(fh, fieldnames=["headword", "root", "pattern", "meanings"])
			writer.writeheader()
			writer.writerow({"headword": "صَبَرَ", "root": "ص ب ر", "pattern": "فَعَلَ", "meanings": "حبس النفس على المكروه."})

		_csvMode, rawCsv = pack_builder.loadRawEntriesFromFile(csvPath)
		outSqlite = os.path.join(self.tempDir.name, "sabr.sqlite")
		count = pack_builder.buildPackDatabase(
			outSqlite,
			{"pack_id": "sabr_pack", "name_ar": "معجم الصبر", "category": "لغوي"},
			rawCsv,
		)
		self.assertEqual(count, 1)

		jsonlPath = os.path.join(self.tempDir.name, "mini.jsonl")
		with open(jsonlPath, "w", encoding="utf-8") as fh:
			fh.write(json.dumps({"headword": "شَكَرَ", "root": "ش ك ر", "meanings": ["أثنى على المنعم."]}, ensure_ascii=False) + "\n")
		_jsonlMode, rawJsonl = pack_builder.loadRawEntriesFromFile(jsonlPath)
		self.assertEqual(len(rawJsonl), 1)

		# Test PackManager import & delete lifecycle.
		userPacksDir = os.path.join(self.tempDir.name, "user_packs")
		pm = PackManager(
			userPacksDir=userPacksDir,
			bundledPacksDir=os.path.join(self.tempDir.name, "empty"),
			legacySampleDbPath=os.path.join(self.tempDir.name, "no_legacy.sqlite"),
		)
		imported = pm.importPack(outSqlite)
		self.assertEqual(imported.packId, "sabr_pack")
		self.assertEqual(len(pm.discoverPacks()), 1)
		self.assertTrue(pm.deletePack("sabr_pack"))
		self.assertEqual(len(pm.discoverPacks()), 0)


class TestParallelEnginePriorityAndTTL(unittest.TestCase):
	def setUp(self) -> None:
		self.tempDir = tempfile.TemporaryDirectory()
		self.packsDir = os.path.join(self.tempDir.name, "packs")
		pack_builder.buildSamplePacks(targetDirs=[self.packsDir])
		self.cachePath = os.path.join(self.tempDir.name, "cache.sqlite")
		self.pm = PackManager(userPacksDir=self.packsDir, bundledPacksDir=self.packsDir)

	def tearDown(self) -> None:
		self.tempDir.cleanup()

	def test_parallel_priority_and_fault_isolation(self) -> None:
		crashingOnline = _MockOnlineProvider("riyadh", "معجم الرياض", shouldRaise=True)
		workingOnline = _MockOnlineProvider(
			"almaany",
			"معجم المعاني",
			entries=[
				LexiconEntry(
					source="معجم المعاني",
					headword="شَغَفَ",
					headwordNormalized="شغف",
					root="ش غ ف",
					meanings=["أحبّ حباً بالغاً."],
					provider="online",
					providerId="almaany",
				)
			],
		)
		engine = LexiconEngine(
			packManager=self.pm,
			cacheDbPath=self.cachePath,
			onlineProviders=[crashingOnline, workingOnline],
		)

		customOrder = ["lisan_alarab", "almaany", "mujam_alwasit", "maqayis_allugha", "qamus_almuhit"]
		results = engine.lookup(
			"شغف",
			mode="entry",
			enableOffline=True,
			enableOnline=True,
			enableCache=True,
			providerOrder=customOrder,
		)
		# Crashing Riyadh provider did not stop the other 5 providers.
		self.assertEqual(len(results), 5)
		self.assertEqual(results[0].providerId, "lisan_alarab")
		self.assertEqual(results[1].providerId, "almaany")
		self.assertEqual(results[2].providerId, "mujam_alwasit")

		# Second lookup should hit cache for almaany without calling it again.
		self.assertEqual(workingOnline.calls, 1)
		results2 = engine.lookup(
			"شغف",
			mode="entry",
			enableOffline=True,
			enableOnline=True,
			enableCache=True,
			providerOrder=customOrder,
		)
		self.assertEqual(len(results2), 5)
		self.assertEqual(workingOnline.calls, 1)

		# Expire almaany cache timestamp beyond 14-day TTL and confirm refresh.
		conn = sqlite3.connect(self.cachePath)
		try:
			expiredTs = time.time() - (ONLINE_CACHE_TTL_SECONDS + 100)
			conn.execute(
				"UPDATE provider_cache SET updated_at = ? WHERE provider_id = 'almaany'",
				(expiredTs,),
			)
			conn.commit()
		finally:
			conn.close()

		engine.lookup(
			"شغف",
			mode="entry",
			enableOffline=False,
			enableOnline=True,
			enableCache=True,
			providerOrder=customOrder,
		)
		self.assertEqual(workingOnline.calls, 2)


class TestHistoryStoreAndComparativeRenderer(unittest.TestCase):
	def setUp(self) -> None:
		self.tempDir = tempfile.TemporaryDirectory()
		self.userDbPath = os.path.join(self.tempDir.name, "user_data.sqlite")

	def tearDown(self) -> None:
		self.tempDir.cleanup()

	def test_history_favorites_and_html_export(self) -> None:
		store = HistoryStore(dbPath=self.userDbPath)
		store.recordSearch("شغف", "entry", ["المعجم الوسيط", "لسان العرب"])
		store.recordSearch("علم", "root", ["مقاييس اللغة"])

		history = store.getHistory()
		self.assertEqual(len(history), 2)
		self.assertEqual(history[0].word, "علم")
		self.assertEqual(history[1].word, "شغف")

		self.assertTrue(store.addFavorite("شغف", root="ش غ ف", summary="أولع به حباً.", citation="الوسيط، مادة (ش غ ف)."))
		self.assertTrue(store.isFavorite("شغف"))
		self.assertEqual(len(store.getFavorites()), 1)

		exportPath = os.path.join(self.tempDir.name, "favs.html")
		store.exportFavoritesHtml(exportPath)
		with open(exportPath, "r", encoding="utf-8") as fh:
			exportedHtml = fh.read()
		self.assertIn('<html lang="ar" dir="rtl">', exportedHtml)
		self.assertIn("شغف", exportedHtml)
		self.assertIn("ش غ ف", exportedHtml)

		self.assertTrue(store.removeFavorite("شغف"))
		self.assertFalse(store.isFavorite("شغف"))
		self.assertTrue(store.clearHistory())
		self.assertEqual(store.getHistory(), [])

	def test_history_store_json_fallback_without_sqlite3(self) -> None:
		import arabicLexicon.historyStore as hs

		orig = hs.sqlite3
		hs.sqlite3 = None
		try:
			store = HistoryStore(dbPath=os.path.join(self.tempDir.name, "fallback.sqlite"))
			store.recordSearch("حكم", "entry", ["لسان العرب"])
			store.addFavorite("حكم", root="ح ك م", summary="قضى بالعدل.")
			self.assertEqual(len(store.getHistory()), 1)
			self.assertTrue(store.isFavorite("حكم"))
			self.assertTrue(os.path.isfile(store.jsonPath))
		finally:
			hs.sqlite3 = orig

	def test_format_citation_and_comparative_html(self) -> None:
		entries = [
			LexiconEntry(
				source="المعجم الوسيط",
				headword="شَغَفَ",
				headwordNormalized="شغف",
				root="ش غ ف",
				pattern="فَعَلَ",
				meanings=["أصاب شغاف قلبه."],
				reference="المعجم الوسيط، مادة (ش غ ف).",
				providerId="mujam_alwasit",
			),
			LexiconEntry(
				source="لسان العرب",
				headword="شَغَفَ",
				headwordNormalized="شغف",
				root="ش غ ف",
				pattern="فَعَلَ",
				meanings=["الشغاف غلاف القلب."],
				reference="لسان العرب، مادة (ش غ ف).",
				providerId="lisan_alarab",
			),
		]

		citation = uiRenderer.formatCitation(entries[0])
		self.assertIn("المعجم الوسيط، مادة (ش غ ف):", citation)
		self.assertIn("أصاب شغاف قلبه.", citation)

		htmlDoc = uiRenderer.renderEntriesHtml(entries, "شغف", mode="entry", diacriticsMode="full")
		self.assertIn('<nav aria-label="فهرس المعاجم">', htmlDoc)
		self.assertIn('href="#dict-mujam_alwasit"', htmlDoc)
		self.assertIn('href="#dict-lisan_alarab"', htmlDoc)
		self.assertIn("<table>", htmlDoc)
		self.assertIn('<thead><tr>', htmlDoc)
		self.assertIn('<th scope="col">المعجم</th>', htmlDoc)
		self.assertIn('<h1 id="dict-mujam_alwasit">المعجم الوسيط</h1>', htmlDoc)
		self.assertIn('<h1 id="dict-lisan_alarab">لسان العرب</h1>', htmlDoc)


if __name__ == "__main__":
	unittest.main(verbosity=2)
