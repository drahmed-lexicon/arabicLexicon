# -*- coding: utf-8 -*-
"""Comprehensive offline + live online diagnostics for arabicLexicon v0.2.2."""

from __future__ import annotations

import os
import sys
import tempfile
import unittest

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GLOBAL_PLUGINS_DIR = os.path.join(ROOT_DIR, "addon", "globalPlugins")
SCRIPTS_DIR = os.path.join(ROOT_DIR, "scripts")
for path in (GLOBAL_PLUGINS_DIR, SCRIPTS_DIR):
	if path not in sys.path:
		sys.path.insert(0, path)

import pack_builder  # noqa: E402
from arabicLexicon.engine import LexiconEngine  # noqa: E402
from arabicLexicon.normalizer import extractRoot  # noqa: E402
from arabicLexicon.providers.documentImporter import _cleanTaxonomyHeadword  # noqa: E402
from arabicLexicon.providers.online import (  # noqa: E402
	AlmaanyProvider,
	BahethProvider,
	RiyadhProvider,
	WikipediaProvider,
	WiktionaryProvider,
)
from arabicLexicon.providers.packManager import PackManager, inspectPackFile  # noqa: E402
from arabicLexicon.providers.sqliteProvider import SqliteProvider  # noqa: E402


class TestOfflineBugFixes(unittest.TestCase):
	def setUp(self) -> None:
		self.tempDir = tempfile.TemporaryDirectory()

	def tearDown(self) -> None:
		self.tempDir.cleanup()

	def test_isri_root_extraction_cases(self) -> None:
		expected = {
			"مكتبة": "كتب",
			"يستغفرون": "غفر",
			"استغفار": "غفر",
			"شغف": "شغف",
			"الشغف": "شغف",
			"شغوف": "شغف",
			"العلماء": "علم",
			"معلومات": "علم",
		}
		for word, expectedRoot in expected.items():
			with self.subTest(word=word):
				self.assertEqual(extractRoot(word), expectedRoot)

	def test_no_false_positive_tharb_for_shaghaf(self) -> None:
		"""Simulate a partial Lisan al-Arab pack containing 'ثرب' whose explanation mentions 'شغف'."""
		partialPath = os.path.join(self.tempDir.name, "partial_lisan.sqlite")
		pack_builder.buildPackDatabase(
			partialPath,
			{
				"pack_id": "partial_lisan",
				"name_ar": "لسان العرب (جزء ناقص)",
				"category": "تراثي",
				"order_type": "root",
			},
			[
				{
					"headword": "ثَربَ",
					"root": "ث ر ب",
					"short_summary": "الثرب: شحم رقيق يغشى الكرش، وقد يشبه به شغف القلب.",
					"definitions": ["الثرب: شحم رقيق يغشى الكرش، وقد يذكر مع شغف وشغاف القلب."],
				}
			],
		)
		info = inspectPackFile(partialPath)
		assert info is not None
		prov = SqliteProvider([partialPath], packInfo=info)

		self.assertEqual(prov.search("شغف", mode="entry"), [])
		self.assertEqual(prov.search("شغف", mode="root"), [])
		self.assertEqual(len(prov.search("ثرب", mode="entry")), 1)

	def test_user_and_bundled_packs_merged(self) -> None:
		userDir = os.path.join(self.tempDir.name, "user_packs")
		bundledDir = os.path.join(self.tempDir.name, "bundled_packs")
		pack_builder.buildSamplePacks(targetDirs=[bundledDir])

		customPath = os.path.join(self.tempDir.name, "custom.sqlite")
		pack_builder.buildPackDatabase(
			customPath,
			{"pack_id": "my_custom_pack", "name_ar": "معجمي الخاص", "category": "تراثي"},
			[{"headword": "صبر", "root": "ص ب ر", "definitions": ["حبس النفس على المكروه."]}],
		)

		pm = PackManager(userPacksDir=userDir, bundledPacksDir=bundledDir)
		pm.importPack(customPath)
		discoveredIds = {p.packId for p in pm.discoverPacks()}
		self.assertIn("my_custom_pack", discoveredIds)
		for sampleId in ("mujam_alwasit", "lisan_alarab", "maqayis_allugha", "qamus_almuhit"):
			self.assertIn(sampleId, discoveredIds)

	def test_taxonomy_headword_cleaning(self) -> None:
		self.assertEqual(_cleanTaxonomyHeadword("فصل الشين: شَغَفَ"), "شَغَفَ")
		self.assertEqual(_cleanTaxonomyHeadword("باب الباء - كَتَبَ"), "كَتَبَ")
		self.assertEqual(_cleanTaxonomyHeadword("حرف الكاف: كِتَابٌ"), "كِتَابٌ")
		self.assertEqual(_cleanTaxonomyHeadword("فصل الشين"), "")
		self.assertEqual(_cleanTaxonomyHeadword("باب الباء"), "")
		self.assertEqual(_cleanTaxonomyHeadword("حرف الكاف"), "")

	def test_bundled_packs_find_maktaba_yastaghfirun_shaghaf(self) -> None:
		bundledDir = os.path.join(
			ROOT_DIR, "addon", "globalPlugins", "arabicLexicon", "data", "packs"
		)
		pm = PackManager(userPacksDir=os.path.join(self.tempDir.name, "empty"), bundledPacksDir=bundledDir)
		engine = LexiconEngine(packManager=pm, cacheDbPath=os.path.join(self.tempDir.name, "cache.sqlite"))

		maktabaRoot = engine.lookup("مكتبة", mode="root", enableOffline=True, enableOnline=False, enableCache=False)
		self.assertTrue(any(e.headwordNormalized == "كتب" for e in maktabaRoot))

		maktabaEntry = engine.lookup("مكتبة", mode="entry", enableOffline=True, enableOnline=False, enableCache=False)
		self.assertTrue(any(e.headwordNormalized == "كتب" for e in maktabaEntry))

		yastaghfirun = engine.lookup("يستغفرون", mode="entry", enableOffline=True, enableOnline=False, enableCache=False)
		self.assertTrue(any(e.headwordNormalized == "غفر" for e in yastaghfirun))

		shaghaf = engine.lookup("شغف", mode="entry", enableOffline=True, enableOnline=False, enableCache=False)
		self.assertTrue(any(e.headwordNormalized == "شغف" for e in shaghaf))


