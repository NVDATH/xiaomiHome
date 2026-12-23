# -*- coding: utf-8 -*-
import os
import re
import tempfile
import threading
import urllib.request
import uuid
import webbrowser
import api
import gui
from gui import guiHelper
from gui.settingsDialogs import SettingsPanel
from logHandler import log
import tones
import ui
import wx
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
			"Device &Token (32-char hex, not needed for TV):",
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

		self.deviceList = sHelper.addLabeledControl(
			"&Configured devices:",
			wx.ListBox,
			choices=[],
		)
		self.deviceList.Bind(wx.EVT_LISTBOX, self._onSelectionChange)

		manageRow = guiHelper.BoxSizerHelper(self, orientation=wx.HORIZONTAL)
		self.addBtn = manageRow.addItem(wx.Button(self, label="&Add..."))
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

		self.downloadToolkitBtn = toolsRow.addItem(wx.Button(self, label="Download && Install &Mi Home Toolkit..."))
		self.downloadToolkitBtn.Bind(wx.EVT_BUTTON, self._onDownloadToolkit)
		sHelper.addItem(toolsRow.sizer)

		self._refreshList(select_idx=0)

	def _formatDeviceEntry(self, dev: dict) -> str:
		drv = get_driver(dev.get("type", ""))
		type_name = drv.display_name if drv else dev.get("type", "Unknown")
		tags = [type_name]
		if dev.get("model"):
			tags.append(dev["model"])
		if dev.get("protocol"):
			tags.append(dev["protocol"].upper())
		loc = dev.get("ip") or dev.get("mac") or "Auto-scan"
		return f"{dev.get('name', 'Unnamed')} ({loc}) [{', '.join(tags)}]"

	def _refreshList(self, select_idx: int | None = None):
		items = [self._formatDeviceEntry(d) for d in self._devices]
		self.deviceList.Set(items)
		if items:
			idx = 0 if select_idx is None else max(0, min(len(items) - 1, select_idx))
			self.deviceList.SetSelection(idx)
		self._updateButtonStates()

	def _onSelectionChange(self, evt):
		self._updateButtonStates()

	def _updateButtonStates(self):
		idx = self.deviceList.GetSelection()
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
		idx = self.deviceList.GetSelection()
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
		idx = self.deviceList.GetSelection()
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

	def _onManageShortcuts(self, evt):
		idx = self.deviceList.GetSelection()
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
		idx = self.deviceList.GetSelection()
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

	def _onDownloadToolkit(self, evt):
		self.downloadToolkitBtn.Disable()
		self._dlCancelled = False
		self._progressDlg = wx.ProgressDialog(
			"Downloading Mi Home Toolkit",
			"Checking latest release...",
			maximum=100,
			parent=self,
			style=wx.PD_APP_MODAL | wx.PD_AUTO_HIDE | wx.PD_CAN_ABORT | wx.PD_ELAPSED_TIME,
		)
		threading.Thread(target=self._fetchAndInstallToolkit, daemon=True).start()

	def _updateDownloadProgress(self, percent: int, status_msg: str) -> bool:
		"""Update wx.ProgressDialog safely from worker thread. Returns False if user clicked Cancel."""
		res = {"cont": True}
		done = threading.Event()

		def _ui_update():
			try:
				if getattr(self, "_progressDlg", None):
					if percent < 0:
						cont, _skip = self._progressDlg.Pulse(status_msg)
					else:
						cont, _skip = self._progressDlg.Update(min(100, max(0, percent)), status_msg)
					res["cont"] = cont
			except RuntimeError:
				res["cont"] = False
			finally:
				done.set()

		wx.CallAfter(_ui_update)
		done.wait(5.0)
		return res["cont"]

	def _fetchAndInstallToolkit(self):
		latest_url = "https://" + "/".join([
			"github.com",
			"ApplY3D",
			"mi-home-toolkit",
			"releases",
			"latest",
		])
		headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
		download_url = None
		target_filename = "MiHomeToolkit-windows-x64.msi"
		saved_path = None
		error_msg = None

		try:
			req = urllib.request.Request(latest_url, headers=headers)
			with urllib.request.urlopen(req, timeout=15) as resp:
				final_url = resp.geturl()
				html = resp.read().decode("utf-8", errors="replace")

			tag_match = re.search(r"/releases/tag/([^/?#]+)", final_url)
			if tag_match:
				tag = tag_match.group(1)
				ver = tag.lstrip("vV")
				for filename in (
					f"MiHomeToolkit-{ver}-windows-x64.msi",
					f"MiHomeToolkit-{ver}-windows-x64-setup.exe",
				):
					candidate = "https://" + "/".join([
						"github.com",
						"ApplY3D",
						"mi-home-toolkit",
						"releases",
						"download",
						tag,
						filename,
					])
					if filename in html or tag in final_url:
						download_url = candidate
						target_filename = filename
						break

			if not download_url:
				href_match = re.search(
					r'href="(/ApplY3D/mi-home-toolkit/releases/download/[^"]+/(MiHomeToolkit-[^"]+(?:windows-x64\.msi|windows-x64-setup\.exe)))"',
					html,
					re.IGNORECASE,
				)
				if href_match:
					download_url = "https://github.com" + href_match.group(1)
					target_filename = href_match.group(2)

			if not download_url:
				raise RuntimeError("Could not find Windows x64 installer link on release page.")

			if not self._updateDownloadProgress(0, f"Downloading {target_filename}..."):
				self._dlCancelled = True
				return

			temp_dir = os.environ.get("TEMP") or tempfile.gettempdir()
			dest_path = os.path.join(temp_dir, target_filename)
			part_path = dest_path + ".part"

			dl_req = urllib.request.Request(download_url, headers=headers)
			with urllib.request.urlopen(dl_req, timeout=30) as resp:
				total_str = resp.headers.get("Content-Length")
				total_bytes = int(total_str) if total_str and total_str.isdigit() else 0
				downloaded = 0
				last_reported_pct = -1
				last_beep_pct = -10

				with open(part_path, "wb") as out_f:
					while True:
						chunk = resp.read(65536)
						if not chunk:
							break
						out_f.write(chunk)
						downloaded += len(chunk)

						if total_bytes > 0:
							pct = int(downloaded * 100 / total_bytes)
							if pct != last_reported_pct:
								last_reported_pct = pct
								mb_done = downloaded / (1024 * 1024)
								mb_total = total_bytes / (1024 * 1024)
								if not self._updateDownloadProgress(
									pct,
									f"Downloading {target_filename}: {pct}% ({mb_done:.1f} / {mb_total:.1f} MB)",
								):
									self._dlCancelled = True
									break
								if pct - last_beep_pct >= 10:
									last_beep_pct = pct
									wx.CallAfter(tones.beep, 440 + pct * 4, 30)
						else:
							mb_done = downloaded / (1024 * 1024)
							if not self._updateDownloadProgress(
								-1,
								f"Downloading {target_filename}: {mb_done:.1f} MB...",
							):
								self._dlCancelled = True
								break

			if self._dlCancelled:
				try:
					if os.path.exists(part_path):
						os.remove(part_path)
				except OSError:
					pass
				return

			if os.path.exists(dest_path):
				try:
					os.remove(dest_path)
				except OSError:
					pass
			os.replace(part_path, dest_path)
			saved_path = dest_path

		except Exception as e:
			log.error(f"XiaomiHome: failed to download toolkit: {e!r}", exc_info=True)
			error_msg = str(e)

		def finish():
			dlg = getattr(self, "_progressDlg", None)
			self._progressDlg = None
			if dlg:
				try:
					dlg.Destroy()
				except RuntimeError:
					pass
			try:
				self.downloadToolkitBtn.Enable()
			except RuntimeError:
				pass

			if self._dlCancelled:
				ui.message("Download cancelled.")
				return

			if saved_path and os.path.exists(saved_path):
				tones.beep(880, 80)
				ui.message(f"Download complete. Launching {target_filename}...")
				try:
					os.startfile(saved_path)
				except Exception as launch_err:
					log.error(f"XiaomiHome: failed to launch installer: {launch_err!r}")
					gui.messageBox(
						f"Downloaded to:\n{saved_path}\n\nCould not launch automatically: {launch_err}",
						"Xiaomi Home",
						wx.OK | wx.ICON_INFORMATION,
					)
			else:
				if gui.messageBox(
					f"Direct download failed ({error_msg}).\n\nDo you want to open the GitHub releases page in your browser instead?",
					"Download Error",
					wx.YES_NO | wx.ICON_WARNING,
				) == wx.YES:
					webbrowser.open(latest_url)

		wx.CallAfter(finish)

	def onSave(self):
		save_config({
			"devices": self._devices,
			"exposed_shortcuts": self._exposedList,
		})
		from . import refresh_plugin_shortcuts
		refresh_plugin_shortcuts()
