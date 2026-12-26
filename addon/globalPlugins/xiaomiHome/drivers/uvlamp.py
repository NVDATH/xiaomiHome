# -*- coding: utf-8 -*-
"""UV-C sterilizer lamp: driver, monitor, window and alerts."""

import csv
import os
import threading
import time

import gui
import tones
import wx
from gui import guiHelper
from logHandler import log

from ..core import execute_device_command, get_data_dir
from .base import CommandDef, Failure, MiioBaseDriver

INTERVAL = 10
_MINUTE = 60
_LOST_AFTER = 3


class UvState(str):
	"""The spoken status of the lamp, carrying the values it was made from."""

	def __new__(cls, text, on, code=None, target=None, left=None, lock=None, radar=None):
		self = super().__new__(cls, text)
		self.on, self.code, self.target, self.left = on, code, target, left
		self.lock, self.radar = lock, radar
		return self


class Tracker:
	"""Turns a series of readings into events: minute, finished, early, unknown, lost, restored, gave_up."""

	FINAL = ("finished", "early", "unknown", "gave_up")

	def __init__(self, now):
		self.last = None
		self.lastAt = None
		self.expectedEnd = None
		self.failures = 0
		self.nextBeep = now + _MINUTE

	def update(self, state, now):
		if state is None:
			self.failures += 1
			if self.expectedEnd is not None and now > self.expectedEnd + 120:
				return "gave_up"
			if self.expectedEnd is None and self.failures >= 30:
				return "gave_up"
			return "lost" if self.failures == _LOST_AFTER else None
		restored = self.failures >= _LOST_AFTER
		self.failures = 0
		if state.on:
			self.last, self.lastAt = state, now
			self.expectedEnd = now + (state.left or (state.target or 45) * 60)
			if now >= self.nextBeep:
				self.nextBeep += _MINUTE
				return "minute"
			return "restored" if restored else None
		if self.last is None:
			return "early"
		gap = now - self.lastAt
		# After a long silence there is no telling whether the cycle completed.
		if gap > INTERVAL * 3:
			return "unknown"
		if self.last.code != 2 and self.last.left is not None and self.last.left - gap <= 5:
			return "finished"
		return "early"

	def remaining(self, now):
		"""Seconds left, estimated from the last reading, or None."""
		if self.last is None or self.last.left is None:
			return None
		return max(0, int(self.last.left - (now - self.lastAt)))


class Monitor:
	"""Polls one lamp on a thread. Hold .lock while sending a command to the same lamp."""

	def __init__(self, read, onEvent, interval=INTERVAL):
		self._read = read
		self._onEvent = onEvent
		self._interval = interval
		self._stopped = threading.Event()
		self.lock = threading.Lock()
		self.startedAt = time.time()
		self.tracker = Tracker(time.monotonic())

	@property
	def active(self):
		return not self._stopped.is_set()

	def start(self):
		threading.Thread(target=self._run, name="XiaomiHomeUvMonitor", daemon=True).start()

	def stop(self):
		self._stopped.set()

	def cached(self):
		"""Return (state, seconds since it was read) if it is recent enough to report, else None."""
		tracker = self.tracker
		if not self.active or tracker.last is None:
			return None
		age = time.monotonic() - tracker.lastAt
		return (tracker.last, age) if age <= self._interval + 5 and not tracker.failures else None

	def poll(self):
		with self.lock:
			if not self.active:
				return
			state = self._read()
			event = self.tracker.update(state, time.monotonic())
			if event in Tracker.FINAL:
				self.stop()
		if event:
			self._onEvent(self, event)

	def _run(self):
		# Give the lamp a moment to apply a command that was just sent.
		if self._stopped.wait(2):
			return
		while True:
			self.poll()
			if self._stopped.wait(self._interval):
				return

def _duration(seconds) -> str:
	if seconds is None:
		return "an unknown time"
	minutes, secs = divmod(int(seconds), 60)
	parts = []
	if minutes:
		parts.append(f"{minutes} minute{'' if minutes == 1 else 's'}")
	if secs or not minutes:
		parts.append(f"{secs} second{'' if secs == 1 else 's'}")
	return " ".join(parts)

