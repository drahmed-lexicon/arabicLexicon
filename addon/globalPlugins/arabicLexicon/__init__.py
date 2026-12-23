# -*- coding: utf-8 -*-
"""GlobalPlugin entry point for the Arabic Lexicon Suite NVDA add-on (v0.2.0)."""

from __future__ import annotations

try:
	import addonHandler  # type: ignore[import-not-found]
	import api  # type: ignore[import-not-found]
	import globalPluginHandler  # type: ignore[import-not-found]
	import gui  # type: ignore[import-not-found]
	import scriptHandler  # type: ignore[import-not-found]
	import tones  # type: ignore[import-not-found]
	import ui  # type: ignore[import-not-found]
	import wx  # type: ignore[import-not-found]

	_NVDA_AVAILABLE = True
except ImportError:
	_NVDA_AVAILABLE = False

import threading

from . import citationSearch, configSpec, phonetics, textCapture, uiRenderer, webDictionaries
from .engine import LexiconEngine
from .historyStore import HistoryStore
from .providers.base import LexiconEntry

if _NVDA_AVAILABLE:
	from .dialogs import openHistoryDialog, openPackManagerDialog
	from .settings import (
		ArabicLexiconSettingsPanel,
		setClearCacheCallback,
		setOpenPackManagerCallback,
	)

	addonHandler.initTranslation()

	# Layer key -> internal script name mapping.
	_LAYER_KEY_MAP: dict[str, str] = {
		"s": "layerQuickLookup",
		"d": "layerDetailedLookup",
		"r": "layerRootLookup",
		"f": "layerFreeSearchDialog",
		"c": "layerClipboardLookup",
		"y": "layerCopyCitation",
		"b": "layerAddFavorite",
		"l": "layerOpenHistory",
		"p": "layerOpenPackManager",
		"o": "layerOpenWebDictionary",
		"v": "layerSpellDiacritics",
		"q": "layerCitationSearch",
		"h": "layerHelp",
		"escape": "layerCancel",
	}

	# Gentle, distinct beep frequencies (Hz, ms).
	_BEEP_ENTER_LAYER = (620, 45)
	_BEEP_SUCCESS = (820, 40)
	_BEEP_NOT_FOUND = (340, 80)
	_BEEP_INVALID_KEY = (260, 60)

	class GlobalPlugin(globalPluginHandler.GlobalPlugin):
		"""NVDA GlobalPlugin providing layered Arabic lexicon lookups."""

		# Translators: Script category name displayed in NVDA Input Gestures dialog.
		scriptCategory = _("المعجم العربي")

		def __init__(self, *args, **kwargs) -> None:
			super().__init__(*args, **kwargs)
			configSpec.registerConfigSpec()
			self.engine = LexiconEngine()
			self.historyStore = HistoryStore()
			self._inLayer = False
			self._lastQuery = ""
			self._lastEntries: list[LexiconEntry] = []

			setClearCacheCallback(self.engine.clearCache)
			setOpenPackManagerCallback(
				lambda parent=None: openPackManagerDialog(self.engine, parent=parent)
			)
			if ArabicLexiconSettingsPanel not in gui.settingsDialogs.NVDASettingsDialog.categoryClasses:
				gui.settingsDialogs.NVDASettingsDialog.categoryClasses.append(ArabicLexiconSettingsPanel)

		def terminate(self) -> None:
			self._inLayer = False
			setClearCacheCallback(None)
			setOpenPackManagerCallback(None)
			try:
				gui.settingsDialogs.NVDASettingsDialog.categoryClasses.remove(ArabicLexiconSettingsPanel)
			except ValueError:
				pass
			super().terminate()

		def _beep(self, frequency: int, durationMs: int) -> None:
			if bool(configSpec.getSetting("enableSounds", True)):
				try:
					tones.beep(frequency, durationMs)
				except Exception:
					pass

		def _beepAsync(self, tone: tuple[int, int]) -> None:
			wx.CallAfter(self._beep, tone[0], tone[1])

		def _speakAsync(self, message: str) -> None:
			wx.CallAfter(ui.message, message)

		def _getNormalizedLayerKey(self, gesture) -> str:
			mainKey = getattr(gesture, "mainKeyName", "") or ""
			return mainKey.lower().strip()

		def getScript(self, gesture):
			"""Intercept all gestures while layer mode is active so keys never leak."""
			if not self._inLayer:
				return super().getScript(gesture)

			key = self._getNormalizedLayerKey(gesture)
			scriptName = _LAYER_KEY_MAP.get(key)
			if scriptName:
				script = getattr(self, f"script_{scriptName}", None)
				if script is not None:
					return script
			return self.script_layerInvalidKey

		def _exitLayer(self) -> None:
			self._inLayer = False

		def _runLookup(
			self,
			word: str,
			mode: str,
			quickSpeech: bool = False,
		) -> None:
			cleaned = (word or "").strip()
			if not cleaned:
				self._beep(*_BEEP_NOT_FOUND)
				# Translators: Announced when no Arabic word could be captured.
				ui.message(_("لم يتم التقاط كلمة عربية."))
				return

			def _onComplete(entries: list[LexiconEntry]) -> None:
				self._lastQuery = cleaned
				self._lastEntries = list(entries)
				sources = list(dict.fromkeys(e.source for e in entries))
				try:
					self.historyStore.recordSearch(cleaned, mode=mode, sources=sources)
				except Exception:
					pass

				diacriticsMode = str(configSpec.getSetting("diacriticsMode", "full"))
				if not entries:
					self._beepAsync(_BEEP_NOT_FOUND)
					# Translators: Announced when no dictionary entries match the query.
					self._speakAsync(_("لم يُعثر على نتائج لكلمة: {word}").format(word=cleaned))
					return

				self._beepAsync(_BEEP_SUCCESS)
				if quickSpeech:
					maxChars = int(configSpec.getSetting("quickSpeechMaxChars", 280))
					summary = uiRenderer.formatQuickSpeech(
						entries,
						maxChars=maxChars,
						diacriticsMode=diacriticsMode,
					)
					self._speakAsync(summary)
				else:
					uiRenderer.showBrowseableResults(
						entries,
						query=cleaned,
						mode=mode,
						diacriticsMode=diacriticsMode,
					)

			def _onError(_exc: Exception) -> None:
				self._beepAsync(_BEEP_NOT_FOUND)
				# Translators: Announced on unexpected lookup failure.
				self._speakAsync(_("حدث خطأ أثناء البحث في المعجم."))

			self.engine.lookupAsync(cleaned, mode=mode, onComplete=_onComplete, onError=_onError)

		@scriptHandler.script(
			# Translators: Description of the gesture that activates the lexicon command layer.
			description=_("تفعيل وضع أوامر المعجم العربي الشامل"),
			gesture="kb:NVDA+alt+d",
		)
		def script_enterLexiconLayer(self, gesture) -> None:
			self._inLayer = True
			self._beep(*_BEEP_ENTER_LAYER)
			# Translators: Announced when the user enters the lexicon command layer.
			ui.message(_("وضع المعجم"))

		@scriptHandler.script(
			# Translators: Quick speech lookup for the word under focus/selection/review.
			description=_("استعلام فوري عن معنى الكلمة دون فتح نافذة"),
		)
		def script_layerQuickLookup(self, gesture) -> None:
			self._exitLayer()
			word = textCapture.captureWord()
			self._runLookup(word, mode="entry", quickSpeech=True)

		@scriptHandler.script(
			# Translators: Detailed comparative HTML lookup for the captured word.
			description=_("عرض تفصيلي مقارن للكلمة في نافذة HTML تصفحية"),
		)
		def script_layerDetailedLookup(self, gesture) -> None:
			self._exitLayer()
			word = textCapture.captureWord()
			self._runLookup(word, mode="entry", quickSpeech=False)

		@scriptHandler.script(
			# Translators: Root search showing related derivatives in HTML window.
			description=_("البحث بالجذر واستعراض المشتقات المرتبطة"),
		)
		def script_layerRootLookup(self, gesture) -> None:
			self._exitLayer()
			word = textCapture.captureWord()
			self._runLookup(word, mode="root", quickSpeech=False)

		@scriptHandler.script(
			# Translators: Opens a free-text Arabic lexicon search dialog.
			description=_("فتح نافذة البحث الحر في المعجم العربي"),
		)
		def script_layerFreeSearchDialog(self, gesture) -> None:
			self._exitLayer()
			initialWord = textCapture.captureWord()

			def _onSubmit(query: str, mode: str) -> None:
				self._runLookup(query, mode=mode, quickSpeech=False)

			uiRenderer.openSearchDialog(onSubmit=_onSubmit, initialQuery=initialWord)

		@scriptHandler.script(
			# Translators: Detailed lookup for the Arabic word currently in the clipboard.
			description=_("البحث التفصيلي عن الكلمة الموجودة في الحافظة"),
		)
		def script_layerClipboardLookup(self, gesture) -> None:
			self._exitLayer()
			word = textCapture.captureClipboardWord()
			if not word:
				self._beep(*_BEEP_NOT_FOUND)
				# Translators: Announced when the clipboard does not contain an Arabic word.
				ui.message(_("لا توجد كلمة عربية في الحافظة."))
				return
			self._runLookup(word, mode="entry", quickSpeech=False)

		@scriptHandler.script(
			# Translators: Copies the scholarly citation of the last lexicon result to clipboard.
			description=_("نسخ التوثيق المرجعي لآخر نتيجة معجمية إلى الحافظة"),
		)
		def script_layerCopyCitation(self, gesture) -> None:
			self._exitLayer()
			if not self._lastEntries:
				self._beep(*_BEEP_NOT_FOUND)
				ui.message(_("لا توجد نتيجة معجمية حديثة لنسخ توثيقها."))
				return
			diacriticsMode = str(configSpec.getSetting("diacriticsMode", "full"))
			citation = uiRenderer.formatCitation(self._lastEntries[0], diacriticsMode=diacriticsMode)
			if api.copyToClip(citation):
				self._beep(*_BEEP_SUCCESS)
				ui.message(_("تم نسخ التوثيق المرجعي إلى الحافظة."))
			else:
				self._beep(*_BEEP_NOT_FOUND)
				ui.message(_("تعذّر نسخ التوثيق المرجعي إلى الحافظة."))

		@scriptHandler.script(
			# Translators: Adds the last searched word to personal favorites.
			description=_("إضافة آخر كلمة تم البحث عنها إلى المفضلة"),
		)
		def script_layerAddFavorite(self, gesture) -> None:
			self._exitLayer()
			if not self._lastQuery:
				self._beep(*_BEEP_NOT_FOUND)
				ui.message(_("لا توجد كلمة حديثة لإضافتها إلى المفضلة."))
				return
			diacriticsMode = str(configSpec.getSetting("diacriticsMode", "full"))
			root = self._lastEntries[0].root if self._lastEntries else ""
			summary = (
				(self._lastEntries[0].shortSummary or (self._lastEntries[0].meanings[0] if self._lastEntries[0].meanings else ""))
				if self._lastEntries
				else ""
			)
			citation = (
				uiRenderer.formatCitation(self._lastEntries[0], diacriticsMode=diacriticsMode)
				if self._lastEntries
				else ""
			)
			if self.historyStore.addFavorite(self._lastQuery, root=root, summary=summary, citation=citation):
				self._beep(*_BEEP_SUCCESS)
				ui.message(_("تمت إضافة «{word}» إلى المفضلة.").format(word=self._lastQuery))
			else:
				self._beep(*_BEEP_NOT_FOUND)
				ui.message(_("تعذّرت إضافة الكلمة إلى المفضلة."))

		@scriptHandler.script(
			# Translators: Opens the search history and favorites dialog.
			description=_("فتح نافذة السجل والمفضلة"),
		)
		def script_layerOpenHistory(self, gesture) -> None:
			self._exitLayer()
			openHistoryDialog(
				self.historyStore,
				onSearchWord=lambda word, mode: self._runLookup(word, mode=mode, quickSpeech=False),
			)

		@scriptHandler.script(
			# Translators: Opens the dictionary pack manager and priority ordering dialog.
			description=_("فتح نافذة مدير حزم المعاجم وترتيبها"),
		)
		def script_layerOpenPackManager(self, gesture) -> None:
			self._exitLayer()
			openPackManagerDialog(self.engine)

		@scriptHandler.script(
			# Translators: Opens the current word in a major Arabic web dictionary in the browser.
			description=_("فتح الكلمة الحالية في المعاجم الكبرى بالمتصفح"),
		)
		def script_layerOpenWebDictionary(self, gesture) -> None:
			self._exitLayer()
			word = textCapture.captureWord() or textCapture.captureClipboardWord()
			if not word:
				self._beep(*_BEEP_NOT_FOUND)
				ui.message(_("لم يتم التقاط كلمة عربية لفتحها في المتصفح."))
				return

			defaultDict = str(configSpec.getSetting("defaultWebDictionary", "ask") or "ask").strip()
			if defaultDict != "ask" and webDictionaries.getWebDictionaryById(defaultDict) is not None:
				chosen = webDictionaries.getWebDictionaryById(defaultDict)
				assert chosen is not None
				webDictionaries.openWebDictionary(chosen.dictId, word)
				self._beep(*_BEEP_SUCCESS)
				ui.message(_("جارٍ فتح «{word}» في {name}.").format(word=word, name=chosen.nameAr))
			else:
				webDictionaries.openWebDictionaryPickerDialog(word)

		@scriptHandler.script(
			# Translators: Spells the captured word letter by letter with Arabic diacritics.
			description=_("نطق الكلمة مشكولة حرفاً بحرف مع الحركات"),
		)
		def script_layerSpellDiacritics(self, gesture) -> None:
			self._exitLayer()
			word = textCapture.captureWord()
			if not word and self._lastEntries:
				word = self._lastEntries[0].headword
			if not word:
				self._beep(*_BEEP_NOT_FOUND)
				ui.message(_("لم يتم التقاط كلمة عربية."))
				return

			if phonetics.hasDiacritics(word):
				spelling = phonetics.spellWithDiacritics(word)
				self._beep(*_BEEP_SUCCESS)
				ui.message(f"{word}: {spelling}")
				return

			def _worker() -> None:
				vocalized = word
				entries = self.engine.lookup(
					word,
					mode="entry",
					enableOffline=True,
					enableOnline=False,
					enableCache=False,
				)
				for entry in entries:
					if phonetics.hasDiacritics(entry.headword):
						vocalized = entry.headword
						break
				spelling = phonetics.spellWithDiacritics(vocalized)
				if phonetics.hasDiacritics(vocalized):
					self._beepAsync(_BEEP_SUCCESS)
					self._speakAsync(f"{vocalized}: {spelling}")
				else:
					self._beepAsync(_BEEP_SUCCESS)
					self._speakAsync(_("الكلمة غير مشكولة. {word}: {spelling}").format(word=word, spelling=spelling))

			threading.Thread(target=_worker, daemon=True).start()

		@scriptHandler.script(
			# Translators: Searches Quranic, Hadith, poetic, and proverb citations across local packs.
			description=_("البحث المستقل في الشواهد القرآنية والحديثية والشعرية والأمثال"),
		)
		def script_layerCitationSearch(self, gesture) -> None:
			self._exitLayer()
			word = textCapture.captureWord()

			def _execute(targetWord: str) -> None:
				cleaned = (targetWord or "").strip()
				if not cleaned:
					self._beep(*_BEEP_NOT_FOUND)
					ui.message(_("لم يتم إدخال كلمة للبحث في الشواهد."))
					return
				ui.message(_("جارٍ البحث عن شواهد «{word}»...").format(word=cleaned))

				def _worker() -> None:
					packs = [p.packInfo for p in self.engine.offlineProviders if p.packInfo is not None]
					results = citationSearch.searchCitations(cleaned, packs, maxResults=40)
					htmlDoc = citationSearch.renderCitationsHtml(cleaned, results)
					if results:
						self._beepAsync(_BEEP_SUCCESS)
					else:
						self._beepAsync(_BEEP_NOT_FOUND)
					wx.CallAfter(
						ui.browseableMessage,
						htmlDoc,
						title=_("شواهد «{word}» - المعجم العربي الشامل").format(word=cleaned),
						isHtml=True,
					)

				threading.Thread(target=_worker, daemon=True).start()

			if word:
				_execute(word)
			else:
				uiRenderer.openSearchDialog(
					onSubmit=lambda q, _m: _execute(q),
					initialQuery="",
				)

		@scriptHandler.script(
			# Translators: Speaks a concise help summary of the layered lexicon commands.
			description=_("نطق قائمة أوامر طبقة المعجم العربي"),
		)
		def script_layerHelp(self, gesture) -> None:
			self._exitLayer()
			# Translators: Concise list of available lexicon layer shortcuts.
			ui.message(
				_(
					"أوامر المعجم: S استعلام فوري، D عرض تفصيلي، R بحث بالجذر، "
					"V تهجئة بالحركات، Q بحث في الشواهد، F بحث حر، C بحث في الحافظة، "
					"O فتح في المتصفح، Y نسخ التوثيق، B إضافة للمفضلة، "
					"L السجل والمفضلة، P مدير حزم المعاجم، H مساعدة، Escape إلغاء."
				)
			)

		@scriptHandler.script(
			# Translators: Cancels and exits the lexicon command layer.
			description=_("إلغاء وضع المعجم العربي"),
		)
		def script_layerCancel(self, gesture) -> None:
			self._exitLayer()
			# Translators: Announced when the user cancels the lexicon command layer.
			ui.message(_("تم إلغاء وضع المعجم"))

		def script_layerInvalidKey(self, gesture) -> None:
			self._exitLayer()
			self._beep(*_BEEP_INVALID_KEY)
			# Translators: Announced when an unrecognized key is pressed in the lexicon layer.
			ui.message(_("مفتاح غير صالح في وضع المعجم"))
