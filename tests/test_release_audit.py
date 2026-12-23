# -*- coding: utf-8 -*-
"""Release readiness, documentation, and security audit tests for v1.0.0."""

from __future__ import annotations

import os
import re
import unittest

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ADDON_DIR = os.path.join(ROOT_DIR, "addon")
MANIFEST_PATH = os.path.join(ROOT_DIR, "manifest.ini")
README_PATH = os.path.join(ROOT_DIR, "README.md")
INIT_PATH = os.path.join(ADDON_DIR, "globalPlugins", "arabicLexicon", "__init__.py")

ALL_14_KEYS = ("S", "D", "R", "F", "C", "V", "Q", "O", "Y", "B", "L", "P", "H", "Escape")


class TestReleaseAudit(unittest.TestCase):
	def test_manifest_v1_metadata(self) -> None:
		with open(MANIFEST_PATH, "r", encoding="utf-8") as fh:
			content = fh.read()
		self.assertIn("name = arabicLexicon", content)
		self.assertIn("version = 1.0.0", content)
		self.assertIn("Arabic Lexicon Suite (المعجم العربي الشامل)", content)
		self.assertIn("Dr. Ahmed Mohamed Abdel-Fattah", content)
		self.assertIn("minimumNVDAVersion = 2024.1", content)
		self.assertIn("lastTestedNVDAVersion = 2026.1", content)
		self.assertIn("docFileName = readme.html", content)

	def test_bilingual_docs_exist_and_document_all_keys(self) -> None:
		docSpecs = [
			(os.path.join(ADDON_DIR, "doc", "ar", "readme.html"), 'dir="rtl"', 'lang="ar"'),
			(os.path.join(ADDON_DIR, "doc", "en", "readme.html"), 'dir="ltr"', 'lang="en"'),
		]
		for docPath, dirAttr, langAttr in docSpecs:
			self.assertTrue(os.path.isfile(docPath), f"Missing {docPath}")
			with open(docPath, "r", encoding="utf-8") as fh:
				htmlText = fh.read()
			self.assertIn(dirAttr, htmlText)
			self.assertIn(langAttr, htmlText)
			self.assertIn("<h1>", htmlText)
			self.assertIn("<h2>", htmlText)
			self.assertIn("<h3>", htmlText)
			self.assertIn("<thead>", htmlText)
			self.assertIn('scope="col"', htmlText)
			for key in ALL_14_KEYS:
				self.assertIn(f"<kbd>{key}</kbd>", htmlText, f"Missing key {key} in {docPath}")

	def test_help_message_mentions_all_14_keys(self) -> None:
		with open(INIT_PATH, "r", encoding="utf-8") as fh:
			code = fh.read()
		match = re.search(r"def script_layerHelp\(.*?\n(?=\t\t@scriptHandler|\t\tdef )", code, re.S)
		self.assertIsNotNone(match)
		assert match is not None
		body = match.group(0)
		for key in ALL_14_KEYS:
			self.assertRegex(body, rf"\b{re.escape(key)}\b", f"Missing key {key} in script_layerHelp")

	def test_no_personal_paths_or_hardcoded_secrets(self) -> None:
		textExtensions = {".py", ".ini", ".html", ".md", ".txt", ".json"}
		scanFiles: list[str] = [MANIFEST_PATH, README_PATH]
		for dirPath, dirNames, fileNames in os.walk(ADDON_DIR):
			dirNames[:] = [d for d in dirNames if d != "__pycache__"]
			for fname in fileNames:
				if os.path.splitext(fname)[1].lower() in textExtensions:
					scanFiles.append(os.path.join(dirPath, fname))

		for filePath in scanFiles:
			with open(filePath, "r", encoding="utf-8", errors="replace") as fh:
				content = fh.read()
			low = content.lower()
			self.assertNotIn("c:\\users\\", low, f"Personal path found in {filePath}")
			self.assertNotIn("c:/users/", low, f"Personal path found in {filePath}")
			# Ensure no non-empty hardcoded API key assignment like riyadhApiKey = "abc123..."
			secretAssign = re.search(
				r'(?:riyadhApiKey|SIWAR_API_KEY|api_key)\s*[:=]\s*["\'][A-Za-z0-9_\-]{16,}["\']',
				content,
			)
			self.assertIsNone(secretAssign, f"Potential hardcoded API key in {filePath}")

	def test_github_repo_files_exist(self) -> None:
		for name in ("README.md", "CHANGELOG.md", "LICENSE", ".gitignore"):
			self.assertTrue(os.path.isfile(os.path.join(ROOT_DIR, name)), f"Missing {name}")


if __name__ == "__main__":
	unittest.main(verbosity=2)
