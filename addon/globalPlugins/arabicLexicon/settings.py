# -*- coding: utf-8 -*-
"""Settings panel for Arabic Lexicon Suite inside NVDA Settings dialog."""

from __future__ import annotations

import threading
from typing import Callable, Optional
import urllib.error

import addonHandler  # type: ignore[import-not-found]
from gui import guiHelper  # type: ignore[import-not-found]
from gui.settingsDialogs import SettingsPanel  # type: ignore[import-not-found]
import ui  # type: ignore[import-not-found]
import wx  # type: ignore[import-not-found]

from . import configSpec, webDictionaries
from .providers.online.riyadhProvider import RiyadhProvider

addonHandler.initTranslation()

_clearCacheCallback: Optional[Callable[[], bool]] = None
_openPackManagerCallback: Optional[Callable[[object], None]] = None


def setClearCacheCallback(callback: Optional[Callable[[], bool]]) -> None:
	"""Register the function invoked when the user clicks 'Clear Cache'."""
	global _clearCacheCallback
	_clearCacheCallback = callback


def setOpenPackManagerCallback(callback: Optional[Callable[[object], None]]) -> None:
	"""Register the function invoked when the user clicks 'Manage Dictionary Packs'."""
	global _openPackManagerCallback
	_openPackManagerCallback = callback


