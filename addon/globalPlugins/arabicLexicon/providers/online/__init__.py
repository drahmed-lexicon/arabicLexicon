# -*- coding: utf-8 -*-
"""Online Arabic lexicon providers package."""

from . import httpClient
from .almaanyProvider import AlmaanyProvider
from .bahethProvider import BahethProvider
from .riyadhProvider import RiyadhProvider
from .wikipediaProvider import WikipediaProvider
from .wiktionaryProvider import WiktionaryProvider

__all__ = [
	"httpClient",
	"WiktionaryProvider",
	"WikipediaProvider",
	"RiyadhProvider",
	"AlmaanyProvider",
	"BahethProvider",
]
