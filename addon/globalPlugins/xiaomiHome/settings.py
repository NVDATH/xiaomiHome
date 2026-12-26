# -*- coding: utf-8 -*-
import re
import threading
import uuid
import api
import gui
from gui import guiHelper
from gui.settingsDialogs import SettingsPanel
import ui
import wx
from .cloudimport import import_devices, pick_device
from .core import (
	get_effective_exposed_shortcuts,
	load_config,
	make_shortcut_key,
	run_device_diagnostics,
	save_config,
	update_device_metadata,
)
from .drivers import DRIVER_CHOICES, get_driver

_IP_RE = re.compile(r"^(\d{1,3})\.(\d{1,3})\.(\d{1,3})\.(\d{1,3})$")
_TOKEN_RE = re.compile(r"^[0-9a-fA-F]{32}$")

def _is_valid_ip(ip: str) -> bool:
	m = _IP_RE.match(ip)
	if not m:
		return False
	return all(0 <= int(part) <= 255 for part in m.groups())

def _is_valid_mac(mac: str) -> bool:
	cleaned = re.sub(r"[:\-\s]", "", mac)
	return bool(re.match(r"^[0-9a-fA-F]{12}$", cleaned))

class _DiagnosticDialog(wx.Dialog):
	def __init__(self, parent, report_text: str):
		super().__init__(parent, title="Xiaomi Home Diagnostics", size=(580, 420))
		sizer = wx.BoxSizer(wx.VERTICAL)

		self.textCtrl = wx.TextCtrl(
			self,
			value=report_text,
			style=wx.TE_MULTILINE | wx.TE_READONLY | wx.HSCROLL,
		)
		sizer.Add(self.textCtrl, 1, wx.EXPAND | wx.ALL, 10)

		btnSizer = wx.BoxSizer(wx.HORIZONTAL)
		self.copyBtn = wx.Button(self, label="&Copy Report")
		self.copyBtn.Bind(wx.EVT_BUTTON, self._onCopy)
		btnSizer.Add(self.copyBtn, 0, wx.RIGHT, 8)

		closeBtn = wx.Button(self, id=wx.ID_CLOSE, label="C&lose")
		closeBtn.Bind(wx.EVT_BUTTON, lambda evt: self.EndModal(wx.ID_CLOSE))
		btnSizer.Add(closeBtn, 0)
		self.SetEscapeId(wx.ID_CLOSE)

		sizer.Add(btnSizer, 0, wx.ALIGN_RIGHT | wx.LEFT | wx.RIGHT | wx.BOTTOM, 10)
		self.SetSizer(sizer)
		self.CentreOnScreen()
		self.textCtrl.SetFocus()

	def _onCopy(self, evt):
		if api.copyToClip(self.textCtrl.GetValue()):
			ui.message("Diagnostic report copied to clipboard.")
		else:
			ui.message("Failed to copy to clipboard.")

class _ShortcutsManagerDialog(wx.Dialog):
	"""Dialog with CustomCheckListBox allowing users to choose which commands appear in NVDA Input Gestures for one device."""

	def __init__(self, parent, device: dict, current_exposed: set[str]):
		dev_name = device.get("name", "Device")
		super().__init__(parent, title=f"Manage Shortcuts - {dev_name}", size=(520, 440))
		self._choices = []  # list of (shortcut_key, display_label)

		dev_type = device.get("type") or "purifier"
		drv = get_driver(dev_type)
		dev_id = device.get("id", "default")
		if drv:
			for cmd in drv.get_flat_commands():
				s_key = make_shortcut_key(dev_id, cmd.action, cmd.value)
				self._choices.append((s_key, cmd.label))

		mainSizer = wx.BoxSizer(wx.VERTICAL)
		sHelper = guiHelper.BoxSizerHelper(self, orientation=wx.VERTICAL)

		choices_labels = [label for _, label in self._choices]
		self.checkList = sHelper.addLabeledControl(
			f"&Select commands for {dev_name} to expose in NVDA Input Gestures:",
			gui.nvdaControls.CustomCheckListBox,
			choices=choices_labels if choices_labels else ["(No commands available)"],
			size=(480, 260),
		)
		if choices_labels:
			for i, (s_key, _) in enumerate(self._choices):
				self.checkList.Check(i, s_key in current_exposed)
		else:
			self.checkList.Disable()
		self.checkList.SetSelection(0)

		sHelper.addDialogDismissButtons(self.CreateButtonSizer(wx.OK | wx.CANCEL))
		mainSizer.Add(sHelper.sizer, border=guiHelper.BORDER_FOR_DIALOGS, flag=wx.ALL)
		self.SetSizerAndFit(mainSizer)
		self.CentreOnScreen()
		self.Bind(wx.EVT_BUTTON, self._onOk, id=wx.ID_OK)
		self.checkList.SetFocus()

	def _onOk(self, evt):
		if not self._choices:
			self.result_exposed = []
		else:
			self.result_exposed = [
				s_key for i, (s_key, _) in enumerate(self._choices) if self.checkList.IsChecked(i)
			]
		self.EndModal(wx.ID_OK)

