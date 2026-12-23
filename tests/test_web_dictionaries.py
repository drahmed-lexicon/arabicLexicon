# -*- coding: utf-8 -*-
"""Unit tests for v0.2.4 web dictionaries bridge, HTML footer, and cleaned provider list."""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
import urllib.parse

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GLOBAL_PLUGINS_DIR = os.path.join(ROOT_DIR, "addon", "globalPlugins")
if GLOBAL_PLUGINS_DIR not in sys.path:
	sys.path.insert(0, GLOBAL_PLUGINS_DIR)

from arabicLexicon import configSpec, uiRenderer, webDictionaries  # noqa: E402
from arabicLexicon.engine import LexiconEngine  # noqa: E402
from arabicLexicon.providers.base import LexiconEntry  # noqa: E402


class TestWebDictionaries(unittest.TestCase):
	def test_encoded_arabic_urls(self) -> None:
		encoded = urllib.parse.quote("شغف", safe="")
		self.assertEqual(
			webDictionaries.buildWebDictionaryUrl("almaany", "شَغَفَ"),
			f"https://www.almaany.com/ar/dict/ar-ar/{encoded}/",
		)
		self.assertEqual(
			webDictionaries.buildWebDictionaryUrl("doha", "شَغَفَ"),
			f"https://www.dohadictionary.org/dictionary/{encoded}",
		)
		self.assertEqual(
			webDictionaries.buildWebDictionaryUrl("riyadh_web", "شَغَفَ"),
			f"https://dictionary.ksaa.gov.sa/result/{encoded}",
		)
		self.assertEqual(
			webDictionaries.buildWebDictionaryUrl("sharjah", "شَغَفَ"),
			"https://almojam.org/",
		)

		links = webDictionaries.getAllWebDictionaryLinks("شغف")
		self.assertEqual(len(links), 4)
		self.assertEqual([item[0] for item in links], ["almaany", "doha", "riyadh_web", "sharjah"])

	def test_default_web_dictionary_config(self) -> None:
		self.assertIn("defaultWebDictionary", configSpec.CONFIG_SPEC)
		self.assertEqual(configSpec.DEFAULTS["defaultWebDictionary"], "ask")
		choices = webDictionaries.getWebDictionaryChoices()
		choiceIds = [code for code, _label in choices]
		self.assertEqual(choiceIds[0], "ask")
		self.assertIn("almaany", choiceIds)
		self.assertIn("doha", choiceIds)
		self.assertIn("riyadh_web", choiceIds)
		self.assertIn("sharjah", choiceIds)

	def test_html_footer_present_with_and_without_results(self) -> None:
		sample = [
			LexiconEntry(
				source="المعجم الوسيط",
				headword="شَغَفَ",
				headwordNormalized="شغف",
				root="ش غ ف",
				meanings=["أصاب شغاف قلبه."],
			)
		]
		for entries in (sample, []):
			htmlDoc = uiRenderer.renderEntriesHtml(entries, "شغف", mode="entry")
			self.assertIn("<h2>تابع البحث عن «شغف» في المتصفح</h2>", htmlDoc)
			self.assertIn("https://www.almaany.com/ar/dict/ar-ar/", htmlDoc)
			self.assertIn("https://www.dohadictionary.org/dictionary/", htmlDoc)
			self.assertIn("https://dictionary.ksaa.gov.sa/result/", htmlDoc)
			self.assertIn("https://almojam.org/", htmlDoc)

	def test_broken_providers_removed_from_engine(self) -> None:
		with tempfile.TemporaryDirectory() as tmp:
			engine = LexiconEngine(sqliteDbPaths=[], cacheDbPath=os.path.join(tmp, "cache.sqlite"))
			onlineIds = {p.providerId for p in engine.onlineProviders}
			self.assertEqual(onlineIds, {"wiktionary", "wikipedia", "riyadh"})
			self.assertNotIn("baheth", onlineIds)
			self.assertNotIn("almaany", onlineIds)
			self.assertNotIn("baheth", configSpec.DEFAULT_PROVIDER_ORDER)
			self.assertNotIn("almaany", configSpec.DEFAULT_PROVIDER_ORDER)


if __name__ == "__main__":
	unittest.main(verbosity=2)