def describe(action, is_on, status_code, target_time, left_time) -> str:
	"""The spoken answer to "status" or "countdown"."""
	if action == "status":
		if is_on:
			state = "counting down" if status_code == 2 else "sterilizing"
			return f"UV-C lamp is ON and {state}. {_duration(left_time)} remaining of {target_time} minutes."
		return f"UV-C lamp is OFF. Timer is set to {target_time} minutes."
	if is_on:
		if status_code == 2:
			return f"Safety countdown before turning on. {target_time} minutes scheduled."
		return f"{_duration(left_time)} remaining out of {target_time} minutes."
	return f"Lamp is OFF. No active countdown (Timer set to {target_time} minutes)."

_DURATIONS = (15, 30, 45)


class UvWindow(wx.Dialog):
	"""controller provides state(), command(action, value), refresh(), minuteBeep and closed(window)."""

	def __init__(self, parent, name, controller):
		super().__init__(parent, title=f"{name} - UV-C Lamp")
		self._controller = controller
		self._shown = None
		helper = guiHelper.BoxSizerHelper(self, orientation=wx.VERTICAL)
		# Multiline, because Tab skips a single-line read-only field.
		self.status = helper.addLabeledControl(
			"&Status:", wx.TextCtrl, style=wx.TE_MULTILINE | wx.TE_READONLY, size=(420, 70))
		# addLabeledControl does not support wx.Gauge.
		helper.addItem(wx.StaticText(self, label="Cycle progress:"))
		self.gauge = helper.addItem(wx.Gauge(self, range=100, size=(420, 20)))
		self.duration = helper.addLabeledControl(
			"D&uration:", wx.Choice, choices=[f"{m} minutes" for m in _DURATIONS])
		self.duration.SetSelection(0)
		buttons = guiHelper.ButtonHelper(wx.HORIZONTAL)
		buttons.addButton(self, label="S&tart").Bind(wx.EVT_BUTTON, self._onStart)
		buttons.addButton(self, label="St&op").Bind(wx.EVT_BUTTON, lambda evt: controller.command("off"))
		buttons.addButton(self, label="&Refresh").Bind(wx.EVT_BUTTON, lambda evt: controller.refresh())
		close = buttons.addButton(self, id=wx.ID_CLOSE, label="C&lose")
		close.Bind(wx.EVT_BUTTON, lambda evt: self.Close())
		helper.addItem(buttons)
		self.minuteBeep = helper.addItem(wx.CheckBox(self, label="&Beep every minute while running"))
		self.minuteBeep.SetValue(controller.minuteBeep)
		self.minuteBeep.Bind(wx.EVT_CHECKBOX, self._onMinuteBeep)
		self.childLock = helper.addItem(wx.CheckBox(self, label="&Child lock"))
		self.childLock.Bind(
			wx.EVT_CHECKBOX, lambda evt: controller.command("lock" if self.childLock.GetValue() else "unlock"))
		self.radar = helper.addItem(wx.CheckBox(self, label="Human presence r&adar"))
		self.radar.Bind(wx.EVT_CHECKBOX, self._onRadar)
		sizer = wx.BoxSizer(wx.VERTICAL)
		sizer.Add(helper.sizer, border=guiHelper.BORDER_FOR_DIALOGS, flag=wx.ALL)
		self.SetSizerAndFit(sizer)
		self.CentreOnScreen()
		self.SetEscapeId(wx.ID_CLOSE)
		self.Bind(wx.EVT_CLOSE, self._onClose)
		self._timer = wx.Timer(self)
		self.Bind(wx.EVT_TIMER, lambda evt: self.update(), self._timer)
		self._timer.Start(1000)
		self.status.SetValue("Reading the lamp...")
		self.status.SetFocus()

	def update(self):
		"""Show a new reading. Unchanged readings are left alone, so braille does not jump."""
		state = self._controller.state()
		if state is None or state is self._shown:
			return
		first = self._shown is None
		self._shown = state
		text = str(state)
		if getattr(state, "on", None) is not None:
			text += f" Checked at {time.strftime('%H:%M:%S')}."
		self.status.SetValue(text)
		if getattr(state, "on", None) is None:
			return
		if state.on and state.target and state.left is not None:
			full = state.target * 60
			if self.gauge.GetRange() != full:
				self.gauge.SetRange(full)
			self.gauge.SetValue(max(0, min(full, full - state.left)))
		else:
			self.gauge.SetValue(0)
		if first and state.target in _DURATIONS:
			self.duration.SetSelection(_DURATIONS.index(state.target))
		if state.lock is not None:
			self.childLock.SetValue(bool(state.lock))
		if state.radar is not None:
			self.radar.SetValue(bool(state.radar))

	def _onStart(self, evt):
		self._controller.command("start", _DURATIONS[self.duration.GetSelection()])

	def _onMinuteBeep(self, evt):
		self._controller.minuteBeep = self.minuteBeep.GetValue()

	def _onRadar(self, evt):
		if not self.radar.GetValue() and gui.messageBox(
			"The radar protects people from UV-C light. Turn it off only if nobody, and no pet, "
			"can enter the room. Turn it off?",
			"UV-C Lamp", wx.YES_NO | wx.NO_DEFAULT | wx.ICON_WARNING, self) != wx.YES:
			self.radar.SetValue(True)
			return
		self._controller.command("radar_on" if self.radar.GetValue() else "radar_off")

	def _onClose(self, evt):
		self._timer.Stop()
		self._controller.closed(self)
		self.Destroy()

