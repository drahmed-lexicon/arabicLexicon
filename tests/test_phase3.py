# -*- coding: utf-8 -*-
"""Unit tests for Phase 3 (0.3.0): phonetics, citationSearch, and docxExporter."""

from __future__ import annotations

import os
import sys
import tempfile
import time
import unittest
import xml.etree.ElementTree as ET
import zipfile

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GLOBAL_PLUGINS_DIR = os.path.join(ROOT_DIR, "addon", "globalPlugins")
BUILT_DIR = os.path.join(ROOT_DIR, "built_packs")
if GLOBAL_PLUGINS_DIR not in sys.path:
	sys.path.insert(0, GLOBAL_PLUGINS_DIR)

from arabicLexicon import citationSearch, docxExporter, phonetics, uiRenderer  # noqa: E402
from arabicLexicon.historyStore import FavoriteRecord  # noqa: E402
from arabicLexicon.providers.base import LexiconEntry  # noqa: E402
from arabicLexicon.providers.packManager import inspectPackFile  # noqa: E402


class TestPhonetics(unittest.TestCase):
	def test_spell_with_diacritics_cases(self) -> None:
		s1 = phonetics.spellWithDiacritics("شُغِفَ")
		self.assertEqual(s1, "شين مضمومة، غين مكسورة، فاء مفتوحة")

		s2 = phonetics.spellWithDiacritics("مُحَرِّك")
		self.assertIn("راء مشددة مكسورة", s2)
		self.assertIn("ميم مضمومة", s2)
		self.assertIn("حاء مفتوحة", s2)

		s3 = phonetics.spellWithDiacritics("كِتَابٌ")
		self.assertIn("كاف مكسورة", s3)
		self.assertIn("باء تنوين ضم", s3)

		s4 = phonetics.spellWithDiacritics("بِرّ")
		self.assertEqual(s4, "باء مكسورة، راء مشددة")

		print("\n[PHONETICS] شُغِفَ =>", s1)
		print("[PHONETICS] مُحَرِّك =>", s2)
		print("[PHONETICS] كِتَابٌ =>", s3)
		print("[PHONETICS] بِرّ =>", s4)

	def test_renderer_includes_phonetic_line(self) -> None:
		entry = LexiconEntry(
			source="المعجم الوسيط",
			headword="شُغِفَ",
			headwordNormalized="شغف",
			root="ش غ ف",
			meanings=["أُولِعَ بِهِ."],
		)
		htmlOut = uiRenderer.renderEntriesHtml([entry], "شغف")
		self.assertIn("الضبط الحرفي:", htmlOut)
		self.assertIn("شين مضمومة، غين مكسورة، فاء مفتوحة", htmlOut)


class TestCitationSearch(unittest.TestCase):
	def test_citation_search_on_full_lisan_pack(self) -> None:
		lisanIdx = os.path.join(BUILT_DIR, "lisan_alarab.idx.json")
		if not os.path.isfile(lisanIdx):
			self.skipTest("Full lisan_alarab pack not found in built_packs/.")
		info = inspectPackFile(lisanIdx)
		assert info is not None

		t0 = time.perf_counter()
		results = citationSearch.searchCitations("شغف", [info], maxResults=40)
		elapsed = time.perf_counter() - t0

		self.assertLess(elapsed, 2.0, f"Citation search too slow: {elapsed:.2f}s")
		self.assertGreaterEqual(len(results), 1)
		htmlOut = citationSearch.renderCitationsHtml("شغف", results)
		self.assertIn('<div dir="rtl" lang="ar">', htmlOut)
		self.assertIn("<h1>", htmlOut)
		self.assertIn("<h2>", htmlOut)

		print(f"\n[CITATIONS] Found {len(results)} citations for 'شغف' in {elapsed*1000:.1f} ms:")
		for item in results[:3]:
			print(f"  - [{item.category}] {item.sourceName} ({item.headword}): {item.snippet[:160]}")


class TestDocxExporter(unittest.TestCase):
	def test_export_favorites_to_valid_rtl_docx(self) -> None:
		favs = [
			FavoriteRecord(
				word="شَغَفَ",
				wordNorm="شغف",
				root="ش غ ف",
				summary='أَصابَ شَغافَ القَلْبِ <مثال> & "شاهد".',
				citation="لسان العرب، ابن منظور، مادة (ش غ ف).",
				addedAt=1766400000.0,
			),
			FavoriteRecord(
				word="عِلْمٌ",
				wordNorm="علم",
				root="ع ل م",
				summary="إِدْراكُ الشَّيْءِ بِحَقيقَتِهِ.",
				citation="المعجم الوسيط، مادة (ع ل م).",
				addedAt=1766400100.0,
			),
		]
		with tempfile.TemporaryDirectory() as tmp:
			outPath = os.path.join(tmp, "معجمي_الشخصي.docx")
			count = docxExporter.exportFavoritesToDocx(favs, outPath)
			self.assertEqual(count, 2)
			self.assertTrue(os.path.isfile(outPath))

			with zipfile.ZipFile(outPath, "r") as zf:
				names = set(zf.namelist())
				required = {
					"[Content_Types].xml",
					"_rels/.rels",
					"word/_rels/document.xml.rels",
					"word/styles.xml",
					"word/document.xml",
				}
				self.assertTrue(required.issubset(names))
				docXml = zf.read("word/document.xml").decode("utf-8")

			# Parse strictly as well-formed XML (verifies escaping of <, >, &, ").
			root = ET.fromstring(docXml)
			self.assertIsNotNone(root)
			self.assertIn("<w:bidi/>", docXml)
			self.assertIn("<w:rtl/>", docXml)
			self.assertIn('w:val="Heading1"', docXml)
			self.assertIn("شَغَفَ", docXml)
			self.assertIn("عِلْمٌ", docXml)
			self.assertIn("لسان العرب", docXml)
			self.assertIn("&lt;مثال&gt;", docXml)


if __name__ == "__main__":
	unittest.main(verbosity=2)