class TestLiveOnlineProviders(unittest.TestCase):
	def test_live_provider_report_and_engine_online_lookup(self) -> None:
		providers = [
			WiktionaryProvider(timeout=8.0),
			WikipediaProvider(timeout=8.0),
			RiyadhProvider(timeout=8.0),
			AlmaanyProvider(timeout=8.0),
			BahethProvider(timeout=8.0),
		]
		words = ["خوارزمية", "حوكمة", "شغف"]

		print("\n=== LIVE ONLINE PROVIDER DIAGNOSTICS ===")
		for prov in providers:
			statusParts = []
			for word in words:
				res = prov.search(word, mode="entry", limit=3)
				if res:
					snippet = (res[0].shortSummary or "")[:140]
					statusParts.append(f"{word}: OK ({len(res)}) -> {snippet}")
				else:
					statusParts.append(f"{word}: EMPTY/ERR")
			defaultFlag = "ON" if prov.enabledByDefault else "OFF"
			print(f"[{prov.providerId} | default={defaultFlag}]")
			for line in statusParts:
				print(f"  - {line}")

		with tempfile.TemporaryDirectory() as tmp:
			engine = LexiconEngine(
				sqliteDbPaths=[],
				cacheDbPath=os.path.join(tmp, "live_cache.sqlite"),
			)
			for word in words:
				entries = engine.lookup(
					word,
					mode="entry",
					enableOffline=False,
					enableOnline=True,
					enableCache=False,
				)
				print(f"\n[ENGINE ONLINE] {word}: {len(entries)} entries")
				for e in entries:
					print(f"  * {e.providerId} ({e.headword}): {e.shortSummary[:220]}")
				self.assertGreaterEqual(len(entries), 1, f"Expected live online definition for '{word}'")


if __name__ == "__main__":
	unittest.main(verbosity=2)
