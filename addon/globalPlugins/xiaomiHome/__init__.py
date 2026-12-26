# -*- coding: utf-8 -*-
import re
import threading
import globalPluginHandler
import globalVars
import gui
from gui.settingsDialogs import NVDASettingsDialog
from logHandler import log
from scriptHandler import script
import tones
import ui
import wx

try:
	from speech.priorities import Spri
except ImportError:
	Spri = None

from .core import (
	execute_device_command,
	get_effective_exposed_shortcuts,
	load_config,
	parse_shortcut_key,
)
from .drivers import get_all_drivers, get_driver
from .drivers.base import Failure
from .settings import XiaomiHomeSettingsPanel


BEEP_INTERVAL = 1.5
_SCRIPT_CATEGORY = "Xiaomi Home"

_workLock = threading.Lock()
_terminating = False
_asking = threading.Event()
_activePlugin = None

def _speak(text: str):
	if _terminating:
		return
	try:
		if Spri is not None:
			ui.message(text, speechPriority=Spri.NOW)
		else:
			ui.message(text)
	except TypeError:
		ui.message(text)

def _say(text: str):
	wx.CallAfter(_speak, text)

def _beep(done: threading.Event):
	if not done.is_set() and not _asking.is_set() and not _terminating:
		tones.beep(550, 40)

def _beeper(done: threading.Event):
	while not done.wait(BEEP_INTERVAL):
		wx.CallAfter(_beep, done)

def _askUser(prompt: str) -> str:
	answer = {"text": ""}
	finished = threading.Event()

	def show():
		gui.mainFrame.prePopup()
		try:
			dlg = wx.TextEntryDialog(gui.mainFrame, prompt, "Xiaomi Home")
			try:
				if dlg.ShowModal() == wx.ID_OK:
					answer["text"] = dlg.GetValue().strip()
			finally:
				dlg.Destroy()
		finally:
			gui.mainFrame.postPopup()
			finished.set()

	_asking.set()
	wx.CallAfter(show)
	finished.wait(120)
	_asking.clear()
	return answer["text"]

def _find_device(dev_id: str) -> dict | None:
	cfg = load_config()
	for d in cfg.get("devices", []):
		if d.get("id") == dev_id:
			return d
	return None

def _execute(dev: dict, action: str, value, ask_cb) -> str:
	def execute():
		return execute_device_command(dev, action, value, say_cb=_say, ask_cb=ask_cb)

	drv = get_driver(dev.get("type", ""))
	return drv.run(dev, action, value, execute) if drv else execute()

def _worker(dev_id: str, action: str, value, done: threading.Event):
	try:
		if not _workLock.acquire(False):
			_say("Another command is still running. Waiting for it.")
			_workLock.acquire()
		try:
			dev = _find_device(dev_id)
			if not dev:
				message = "Device not found. It may have been removed in Settings."
			else:
				cfg = load_config()
				multi = len(cfg.get("devices", [])) > 1
				prefix = f"{dev.get('name', 'Device')}: " if multi else ""
				ask_cb = _askUser if action == "pair" else None
				raw_msg = _execute(dev, action, value, ask_cb)
				message = f"{prefix}{raw_msg}" if prefix and not raw_msg.startswith(prefix) else raw_msg
		except Exception as e:
			log.error(f"XiaomiHome: command {dev_id}/{action} failed", exc_info=True)
			message = f"Unexpected error: {e}"
		finally:
			_workLock.release()
	finally:
		done.set()
	log.info(f"XiaomiHome: TEMP result {action}: {message!r}")
	_say(message)

