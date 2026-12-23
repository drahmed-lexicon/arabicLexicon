# -*- coding: utf-8 -*-
"""Unit tests for Word (.docx) and Shamela (.html/.txt/.db) import support."""

from __future__ import annotations

import io
import os
import sqlite3
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
import zipfile

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GLOBAL_PLUGINS_DIR = os.path.join(ROOT_DIR, "addon", "globalPlugins")
SCRIPTS_DIR = os.path.join(ROOT_DIR, "scripts")
for path in (GLOBAL_PLUGINS_DIR, SCRIPTS_DIR):
	if path not in sys.path:
		sys.path.insert(0, path)

import pack_builder  # noqa: E402
from arabicLexicon.providers.documentImporter import (  # noqa: E402
	cleanShamelaText,
	extractEntriesFromDocument,
)
from arabicLexicon.providers.packManager import inspectPackFile  # noqa: E402
from arabicLexicon.providers.sqliteProvider import SqliteProvider  # noqa: E402


def _createSyntheticDocx(docxPath: str, paragraphsXml: str) -> None:
	documentXml = (
		'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
		'<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
		f"<w:body>{paragraphsXml}</w:body></w:document>"
	)
	contentTypesXml = (
		'<?xml version="1.0" encoding="UTF-8"?>'
		'<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
		'<Default Extension="xml" ContentType="application/xml"/>'
		'<Override PartName="/word/document.xml" '
		'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
		"</Types>"
	)
	with zipfile.ZipFile(docxPath, "w", compression=zipfile.ZIP_DEFLATED) as zf:
		zf.writestr("[Content_Types].xml", contentTypesXml)
		zf.writestr("word/document.xml", documentXml.encode("utf-8"))


