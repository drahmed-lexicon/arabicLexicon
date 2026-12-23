# -*- coding: utf-8 -*-
"""Accessible wx.Dialog store for downloading full free Arabic dictionaries."""

from __future__ import annotations

import threading
from typing import Callable, Optional

from .. import configSpec
from ..engine import LexiconEngine
from ..providers.packDownloader import (
	CatalogItem,
	DownloadCancelledError,
	downloadAndInstallPack,
	fetchCatalog,
)

_BEEP_DONE = (840, 55)


def _safeTr(text: str) -> str:
	translator = globals().get("_")
	if callable(translator):
		return str(translator(text))
	return text


def _beepIfEnabled(frequency: int, durationMs: int) -> None:
	if not bool(configSpec.getSetting("enableSounds", True)):
		return
	try:
		import tones  # type: ignore[import-not-found]

		tones.beep(frequency, durationMs)
	except Exception:
		pass


def openPackStoreDialog(
	engine: LexiconEngine,
	parent=None,
	onInstalled: Optional[Callable[[list[str]], None]] = None,
) -> None:
	"""Open the accessible PackStoreDialog via wx.CallAfter."""
	import gui  # type: ignore[import-not-found]
	from gui import guiHelper  # type: ignore[import-not-found]
	import ui  # type: ignore[import-not-found]
	import wx  # type: ignore[import-not-found]

	def _show() -> None:
		dialog = wx.Dialog(
			parent or gui.mainFrame,
			title=_safeTr("متجر تنزيل المعاجم العربية المجانية"),
			style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER,
		)
		mainSizer = wx.BoxSizer(wx.VERTICAL)
		sHelper = guiHelper.BoxSizerHelper(dialog, orientation=wx.VERTICAL)

		statusLabel = wx.StaticText(dialog, label=_safeTr("جارٍ تحميل قائمة المعاجم المتاحة..."))
		sHelper.addItem(statusLabel, flag=wx.EXPAND)

		checkList = wx.CheckListBox(dialog)
		sHelper.addItem(checkList, proportion=1, flag=wx.EXPAND)

		gauge = wx.Gauge(dialog, range=100)
		sHelper.addItem(gauge, flag=wx.EXPAND)

		# Buttons in logical Tab order: Download, Select Uninstalled, Cancel Download, Close.
		btnRow = wx.BoxSizer(wx.HORIZONTAL)
		downloadBtn = wx.Button(dialog, label=_safeTr("&تنزيل وتثبيت المحدد"))
		selectUninstalledBtn = wx.Button(dialog, label=_safeTr("تحديد غير المث&بّتة"))
		cancelDlBtn = wx.Button(dialog, label=_safeTr("&إلغاء التنزيل"))
		cancelDlBtn.Enable(False)
		closeBtn = wx.Button(dialog, id=wx.ID_CANCEL, label=_safeTr("إ&غلاق"))

		btnRow.Add(downloadBtn, flag=wx.RIGHT, border=6)
		btnRow.Add(selectUninstalledBtn, flag=wx.RIGHT, border=6)
		btnRow.Add(cancelDlBtn, flag=wx.RIGHT, border=6)
		btnRow.Add(closeBtn)
		sHelper.addItem(btnRow, flag=wx.ALIGN_CENTER_HORIZONTAL)

		state: dict[str, object] = {
			"items": [],
			"downloading": False,
			"cancelEvent": threading.Event(),
			"closed": False,
		}

		def _isAlive() -> bool:
			return not bool(state["closed"]) and bool(dialog)

		def _formatRow(item: CatalogItem) -> str:
			statusText = _safeTr("مثبّت") if item.installed else _safeTr("متاح للتنزيل")
			authorPart = f" — {item.author}" if item.author else ""
			countPart = f"{item.entriesCount:,} مادة" if item.entriesCount > 0 else ""
			sizePart = f"{item.sizeMb:.1f} MB" if item.sizeBytes > 0 else ""
			details = " | ".join(p for p in (countPart, sizePart, statusText) if p)
			return f"{item.nameAr}{authorPart} ({details})"

		def _renderList(items: list[CatalogItem]) -> None:
			if not _isAlive():
				return
			state["items"] = items
			checkList.Clear()
			for item in items:
				checkList.Append(_formatRow(item))
			if items:
				checkList.SetSelection(0)
			installedCount = sum(1 for i in items if i.installed)
			statusLabel.SetLabel(
				_safeTr("تم تحميل {total} معجم ({inst} مثبّت). اختر المعاجم بمسافة Space.").format(
					total=len(items), inst=installedCount
				)
			)
			downloadBtn.Enable(bool(items))
			selectUninstalledBtn.Enable(bool(items))

		def _loadCatalogAsync() -> None:
			ui.message(_safeTr("جارٍ تحميل قائمة المعاجم المتاحة..."))

			def _worker() -> None:
				try:
					items = fetchCatalog(engine.packManager, featuredOnly=True)
					wx.CallAfter(_renderList, items)
					wx.CallAfter(
						ui.message,
						_safeTr("جاهز. يتوفر {count} معجم عربي.").format(count=len(items)),
					)
				except Exception as exc:
					def _onErr() -> None:
						if _isAlive():
							statusLabel.SetLabel(
								_safeTr("تعذّر تحميل قائمة المعاجم: {err}").format(err=str(exc))
							)
							downloadBtn.Enable(False)
							selectUninstalledBtn.Enable(False)
						ui.message(_safeTr("تعذّر تحميل قائمة المعاجم من الإنترنت."))

					wx.CallAfter(_onErr)

			threading.Thread(target=_worker, daemon=True).start()

		def _onSelectUninstalled(_event: wx.CommandEvent) -> None:
			items: list[CatalogItem] = state["items"]  # type: ignore[assignment]
			selected = 0
			for idx, item in enumerate(items):
				shouldCheck = not item.installed
				checkList.Check(idx, shouldCheck)
				if shouldCheck:
					selected += 1
			ui.message(_safeTr("تم تحديد {count} معجم غير مثبّت.").format(count=selected))

		def _setDownloadingUi(active: bool) -> None:
			if not _isAlive():
				return
			state["downloading"] = active
			downloadBtn.Enable(not active)
			selectUninstalledBtn.Enable(not active)
			checkList.Enable(not active)
			cancelDlBtn.Enable(active)

		def _onCancelDownload(_event: wx.CommandEvent) -> None:
			cancelEv: threading.Event = state["cancelEvent"]  # type: ignore[assignment]
			cancelEv.set()
			cancelDlBtn.Enable(False)
			statusLabel.SetLabel(_safeTr("جارٍ إلغاء التنزيل وتنظيف الملفات المؤقتة..."))
			ui.message(_safeTr("جارٍ إلغاء التنزيل..."))

		def _onDownloadSelected(_event: wx.CommandEvent) -> None:
			items: list[CatalogItem] = state["items"]  # type: ignore[assignment]
			selectedItems = [items[i] for i in range(len(items)) if checkList.IsChecked(i)]
			if not selectedItems:
				ui.message(_safeTr("الرجاء تحديد معجم واحد على الأقل بمسافة Space."))
				return

			cancelEv = threading.Event()
			state["cancelEvent"] = cancelEv
			_setDownloadingUi(True)
			gauge.SetValue(0)
			ui.message(_safeTr("بدأ تنزيل {count} معجم...").format(count=len(selectedItems)))

			def _worker() -> None:
				installedIds: list[str] = []
				spokenMilestones: set[tuple[str, int]] = set()
				try:
					for item in selectedItems:
						if cancelEv.is_set():
							raise DownloadCancelledError("تم إلغاء التنزيل.")

						def _onStatus(msg: str, pct: int, currentItem: CatalogItem = item) -> None:
							def _updateUi() -> None:
								if _isAlive():
									statusLabel.SetLabel(msg)
									gauge.SetValue(max(0, min(100, pct)))

							wx.CallAfter(_updateUi)
							for milestone in (25, 50, 75):
								key = (currentItem.packId, milestone)
								if pct >= milestone and pct < 100 and key not in spokenMilestones:
									spokenMilestones.add(key)
									wx.CallAfter(
										ui.message,
										_safeTr("تنزيل {name} {pct} بالمئة").format(
											name=currentItem.nameAr, pct=milestone
										),
									)

						downloadAndInstallPack(
							item,
							engine.packManager.userPacksDir,
							cancelEvent=cancelEv,
							onStatus=_onStatus,
						)
						item.installed = True
						installedIds.append(item.packId)
						wx.CallAfter(
							ui.message,
							_safeTr("اكتمل تثبيت {name}.").format(name=item.nameAr),
						)

					def _finishOk() -> None:
						if installedIds:
							engine.reloadPacks()
							enabledCfg = configSpec.getEnabledProviders()
							if enabledCfg is not None:
								changed = False
								for pid in installedIds:
									if pid not in enabledCfg:
										enabledCfg.append(pid)
										changed = True
								if changed:
									configSpec.setEnabledProviders(enabledCfg)
							if onInstalled is not None:
								onInstalled(installedIds)
						if _isAlive():
							_setDownloadingUi(False)
							_renderList(items)
							gauge.SetValue(100)
						_beepIfEnabled(*_BEEP_DONE)
						ui.message(
							_safeTr("تم تثبيت {count} معجم بنجاح وتفعيلها مباشرة.").format(
								count=len(installedIds)
							)
						)

					wx.CallAfter(_finishOk)

				except DownloadCancelledError:
					def _finishCancel() -> None:
						if _isAlive():
							_setDownloadingUi(False)
							gauge.SetValue(0)
							statusLabel.SetLabel(_safeTr("تم إلغاء التنزيل وتنظيف الملفات المؤقتة."))
						ui.message(_safeTr("تم إلغاء التنزيل."))

					wx.CallAfter(_finishCancel)
				except Exception as exc:
					def _finishErr() -> None:
						if _isAlive():
							_setDownloadingUi(False)
							statusLabel.SetLabel(_safeTr("خطأ: {err}").format(err=str(exc)))
						ui.message(_safeTr("فشل التنزيل: {err}").format(err=str(exc)))

					wx.CallAfter(_finishErr)

			threading.Thread(target=_worker, daemon=True).start()

		def _onClose(_event: wx.CommandEvent) -> None:
			if state["downloading"]:
				cancelEv: threading.Event = state["cancelEvent"]  # type: ignore[assignment]
				cancelEv.set()
			state["closed"] = True
			dialog.EndModal(wx.ID_CANCEL)

		downloadBtn.Bind(wx.EVT_BUTTON, _onDownloadSelected)
		selectUninstalledBtn.Bind(wx.EVT_BUTTON, _onSelectUninstalled)
		cancelDlBtn.Bind(wx.EVT_BUTTON, _onCancelDownload)
		closeBtn.Bind(wx.EVT_BUTTON, _onClose)
		dialog.Bind(wx.EVT_CLOSE, _onClose)

		downloadBtn.Enable(False)
		selectUninstalledBtn.Enable(False)

		mainSizer.Add(sHelper.sizer, proportion=1, flag=wx.EXPAND | wx.ALL, border=10)
		dialog.SetSizerAndFit(mainSizer)
		dialog.SetMinSize((640, 420))
		dialog.CentreOnScreen()
		checkList.SetFocus()

		_loadCatalogAsync()
		try:
			dialog.ShowModal()
		finally:
			state["closed"] = True
			dialog.Destroy()

	wx.CallAfter(_show)
