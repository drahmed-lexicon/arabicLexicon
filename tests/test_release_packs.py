# -*- coding: utf-8 -*-
"""Verify release_packs/*.zip + catalog.json and sqlite3-free NVDA installation."""

from __future__ import annotations

import json
import os
import sys
import tempfile
import time
import unittest
from unittest.mock import patch
import zipfile

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GLOBAL_PLUGINS_DIR = os.path.join(ROOT_DIR, "addon", "globalPlugins")
RELEASE_DIR = os.path.join(ROOT_DIR, "release_packs")
if GLOBAL_PLUGINS_DIR not in sys.path:
	sys.path.insert(0, GLOBAL_PLUGINS_DIR)

from arabicLexicon.providers import packDownloader as pd  # noqa: E402
from arabicLexicon.providers import sqliteProvider as sp  # noqa: E402
from arabicLexicon.providers.packManager import inspectPackFile  # noqa: E402

EXPECTED_PACKS = (
	"lisan_alarab",
	"qamus_almuhit",
	"maqayis_allugha",
	"mujam_alwasit",
	"alsihah",
	"mujam_alghani",
)


class TestReleasePacks(unittest.TestCase):
	def test_all_six_zips_and_catalog_exist_and_sqlite_free(self) -> None:
		catalogPath = os.path.join(RELEASE_DIR, "catalog.json")
		self.assertTrue(os.path.isfile(catalogPath))
		with open(catalogPath, "r", encoding="utf-8") as fh:
			catalog = json.load(fh)

		items = pd.parseCatalogPayload(catalog, installedPackIds=set(), featuredOnly=True)
		self.assertEqual(len(items), 6)
		self.assertEqual({it.packId for it in items}, set(EXPECTED_PACKS))

		for packId in EXPECTED_PACKS:
			zipPath = os.path.join(RELEASE_DIR, f"{packId}.zip")
			self.assertTrue(os.path.isfile(zipPath), f"Missing {zipPath}")
			with zipfile.ZipFile(zipPath, "r") as zf:
				names = set(zf.namelist())
				self.assertEqual(
					names,
					{f"{packId}.jsonl", f"{packId}.idx.json"},
					f"Unexpected members in {zipPath}: {names}",
				)

	def test_nvda_sqlite_free_install_and_fast_lookup(self) -> None:
		catalogPath = os.path.join(RELEASE_DIR, "catalog.json")
		with open(catalogPath, "r", encoding="utf-8") as fh:
			catalog = json.load(fh)
		items = pd.parseCatalogPayload(catalog, installedPackIds=set(), featuredOnly=True)
		maqayis = next(it for it in items if it.packId == "maqayis_allugha")
		localZip = os.path.join(RELEASE_DIR, "maqayis_allugha.zip")

		def _fakeDownload(url, destPath, cancelEvent, onProgress=None, timeout=30.0):
			with open(localZip, "rb") as src, open(destPath, "wb") as dst:
				dst.write(src.read())
			if onProgress:
				onProgress(100)

		with tempfile.TemporaryDirectory() as tmpDir:
			origPdSqlite = pd.sqlite3
			origSpSqlite = sp.sqlite3
			pd.sqlite3 = None
			sp.sqlite3 = None
			try:
				with patch.object(pd, "_downloadWithProgress", side_effect=_fakeDownload):
					count = pd.downloadAndInstallPack(maqayis, tmpDir)
				self.assertEqual(count, 4669)

				idxPath = os.path.join(tmpDir, "maqayis_allugha.idx.json")
				info = inspectPackFile(idxPath)
				self.assertIsNotNone(info)
				assert info is not None
				prov = sp.SqliteProvider([idxPath], packInfo=info)

				# Warm up .idx.json once (matches NVDA runtime after first lookup).
				prov.search("علم", mode="entry", limit=3)

				t0 = time.perf_counter()
				hits = prov.search("شغف", mode="entry", limit=5)
				elapsedMs = (time.perf_counter() - t0) * 1000.0

				self.assertGreaterEqual(len(hits), 1)
				self.assertEqual(hits[0].source, "مقاييس اللغة")
				self.assertIn("غِلاف القلب", hits[0].shortSummary)
				self.assertLess(elapsedMs, 5.0, f"Lookup took too long: {elapsedMs:.2f} ms")
				print(f"\n[maqayis_allugha.zip] sqlite3-free lookup latency: {elapsedMs:.3f} ms")
			finally:
				pd.sqlite3 = origPdSqlite
				sp.sqlite3 = origSpSqlite


if __name__ == "__main__":
	unittest.main(verbosity=2)