class _DeviceEditDialog(wx.Dialog):
	def __init__(self, parent, device: dict | None = None):
		is_edit = device is not None
		super().__init__(parent, title="Edit Device" if is_edit else "Add Device")
		self._orig = dict(device) if device else {}

		sizer = wx.BoxSizer(wx.VERTICAL)
		sHelper = guiHelper.BoxSizerHelper(self, sizer=sizer)

		type_labels = [label for _, label in DRIVER_CHOICES]
		self.typeChoice = sHelper.addLabeledControl(
			"Device &type:",
			wx.Choice,
			choices=type_labels,
		)
		orig_type = self._orig.get("type", "purifier")
		sel_idx = next((i for i, (t, _) in enumerate(DRIVER_CHOICES) if t == orig_type), 0)
		self.typeChoice.SetSelection(sel_idx)
		self.typeChoice.Bind(wx.EVT_CHOICE, self._onTypeChange)

		# Placed after the type, which decides the devices that are offered.
		fillBtn = sHelper.addItem(wx.Button(self, label="Fill from &account..."))
		fillBtn.Bind(wx.EVT_BUTTON, lambda evt: pick_device(self, self._selectedType(), self._fill))

		self.nameText = sHelper.addLabeledControl(
			"&Nickname (e.g. Bedroom Purifier, Living Room TV):",
			wx.TextCtrl,
			value=self._orig.get("name", ""),
		)
		self.ipText = sHelper.addLabeledControl(
			"Static &IP address (optional):",
			wx.TextCtrl,
			value=self._orig.get("ip", ""),
		)
		self.macText = sHelper.addLabeledControl(
			"&MAC address (for auto-discovery / Wake-on-LAN):",
			wx.TextCtrl,
			value=self._orig.get("mac", ""),
		)
		self.tokenText = sHelper.addLabeledControl(
			"Device to&ken (32-char hex, not needed for TV):",
			wx.TextCtrl,
			value=self._orig.get("token", ""),
		)
		self.modelText = sHelper.addLabeledControl(
			"Device M&odel (optional, auto-detected if blank):",
			wx.TextCtrl,
			value=self._orig.get("model", ""),
		)

		btnSizer = self.CreateButtonSizer(wx.OK | wx.CANCEL)
		if btnSizer:
			sizer.Add(btnSizer, 0, wx.ALIGN_RIGHT | wx.ALL, 10)

		self.SetSizerAndFit(sizer)
		self.CentreOnScreen()
		self.Bind(wx.EVT_BUTTON, self._onOk, id=wx.ID_OK)
		self._updateFieldStates()
		self.typeChoice.SetFocus()

	def _fill(self, values: dict):
		index = next((i for i, (t, _) in enumerate(DRIVER_CHOICES) if t == values["type"]), wx.NOT_FOUND)
		if index != wx.NOT_FOUND:
			self.typeChoice.SetSelection(index)
			self._updateFieldStates()
		# A nickname the person already typed is kept.
		if not self.nameText.GetValue().strip():
			self.nameText.SetValue(values["name"])
		for control, key in (
			(self.ipText, "ip"), (self.macText, "mac"), (self.tokenText, "token"), (self.modelText, "model")):
			control.SetValue(values[key])
		self.nameText.SetFocus()
		ui.message("Filled from your account. Check the fields, then press OK.")

	def _selectedType(self) -> str:
		idx = self.typeChoice.GetSelection()
		return DRIVER_CHOICES[idx][0] if idx != wx.NOT_FOUND else "purifier"

	def _onTypeChange(self, evt):
		self._updateFieldStates()

	def _updateFieldStates(self):
		drv = get_driver(self._selectedType())
		needs_token = drv.requires_token if drv else True
		self.tokenText.Enable(needs_token)
		self.modelText.Enable(needs_token)

	def _onOk(self, evt):
		dev_type = self._selectedType()
		drv = get_driver(dev_type)
		needs_token = drv.requires_token if drv else True

		name = self.nameText.GetValue().strip()
		ip = self.ipText.GetValue().strip()
		mac = self.macText.GetValue().strip()
		token = self.tokenText.GetValue().strip() if needs_token else ""
		model = self.modelText.GetValue().strip() if needs_token else ""

		if not name:
			gui.messageBox("Please enter a nickname for this device.", "Validation Error", wx.OK | wx.ICON_ERROR, self)
			self.nameText.SetFocus()
			return

		if needs_token and not ip and not mac:
			gui.messageBox(
				"Please enter at least a Static IP address or a MAC address so NVDA can locate this device.",
				"Validation Error",
				wx.OK | wx.ICON_ERROR,
				self,
			)
			self.ipText.SetFocus()
			return

		if ip and not _is_valid_ip(ip):
			gui.messageBox("Invalid IP address format. Example: 192.168.1.50", "Validation Error", wx.OK | wx.ICON_ERROR, self)
			self.ipText.SetFocus()
			return

		if mac and not _is_valid_mac(mac):
			gui.messageBox("Invalid MAC address format. Example: AA:BB:CC:DD:EE:FF", "Validation Error", wx.OK | wx.ICON_ERROR, self)
			self.macText.SetFocus()
			return

		if needs_token:
			if not token:
				gui.messageBox("Please enter the 32-character hexadecimal Device Token.", "Validation Error", wx.OK | wx.ICON_ERROR, self)
				self.tokenText.SetFocus()
				return
			if not _TOKEN_RE.match(token):
				gui.messageBox(
					"Invalid Device Token. It must be exactly 32 hexadecimal characters (0-9, a-f).",
					"Validation Error",
					wx.OK | wx.ICON_ERROR,
					self,
				)
				self.tokenText.SetFocus()
				return

		changed_hw = (
			dev_type != self._orig.get("type", "")
			or ip != self._orig.get("ip", "")
			or mac != self._orig.get("mac", "")
			or token != self._orig.get("token", "")
			or model != self._orig.get("model", "")
		)
		self.result_device = {
			"id": self._orig.get("id") or uuid.uuid4().hex[:8],
			"type": dev_type,
			"name": name,
			"ip": ip,
			"mac": mac,
			"token": token,
			"model": model,
			"protocol": "" if changed_hw else self._orig.get("protocol", ""),
		}
		self.EndModal(wx.ID_OK)