class _RangeSliderDialog(wx.Dialog):
	"""Generic interactive slider dialog for fan speed, brightness, etc."""

	def __init__(self, parent, title: str, label: str, dev_id: str, set_action: str, min_val: int, max_val: int, initial_val: int):
		super().__init__(parent, title=title)
		self._dev_id = dev_id
		self._set_action = set_action
		self._debounceTimer = wx.Timer(self)
		self._pendingVal = None
		self._sending = False
		self._queuedVal = None
		self._closed = False

		sizer = wx.BoxSizer(wx.VERTICAL)
		lbl = wx.StaticText(self, label=label)
		sizer.Add(lbl, 0, wx.ALL, 10)

		self.slider = wx.Slider(
			self,
			value=max(min_val, min(max_val, int(initial_val))),
			minValue=min_val,
			maxValue=max_val,
			style=wx.SL_HORIZONTAL | wx.SL_LABELS,
		)
		sizer.Add(self.slider, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 10)

		btnSizer = self.CreateButtonSizer(wx.CLOSE)
		if btnSizer:
			sizer.Add(btnSizer, 0, wx.ALIGN_RIGHT | wx.ALL, 10)
		self.SetEscapeId(wx.ID_CLOSE)

		self.SetSizerAndFit(sizer)
		self.CentreOnScreen()

		self.slider.Bind(wx.EVT_SLIDER, self._onSlide)
		self.Bind(wx.EVT_TIMER, self._onDebounce, self._debounceTimer)
		self.Bind(wx.EVT_CLOSE, self._onClose)
		self.Bind(wx.EVT_BUTTON, self._onClose, id=wx.ID_CLOSE)
		self.slider.SetFocus()

	def _onSlide(self, evt):
		self._pendingVal = self.slider.GetValue()
		self._debounceTimer.StartOnce(450)
		evt.Skip()

	def _onDebounce(self, evt):
		if self._pendingVal is None or self._closed:
			return
		val = self._pendingVal
		self._pendingVal = None
		if self._sending:
			self._queuedVal = val
			return
		self._dispatchVal(val)

	def _dispatchVal(self, val: int):
		self._sending = True
		threading.Thread(target=self._workerSend, args=(val,), daemon=True).start()

	def _workerSend(self, val: int):
		try:
			dev = _find_device(self._dev_id)
			msg = execute_device_command(dev, self._set_action, val) if dev else Failure("Device not found.")
		except Exception as e:
			log.error(f"XiaomiHome: slider {self._set_action} failed", exc_info=True)
			msg = Failure(f"Unexpected error: {e}")
		wx.CallAfter(self._onSendComplete, msg)

	def _onSendComplete(self, msg: str):
		self._sending = False
		if self._closed:
			return
		if self._queuedVal is not None:
			next_val = self._queuedVal
			self._queuedVal = None
			self._dispatchVal(next_val)
		elif isinstance(msg, Failure):
			_speak(msg)

	def _onClose(self, evt):
		self._closed = True
		self._debounceTimer.Stop()
		if self._pendingVal is not None:
			start_command(self._dev_id, self._set_action, self._pendingVal)
			self._pendingVal = None
		self.EndModal(wx.ID_CLOSE)

def _open_slider_dialog(dev_id: str, action: str):
	dev = _find_device(dev_id)
	if not dev:
		_speak("Device not found.")
		return
	drv = get_driver(dev.get("type", ""))
	spec = drv.get_slider_spec(action) if drv else None
	if not spec:
		_speak("Slider control is not supported for this action.")
		return

	def fetch_and_show():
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

		def show():
			if _terminating:
				return
			gui.mainFrame.prePopup()
			try:
				dlg = _RangeSliderDialog(
					gui.mainFrame,
					title=f"{dev.get('name', 'Device')} - {spec['title']}",
					label=spec["label"],
					dev_id=dev_id,
					set_action=spec["set_action"],
					min_val=spec["min"],
					max_val=spec.get("max_miio", spec["max"]) if dev.get("protocol") == "miio" else spec["max"],
					initial_val=initial,
				)
				try:
					dlg.ShowModal()
				finally:
					try:
						dlg.Destroy()
					except RuntimeError:
						pass
			finally:
				gui.mainFrame.postPopup()

		wx.CallAfter(show)

	threading.Thread(target=fetch_and_show, name="XiaomiHomeSliderInit", daemon=True).start()

def start_command(dev_id: str, action: str, value=None):
	dev = _find_device(dev_id)
	drv = get_driver(dev.get("type", "")) if dev else None
	if drv and drv.open_action(dev_id, action):
		return
	if action.endswith("_dialog"):
		_open_slider_dialog(dev_id, action)
		return
	done = threading.Event()
	threading.Thread(target=_beeper, args=(done,), name="XiaomiHomeBeeper", daemon=True).start()
	threading.Thread(target=_worker, args=(dev_id, action, value, done), name="XiaomiHomeWorker", daemon=True).start()

def _build_driver_menu(menu: wx.Menu, entries: list, dev_id: str):
	for label, action, second in entries:
		if isinstance(second, list):
			sub = wx.Menu()
			_build_driver_menu(sub, second, dev_id)
			menu.AppendSubMenu(sub, label)
		else:
			item = menu.Append(wx.ID_ANY, label)
			menu.Bind(wx.EVT_MENU, lambda evt, d=dev_id, a=action, v=second: start_command(d, a, v), item)

def _populate_devices_menu(menu: wx.Menu):
	cfg = load_config()
	devices = cfg.get("devices", [])
	if not devices:
		item = menu.Append(wx.ID_ANY, "No devices configured (open Settings...)")
		menu.Bind(wx.EVT_MENU, lambda evt: wx.CallAfter(gui.mainFrame.popupSettingsDialog, NVDASettingsDialog, XiaomiHomeSettingsPanel), item)
		return

	if len(devices) == 1:
		dev = devices[0]
		drv = get_driver(dev.get("type", ""))
		if drv:
			_build_driver_menu(menu, drv.get_menu_entries(), dev["id"])
		return

	for dev in devices:
		drv = get_driver(dev.get("type", ""))
		if not drv:
			continue
		sub = wx.Menu()
		_build_driver_menu(sub, drv.get_menu_entries(), dev["id"])
		menu.AppendSubMenu(sub, dev.get("name", "Unnamed Device"))

