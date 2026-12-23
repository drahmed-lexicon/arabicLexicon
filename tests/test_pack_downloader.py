# -*- coding: utf-8 -*-
"""Unit tests for v0.2.6 packDownloader, atomic install, Al-Ghani summary, and sample hiding."""

from __future__ import annotations

import json
import os
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch
import zipfile

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GLOBAL_PLUGINS_DIR = os.path.join(ROOT_DIR, "addon", "globalPlugins")
SCRIPTS_DIR = os.path.join(ROOT_DIR, "scripts")
for path in (GLOBAL_PLUGINS_DIR, SCRIPTS_DIR):
	if path not in sys.path:
		sys.path.insert(0, path)

import pack_builder  # noqa: E402
from arabicLexicon.providers import packDownloader as pd  # noqa: E402
from arabicLexicon.providers.packManager import PackManager  # noqa: E402


class TestPackDownloader(unittest.TestCase):
	def setUp(self) -> None:
		self.tempDir = tempfile.TemporaryDirectory()

	def tearDown(self) -> None:
		self.tempDir.cleanup()

	def test_parse_catalog_and_installed_status(self) -> None:
		mockCatalog = {
			"dicts": [
				{
					"id": "lisanularab",
					"title": "لسان العرب",
					"author": "ابن منظور",
					"entries_count": 9393,
					"compressed_size_bytes": 11282677,
					"download_url": "https://example.com/lisanularab.db.gz",
				},
				{
					"id": "mujam_ghani",
					"title": "معجم الغني",
					"author": "عبد الغني أبو العزم",
					"entries_count": 29810,
					"compressed_size_bytes": 3659530,
					"download_url": "https://example.com/mujam_ghani.zip",
				},
				{
					"id": "unrelated_dict",
					"title": "معجم غير مميز",
					"download_url": "https://example.com/other.db.gz",
				},
			]
		}
		items = pd.parseCatalogPayload(mockCatalog, installedPackIds={"lisan_alarab"}, featuredOnly=True)
		self.assertEqual(len(items), 2)
		self.assertEqual(items[0].packId, "lisan_alarab")
		self.assertTrue(items[0].installed)
		self.assertEqual(items[0].formatHint, "db.gz")
		self.assertEqual(items[1].packId, "mujam_alghani")
		self.assertFalse(items[1].installed)
		self.assertEqual(items[1].formatHint, "zip")

	def test_ghani_clean_short_summary(self) -> None:
		defs = [
			"[ش غ ف].",
			"(فعل: ثلاثي لازم، متعد بحرف).",
			"شَغِفَ بِهِ: أَحَبَّهُ، وَأُولِعَ بِهِ حُبّاً شَديداً.",
		]
		summary = pd.makeCleanShortSummary(defs)
		self.assertFalse(summary.startswith("["))
		self.assertNotIn("[ش غ ف]", summary)
		self.assertNotIn("فعل:", summary)
		self.assertIn("أَحَبَّهُ", summary)

		# Single-line Al-Ghani variant:
		single = ["[ش غ ف]. (فعل: مَبْنِيٌّ لِلْمَجْهُولِ). \"شُغِفَ بِهِ\": أَحَبَّهُ، أُولِعَ بِهِ."]
		summary2 = pd.makeCleanShortSummary(single)
		self.assertFalse(summary2.startswith("["))
		self.assertIn("شُغِفَ بِهِ", summary2)

	def test_atomic_zip_install_and_safe_cancel(self) -> None:
		userPacksDir = os.path.join(self.tempDir.name, "user_packs")
		os.makedirs(userPacksDir, exist_ok=True)

		# Create a valid prebuilt .zip pack containing .jsonl + .idx.json
		zipPath = os.path.join(self.tempDir.name, "fake_pack.zip")
		sampleObj = {
			"headword": "شَغَفَ",
			"headword_norm": "شغف",
			"root": "ش غ ف",
			"root_norm": "شغف",
			"short_summary": "أصاب شغاف قلبه.",
			"definitions_json": ["أصاب شغاف قلبه."],
			"examples_json": [],
			"citation": "معجم اختبار.",
		}
		lineBytes = (json.dumps(sampleObj, ensure_ascii=False) + "\n").encode("utf-8")
		idxObj = {
			"metadata": {
				"pack_id": "mujam_test_zip",
				"name_ar": "معجم ZIP",
				"name_en": "ZIP Lexicon",
				"author": "اختبار",
				"category": "تراثي",
				"order_type": "root",
				"version": "1.0.0",
				"entry_count": "1",
			},
			"headword_index": {"شغف": [0]},
			"root_index": {"شغف": [0]},
		}
		with zipfile.ZipFile(zipPath, "w", compression=zipfile.ZIP_DEFLATED) as zf:
			zf.writestr("mujam_test_zip.jsonl", lineBytes)
			zf.writestr("mujam_test_zip.idx.json", json.dumps(idxObj, ensure_ascii=False).encode("utf-8"))

		item = pd.CatalogItem(
			catalogId="fake",
			packId="mujam_test_zip",
			nameAr="معجم ZIP",
			nameEn="ZIP Lexicon",
			author="اختبار",
			category="تراثي",
			orderType="root",
			entriesCount=1,
			sizeBytes=os.path.getsize(zipPath),
			downloadUrl="https://example.com/mujam_test_zip.zip",
			formatHint="zip",
		)

		def _fakeDownload(url, destPath, cancelEvent, onProgress=None, timeout=30.0):
			if cancelEvent.is_set():
				raise pd.DownloadCancelledError("cancelled")
			with open(zipPath, "rb") as src, open(destPath, "wb") as dst:
				dst.write(src.read())
			if onProgress:
				onProgress(100)

		# 1. Verify cancel leaves zero files in userPacksDir
		cancelEv = threading.Event()
		cancelEv.set()
		with patch.object(pd, "_downloadWithProgress", side_effect=_fakeDownload):
			with self.assertRaises(pd.DownloadCancelledError):
				pd.downloadAndInstallPack(item, userPacksDir, cancelEvent=cancelEv)
		self.assertEqual(os.listdir(userPacksDir), [])

		# 2. Verify successful atomic install works even when sqlite3 is None
		origSqlite = pd.sqlite3
		pd.sqlite3 = None
		try:
			with patch.object(pd, "_downloadWithProgress", side_effect=_fakeDownload):
				count = pd.downloadAndInstallPack(item, userPacksDir)
			self.assertEqual(count, 1)
			files = set(os.listdir(userPacksDir))
			self.assertIn("mujam_test_zip.jsonl", files)
			self.assertIn("mujam_test_zip.idx.json", files)
			self.assertFalse(any(f.endswith(".tmp") for f in files))
		finally:
			pd.sqlite3 = origSqlite

	def test_sqlite_missing_gives_clear_arabic_error_for_raw_db_gz(self) -> None:
		item = pd.CatalogItem(
			catalogId="lisanularab",
			packId="lisan_alarab",
			nameAr="لسان العرب",
			nameEn="Lisan Al-Arab",
			author="ابن منظور",
			category="تراثي",
			orderType="root",
			entriesCount=9392,
			sizeBytes=10_000_000,
			downloadUrl="https://example.com/lisanularab.db.gz",
			formatHint="db.gz",
		)
		origSqlite = pd.sqlite3
		pd.sqlite3 = None
		try:
			with self.assertRaises(RuntimeError) as ctx:
				pd.downloadAndInstallPack(item, os.path.join(self.tempDir.name, "packs"))
			self.assertIn("sqlite3", str(ctx.exception))
			self.assertIn("fetch_open_dictionaries.py", str(ctx.exception))
		finally:
			pd.sqlite3 = origSqlite

	def test_full_pack_hides_bundled_sample_with_same_pack_id(self) -> None:
		userDir = os.path.join(self.tempDir.name, "user")
		bundledDir = os.path.join(self.tempDir.name, "bundled")
		pack_builder.buildSamplePacks(targetDirs=[bundledDir])

		# Install a "full" lisan_alarab in userDir with 1 custom entry count marker.
		fullPath = os.path.join(userDir, "lisan_alarab.sqlite")
		pack_builder.buildPackDatabase(
			fullPath,
			{
				"pack_id": "lisan_alarab",
				"name_ar": "لسان العرب الكامل",
				"category": "تراثي",
				"order_type": "root",
			},
			[
				{"headword": "شغف", "root": "ش غ ف", "definitions": ["معنى كامل."]},
				{"headword": "ثرب", "root": "ث ر ب", "definitions": ["معنى آخر."]},
			],
		)

		pm = PackManager(userPacksDir=userDir, bundledPacksDir=bundledDir)
		discovered = pm.discoverPacks()
		lisanPacks = [p for p in discovered if p.packId == "lisan_alarab"]
		self.assertEqual(len(lisanPacks), 1)
		self.assertFalse(lisanPacks[0].isBundled)
		self.assertEqual(lisanPacks[0].nameAr, "لسان العرب الكامل")


if __name__ == "__main__":
	unittest.main(verbosity=2)
