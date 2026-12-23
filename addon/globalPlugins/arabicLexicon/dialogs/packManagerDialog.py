# -*- coding: utf-8 -*-
"""Accessible wx.Dialog for managing dictionary packs, Word/Shamela import, and priority ordering."""

from __future__ import annotations

import json
import os
import re
import threading
import time

try:
	import sqlite3
except ImportError:
	sqlite3 = None  # type: ignore[assignment]

from .. import configSpec
from ..engine import LexiconEngine
from ..normalizer import normalizeArabic, normalizeRoot
from ..providers.documentImporter import extractEntriesFromDocument, writeJsonPackV2


def _safeTr(text: str) -> str:
	translator = globals().get("_")
	if callable(translator):
		return str(translator(text))
	return text


def _makeSafePackId(nameAr: str, sourcePath: str) -> str:
	stem = os.path.splitext(os.path.basename(sourcePath))[0]
	asciiStem = re.sub(r"[^a-zA-Z0-9_]+", "_", stem).strip("_").lower()
	if asciiStem:
		return asciiStem[:40]
	return f"imported_{int(time.time())}"


def _writePackFromExtracted(
	packsDir: str,
	packId: str,
	metadata: dict[str, str],
	entries: list[dict],
) -> tuple[str, int]:
	"""Write companion .json pack always, and schema v2 .sqlite when sqlite3 is available."""
	os.makedirs(packsDir, exist_ok=True)
	jsonPath = os.path.join(packsDir, f"{packId}.json")
	count = writeJsonPackV2(jsonPath, metadata, entries)

	if sqlite3 is None:
		return jsonPath, count

	sqlitePath = os.path.join(packsDir, f"{packId}.sqlite")
	if os.path.exists(sqlitePath):
		os.remove(sqlitePath)

	fullMeta = dict(metadata)
	fullMeta["entry_count"] = str(count)

	conn = sqlite3.connect(sqlitePath)
	try:
		conn.execute("CREATE TABLE metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
		conn.execute(
			"""
			CREATE TABLE entries (
				id INTEGER PRIMARY KEY AUTOINCREMENT,
				headword TEXT NOT NULL,
				headword_norm TEXT NOT NULL,
				root TEXT NOT NULL DEFAULT '',
				root_norm TEXT NOT NULL DEFAULT '',
				morph_pattern TEXT NOT NULL DEFAULT '',
				short_summary TEXT NOT NULL DEFAULT '',
				definitions_json TEXT NOT NULL DEFAULT '[]',
				examples_json TEXT NOT NULL DEFAULT '[]',
				citation TEXT NOT NULL DEFAULT ''
			)
			"""
		)
		conn.execute("CREATE INDEX idx_v2_headword_norm ON entries(headword_norm)")
		conn.execute("CREATE INDEX idx_v2_root_norm ON entries(root_norm)")
		conn.execute(
			"CREATE VIRTUAL TABLE entries_fts USING fts5(headword_norm, root_norm, definitions_plain, content='')"
		)

		for key, value in fullMeta.items():
			conn.execute("INSERT INTO metadata (key, value) VALUES (?, ?)", (key, str(value)))

		for rec in entries:
			headword = str(rec.get("headword") or "").strip()
			if not headword:
				continue
			defs = list(rec.get("definitions") or rec.get("definitions_json") or [])
			examples = list(rec.get("examples") or rec.get("examples_json") or [])
			root = str(rec.get("root") or "").strip()
			hwNorm = str(rec.get("headword_norm") or normalizeArabic(headword))
			rootNorm = str(rec.get("root_norm") or normalizeRoot(root))
			summary = str(rec.get("short_summary") or (defs[0] if defs else "")).strip()
			citation = str(rec.get("citation") or f"{metadata['name_ar']}، مادة ({root or headword}).")
			cur = conn.execute(
				"""
				INSERT INTO entries (
					headword, headword_norm, root, root_norm, morph_pattern,
					short_summary, definitions_json, examples_json, citation
				) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
				""",
				(
					headword,
					hwNorm,
					root,
					rootNorm,
					str(rec.get("morph_pattern") or ""),
					summary,
					json.dumps(defs, ensure_ascii=False),
					json.dumps(examples, ensure_ascii=False),
					citation,
				),
			)
			conn.execute(
				"INSERT INTO entries_fts (rowid, headword_norm, root_norm, definitions_plain) VALUES (?, ?, ?, ?)",
				(cur.lastrowid, hwNorm, rootNorm, normalizeArabic(" ".join(defs))),
			)
		conn.commit()
	finally:
		conn.close()

	return sqlitePath, count


def openPackManagerDialog(engine: LexiconEngine, parent=None) -> None:
	"""Open the keyboard-accessible Dictionary Pack Manager dialog via wx.CallAfter."""
	import gui  # type: ignore[import-not-found]
	from gui import guiHelper  # type: ignore[import-not-found]
	import ui  # type: ignore[import-not-found]
	import wx  # type: ignore[import-not-found]

	def _show() -> None:
		dialog = wx.Dialog(
			parent or gui.mainFrame,
			title=_safeTr("مدير حزم المعاجم وترتيب الأولوية"),
			style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER,
		)
		mainSizer = wx.BoxSizer(wx.VERTICAL)
		sHelper = guiHelper.BoxSizerHelper(dialog, orientation=wx.VERTICAL)

		intro = wx.StaticText(
			dialog,
			label=_safeTr(
				"اختر المعاجم المفعّلة بمسافة Space، واستخدم أزرار التحريك لتحديد أولوية العرض والنطق الفوري:"
			),
		)
		sHelper.addItem(intro, flag=wx.EXPAND)

		providersList = wx.CheckListBox(dialog)
		sHelper.addItem(providersList, proportion=1, flag=wx.EXPAND)

		state: dict[str, list[dict[str, object]]] = {"items": []}

		def _persistState() -> None:
			items = state["items"]
			order = [str(item["id"]) for item in items]
			enabled = [
				str(items[idx]["id"])
				for idx in range(len(items))
				if providersList.IsChecked(idx)
			]
			configSpec.setProviderOrder(order)
			configSpec.setEnabledProviders(enabled)

		def _populate(selectIndex: int = 0) -> None:
			engine.reloadPacks()
			items = engine.getAvailableProvidersInfo()
			state["items"] = items
			enabledCfg = configSpec.getEnabledProviders()
			enabledSet = set(enabledCfg) if enabledCfg is not None else None

			providersList.Clear()
			for idx, item in enumerate(items):
				kind = _safeTr("أونلاين") if item["isOnline"] else _safeTr("أوفلاين")
				count = int(item.get("entryCount", 0) or 0)
				countText = f" - {count} مادة" if count > 0 else ""
				label = f"{item['name']} ({kind} | {item['category']}{countText})"
				providersList.Append(label)
				isChecked = (
					bool(item.get("enabledByDefault", True))
					if enabledSet is None
					else (str(item["id"]) in enabledSet)
				)
				providersList.Check(idx, isChecked)

			if items:
				clamped = max(0, min(selectIndex, len(items) - 1))
				providersList.SetSelection(clamped)

		btnHelper = guiHelper.ButtonHelper(wx.HORIZONTAL)
		storeBtn = btnHelper.addButton(
			dialog, label=_safeTr("تنزيل معاجم عربية كاملة من الإ&نترنت...")
		)
		importBtn = btnHelper.addButton(dialog, label=_safeTr("&استيراد حزمة معجم (.sqlite)"))
		importDocBtn = btnHelper.addButton(
			dialog, label=_safeTr("استيراد معجم من &Word أو الشاملة...")
		)
		moveUpBtn = btnHelper.addButton(dialog, label=_safeTr("تحريك لأ&على"))
		moveDownBtn = btnHelper.addButton(dialog, label=_safeTr("تحريك لأ&سفل"))
		deleteBtn = btnHelper.addButton(dialog, label=_safeTr("&حذف حزمة"))
		closeBtn = btnHelper.addButton(dialog, id=wx.ID_CANCEL, label=_safeTr("إ&غلاق"))
		sHelper.addDialogDismissButtons(btnHelper)

		def _onCheck(_event: wx.CommandEvent) -> None:
			_persistState()

		def _onImport(_event: wx.CommandEvent) -> None:
			with wx.FileDialog(
				dialog,
				message=_safeTr("اختر ملف حزمة معجم (SQLite أو JSON)"),
				wildcard="Lexicon Packs (*.sqlite;*.json)|*.sqlite;*.json|SQLite (*.sqlite)|*.sqlite",
				style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST,
			) as fileDlg:
				if fileDlg.ShowModal() != wx.ID_OK:
					return
				sourcePath = fileDlg.GetPath()

			try:
				info = engine.packManager.importPack(sourcePath)
				_populate(0)
				_persistState()
				ui.message(_safeTr("تم استيراد المعجم بنجاح: {name}").format(name=info.nameAr))
			except Exception as exc:
				ui.message(_safeTr("فشل استيراد الحزمة: {err}").format(err=str(exc)))

		def _onImportFromDocument(_event: wx.CommandEvent) -> None:
			with wx.FileDialog(
				dialog,
				message=_safeTr("اختر ملف Word أو الشاملة"),
				wildcard=(
					"Word & Shamela (*.docx;*.htm;*.html;*.txt;*.db)|"
					"*.docx;*.htm;*.html;*.txt;*.db"
				),
				style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST,
			) as fileDlg:
				if fileDlg.ShowModal() != wx.ID_OK:
					return
				sourcePath = fileDlg.GetPath()

			metaDlg = wx.Dialog(
				dialog,
				title=_safeTr("إعدادات استيراد معجم Word / الشاملة"),
				style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER,
			)
			mSizer = wx.BoxSizer(wx.VERTICAL)
			mHelper = guiHelper.BoxSizerHelper(metaDlg, orientation=wx.VERTICAL)

			defaultName = os.path.splitext(os.path.basename(sourcePath))[0]
			nameCtrl = mHelper.addLabeledControl(
				_safeTr("اسم المعجم بالعربية:"),
				wx.TextCtrl,
				value=defaultName,
			)
			authorCtrl = mHelper.addLabeledControl(
				_safeTr("المؤلف (اختياري):"),
				wx.TextCtrl,
				value="",
			)
			orderChoice = mHelper.addLabeledControl(
				_safeTr("نمط الترتيب:"),
				wx.Choice,
				choices=[_safeTr("بالجذر"), _safeTr("بالمدخل")],
			)
			orderChoice.SetSelection(0)

			splitOptions = [
				("auto", _safeTr("تلقائي")),
				("headings", _safeTr("العناوين")),
				("brackets", _safeTr("الأقواس")),
				("bold", _safeTr("الخط العريض")),
			]
			splitChoice = mHelper.addLabeledControl(
				_safeTr("نمط فصل المواد:"),
				wx.Choice,
				choices=[label for _k, label in splitOptions],
			)
			splitChoice.SetSelection(0)

			btns = metaDlg.CreateStdDialogButtonSizer(wx.OK | wx.CANCEL)
			okBtn = metaDlg.FindWindowById(wx.ID_OK)
			if okBtn:
				okBtn.SetLabel(_safeTr("بدء الاستيراد"))
				okBtn.SetDefault()
			cancelBtn = metaDlg.FindWindowById(wx.ID_CANCEL)
			if cancelBtn:
				cancelBtn.SetLabel(_safeTr("إلغاء"))
			mSizer.Add(mHelper.sizer, proportion=1, flag=wx.EXPAND | wx.ALL, border=10)
			mSizer.Add(btns, flag=wx.ALL | wx.EXPAND, border=10)
			metaDlg.SetSizerAndFit(mSizer)
			metaDlg.SetMinSize((420, metaDlg.GetSize().height))
			metaDlg.CentreOnScreen()
			nameCtrl.SetFocus()

			try:
				if metaDlg.ShowModal() != wx.ID_OK:
					return
				nameAr = nameCtrl.GetValue().strip() or defaultName
				author = authorCtrl.GetValue().strip()
				orderType = "root" if orderChoice.GetSelection() == 0 else "lemma"
				splitIdx = splitChoice.GetSelection()
				splitMode = splitOptions[splitIdx][0] if 0 <= splitIdx < len(splitOptions) else "auto"
			finally:
				metaDlg.Destroy()

			packId = _makeSafePackId(nameAr, sourcePath)
			metadata = {
				"pack_id": packId,
				"name_ar": nameAr,
				"name_en": packId,
				"author": author,
				"category": "تراثي",
				"order_type": orderType,
				"version": "1.0.0",
			}

			ui.message(_safeTr("بدأ استيراد المعجم «{name}» في الخلفية...").format(name=nameAr))

			def _worker() -> None:
				try:
					_usedMode, entries = extractEntriesFromDocument(
						sourcePath,
						splitMode=splitMode,
						cleanShamela=True,
						defaultSource=nameAr,
					)
					if not entries:
						wx.CallAfter(
							ui.message,
							_safeTr("لم يُعثر على مواد معجمية صالحة داخل الملف المحدد."),
						)
						return

					_outPath, count = _writePackFromExtracted(
						engine.packManager.userPacksDir,
						packId,
						metadata,
						entries,
					)

					def _finish() -> None:
						if dialog:
							_populate(0)
							# Ensure the newly imported pack is enabled immediately.
							enabledCfg = configSpec.getEnabledProviders()
							if enabledCfg is not None and packId not in enabledCfg:
								enabledCfg.append(packId)
								configSpec.setEnabledProviders(enabledCfg)
							_populate(0)
							_persistState()
						ui.message(
							_safeTr("تم استيراد المعجم «{name}» بنجاح ({count} مادة).").format(
								name=nameAr, count=count
							)
						)

					wx.CallAfter(_finish)
				except Exception as exc:
					wx.CallAfter(
						ui.message,
						_safeTr("فشل استيراد الملف: {err}").format(err=str(exc)),
					)

			threading.Thread(target=_worker, daemon=True).start()

		def _moveSelected(delta: int) -> None:
			idx = providersList.GetSelection()
			items = state["items"]
			target = idx + delta
			if idx < 0 or target < 0 or target >= len(items):
				return

			checkedStates = [providersList.IsChecked(i) for i in range(len(items))]
			items[idx], items[target] = items[target], items[idx]
			checkedStates[idx], checkedStates[target] = checkedStates[target], checkedStates[idx]

			order = [str(item["id"]) for item in items]
			enabled = [str(items[i]["id"]) for i in range(len(items)) if checkedStates[i]]
			configSpec.setProviderOrder(order)
			configSpec.setEnabledProviders(enabled)

			_populate(target)
			ui.message(
				_safeTr("تم نقل {name} إلى الترتيب {pos}").format(
					name=items[target]["name"], pos=target + 1
				)
			)

		def _onDelete(_event: wx.CommandEvent) -> None:
			idx = providersList.GetSelection()
			items = state["items"]
			if idx < 0 or idx >= len(items):
				return
			item = items[idx]
			if item["isOnline"]:
				ui.message(_safeTr("لا يمكن حذف مزوّد أونلاين؛ يمكنك تعطيله بإزالة علامة التحديد."))
				return
			if item.get("isBundled", False):
				ui.message(_safeTr("لا يمكن حذف الحزمة المدمجة الافتراضية؛ يمكنك تعطيلها فقط."))
				return

			packId = str(item["id"])
			if engine.packManager.deletePack(packId):
				_populate(max(0, idx - 1))
				_persistState()
				ui.message(_safeTr("تم حذف الحزمة: {name}").format(name=item["name"]))
			else:
				ui.message(_safeTr("تعذّر حذف الحزمة."))

		def _onOpenStore(_event: wx.CommandEvent) -> None:
			from .packStoreDialog import openPackStoreDialog

			openPackStoreDialog(
				engine,
				parent=dialog,
				onInstalled=lambda _ids: _populate(0),
			)

		storeBtn.Bind(wx.EVT_BUTTON, _onOpenStore)
		providersList.Bind(wx.EVT_CHECKLISTBOX, _onCheck)
		importBtn.Bind(wx.EVT_BUTTON, _onImport)
		importDocBtn.Bind(wx.EVT_BUTTON, _onImportFromDocument)
		moveUpBtn.Bind(wx.EVT_BUTTON, lambda _e: _moveSelected(-1))
		moveDownBtn.Bind(wx.EVT_BUTTON, lambda _e: _moveSelected(1))
		deleteBtn.Bind(wx.EVT_BUTTON, _onDelete)
		closeBtn.Bind(wx.EVT_BUTTON, lambda _e: dialog.EndModal(wx.ID_CANCEL))

		mainSizer.Add(sHelper.sizer, proportion=1, flag=wx.EXPAND | wx.ALL, border=10)
		dialog.SetSizerAndFit(mainSizer)
		dialog.SetMinSize((680, 440))
		dialog.CentreOnScreen()

		_populate(0)
		providersList.SetFocus()

		try:
			dialog.ShowModal()
			_persistState()
		finally:
			dialog.Destroy()

	wx.CallAfter(_show)
