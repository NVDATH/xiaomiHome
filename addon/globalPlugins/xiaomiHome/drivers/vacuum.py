# -*- coding: utf-8 -*-
from .base import CommandDef, MiioBaseDriver

class RobotVacuumDriver(MiioBaseDriver):
	device_type = "vacuum"
	display_name = "Robot Vacuum Cleaner"
	requires_token = True

	def get_menu_entries(self) -> list:
		return [
			("&Status", "status", None),
			("Start &cleaning", "start", None),
			("&Pause", "pause", None),
			("S&top", "stop", None),
			("Return to &dock (Charge)", "home", None),
			("&Find robot (Locate)", "find", None),
			("Fan po&wer...", "fanspeed_dialog", None),
		]

	def get_flat_commands(self) -> list[CommandDef]:
		return [
			CommandDef("Status", "status", None, default_shortcut=True),
			CommandDef("Start cleaning", "start", None, default_shortcut=True),
			CommandDef("Pause", "pause", None, default_shortcut=True),
			CommandDef("Stop", "stop", None, default_shortcut=False),
			CommandDef("Return to dock (Charge)", "home", None, default_shortcut=True),
			CommandDef("Find robot (Locate)", "find", None, default_shortcut=False),
			CommandDef("Fan power slider...", "fanspeed_dialog", None, default_shortcut=False),
		]

	def get_slider_spec(self, dialog_action: str) -> dict | None:
		if dialog_action == "fanspeed_dialog":
			return {
				"title": "Vacuum Fan Power",
				"label": "&Suction power (1 to 100 percent):",
				"get_action": "get_fanspeed",
				"set_action": "fanspeed",
				"min": 1,
				"max": 100,
				"default": 60,
			}
		return None

	def _guess_protocol(self, model: str) -> str:
		m = model.lower()
		if "dreame" in m or ".vacuum.p" in m or ".vacuum.c" in m:
			return "miot"
		return "miio"

	def _create_instance(self, miio, ip: str, token: str, protocol: str, model: str):
		m = model.lower()
		if "viomi" in m:
			return miio.ViomiVacuum(ip=ip, token=token, model=model or None)
		if protocol == "miot" or "dreame" in m:
			return miio.DreameVacuum(ip=ip, token=token, model=model or None)
		return miio.RoborockVacuum(ip=ip, token=token, model=model or None)

	def _run_action(self, vac, protocol: str, action: str, value=None) -> str:
		if action == "status":
			status = vac.status()
			state = getattr(status, "state", None)
			if state is not None:
				state_str = getattr(state, "name", None) or getattr(state, "value", None) or str(state)
			else:
				state_str = "Unknown"
			parts = [f"Vacuum state: {state_str}."]
			battery = getattr(status, "battery", None)
			if battery is not None:
				parts.append(f"Battery {battery} percent.")
			fanspeed = getattr(status, "fanspeed", None) or getattr(status, "fan_speed", None)
			if fanspeed is not None:
				parts.append(f"Fan power {fanspeed}.")
			area = getattr(status, "clean_area", None)
			if area is not None:
				parts.append(f"Cleaned area {area} square meters.")
			error = getattr(status, "error", None)
			if error and str(error).lower() not in ("no error", "none", "0"):
				parts.append(f"Error: {error}.")
			return " ".join(parts)

		if action == "get_fanspeed":
			status = vac.status()
			spd = getattr(status, "fanspeed", None) or getattr(status, "fan_speed", None)
			return str(int(spd or 60))

		if action == "start":
			vac.start()
			return "Vacuum started cleaning."

		if action == "pause":
			vac.pause()
			return "Vacuum paused."

		if action == "stop":
			vac.stop()
			return "Vacuum stopped."

		if action == "home":
			vac.home()
			return "Vacuum returning to charging dock."

		if action == "find":
			vac.find()
			return "Sent locate sound to vacuum."

		if action == "fanspeed":
			spd = max(1, min(100, int(value)))
			vac.set_fan_speed(spd)
			return f"Vacuum suction power set to {spd}."

		raise ValueError(f"Unknown vacuum action: {action!r}")