def refresh_plugin_shortcuts():
	if _activePlugin is not None:
		_activePlugin.rebuild_dynamic_scripts()
		_activePlugin.rebuild_tools_menu()

class GlobalPlugin(globalPluginHandler.GlobalPlugin):

	def __init__(self):
		global _activePlugin
		super().__init__()
		_activePlugin = self
		for drv in get_all_drivers():
			drv.bind(_find_device, _speak, start_command)
		self._dynamicScriptNames = []
		NVDASettingsDialog.categoryClasses.append(XiaomiHomeSettingsPanel)
		self._toolsMenuItem = None
		self._createToolsMenu()
		self.rebuild_dynamic_scripts()

	def _createToolsMenu(self):
		toolsMenu = gui.mainFrame.sysTrayIcon.toolsMenu
		self._toolsSubMenu = wx.Menu()
		self.rebuild_tools_menu()
		self._toolsMenuItem = toolsMenu.AppendSubMenu(self._toolsSubMenu, "&Xiaomi Home")

	def rebuild_tools_menu(self):
		if not getattr(self, "_toolsSubMenu", None):
			return
		for item in list(self._toolsSubMenu.GetMenuItems()):
			self._toolsSubMenu.DestroyItem(item)
		_populate_devices_menu(self._toolsSubMenu)
		self._toolsSubMenu.AppendSeparator()
		settingsItem = self._toolsSubMenu.Append(wx.ID_ANY, "Settin&gs...")
		self._toolsSubMenu.Bind(
			wx.EVT_MENU,
			lambda e: wx.CallAfter(gui.mainFrame.popupSettingsDialog, NVDASettingsDialog, XiaomiHomeSettingsPanel),
			settingsItem,
		)

	def rebuild_dynamic_scripts(self):
		"""Dynamically attach script methods so NVDA Input Gestures discovers them via dir(self)."""
		for attr_name in self._dynamicScriptNames:
			if hasattr(self, attr_name):
				try:
					delattr(self, attr_name)
				except AttributeError:
					pass
			if hasattr(self.__class__, attr_name):
				try:
					delattr(self.__class__, attr_name)
				except AttributeError:
					pass
		self._dynamicScriptNames.clear()

		cfg = load_config()
		devices_by_id = {d.get("id"): d for d in cfg.get("devices", []) if d.get("id")}
		exposed = get_effective_exposed_shortcuts(cfg)

		for s_key in sorted(exposed):
			dev_id, action, value = parse_shortcut_key(s_key)
			dev = devices_by_id.get(dev_id)
			if not dev:
				continue
			dev_type = dev.get("type") or "purifier"
			drv = get_driver(dev_type)
			if not drv:
				continue
			cmd_label = drv.get_command_label(action, value)
			if not cmd_label:
				continue

			safe_name = re.sub(r"[^a-zA-Z0-9_]", "_", f"script_xh_{dev_id}_{action}_{value if value is not None else 'none'}")
			desc = f"{dev.get('name', 'Device')}: {cmd_label}"

			def _make_handler(d_id, act, val, description):
				def _handler(plugin_self, gesture):
					start_command(d_id, act, val)
				_handler.__doc__ = description
				_handler.category = _SCRIPT_CATEGORY
				return _handler

			handler = _make_handler(dev_id, action, value, desc)
			setattr(self.__class__, safe_name, handler)
			self._dynamicScriptNames.append(safe_name)

	@script(description="Show Xiaomi Home devices menu", category=_SCRIPT_CATEGORY)
	def script_showMenu(self, gesture):
		wx.CallAfter(self._showPopupMenu)

	def _showPopupMenu(self):
		gui.mainFrame.prePopup()
		try:
			menu = wx.Menu()
			_populate_devices_menu(menu)
			gui.mainFrame.PopupMenu(menu)
			menu.Destroy()
		finally:
			gui.mainFrame.postPopup()

	def terminate(self):
		global _terminating, _activePlugin
		_terminating = True
		_activePlugin = None
		for drv in get_all_drivers():
			drv.shutdown()
		try:
			NVDASettingsDialog.categoryClasses.remove(XiaomiHomeSettingsPanel)
		except ValueError:
			pass
		if self._toolsMenuItem is not None:
			try:
				gui.mainFrame.sysTrayIcon.toolsMenu.Remove(self._toolsMenuItem)
			except Exception:
				pass
			self._toolsMenuItem = None
		super().terminate()

# Device tokens and network commands must not be usable on secure screens.
if globalVars.appArgs.secure:
	GlobalPlugin = globalPluginHandler.GlobalPlugin  # noqa: F811