class UvController:
	"""One per lamp."""

	def __init__(self, devId, findDevice, say, startCommand):
		self.devId = devId
		self._findDevice = findDevice
		self._say = say
		self._startCommand = startCommand
		self.monitor = None
		self.window = None
		self.minuteBeep = True
		self._lastState = None
		self._stopped = False

	def read(self):
		"""Ask the lamp now. Return a UvState, or None when it cannot be read."""
		try:
			device = self._findDevice(self.devId)
			result = execute_device_command(device, "poll") if device else None
		except Exception:
			log.error("XiaomiHome: cannot read the UV lamp", exc_info=True)
			return None
		if not isinstance(result, UvState):
			return None
		self._lastState = result
		return result

	def watch(self):
		"""Start watching, replacing an earlier watch."""
		self.unwatch()
		if not self._stopped:
			self.monitor = Monitor(self.read, self._onMonitorEvent)
			self.monitor.start()

	def unwatch(self):
		if self.monitor is not None:
			self.monitor.stop()

	def shutdown(self):
		self._stopped = True
		self.unwatch()
		if self.window is not None:
			self.window.Close()

	def cachedText(self, action):
		"""The status from the last poll, or None if the lamp has to be asked."""
		cached = self.monitor.cached() if self.monitor else None
		if cached is None:
			return None
		state, age = cached
		left = None if state.left is None else max(0, int(state.left - age))
		return describe(action, state.on, state.code, state.target, left)

	# Window interface

	def state(self):
		return self._lastState

	def refresh(self):
		def work():
			monitoring = self.monitor is not None and self.monitor.active
			if monitoring:
				with self.monitor.lock:
					state = self.read()
			else:
				state = self.read()
			if state is None:
				self._lastState = "The lamp cannot be reached, so its state is unknown."
				wx.CallAfter(self._say, self._lastState)
			# A lamp switched on elsewhere is watched from now on.
			elif state.on and not monitoring:
				wx.CallAfter(self.watch)

		threading.Thread(target=work, name="XiaomiHomeUvRefresh", daemon=True).start()

	def command(self, action, value=None):
		self._startCommand(self.devId, action, value)

	def closed(self, window):
		if self.window is window:
			self.window = None

	def showWindow(self):
		if self.window is not None:
			self.window.Raise()
			return
		device = self._findDevice(self.devId)
		if not device:
			return
		self._lastState = None
		gui.mainFrame.prePopup()
		try:
			self.window = UvWindow(gui.mainFrame, device.get("name", "UV-C Lamp"), self)
			self.window.Show()
			self.window.Raise()
		finally:
			gui.mainFrame.postPopup()
		self.refresh()

	# Monitor events

	def _onMonitorEvent(self, monitor, event):
		wx.CallAfter(self._handle, monitor, event)

	def _handle(self, monitor, event):
		if self._stopped:
			return
		device = self._findDevice(self.devId) or {}
		name = device.get("name", "UV-C lamp")
		tracker = monitor.tracker
		if event == "minute":
			if self.minuteBeep:
				tones.beep(880, 60)
			return
		if event == "finished":
			tones.beep(660, 150)
			wx.CallLater(300, tones.beep, 660, 150)
			self._say(f"{name}: UV cycle finished.")
		elif event == "early":
			tones.beep(220, 1500)
			left = tracker.remaining(tracker.lastAt) if tracker.last else None
			detail = f" with about {left // 60} minutes {left % 60} seconds left" if left else ""
			self._say(f"Warning. {name} switched off early{detail}.")
		elif event == "unknown":
			tones.beep(220, 800)
			self._say(f"{name} is off now. Contact was lost, so it is not known whether the cycle finished.")
		elif event in ("lost", "gave_up"):
			for delay in (0, 250, 500):
				wx.CallLater(delay + 1, tones.beep, 330, 150)
			ending = " Monitoring stopped." if event == "gave_up" else ""
			self._say(f"Cannot reach {name}. Its state is unknown; do not assume it is off.{ending}")
		elif event == "restored":
			self._say(f"Contact with {name} restored.")
		if event in tracker.FINAL:
			self._writeRun(monitor, event)

	def _writeRun(self, monitor, result):
		tracker = monitor.tracker
		last = tracker.last
		path = os.path.join(get_data_dir(), "uv_runs.csv")
		row = [
			time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(monitor.startedAt)),
			time.strftime("%Y-%m-%d %H:%M:%S"),
			result,
			"" if last is None else last.left,
			"" if last is None else last.code,
			"" if last is None else last.radar,
		]
		try:
			new = not os.path.exists(path)
			with open(path, "a", encoding="utf-8-sig" if new else "utf-8", newline="") as f:
				writer = csv.writer(f)
				if new:
					writer.writerow(["started", "ended", "result", "seconds_left_at_last_check", "status_code", "radar"])
				writer.writerow(row)
		except OSError:
			log.error("XiaomiHome: cannot write uv_runs.csv", exc_info=True)

