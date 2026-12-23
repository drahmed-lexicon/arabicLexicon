# -*- coding: utf-8 -*-
"""Abstract base provider and core lexical entry data model."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any


@dataclass
class LexiconEntry:
	"""Structured lexical entry returned by any local or online provider."""

	source: str
	headword: str
	headwordNormalized: str
	root: str = ""
	pattern: str = ""
	meanings: list[str] = field(default_factory=list)
	examples: list[str] = field(default_factory=list)
	reference: str = ""
	provider: str = "sqlite"
	matchType: str = "exact"
	shortSummary: str = ""
	providerId: str = ""

	def __post_init__(self) -> None:
		if not self.providerId:
			self.providerId = self.provider or "sqlite"
		if not self.shortSummary and self.meanings:
			self.shortSummary = self.meanings[0]

	def toDict(self) -> dict[str, Any]:
		"""Serialize entry to a JSON-compatible dictionary for caching."""
		return {
			"source": self.source,
			"headword": self.headword,
			"headwordNormalized": self.headwordNormalized,
			"root": self.root,
			"pattern": self.pattern,
			"meanings": list(self.meanings),
			"examples": list(self.examples),
			"reference": self.reference,
			"provider": self.provider,
			"matchType": self.matchType,
			"shortSummary": self.shortSummary,
			"providerId": self.providerId,
		}

	@classmethod
	def fromDict(cls, data: dict[str, Any]) -> "LexiconEntry":
		"""Deserialize entry from a dictionary."""
		return cls(
			source=str(data.get("source", "")),
			headword=str(data.get("headword", "")),
			headwordNormalized=str(data.get("headwordNormalized", "")),
			root=str(data.get("root", "")),
			pattern=str(data.get("pattern", "")),
			meanings=[str(m) for m in data.get("meanings", [])],
			examples=[str(e) for e in data.get("examples", [])],
			reference=str(data.get("reference", "")),
			provider=str(data.get("provider", "sqlite")),
			matchType=str(data.get("matchType", "exact")),
			shortSummary=str(data.get("shortSummary", "")),
			providerId=str(data.get("providerId", "")),
		)


class BaseProvider(ABC):
	"""Abstract interface for all lexicon lookup providers."""

	name: str = "base"
	providerId: str = "base"
	displayName: str = "معجم"
	isOnline: bool = False
	enabledByDefault: bool = True

	@abstractmethod
	def search(self, query: str, mode: str = "entry", limit: int = 20) -> list[LexiconEntry]:
		"""Search for lexical entries matching the query.

		Args:
			query: Arabic word or root to look up.
			mode: Either "entry" (headword lookup) or "root" (root/derivatives lookup).
			limit: Maximum number of entries to return.
		"""
		raise NotImplementedError
