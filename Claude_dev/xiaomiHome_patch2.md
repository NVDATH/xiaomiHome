# Xiaomi Home patch 2

Files to open before applying:
- globalPlugins/XiaomiHome/__init__.py (the main one, NOT drivers/__init__.py)
- globalPlugins/XiaomiHome/core.py
- globalPlugins/XiaomiHome/settings.py
- globalPlugins/XiaomiHome/drivers/base.py
- globalPlugins/XiaomiHome/drivers/fan.py
- globalPlugins/XiaomiHome/drivers/light.py
- globalPlugins/XiaomiHome/drivers/vacuum.py

@@@ PATCH 1/30 | globalPlugins/XiaomiHome/drivers/base.py | Failure message type
@@@ OLD
@dataclass
class CommandDef:
@@@ NEW
class Failure(str):
	"""A message saying a command did not work, recognisable in any language."""

@dataclass
class CommandDef:
@@@ END

@@@ PATCH 2/30 | globalPlugins/XiaomiHome/drivers/base.py | Mark token, library and candidate failures
@@@ OLD
			return f"{dev_name}: token is missing. Please configure it in NVDA Settings > Xiaomi Home."
@@@ NEW
			return Failure(f"{dev_name}: token is missing. Please configure it in NVDA Settings > Xiaomi Home.")
@@@ END

@@@ PATCH 3/30 | globalPlugins/XiaomiHome/drivers/base.py | Mark library failure
@@@ OLD
			return f"Failed to load python-miio library: {e}"
@@@ NEW
			return Failure(f"Failed to load python-miio library: {e}")
@@@ END

@@@ PATCH 4/30 | globalPlugins/XiaomiHome/drivers/base.py | Mark rejection on a known address
@@@ OLD
				save_cached_ip(dev_id, ip)
				return res
			except rejected as e:
				return f"{dev_name} rejected the command: {e}"
@@@ NEW
				save_cached_ip(dev_id, ip)
				return res
			except rejected as e:
				return Failure(f"{dev_name} rejected the command: {e}")
@@@ END

@@@ PATCH 5/30 | globalPlugins/XiaomiHome/drivers/base.py | Mark search and connection failures
@@@ OLD
			return f"{dev_name} not reachable at configured IP and MAC address is missing for scan."

		if say_cb:
			say_cb(f"Searching the network for {dev_name}...")

		fresh_ip = scan_ip_by_mac(mac, dev_id)
		if not fresh_ip:
			return f"{dev_name} not found on the network. Please check power and Wi-Fi connection."

		try:
			return self._exec_with_auto_protocol(miio, fresh_ip, token, device, action, value, on_detected_cb=on_detected_cb)
		except rejected as e:
			return f"{dev_name} rejected the command: {e}"
		except no_answer as e:
			return f"Connection failed: {e}"
@@@ NEW
			return Failure(f"{dev_name} not reachable at configured IP and MAC address is missing for scan.")

		if say_cb:
			say_cb(f"Searching the network for {dev_name}...")

		fresh_ip = scan_ip_by_mac(mac, dev_id)
		if not fresh_ip:
			return Failure(f"{dev_name} not found on the network. Please check power and Wi-Fi connection.")

		try:
			return self._exec_with_auto_protocol(miio, fresh_ip, token, device, action, value, on_detected_cb=on_detected_cb)
		except rejected as e:
			return Failure(f"{dev_name} rejected the command: {e}")
		except no_answer as e:
			return Failure(f"Connection failed: {e}")
@@@ END

@@@ PATCH 6/30 | globalPlugins/XiaomiHome/__init__.py | Import globalVars and Failure
@@@ OLD
import globalPluginHandler
import gui
@@@ NEW
import globalPluginHandler
import globalVars
import gui
@@@ END

@@@ PATCH 7/30 | globalPlugins/XiaomiHome/__init__.py | Import Failure
@@@ OLD
from .drivers import get_driver
@@@ NEW
from .drivers import get_driver
from .drivers.base import Failure
@@@ END

@@@ PATCH 8/30 | globalPlugins/XiaomiHome/__init__.py | A slider send that fails is spoken and does not block later sends
@@@ OLD
		dev = _find_device(self._dev_id)
		msg = execute_device_command(dev, self._set_action, val) if dev else "Device not found."
		wx.CallAfter(self._onSendComplete, msg)
@@@ NEW
		try:
			dev = _find_device(self._dev_id)
			msg = execute_device_command(dev, self._set_action, val) if dev else Failure("Device not found.")
		except Exception as e:
			log.error(f"XiaomiHome: slider {self._set_action} failed", exc_info=True)
			msg = Failure(f"Unexpected error: {e}")
		wx.CallAfter(self._onSendComplete, msg)
@@@ END

