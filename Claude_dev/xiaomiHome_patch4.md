# Xiaomi Home patch 4 (UV-C lamp monitor)

Add the three new files first. Files to open before applying:
- globalPlugins/XiaomiHome/__init__.py (the main one, NOT drivers/__init__.py)
- globalPlugins/XiaomiHome/drivers/uvlamp.py

@@@ PATCH 1/10 | globalPlugins/XiaomiHome/drivers/uvlamp.py | UV-C monitor step 1
@@@ OLD
from .base import CommandDef, MiioBaseDriver
@@@ NEW
from ..uvmonitor import UvState
from .base import CommandDef, Failure, MiioBaseDriver
@@@ END

@@@ PATCH 2/10 | globalPlugins/XiaomiHome/drivers/uvlamp.py | UV-C monitor step 2
@@@ OLD
class UvLampDriver(MiioBaseDriver):
@@@ NEW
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

class UvLampDriver(MiioBaseDriver):
@@@ END

@@@ PATCH 3/10 | globalPlugins/XiaomiHome/drivers/uvlamp.py | UV-C monitor step 3
@@@ OLD
			("&Countdown", "countdown", None),
@@@ NEW
			("&Countdown", "countdown", None),
			("&Window...", "uv_window", None),
@@@ END

@@@ PATCH 4/10 | globalPlugins/XiaomiHome/drivers/uvlamp.py | UV-C monitor step 4
@@@ OLD
			CommandDef("Countdown check", "countdown", None, default_shortcut=True),
@@@ NEW
			CommandDef("Countdown check", "countdown", None, default_shortcut=True),
			CommandDef("Open lamp window", "uv_window", None, default_shortcut=False),
@@@ END

@@@ PATCH 5/10 | globalPlugins/XiaomiHome/drivers/uvlamp.py | UV-C monitor step 5
@@@ OLD
		if action in ("status", "countdown"):
			is_on, status_code, target_time, left_time = prop(2), prop(3), prop(6), prop(7)
			if is_on is None:
				return "UV-C lamp state could not be read. Do not assume it is off."
			# The lamp reports the timer setting in minutes and the remaining time in seconds.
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
@@@ NEW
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
@@@ END

@@@ PATCH 6/10 | globalPlugins/XiaomiHome/__init__.py | UV-C monitor step 6
@@@ OLD
from .settings import XiaomiHomeSettingsPanel
@@@ NEW
from .settings import XiaomiHomeSettingsPanel
from .uvcontrol import UvController
@@@ END

@@@ PATCH 7/10 | globalPlugins/XiaomiHome/__init__.py | UV-C monitor step 7
@@@ OLD
def _worker(dev_id: str, action: str, value, done: threading.Event):
@@@ NEW
_uvControllers = {}

def _uv(dev_id: str) -> UvController:
	if dev_id not in _uvControllers:
		_uvControllers[dev_id] = UvController(dev_id, _find_device, _speak, start_command)
	return _uvControllers[dev_id]

def _execute(dev: dict, action: str, value, ask_cb) -> str:
	"""Run a command; for a UV lamp also start or end its monitoring."""
	if dev.get("type") != "uvlamp":
		return execute_device_command(dev, action, value, say_cb=_say, ask_cb=ask_cb)
	uv = _uv(dev["id"])
	if action in ("status", "countdown"):
		cached = uv.cachedText(action)
		if cached:
			return cached
	monitor = uv.monitor
	# Keep the monitor from polling while the command is sent.
	if monitor is not None:
		monitor.lock.acquire()
	try:
		result = execute_device_command(dev, action, value, say_cb=_say, ask_cb=ask_cb)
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

def _worker(dev_id: str, action: str, value, done: threading.Event):
@@@ END

@@@ PATCH 8/10 | globalPlugins/XiaomiHome/__init__.py | UV-C monitor step 8
@@@ OLD
				raw_msg = execute_device_command(dev, action, value, say_cb=_say, ask_cb=ask_cb)
@@@ NEW
				raw_msg = _execute(dev, action, value, ask_cb)
@@@ END

@@@ PATCH 9/10 | globalPlugins/XiaomiHome/__init__.py | UV-C monitor step 9
@@@ OLD
def start_command(dev_id: str, action: str, value=None):
@@@ NEW
def start_command(dev_id: str, action: str, value=None):
	if action == "uv_window":
		wx.CallAfter(lambda: _uv(dev_id).showWindow())
		return
@@@ END

@@@ PATCH 10/10 | globalPlugins/XiaomiHome/__init__.py | UV-C monitor step 10
@@@ OLD
		_terminating = True
		_activePlugin = None
@@@ NEW
		_terminating = True
		_activePlugin = None
		for controller in _uvControllers.values():
			controller.shutdown()
		_uvControllers.clear()
@@@ END
