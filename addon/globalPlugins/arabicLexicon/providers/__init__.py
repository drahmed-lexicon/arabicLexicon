# -*- coding: utf-8 -*-
"""Lexicon data providers package."""

from .base import BaseProvider, LexiconEntry
from .online import (
	AlmaanyProvider,
	BahethProvider,
	RiyadhProvider,
	WikipediaProvider,
	WiktionaryProvider,
	httpClient,
)
from .onlineProvider import OnlineProvider
from .packManager import PackInfo, PackManager
from .sqliteProvider import SqliteProvider

__all__ = [
	"BaseProvider",
	"LexiconEntry",
	"PackInfo",
	"PackManager",
	"SqliteProvider",
	"OnlineProvider",
	"httpClient",
	"WiktionaryProvider",
	"WikipediaProvider",
	"RiyadhProvider",
	"AlmaanyProvider",
	"BahethProvider",
]