@@@ PATCH 9/30 | globalPlugins/XiaomiHome/__init__.py | Detect failures without English words
@@@ OLD
		elif "error" in msg.lower() or "failed" in msg.lower() or "rejected" in msg.lower():
@@@ NEW
		elif isinstance(msg, Failure):
@@@ END

@@@ PATCH 10/30 | globalPlugins/XiaomiHome/__init__.py | Say why the slider cannot open
@@@ OLD
		raw = execute_device_command(dev, spec["get_action"], None)
		try:
			initial = int(raw)
		except (TypeError, ValueError):
			initial = spec["default"]
@@@ NEW
		try:
			raw = execute_device_command(dev, spec["get_action"], None, say_cb=_say)
		except Exception as e:
			log.error(f"XiaomiHome: cannot read the value for {action}", exc_info=True)
			raw = Failure(f"Unexpected error: {e}")
		if isinstance(raw, Failure):
			_say(raw)
			return
		try:
			initial = int(raw)
		except (TypeError, ValueError):
			initial = spec["default"]
@@@ END

@@@ PATCH 11/30 | globalPlugins/XiaomiHome/__init__.py | Settings mnemonic in the Tools submenu
@@@ OLD
		settingsItem = self._toolsSubMenu.Append(wx.ID_ANY, "&Settings...")
@@@ NEW
		settingsItem = self._toolsSubMenu.Append(wx.ID_ANY, "Settin&gs...")
@@@ END

@@@ PATCH 12/30 | globalPlugins/XiaomiHome/__init__.py | Do nothing on secure screens
@@@ OLD
			try:
				gui.mainFrame.sysTrayIcon.toolsMenu.Remove(self._toolsMenuItem)
			except Exception:
				pass
			self._toolsMenuItem = None
		super().terminate()
@@@ NEW
			try:
				gui.mainFrame.sysTrayIcon.toolsMenu.Remove(self._toolsMenuItem)
			except Exception:
				pass
			self._toolsMenuItem = None
		super().terminate()

# Device tokens and network commands must not be usable on secure screens.
if globalVars.appArgs.secure:
	GlobalPlugin = globalPluginHandler.GlobalPlugin  # noqa: F811
@@@ END

@@@ PATCH 13/30 | globalPlugins/XiaomiHome/core.py | Import time
@@@ OLD
import sys
import types
@@@ NEW
import sys
import time
import types
@@@ END

@@@ PATCH 14/30 | globalPlugins/XiaomiHome/core.py | Keep a damaged config file
@@@ OLD
		if not isinstance(data, dict):
			return default
		devices = data.get("devices")
@@@ NEW
		if not isinstance(data, dict):
			raise ValueError("config.json does not hold an object")
		devices = data.get("devices")
@@@ END

@@@ PATCH 15/30 | globalPlugins/XiaomiHome/core.py | Set a damaged file aside and save atomically
@@@ OLD
		return {"devices": devices, "exposed_shortcuts": exposed}
	except Exception:
		return default
@@@ NEW
		return {"devices": devices, "exposed_shortcuts": exposed}
	except ValueError:
		# Damaged content: move it away so that the next save cannot destroy the tokens in it.
		backup = f"{_CONFIG_PATH}.{int(time.time())}.bad"
		logging.getLogger(__name__).error(f"XiaomiHome: config.json is damaged, kept as {backup}", exc_info=True)
		try:
			os.replace(_CONFIG_PATH, backup)
		except OSError:
			pass
		return default
	except Exception:
		logging.getLogger(__name__).error("XiaomiHome: cannot read config.json", exc_info=True)
		return default
@@@ END

@@@ PATCH 16/30 | globalPlugins/XiaomiHome/core.py | Write to a temporary file first
@@@ OLD
		with open(_CONFIG_PATH, "w", encoding="utf-8") as f:
			json.dump(cfg, f, indent=2, ensure_ascii=False)
	except OSError:
		pass
@@@ NEW
		temp_path = _CONFIG_PATH + ".tmp"
		with open(temp_path, "w", encoding="utf-8") as f:
			json.dump(cfg, f, indent=2, ensure_ascii=False)
		os.replace(temp_path, _CONFIG_PATH)
	except OSError:
		logging.getLogger(__name__).error("XiaomiHome: cannot save config.json", exc_info=True)
@@@ END

@@@ PATCH 17/30 | globalPlugins/XiaomiHome/settings.py | Device type and Token mnemonics
@@@ OLD
			"Device &Token (32-char hex, not needed for TV):",
@@@ NEW
			"Device to&ken (32-char hex, not needed for TV):",
@@@ END

@@@ PATCH 18/30 | globalPlugins/XiaomiHome/settings.py | Device list with columns
@@@ OLD
		self.deviceList = sHelper.addLabeledControl(
			"&Configured devices:",
			wx.ListBox,
			choices=[],
		)
		self.deviceList.Bind(wx.EVT_LISTBOX, self._onSelectionChange)
