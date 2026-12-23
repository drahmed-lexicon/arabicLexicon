# -*- coding: utf-8 -*-
"""Unit tests for fast byte-offset indexed .jsonl + .idx.json offline packs."""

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
from arabicLexicon.providers import sqliteProvider as sp  # noqa: E402
from arabicLexicon.providers.packManager import PackManager, inspectPackFile  # noqa: E402


class TestIndexedJsonlPacks(unittest.TestCase):
	def setUp(self) -> None:
		self.tempDir = tempfile.TemporaryDirectory()

	def tearDown(self) -> None:
		self.tempDir.cleanup()

	def test_indexed_jsonl_seek_lookup_without_sqlite3(self) -> None:
		outSqlite = os.path.join(self.tempDir.name, "fast_lex.sqlite")
		entries = [
			{
				"headword": "شَغَفَ",
				"root": "ش غ ف",
				"definitions": ["أَصابَ شَغافَ القَلْبِ."],
			},
			{
				"headword": "ثَربَ",
				"root": "ث ر ب",
				"definitions": ["شَحْمٌ رَقيقٌ يَغْشى الكَرِشَ، وَقَدْ يُذْكَرُ مَعَ شَغَفَ."],
			},
			{
				"headword": "غَفَرَ",
				"root": "غ ف ر",
				"definitions": ["سَتَرَ الذَّنْبَ وَصَفَحَ عَنْهُ."],
			},
		]
		pack_builder.buildPackDatabase(
			outSqlite,
			{"pack_id": "fast_lex", "name_ar": "معجم سريع", "category": "تراثي"},
			entries,
			writeJsonCompanion=False,
			writeIndexedJsonl=True,
		)

		jsonlPath = os.path.splitext(outSqlite)[0] + ".jsonl"
		idxPath = os.path.splitext(outSqlite)[0] + ".idx.json"
		self.assertTrue(os.path.isfile(jsonlPath))
		self.assertTrue(os.path.isfile(idxPath))

		orig = sp.sqlite3
		sp.sqlite3 = None
		try:
			info = inspectPackFile(outSqlite)
			self.assertIsNotNone(info)
			assert info is not None
			prov = sp.SqliteProvider([outSqlite], packInfo=info)

			hits = prov.search("شغف", mode="entry")
			self.assertEqual(len(hits), 1)
			self.assertEqual(hits[0].headword, "شَغَفَ")

			yastaghfirun = prov.search("يستغفرون", mode="entry")
			self.assertEqual(len(yastaghfirun), 1)
			self.assertEqual(yastaghfirun[0].headword, "غَفَرَ")

			# Must NOT match 'ثرب' for 'خوارزمية'
			self.assertEqual(prov.search("خوارزمية", mode="entry"), [])
		finally:
			sp.sqlite3 = orig

		# PackManager delete removes .sqlite, .jsonl, and .idx.json
		pm = PackManager(
			userPacksDir=self.tempDir.name,
			bundledPacksDir=os.path.join(self.tempDir.name, "empty"),
			legacySampleDbPath=os.path.join(self.tempDir.name, "none.sqlite"),
		)
		self.assertTrue(pm.deletePack("fast_lex"))
		self.assertFalse(os.path.exists(outSqlite))
		self.assertFalse(os.path.exists(jsonlPath))
		self.assertFalse(os.path.exists(idxPath))


if __name__ == "__main__":
	unittest.main(verbosity=2)