class UvLampDriver(MiioBaseDriver):
	device_type = "uvlamp"
	display_name = "UV-C Sterilizer Lamp"
	requires_token = True

	def __init__(self):
		self._controllers = {}
		self._host = None

	def bind(self, find_device, say, start_command):
		self._host = (find_device, say, start_command)

	def _controller(self, dev_id: str) -> UvController:
		if dev_id not in self._controllers:
			self._controllers[dev_id] = UvController(dev_id, *self._host)
		return self._controllers[dev_id]

	def open_action(self, dev_id: str, action: str) -> bool:
		if action != "uv_window":
			return False
		wx.CallAfter(lambda: self._controller(dev_id).showWindow())
		return True

	def run(self, device: dict, action: str, value, execute) -> str:
		"""Run a command, and start or end the monitoring that goes with it."""
		uv = self._controller(device["id"])
		if action in ("status", "countdown"):
			cached = uv.cachedText(action)
			if cached:
				return cached
		monitor = uv.monitor
		# Keep the monitor from polling while the command is sent.
		if monitor is not None:
			monitor.lock.acquire()
		try:
			result = execute()
			if not isinstance(result, Failure):
				if action == "off":
					uv.unwatch()
				elif action in ("on", "start"):
					uv.watch()
		finally:
			if monitor is not None:
				monitor.lock.release()
		if uv.window is not None and action not in ("status", "countdown"):
			uv.refresh()
		return result

	def shutdown(self):
		for controller in self._controllers.values():
			controller.shutdown()
		self._controllers.clear()

	def get_menu_entries(self) -> list:
		return [
			("&Status", "status", None),
			("&Countdown", "countdown", None),
			("&Window...", "uv_window", None),
			("Turn &on", "on", None),
			("Turn o&ff", "off", None),
			("Set &timer", None, [
				("&15 minutes", "time", 15),
				("&30 minutes", "time", 30),
				("&45 minutes", "time", 45),
			]),
			("Child &lock", None, [
				("&Enable", "lock", None),
				("&Disable", "unlock", None),
			]),
			("&Radar", None, [
				("&Enable", "radar_on", None),
				("&Disable", "radar_off", None),
			]),
		]

	def get_flat_commands(self) -> list[CommandDef]:
		return [
			CommandDef("Status", "status", None, default_shortcut=True),
			CommandDef("Countdown check", "countdown", None, default_shortcut=True),
			CommandDef("Open lamp window", "uv_window", None, default_shortcut=False),
			CommandDef("Turn ON", "on", None, default_shortcut=False),
			CommandDef("Turn OFF", "off", None, default_shortcut=True),
			CommandDef("Set timer: 15 minutes", "time", 15, default_shortcut=False),
			CommandDef("Set timer: 30 minutes", "time", 30, default_shortcut=False),
			CommandDef("Set timer: 45 minutes", "time", 45, default_shortcut=False),
			CommandDef("Child lock: Enable", "lock", None, default_shortcut=False),
			CommandDef("Child lock: Disable", "unlock", None, default_shortcut=False),
			CommandDef("Radar: Enable", "radar_on", None, default_shortcut=False),
			CommandDef("Radar: Disable", "radar_off", None, default_shortcut=False),
		]

	def _guess_protocol(self, model: str) -> str:
		return "miot"

	def _create_instance(self, miio, ip: str, token: str, protocol: str, model: str):
		return miio.MiotDevice(ip=ip, token=token, model=model or None)

	def _run_action(self, lamp, protocol: str, action: str, value=None) -> str:
		def prop(piid):
			return self._get_prop(lamp, 2, piid)

		if action in ("status", "countdown", "poll"):
			is_on, status_code, target_time, left_time = prop(2), prop(3), prop(6), prop(7)
			if is_on is None:
				return Failure("UV-C lamp state could not be read. Do not assume it is off.")
			# The lamp reports the timer setting in minutes and the remaining time in seconds.
			text = describe("status" if action == "poll" else action, is_on, status_code, target_time, left_time)
			if action != "poll":
				return text
			return UvState(
				text, bool(is_on), status_code, target_time, left_time,
				lock=self._get_prop(lamp, 4, 1), radar=self._get_prop(lamp, 5, 1))

		if action == "start":
			minutes = int(value)
			self._set_prop(lamp, 2, 6, minutes)
			self._set_prop(lamp, 2, 2, True)
			return f"UV-C lamp turned ON for {minutes} minutes. Please leave the room immediately."

		if action == "on":
			self._set_prop(lamp, 2, 2, True)
			return "UV-C lamp turned ON. Please leave the room immediately."

		if action == "off":
			self._set_prop(lamp, 2, 2, False)
			return "UV-C lamp turned OFF."

		if action == "time":
			minutes = int(value)
			self._set_prop(lamp, 2, 6, minutes)
			return f"UV-C lamp timer set to {minutes} minutes."

		if action == "lock":
			self._set_prop(lamp, 4, 1, True)
			return "Child lock enabled."

		if action == "unlock":
			self._set_prop(lamp, 4, 1, False)
			return "Child lock disabled."

		if action == "radar_on":
			self._set_prop(lamp, 5, 1, True)
			return "Human presence radar enabled."

		if action == "radar_off":
			self._set_prop(lamp, 5, 1, False)
			return "Human presence radar disabled."

		raise ValueError(f"Unknown UV-C action: {action!r}")
