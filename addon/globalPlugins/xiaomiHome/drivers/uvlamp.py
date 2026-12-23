# -*- coding: utf-8 -*-
from .base import CommandDef, MiioBaseDriver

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

class UvLampDriver(MiioBaseDriver):
	device_type = "uvlamp"
	display_name = "UV-C Sterilizer Lamp"
	requires_token = True

	def get_menu_entries(self) -> list:
		return [
			("&Status", "status", None),
			("&Countdown", "countdown", None),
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