class XiaomiHomeSettingsPanel(SettingsPanel):
	title = "Xiaomi Home"

	def makeSettings(self, settingsSizer):
		cfg = load_config()
		self._devices = [dict(d) for d in cfg.get("devices", [])]
		self._exposedList = cfg.get("exposed_shortcuts")  # None or list[str]

		sHelper = guiHelper.BoxSizerHelper(self, sizer=settingsSizer)

		# A list with columns is spoken correctly when it is empty, unlike a list box.
		self.deviceList = sHelper.addLabeledControl(
			"De&vices:",
			wx.ListCtrl,
			style=wx.LC_REPORT | wx.LC_SINGLE_SEL,
			size=(640, 150),
		)
		columns = (("Name", 170), ("Type", 190), ("Address", 130), ("Model", 120), ("Protocol", 70))
		for index, (title, width) in enumerate(columns):
			self.deviceList.InsertColumn(index, title, width=self.FromDIP(width))
		self.deviceList.Bind(wx.EVT_LIST_ITEM_SELECTED, self._onSelectionChange)
		self.deviceList.Bind(wx.EVT_LIST_ITEM_DESELECTED, self._onSelectionChange)

		manageRow = guiHelper.BoxSizerHelper(self, orientation=wx.HORIZONTAL)
		self.addBtn = manageRow.addItem(wx.Button(self, label="A&dd..."))
		self.addBtn.Bind(wx.EVT_BUTTON, self._onAdd)

		self.editBtn = manageRow.addItem(wx.Button(self, label="&Edit..."))
		self.editBtn.Bind(wx.EVT_BUTTON, self._onEdit)

		self.removeBtn = manageRow.addItem(wx.Button(self, label="&Remove"))
		self.removeBtn.Bind(wx.EVT_BUTTON, self._onRemove)
		sHelper.addItem(manageRow.sizer)

		toolsRow = guiHelper.BoxSizerHelper(self, orientation=wx.HORIZONTAL)
		self.shortcutsBtn = toolsRow.addItem(wx.Button(self, label="Manage This Device &Shortcuts..."))
		self.shortcutsBtn.Bind(wx.EVT_BUTTON, self._onManageShortcuts)

		self.diagBtn = toolsRow.addItem(wx.Button(self, label="Run Dia&gnostics..."))
		self.diagBtn.Bind(wx.EVT_BUTTON, self._onRunDiagnostics)

		self.importBtn = toolsRow.addItem(wx.Button(self, label="Get devices from &Mi account..."))
		self.importBtn.Bind(wx.EVT_BUTTON, self._onImport)
		sHelper.addItem(toolsRow.sizer)

		self._refreshList(select_idx=0)

	def _deviceRow(self, dev: dict) -> tuple:
		drv = get_driver(dev.get("type", ""))
		return (
			dev.get("name", "Unnamed"),
			drv.display_name if drv else dev.get("type", "Unknown"),
			dev.get("ip") or dev.get("mac") or "Auto-scan",
			dev.get("model", ""),
			dev.get("protocol", "").upper(),
		)

	def _refreshList(self, select_idx: int | None = None):
		# An emptied list that keeps the focus is spoken as "unknown", so leave it first.
		if not self._devices and self.deviceList.HasFocus():
			self.addBtn.SetFocus()
		self.deviceList.DeleteAllItems()
		for dev in self._devices:
			self.deviceList.Append(self._deviceRow(dev))
		if self._devices:
			idx = 0 if select_idx is None else max(0, min(len(self._devices) - 1, select_idx))
			self.deviceList.Select(idx)
			self.deviceList.Focus(idx)
		self._updateButtonStates()

	def _onSelectionChange(self, evt):
		self._updateButtonStates()
		evt.Skip()

	def _updateButtonStates(self):
		idx = self.deviceList.GetFirstSelected()
		has_sel = idx != wx.NOT_FOUND and 0 <= idx < len(self._devices)
		self.editBtn.Enable(has_sel)
		self.removeBtn.Enable(has_sel)
		self.diagBtn.Enable(has_sel)
		self.shortcutsBtn.Enable(has_sel)

	def _onAdd(self, evt):
		dlg = _DeviceEditDialog(self, None)
		try:
			if dlg.ShowModal() == wx.ID_OK:
				new_dev = dlg.result_device
				self._devices.append(new_dev)
				self._refreshList(select_idx=len(self._devices) - 1)
		finally:
			try:
				dlg.Destroy()
			except RuntimeError:
				pass

	def _onEdit(self, evt):
		idx = self.deviceList.GetFirstSelected()
		if idx == wx.NOT_FOUND:
			return
		dlg = _DeviceEditDialog(self, self._devices[idx])
		try:
			if dlg.ShowModal() == wx.ID_OK:
				self._devices[idx] = dlg.result_device
				self._refreshList(select_idx=idx)
		finally:
			try:
				dlg.Destroy()
			except RuntimeError:
				pass

	def _onRemove(self, evt):
		idx = self.deviceList.GetFirstSelected()
		if idx == wx.NOT_FOUND:
			return
		dev = self._devices[idx]
		if gui.messageBox(
			f"Remove '{dev.get('name', 'this device')}'?",
			"Confirm Removal",
			wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION,
			self,
		) == wx.YES:
			removed_id = dev.get("id", "")
			self._devices.pop(idx)
			if self._exposedList is not None and removed_id:
				prefix = f"{removed_id}:"
				self._exposedList = [k for k in self._exposedList if not k.startswith(prefix)]
			self._refreshList(select_idx=idx)
			(self.deviceList if self._devices else self.addBtn).SetFocus()

	def _onManageShortcuts(self, evt):
		idx = self.deviceList.GetFirstSelected()
		if idx == wx.NOT_FOUND or not (0 <= idx < len(self._devices)):
			return
		dev = self._devices[idx]
		dev_id = dev.get("id", "default")
		temp_cfg = {"devices": self._devices, "exposed_shortcuts": self._exposedList}
		current_exposed = get_effective_exposed_shortcuts(temp_cfg)
		dlg = _ShortcutsManagerDialog(self, dev, current_exposed)
		try:
			if dlg.ShowModal() == wx.ID_OK:
				prefix = f"{dev_id}:"
				other_exposed = [k for k in current_exposed if not k.startswith(prefix)]
				self._exposedList = other_exposed + dlg.result_exposed
				ui.message(f"{len(dlg.result_exposed)} shortcut commands selected for {dev.get('name', 'device')}.")
		finally:
			try:
				dlg.Destroy()
			except RuntimeError:
				pass

	def _onRunDiagnostics(self, evt):
		idx = self.deviceList.GetFirstSelected()
		if idx == wx.NOT_FOUND or not (0 <= idx < len(self._devices)):
			return
		dev = dict(self._devices[idx])
		dev_name = dev.get("name", "device")
		self.diagBtn.Disable()

		prog_dlg = wx.ProgressDialog(
			"Running Diagnostics",
			f"Testing connection and protocol for {dev_name}, please wait...",
			maximum=100,
			parent=self,
			style=wx.PD_APP_MODAL | wx.PD_ELAPSED_TIME,
		)
		pulse_timer = wx.Timer(self)

		def _on_pulse(e):
			try:
				prog_dlg.Pulse()
			except RuntimeError:
				pass

		self.Bind(wx.EVT_TIMER, _on_pulse, pulse_timer)
		pulse_timer.Start(250)

		def worker():
			try:
				report = run_device_diagnostics(dev)
			except Exception as e:
				report = f"Diagnostics crashed unexpectedly: {e!r}"

			def show_result():
				pulse_timer.Stop()
				self.Unbind(wx.EVT_TIMER, handler=_on_pulse)
				try:
					prog_dlg.Destroy()
				except RuntimeError:
					pass
				try:
					self.diagBtn.Enable()
				except RuntimeError:
					return
				if 0 <= idx < len(self._devices) and self._devices[idx].get("id") == dev.get("id"):
					if dev.get("protocol"):
						self._devices[idx]["protocol"] = dev["protocol"]
					if dev.get("model"):
						self._devices[idx]["model"] = dev["model"]
					self._refreshList(select_idx=idx)
				update_device_metadata(dev)
				dlg = _DiagnosticDialog(self, report)
				try:
					dlg.ShowModal()
				finally:
					try:
						dlg.Destroy()
					except RuntimeError:
						pass
				try:
					self.diagBtn.SetFocus()
				except RuntimeError:
					pass

			wx.CallAfter(show_result)

		threading.Thread(target=worker, name="XiaomiHomeDiagnostics", daemon=True).start()

	def _onImport(self, evt):
		def done(added, updated):
			self._refreshList(select_idx=len(self._devices) - 1)
			self.deviceList.SetFocus()
			ui.message(f"{added} devices added, {updated} updated. Press OK to keep them.")

		import_devices(self, self._devices, done)

	def onSave(self):
		save_config({
			"devices": self._devices,
			"exposed_shortcuts": self._exposedList,
		})
		from . import refresh_plugin_shortcuts
		refresh_plugin_shortcuts()
