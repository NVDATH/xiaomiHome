# Xiaomi Home patch 7 (one file for the UV lamp)

First replace drivers/uvlamp.py with the new file, and delete uvmonitor.py, uvwindow.py and uvcontrol.py.
Files to open before applying:
- globalPlugins/XiaomiHome/__init__.py (the main one, NOT drivers/__init__.py)
- globalPlugins/XiaomiHome/drivers/base.py

@@@ PATCH 1/7 | globalPlugins/XiaomiHome/drivers/base.py | Driver hooks
@@@ OLD
	def get_slider_spec(self, dialog_action: str) -> dict | None:
@@@ NEW
	# Hooks for a driver with behaviour of its own, such as a window or monitoring.

	def bind(self, find_device, say, start_command):
		"""Receive the plugin functions a driver may need."""

	def open_action(self, dev_id: str, action: str) -> bool:
		"""Handle an action that opens something; return False for an ordinary command."""
		return False

	def run(self, device: dict, action: str, value, execute) -> str:
		"""Run a command; execute() sends it to the device."""
		return execute()

	def shutdown(self):
		"""Release what the driver started."""

	def get_slider_spec(self, dialog_action: str) -> dict | None:
@@@ END

@@@ PATCH 2/7 | globalPlugins/XiaomiHome/__init__.py | Import the driver list
@@@ OLD
from .drivers import get_driver
@@@ NEW
from .drivers import get_all_drivers, get_driver
@@@ END

@@@ PATCH 3/7 | globalPlugins/XiaomiHome/__init__.py | Drop the UV import
@@@ OLD
from .uvcontrol import UvController
@@@ NEW
@@@ END

@@@ PATCH 4/7 | globalPlugins/XiaomiHome/__init__.py | Generic command execution
@@@ OLD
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
@@@ NEW
def _execute(dev: dict, action: str, value, ask_cb) -> str:
	def execute():
		return execute_device_command(dev, action, value, say_cb=_say, ask_cb=ask_cb)

	drv = get_driver(dev.get("type", ""))
	return drv.run(dev, action, value, execute) if drv else execute()
@@@ END

@@@ PATCH 5/7 | globalPlugins/XiaomiHome/__init__.py | Let the driver open its own window
@@@ OLD
	if action == "uv_window":
		wx.CallAfter(lambda: _uv(dev_id).showWindow())
		return
@@@ NEW
	dev = _find_device(dev_id)
	drv = get_driver(dev.get("type", "")) if dev else None
	if drv and drv.open_action(dev_id, action):
		return
@@@ END

@@@ PATCH 6/7 | globalPlugins/XiaomiHome/__init__.py | Shut drivers down
@@@ OLD
		for controller in _uvControllers.values():
			controller.shutdown()
		_uvControllers.clear()
@@@ NEW
		for drv in get_all_drivers():
			drv.shutdown()
@@@ END

@@@ PATCH 7/7 | globalPlugins/XiaomiHome/__init__.py | Give drivers the plugin functions
@@@ OLD
		_activePlugin = self
@@@ NEW
		_activePlugin = self
		for drv in get_all_drivers():
			drv.bind(_find_device, _speak, start_command)
@@@ END