class TestWordAndShamelaImport(unittest.TestCase):
	def setUp(self) -> None:
		self.tempDir = tempfile.TemporaryDirectory()

	def tearDown(self) -> None:
		self.tempDir.cleanup()

	def test_clean_shamela_preserves_diacritics(self) -> None:
		dirty = "شَغَفَ الحُبُّ قَلْبَهُ (1/245) [ص: 120]\n_________\nأَي أَصابَ شَغافَهُ."
		cleaned = cleanShamelaText(dirty)
		self.assertNotIn("(1/245)", cleaned)
		self.assertNotIn("[ص: 120]", cleaned)
		self.assertNotIn("_____", cleaned)
		self.assertIn("شَغَفَ", cleaned)
		self.assertIn("شَغافَهُ.", cleaned)

	def test_docx_headings_to_v2_pack_and_search(self) -> None:
		docxPath = os.path.join(self.tempDir.name, "shamela_headings.docx")
		paras = (
			'<w:p><w:pPr><w:pStyle w:val="Heading1"/></w:pPr>'
			'<w:r><w:t>شَغَفَ</w:t></w:r></w:p>'
			'<w:p><w:r><w:t>شَغَفَ الحُبُّ قَلْبَهُ: أَصابَ شَغافَهُ (1/245).</w:t></w:r></w:p>'
			'<w:p><w:r><w:t>_________</w:t></w:r></w:p>'
			'<w:p><w:pPr><w:pStyle w:val="Heading1"/></w:pPr>'
			'<w:r><w:t>مادة (ع ل م)</w:t></w:r></w:p>'
			'<w:p><w:r><w:t>العِلْمُ نَقيضُ الجَهْلِ [ص: 88].</w:t></w:r></w:p>'
		)
		_createSyntheticDocx(docxPath, paras)

		outSqlite = os.path.join(self.tempDir.name, "docx_pack.sqlite")
		rc = pack_builder.main(
			[
				"--input",
				docxPath,
				"--output",
				outSqlite,
				"--pack-id",
				"docx_test",
				"--name-ar",
				"معجم الوورد التجريبي",
			]
		)
		self.assertEqual(rc, 0)
		self.assertTrue(os.path.isfile(outSqlite))
		self.assertTrue(os.path.isfile(os.path.splitext(outSqlite)[0] + ".json"))

		info = inspectPackFile(outSqlite)
		self.assertIsNotNone(info)
		assert info is not None
		self.assertEqual(info.entryCount, 2)

		provider = SqliteProvider([outSqlite], packInfo=info)
		hits = provider.search("شغف", mode="entry")
		self.assertEqual(len(hits), 1)
		self.assertEqual(hits[0].root, "ش غ ف")
		self.assertNotIn("(1/245)", hits[0].shortSummary)

		rootHits = provider.search("علم", mode="root")
		self.assertEqual(len(rootHits), 1)
		self.assertNotIn("[ص: 88]", rootHits[0].shortSummary)

	def test_docx_bold_auto_split(self) -> None:
		docxPath = os.path.join(self.tempDir.name, "bold_dict.docx")
		paras = (
			'<w:p><w:r><w:rPr><w:b/></w:rPr><w:t>غَفَرَ</w:t></w:r>'
			'<w:r><w:t>: سَتَرَ الذَّنْبَ وَصَفَحَ عَنْهُ.</w:t></w:r></w:p>'
			'<w:p><w:r><w:rPr><w:b/></w:rPr><w:t>عَقَلَ</w:t></w:r>'
			'<w:r><w:t>: أَدْرَكَ الشَّيْءَ وَفَهِمَهُ.</w:t></w:r></w:p>'
		)
		_createSyntheticDocx(docxPath, paras)

		mode, entries = extractEntriesFromDocument(docxPath, splitMode="auto", defaultSource="معجم")
		self.assertEqual(mode, "bold")
		self.assertEqual(len(entries), 2)
		self.assertEqual(entries[0]["headword"], "غَفَرَ")
		self.assertEqual(entries[1]["headword"], "عَقَلَ")

	def test_shamela_db_to_v2_pack_and_search(self) -> None:
		shamelaDb = os.path.join(self.tempDir.name, "shamela_book.db")
		conn = sqlite3.connect(shamelaDb)
		try:
			conn.execute("CREATE TABLE title (id INTEGER PRIMARY KEY, tit TEXT, page_id INTEGER)")
			conn.execute("CREATE TABLE page (id INTEGER PRIMARY KEY, content TEXT)")
			conn.execute("INSERT INTO title (tit, page_id) VALUES (?, ?)", ("مادة (ك ت ب)", 1))
			conn.execute("INSERT INTO title (tit, page_id) VALUES (?, ?)", ("مادة (ن ط ق)", 3))
			conn.execute("INSERT INTO page (id, content) VALUES (?, ?)", (1, "كَتَبَ الشَّيْءَ: خَطَّهُ بِالقَلَمِ (2/10)."))
			conn.execute("INSERT INTO page (id, content) VALUES (?, ?)", (2, "الكِتابُ: الصُّحُفُ المَجْموعَةُ [ص: 11]."))
			conn.execute("INSERT INTO page (id, content) VALUES (?, ?)", (3, "نَطَقَ الإِنْسانُ: تَكَلَّمَ بِصَوْتٍ وَحُروفٍ."))
			conn.commit()
		finally:
			conn.close()

		outSqlite = os.path.join(self.tempDir.name, "shamela_pack.sqlite")
		rc = pack_builder.main(
			[
				"--input",
				shamelaDb,
				"--output",
				outSqlite,
				"--pack-id",
				"shamela_test",
				"--name-ar",
				"معجم الشاملة التجريبي",
			]
		)
		self.assertEqual(rc, 0)
		info = inspectPackFile(outSqlite)
		self.assertIsNotNone(info)
		assert info is not None
		self.assertEqual(info.entryCount, 2)

		provider = SqliteProvider([outSqlite], packInfo=info)
		results = provider.search("كتب", mode="root")
		self.assertEqual(len(results), 1)
		self.assertEqual(len(results[0].meanings), 2)
		self.assertNotIn("(2/10)", results[0].meanings[0])
		self.assertNotIn("[ص: 11]", results[0].meanings[1])

	def test_txt_brackets_regex_and_html_import(self) -> None:
		txtPath = os.path.join(self.tempDir.name, "brackets.txt")
		with open(txtPath, "w", encoding="utf-8") as fh:
			fh.write("[حكم] قَضى وَفَصَلَ بِالعَدْلِ.\n«عدل» أَنْصَفَ وَساوى في الحُكْمِ.\n")

		mode, entries = extractEntriesFromDocument(txtPath, splitMode="auto", defaultSource="نص")
		self.assertEqual(mode, "brackets")
		self.assertEqual(len(entries), 2)

		# Custom regex mode.
		regexPath = os.path.join(self.tempDir.name, "custom.txt")
		with open(regexPath, "w", encoding="utf-8") as fh:
			fh.write("@@رحم\nرَقَّ لَهُ وَعَطَفَ عَلَيْهِ.\n@@بصر\nأَدْرَكَ الشَّيْءَ بِعَيْنِهِ.\n")
		rMode, rEntries = extractEntriesFromDocument(
			regexPath,
			splitMode="regex",
			entryRegex=r"^@@(?P<headword>[^\s]+)$",
			defaultSource="مخصص",
		)
		self.assertEqual(rMode, "regex")
		self.assertEqual(len(rEntries), 2)

		# HTML heading mode.
		htmlPath = os.path.join(self.tempDir.name, "sample.html")
		with open(htmlPath, "w", encoding="utf-8") as fh:
			fh.write(
				"<html><body>"
				"<h2>فَصُحَ</h2><p>سَلِمَ كَلامُهُ مِنَ اللَّحْنِ (1/5).</p>"
				"<h2>قَرَأَ</h2><p>تَتَبَّعَ الكَلِماتِ نُطْقاً أَوْ فَهْماً.</p>"
				"</body></html>"
			)
		hMode, hEntries = extractEntriesFromDocument(htmlPath, splitMode="auto", defaultSource="ويب")
		self.assertEqual(hMode, "headings")
		self.assertEqual(len(hEntries), 2)
		self.assertNotIn("(1/5)", hEntries[0]["short_summary"])

	def test_preview_mode_does_not_create_output_file(self) -> None:
		txtPath = os.path.join(self.tempDir.name, "preview.txt")
		outSqlite = os.path.join(self.tempDir.name, "should_not_exist.sqlite")
		with open(txtPath, "w", encoding="utf-8") as fh:
			fh.write("[سمع] أَدْرَكَ الصَّوْتَ بِأُذُنِهِ.\n[فصح] جادَ مَنْطِقُهُ.\n")

		buf = io.StringIO()
		with redirect_stdout(buf):
			rc = pack_builder.main(["--input", txtPath, "--preview", "10", "--output", outSqlite])
		self.assertEqual(rc, 0)
		self.assertFalse(os.path.exists(outSqlite))
		self.assertIn("سمع", buf.getvalue())
		self.assertIn("فصح", buf.getvalue())


if __name__ == "__main__":
	unittest.main(verbosity=2)