@@@ NEW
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
@@@ END

@@@ PATCH 19/30 | globalPlugins/XiaomiHome/settings.py | Add button mnemonic
@@@ OLD
		self.addBtn = manageRow.addItem(wx.Button(self, label="&Add..."))
@@@ NEW
		self.addBtn = manageRow.addItem(wx.Button(self, label="A&dd..."))
@@@ END

@@@ PATCH 20/30 | globalPlugins/XiaomiHome/settings.py | Fill the column list
@@@ OLD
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
@@@ NEW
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
@@@ END

@@@ PATCH 21/30 | globalPlugins/XiaomiHome/settings.py | Edit uses the selected row
@@@ OLD
	def _onEdit(self, evt):
		idx = self.deviceList.GetSelection()
@@@ NEW
	def _onEdit(self, evt):
		idx = self.deviceList.GetFirstSelected()
@@@ END

@@@ PATCH 22/30 | globalPlugins/XiaomiHome/settings.py | Remove uses the selected row
@@@ OLD
	def _onRemove(self, evt):
		idx = self.deviceList.GetSelection()
@@@ NEW
	def _onRemove(self, evt):
		idx = self.deviceList.GetFirstSelected()
@@@ END

@@@ PATCH 23/30 | globalPlugins/XiaomiHome/settings.py | Keep focus usable after removing
@@@ OLD
				self._exposedList = [k for k in self._exposedList if not k.startswith(prefix)]
			self._refreshList(select_idx=idx)
@@@ NEW
				self._exposedList = [k for k in self._exposedList if not k.startswith(prefix)]
			self._refreshList(select_idx=idx)
			(self.deviceList if self._devices else self.addBtn).SetFocus()
@@@ END

@@@ PATCH 24/30 | globalPlugins/XiaomiHome/settings.py | Shortcuts use the selected row
@@@ OLD
	def _onManageShortcuts(self, evt):
		idx = self.deviceList.GetSelection()
@@@ NEW
	def _onManageShortcuts(self, evt):
		idx = self.deviceList.GetFirstSelected()
@@@ END

@@@ PATCH 25/30 | globalPlugins/XiaomiHome/settings.py | Diagnostics use the selected row
@@@ OLD
	def _onRunDiagnostics(self, evt):
		idx = self.deviceList.GetSelection()
@@@ NEW
	def _onRunDiagnostics(self, evt):
		idx = self.deviceList.GetFirstSelected()
@@@ END

@@@ PATCH 26/30 | globalPlugins/XiaomiHome/settings.py | Ask before running the installer
@@@ OLD
				ui.message(f"Download complete. Launching {target_filename}...")
				try:
@@@ NEW
				if gui.messageBox(
					f"Downloaded to:\n{saved_path}\n\nThis installer comes from the ApplY3D/mi-home-toolkit project on GitHub. Run it now?",
					"Xiaomi Home",
					wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION,
				) != wx.YES:
					return
				ui.message(f"Launching {target_filename}...")
				try:
@@@ END

@@@ PATCH 27/30 | globalPlugins/XiaomiHome/drivers/fan.py | Fan speed mnemonic
@@@ OLD
			("Fan &speed...", "speed_dialog", None),
@@@ NEW
			("Fan spee&d...", "speed_dialog", None),
@@@ END

@@@ PATCH 28/30 | globalPlugins/XiaomiHome/drivers/fan.py | LED On and Off mnemonics
@@@ OLD
			("&LED", None, [
				("&On", "led_on", None),
				("&Off", "led_off", None),
@@@ NEW
			("&LED", None, [
				("&On", "led_on", None),
				("O&ff", "led_off", None),
@@@ END

@@@ PATCH 29/30 | globalPlugins/XiaomiHome/drivers/light.py | Toggle and temperature mnemonics
@@@ OLD
			("Color &temperature", None, [
@@@ NEW
			("&Color temperature", None, [
@@@ END

@@@ PATCH 30/30 | globalPlugins/XiaomiHome/drivers/vacuum.py | Vacuum mnemonics
@@@ OLD
			("&Start cleaning", "start", None),
			("&Pause", "pause", None),
			("&Stop", "stop", None),
			("Return to &dock (Charge)", "home", None),
			("&Find robot (Locate)", "find", None),
			("Fan &power...", "fanspeed_dialog", None),
@@@ NEW
			("Start &cleaning", "start", None),
			("&Pause", "pause", None),
			("S&top", "stop", None),
			("Return to &dock (Charge)", "home", None),
			("&Find robot (Locate)", "find", None),
			("Fan po&wer...", "fanspeed_dialog", None),
@@@ END
