# -*- coding: utf-8 -*-
from .base import CommandDef, MiioBaseDriver

class SmartLightDriver(MiioBaseDriver):
	device_type = "light"
	display_name = "Smart Light / Lamp / Bulb"
	requires_token = True

	def get_menu_entries(self) -> list:
		return [
			("&Status", "status", None),
			("Turn &on", "on", None),
			("Turn o&ff", "off", None),
			("&Toggle", "toggle", None),
			("&Brightness...", "brightness_dialog", None),
			("&Color temperature", None, [
				("&Warm (2700K)", "ct", 2700),
				("&Neutral (4000K)", "ct", 4000),
				("&Daylight (5700K)", "ct", 5700),
			]),
		]

	def get_flat_commands(self) -> list[CommandDef]:
		return [
			CommandDef("Status", "status", None, default_shortcut=True),
			CommandDef("Turn ON", "on", None, default_shortcut=True),
			CommandDef("Turn OFF", "off", None, default_shortcut=True),
			CommandDef("Toggle power", "toggle", None, default_shortcut=True),
			CommandDef("Brightness slider...", "brightness_dialog", None, default_shortcut=False),
			CommandDef("Color temp: Warm (2700K)", "ct", 2700, default_shortcut=False),
			CommandDef("Color temp: Neutral (4000K)", "ct", 4000, default_shortcut=False),
			CommandDef("Color temp: Daylight (5700K)", "ct", 5700, default_shortcut=False),
		]

	def get_slider_spec(self, dialog_action: str) -> dict | None:
		if dialog_action == "brightness_dialog":
			return {
				"title": "Light Brightness",
				"label": "&Brightness (1 to 100 percent):",
				"get_action": "get_brightness",
				"set_action": "brightness",
				"min": 1,
				"max": 100,
				"default": 50,
			}
		return None

	def _guess_protocol(self, model: str) -> str:
		m = model.lower()
		if ".miot" in m or any(k in m for k in ("lamp", "light", "mb1", "mb3", "mb4", "mjtd")):
			return "miot"
		return "miio"

	def _create_instance(self, miio, ip: str, token: str, protocol: str, model: str):
		if protocol == "miot":
			return miio.MiotDevice(ip=ip, token=token, model=model or None)
		m = model.lower()
		if "philips" in m:
			if "eyecare" in m:
				return miio.PhilipsEyecare(ip=ip, token=token, model=model or None)
			return miio.PhilipsBulb(ip=ip, token=token, model=model or None)
		return miio.Yeelight(ip=ip, token=token, model=model or None)

	def _read_state(self, light, is_miot: bool) -> tuple[bool | None, str]:
		if is_miot:
			raw = self._get_prop(light, 2, 1)
			power = None if raw is None else bool(raw)
			parts = [f"Light is {'ON' if power else 'OFF' if power is not None else 'in an unknown state'}."]
			try:
				b_res = light.get_property_by(siid=2, piid=2)
				if b_res and b_res[0].get("value") is not None:
					parts.append(f"Brightness {b_res[0]['value']} percent.")
			except Exception:
				pass
			return power, " ".join(parts)

		status = light.status()
		power = getattr(status, "is_on", None)
		if power is None:
			raw_p = getattr(status, "power", None)
			if isinstance(raw_p, bool):
				power = raw_p
			elif isinstance(raw_p, str):
				power = (raw_p.lower() == "on")

		parts = [f"Light is {'ON' if power else 'OFF' if power is not None else 'in an unknown state'}."]
		bri = getattr(status, "brightness", None)
		if bri is not None:
			parts.append(f"Brightness {bri} percent.")
		ct = getattr(status, "color_temp", None) or getattr(status, "color_temperature", None)
		if ct is not None:
			parts.append(f"Color temperature {ct} K.")
		return power, " ".join(parts)

	def _run_action(self, light, protocol: str, action: str, value=None) -> str:
		is_miot = (protocol == "miot")

		if action == "status":
			return self._read_state(light, is_miot)[1]

		if action == "get_brightness":
			if is_miot:
				res = light.get_property_by(siid=2, piid=2)
				return str(int(res[0].get("value") or 50))
			status = light.status()
			return str(int(getattr(status, "brightness", None) or 50))

		if action == "on":
			if is_miot:
				self._set_prop(light, 2, 1, True)
			else:
				light.on()
			return "Light turned ON."

		if action == "off":
			if is_miot:
				self._set_prop(light, 2, 1, False)
			else:
				light.off()
			return "Light turned OFF."

		if action == "toggle":
			power, _ = self._read_state(light, is_miot)
			if power is None:
				return "Light state could not be read, so it was not toggled."
			if power:
				if is_miot:
					self._set_prop(light, 2, 1, False)
				else:
					light.off()
				return "Light was ON, turned OFF."
			if is_miot:
				self._set_prop(light, 2, 1, True)
			else:
				light.on()
			return "Light was OFF, turned ON."

		if action == "brightness":
			bri = max(1, min(100, int(value)))
			if is_miot:
				self._set_prop(light, 2, 2, bri)
			else:
				light.set_brightness(bri)
			return f"Light brightness set to {bri} percent."

		if action == "ct":
			kelvin = int(value)
			if is_miot:
				self._set_prop(light, 2, 3, kelvin)
			else:
				light.set_color_temp(kelvin)
			return f"Light color temperature set to {kelvin} K."

		raise ValueError(f"Unknown light action: {action!r}")
