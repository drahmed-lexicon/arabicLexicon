# -*- coding: utf-8 -*-
"""Configuration specification and helpers for the Arabic Lexicon NVDA add-on."""

from __future__ import annotations

import json
from typing import Any

SECTION_NAME = "arabicLexicon"

DEFAULT_PROVIDER_ORDER: list[str] = [
	"mujam_alwasit",
	"lisan_alarab",
	"maqayis_allugha",
	"qamus_almuhit",
	"wiktionary",
	"wikipedia",
	"riyadh",
]

CONFIG_SPEC: dict[str, str] = {
	"enableOffline": "boolean(default=True)",
	"enableOnline": "boolean(default=True)",
	"diacriticsMode": "string(default='full')",
	"enableSounds": "boolean(default=True)",
	"enableCache": "boolean(default=True)",
	"quickSpeechMaxChars": "integer(default=280, min=80, max=1000)",
	"enabledProviders": "string(default='')",
	"providerOrder": "string(default='')",
	"riyadhApiKey": "string(default='')",
	"defaultWebDictionary": "string(default='ask')",
	"packsCatalogUrl": "string(default='https://github.com/drahmed-lexicon/arabicLexicon/releases/download/packs-v1/catalog.json')",
}

VALID_DIACRITICS_MODES = ("full", "partial", "none")

DEFAULTS: dict[str, Any] = {
	"enableOffline": True,
	"enableOnline": True,
	"diacriticsMode": "full",
	"enableSounds": True,
	"enableCache": True,
	"quickSpeechMaxChars": 280,
	"enabledProviders": "",
	"providerOrder": "",
	"riyadhApiKey": "",
	"defaultWebDictionary": "ask",
	"packsCatalogUrl": "https://github.com/drahmed-lexicon/arabicLexicon/releases/download/packs-v1/catalog.json",
}


def registerConfigSpec() -> None:
	"""Register the add-on configuration schema inside NVDA's config.conf.spec."""
	try:
		import config  # type: ignore[import-not-found]
	except ImportError:
		return

	if SECTION_NAME not in config.conf.spec:
		config.conf.spec[SECTION_NAME] = dict(CONFIG_SPEC)
	else:
		for key, spec in CONFIG_SPEC.items():
			config.conf.spec[SECTION_NAME].setdefault(key, spec)


def getSetting(key: str, fallback: Any = None) -> Any:
	"""Read a setting from NVDA config, falling back safely outside NVDA."""
	defaultValue = DEFAULTS.get(key) if fallback is None else fallback
	try:
		import config  # type: ignore[import-not-found]

		if SECTION_NAME not in config.conf.spec:
			registerConfigSpec()
		return config.conf[SECTION_NAME][key]
	except Exception:
		return defaultValue


def setSetting(key: str, value: Any) -> None:
	"""Write a setting value into NVDA config when running inside NVDA."""
	try:
		import config  # type: ignore[import-not-found]

		if SECTION_NAME not in config.conf.spec:
			registerConfigSpec()
		config.conf[SECTION_NAME][key] = value
	except Exception:
		return


def _parseStringList(raw: Any) -> list[str]:
	if isinstance(raw, list):
		return [str(item).strip() for item in raw if str(item).strip()]
	if not raw or not isinstance(raw, str):
		return []
	text = raw.strip()
	if not text:
		return []
	try:
		parsed = json.loads(text)
		if isinstance(parsed, list):
			return [str(item).strip() for item in parsed if str(item).strip()]
	except (json.JSONDecodeError, TypeError):
		pass
	return [part.strip() for part in text.split(",") if part.strip()]


def getEnabledProviders() -> OptionalList:
	"""Return list of enabled provider IDs, or None if not explicitly restricted."""
	raw = getSetting("enabledProviders", "")
	if raw == "":
		return None
	return _parseStringList(raw)


def setEnabledProviders(providerIds: list[str]) -> None:
	"""Persist enabled provider IDs as JSON string."""
	setSetting("enabledProviders", json.dumps(list(dict.fromkeys(providerIds)), ensure_ascii=False))


def getProviderOrder() -> list[str]:
	"""Return user-configured provider priority order."""
	raw = getSetting("providerOrder", "")
	parsed = _parseStringList(raw)
	return parsed if parsed else list(DEFAULT_PROVIDER_ORDER)


def setProviderOrder(providerIds: list[str]) -> None:
	"""Persist provider priority order as JSON string."""
	setSetting("providerOrder", json.dumps(list(dict.fromkeys(providerIds)), ensure_ascii=False))


OptionalList = list[str] | None