class ArabicLexiconSettingsPanel(SettingsPanel):
	"""NVDA Settings panel for Arabic Lexicon Suite."""

	# Translators: Title of the add-on settings category in NVDA Settings dialog.
	title = _("المعجم العربي")

	_DIACRITICS_OPTIONS: list[tuple[str, str]] = [
		# Translators: Display full Arabic diacritics.
		("full", _("تشكيل كامل")),
		# Translators: Display diacritics on the headword only.
		("partial", _("تشكيل المدخل فقط")),
		# Translators: Strip diacritics from displayed text.
		("none", _("دون تشكيل")),
	]

	def makeSettings(self, settingsSizer: wx.BoxSizer) -> None:
		sHelper = guiHelper.BoxSizerHelper(self, sizer=settingsSizer)

		self.enableOfflineCheck = sHelper.addItem(
			wx.CheckBox(
				self,
				# Translators: Checkbox label to enable offline SQLite lexicons.
				label=_("تفعيل المعاجم المحلية &أوفلاين (SQLite FTS5)"),
			)
		)
		self.enableOfflineCheck.SetValue(bool(configSpec.getSetting("enableOffline", True)))

		self.enableOnlineCheck = sHelper.addItem(
			wx.CheckBox(
				self,
				# Translators: Checkbox label to enable online dictionary providers.
				label=_("تفعيل المزوّدات &أونلاين (ويكاموس، ويكيبيديا، وغيرها)"),
			)
		)
		self.enableOnlineCheck.SetValue(bool(configSpec.getSetting("enableOnline", True)))

		diacriticsLabels = [label for _code, label in self._DIACRITICS_OPTIONS]
		self.diacriticsChoice = sHelper.addLabeledControl(
			# Translators: Label for the diacritics display mode choice control.
			_("نمط عرض &التشكيل:"),
			wx.Choice,
			choices=diacriticsLabels,
		)
		currentMode = str(configSpec.getSetting("diacriticsMode", "full"))
		selectedIndex = 0
		for idx, (code, _label) in enumerate(self._DIACRITICS_OPTIONS):
			if code == currentMode:
				selectedIndex = idx
				break
		self.diacriticsChoice.SetSelection(selectedIndex)

		self.enableSoundsCheck = sHelper.addItem(
			wx.CheckBox(
				self,
				# Translators: Checkbox label to enable sound cues.
				label=_("تفعيل التنبيهات &الصوتية للطبقة والنتائج"),
			)
		)
		self.enableSoundsCheck.SetValue(bool(configSpec.getSetting("enableSounds", True)))

		self.enableCacheCheck = sHelper.addItem(
			wx.CheckBox(
				self,
				# Translators: Checkbox label to enable local query caching.
				label=_("تفعيل التخزين &المؤقت للنتائج (صلاحية 14 يوماً للأونلاين)"),
			)
		)
		self.enableCacheCheck.SetValue(bool(configSpec.getSetting("enableCache", True)))

		self.quickSpeechSpin = sHelper.addLabeledControl(
			# Translators: Label for the maximum character count in quick speech mode.
			_("الحد الأقصى لحروف النطق الفوري:"),
			wx.SpinCtrl,
			min=80,
			max=1000,
			initial=int(configSpec.getSetting("quickSpeechMaxChars", 280)),
		)

		self._webDictOptions = webDictionaries.getWebDictionaryChoices()
		self.defaultWebDictChoice = sHelper.addLabeledControl(
			# Translators: Default web dictionary opened by the O layer command.
			_("المعجم الافتراضي للفتح في المتصفح (&O):"),
			wx.Choice,
			choices=[label for _code, label in self._webDictOptions],
		)
		currentWebDict = str(configSpec.getSetting("defaultWebDictionary", "ask"))
		webDictIdx = 0
		for idx, (code, _label) in enumerate(self._webDictOptions):
			if code == currentWebDict:
				webDictIdx = idx
				break
		self.defaultWebDictChoice.SetSelection(webDictIdx)

		apiKeyRow = wx.BoxSizer(wx.HORIZONTAL)
		self.riyadhApiKeyCtrl = wx.TextCtrl(
			self,
			value=str(configSpec.getSetting("riyadhApiKey", "") or ""),
			style=wx.TE_PASSWORD,
		)
		self.testSiwarKeyButton = wx.Button(
			self,
			# Translators: Button label to test the Siwar v1 API key via GET /public/lexicons.
			label=_("اختبار مفتاح &سوار"),
		)
		self.testSiwarKeyButton.Bind(wx.EVT_BUTTON, self._onTestSiwarKey)
		apiKeyRow.Add(self.riyadhApiKeyCtrl, proportion=1, flag=wx.EXPAND | wx.RIGHT, border=6)
		apiKeyRow.Add(self.testSiwarKeyButton, proportion=0, flag=wx.ALIGN_CENTER_VERTICAL)

		apiKeyLabel = wx.StaticText(
			self,
			# Translators: Optional API key for Siwar / Riyadh Contemporary Arabic Dictionary.
			label=_("مفتاح API لمعجم الرياض / منصة سوار (اختياري):"),
		)
		sHelper.addItem(apiKeyLabel)
		sHelper.addItem(apiKeyRow, flag=wx.EXPAND)

		self.packManagerButton = sHelper.addItem(
			wx.Button(
				self,
				# Translators: Button label to open the dictionary pack manager dialog.
				label=_("مدير حزم المعاجم و&ترتيبها..."),
			)
		)
		self.packManagerButton.Bind(wx.EVT_BUTTON, self._onOpenPackManager)

		self.clearCacheButton = sHelper.addItem(
			wx.Button(
				self,
				# Translators: Button label to clear the local cache database.
				label=_("&مسح الذاكرة المؤقتة"),
			)
		)
		self.clearCacheButton.Bind(wx.EVT_BUTTON, self._onClearCache)

	def _onTestSiwarKey(self, event: wx.CommandEvent) -> None:
		apiKey = self.riyadhApiKeyCtrl.GetValue().strip()
		if not apiKey:
			ui.message(_("يرجى إدخال مفتاح سوار أولاً."))
			return

		ui.message(_("جارٍ اختبار مفتاح سوار..."))

		def _worker() -> None:
			provider = RiyadhProvider(apiKey=apiKey, timeout=6.0)
			try:
				lexicons = provider.fetchPublicLexicons(apiKey=apiKey)
				wx.CallAfter(
					ui.message,
					_("نجح الاتصال بمنصة سوار. عدد المعاجم المتاحة: {count}.").format(
						count=len(lexicons)
					),
				)
			except urllib.error.HTTPError as exc:
				if exc.code == 401:
					wx.CallAfter(
						ui.message,
						_("مفتاح سوار غير صالح أو منتهي الصلاحية أو استُنفد حد الاستدعاءات (401)."),
					)
				else:
					wx.CallAfter(
						ui.message,
						_("فشل اختبار مفتاح سوار (HTTP {code}).").format(code=exc.code),
					)
			except Exception as exc:
				wx.CallAfter(
					ui.message,
					_("تعذّر الاتصال بمنصة سوار: {err}").format(err=str(exc)),
				)

		threading.Thread(target=_worker, daemon=True).start()

	def _onOpenPackManager(self, event: wx.CommandEvent) -> None:
		callback = _openPackManagerCallback
		if callback is None:
			ui.message(_("تعذّر فتح مدير حزم المعاجم حالياً."))
			return
		callback(self)

	def _onClearCache(self, event: wx.CommandEvent) -> None:
		callback = _clearCacheCallback
		if callback is None:
			# Translators: Announced when cache clearing is unavailable.
			ui.message(_("تعذّر الوصول إلى الذاكرة المؤقتة حالياً."))
			return

		def _worker() -> None:
			try:
				cleared = callback()
			except Exception:
				cleared = False
			if cleared:
				# Translators: Announced after successfully clearing the cache.
				wx.CallAfter(ui.message, _("تم مسح الذاكرة المؤقتة بنجاح."))
			else:
				# Translators: Announced when clearing the cache fails.
				wx.CallAfter(ui.message, _("حدث خطأ أثناء مسح الذاكرة المؤقتة."))

		threading.Thread(target=_worker, daemon=True).start()

	def onSave(self) -> None:
		configSpec.setSetting("enableOffline", bool(self.enableOfflineCheck.GetValue()))
		configSpec.setSetting("enableOnline", bool(self.enableOnlineCheck.GetValue()))

		choiceIndex = self.diacriticsChoice.GetSelection()
		if 0 <= choiceIndex < len(self._DIACRITICS_OPTIONS):
			mode = self._DIACRITICS_OPTIONS[choiceIndex][0]
		else:
			mode = "full"
		configSpec.setSetting("diacriticsMode", mode)

		configSpec.setSetting("enableSounds", bool(self.enableSoundsCheck.GetValue()))
		configSpec.setSetting("enableCache", bool(self.enableCacheCheck.GetValue()))
		configSpec.setSetting("quickSpeechMaxChars", int(self.quickSpeechSpin.GetValue()))
		webIdx = self.defaultWebDictChoice.GetSelection()
		if 0 <= webIdx < len(self._webDictOptions):
			configSpec.setSetting("defaultWebDictionary", self._webDictOptions[webIdx][0])
		else:
			configSpec.setSetting("defaultWebDictionary", "ask")
		configSpec.setSetting("riyadhApiKey", self.riyadhApiKeyCtrl.GetValue().strip())
