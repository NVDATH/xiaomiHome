# -*- coding: utf-8 -*-
from .base import CommandDef, MiioBaseDriver

class SmartPlugDriver(MiioBaseDriver):
	device_type = "plug"
	display_name = "Smart Plug / Power Strip"
	requires_token = True

	def get_menu_entries(self) -> list:
		return [
			("&Status", "status", None),
			("Turn &on", "on", None),
			("Turn o&ff", "off", None),
			("&Toggle", "toggle", None),
		]

	def get_flat_commands(self) -> list[CommandDef]:
		return [
			CommandDef("Status", "status", None, default_shortcut=True),
			CommandDef("Turn ON", "on", None, default_shortcut=True),
			CommandDef("Turn OFF", "off", None, default_shortcut=True),
			CommandDef("Toggle power", "toggle", None, default_shortcut=True),
		]

	def _guess_protocol(self, model: str) -> str:
		m = model.lower()
		if ".miot" in m or any(k in m for k in ("212a01", "v3", "mb3", "ma4")):
			return "miot"
		return "miio"

	def _create_instance(self, miio, ip: str, token: str, protocol: str, model: str):
		if protocol == "miot":
			return miio.MiotDevice(ip=ip, token=token, model=model or None)
		m = model.lower()
		if "powerstrip" in m or "strip" in m:
			return miio.PowerStrip(ip=ip, token=token, model=model or None)
		return miio.ChuangmiPlug(ip=ip, token=token, model=model or None)

	def _read_state(self, plug, is_miot: bool) -> tuple[bool | None, str]:
		if is_miot:
			raw = self._get_prop(plug, 2, 1)
			power = None if raw is None else bool(raw)
			text = f"Smart plug is {'ON' if power else 'OFF' if power is not None else 'in an unknown state'}."
			return power, text

		status = plug.status()
		power = getattr(status, "is_on", None)
		if power is None:
			raw_p = getattr(status, "power", None)
			if isinstance(raw_p, bool):
				power = raw_p
			elif isinstance(raw_p, str):
				power = (raw_p.lower() == "on")

		text = f"Smart plug is {'ON' if power else 'OFF' if power is not None else 'in an unknown state'}."
		temp = getattr(status, "temperature", None)
		if temp is not None:
			text += f" Temperature {temp} °C."
		load_power = getattr(status, "load_power", None)
		if load_power is not None:
			text += f" Power draw {load_power} W."
		return power, text

	def _run_action(self, plug, protocol: str, action: str, value=None) -> str:
		is_miot = (protocol == "miot")

		if action == "status":
			return self._read_state(plug, is_miot)[1]

		if action == "on":
			if is_miot:
				self._set_prop(plug, 2, 1, True)
			else:
				plug.on()
			return "Smart plug turned ON."

		if action == "off":
			if is_miot:
				self._set_prop(plug, 2, 1, False)
			else:
				plug.off()
			return "Smart plug turned OFF."

		if action == "toggle":
			power, _ = self._read_state(plug, is_miot)
			if power is None:
				return "Smart plug state could not be read, so it was not toggled."
			if power:
				if is_miot:
					self._set_prop(plug, 2, 1, False)
				else:
					plug.off()
				return "Smart plug was ON, turned OFF."
			if is_miot:
				self._set_prop(plug, 2, 1, True)
			else:
				plug.on()
			return "Smart plug was OFF, turned ON."

		raise ValueError(f"Unknown smart plug action: {action!r}")
