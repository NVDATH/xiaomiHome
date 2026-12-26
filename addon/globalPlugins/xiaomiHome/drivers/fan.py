# -*- coding: utf-8 -*-
from .base import CommandDef, MiioBaseDriver

class SmartFanDriver(MiioBaseDriver):
	device_type = "fan"
	display_name = "Smart Standing Fan"
	requires_token = True

	def get_menu_entries(self) -> list:
		return [
			("&Status", "status", None),
			("Turn &on", "on", None),
			("Turn o&ff", "off", None),
			("&Mode", None, [
				("&Straight wind", "mode", "straight"),
				("&Natural wind", "mode", "nature"),
			]),
			("Fan spee&d...", "speed_dialog", None),
			("Os&cillation", None, [
				("&Enable", "oscillate_on", None),
				("&Disable", "oscillate_off", None),
			]),
			("&LED", None, [
				("&On", "led_on", None),
				("O&ff", "led_off", None),
			]),
			("&Buzzer", None, [
				("&Enable", "buzzer_on", None),
				("&Disable", "buzzer_off", None),
			]),
		]

	def get_flat_commands(self) -> list[CommandDef]:
		return [
			CommandDef("Status", "status", None, default_shortcut=True),
			CommandDef("Turn ON", "on", None, default_shortcut=True),
			CommandDef("Turn OFF", "off", None, default_shortcut=True),
			CommandDef("Mode: Straight wind", "mode", "straight", default_shortcut=False),
			CommandDef("Mode: Natural wind", "mode", "nature", default_shortcut=False),
			CommandDef("Fan speed slider...", "speed_dialog", None, default_shortcut=False),
			CommandDef("Oscillation: Enable", "oscillate_on", None, default_shortcut=False),
			CommandDef("Oscillation: Disable", "oscillate_off", None, default_shortcut=False),
			CommandDef("LED: On", "led_on", None, default_shortcut=False),
			CommandDef("LED: Off", "led_off", None, default_shortcut=False),
			CommandDef("Buzzer: Enable", "buzzer_on", None, default_shortcut=False),
			CommandDef("Buzzer: Disable", "buzzer_off", None, default_shortcut=False),
		]

	def get_slider_spec(self, dialog_action: str) -> dict | None:
		if dialog_action == "speed_dialog":
			return {
				"title": "Fan Speed",
				"label": "&Fan speed (1 to 100):",
				"get_action": "get_speed",
				"set_action": "speed",
				"min": 1,
				"max": 100,
				"default": 50,
			}
		return None

	def _guess_protocol(self, model: str) -> str:
		m = model.lower()
		if ".miot" in m or any(k in m for k in ("p5", "p9", "p10", "p11", "p18", "1c", "za5")):
			return "miot"
		return "miio"

	def _create_instance(self, miio, ip: str, token: str, protocol: str, model: str):
		m = model.lower()
		if protocol == "miot":
			if "1c" in m:
				from miio.integrations.fan.dmaker.fan_miot import Fan1C
				return Fan1C(ip=ip, token=token, model=model or None)
			from miio.integrations.fan.dmaker.fan_miot import FanMiot
			return FanMiot(ip=ip, token=token, model=model or None)
		if "p5" in m:
			from miio.integrations.fan.dmaker.fan_miot import FanP5
			return FanP5(ip=ip, token=token, model=model or None)
		return miio.Fan(ip=ip, token=token, model=model or None)

	def _run_action(self, fan, protocol: str, action: str, value=None) -> str:
		if action == "status":
			status = fan.status()
			power = getattr(status, "is_on", None)
			if power is None:
				power = getattr(status, "power", None) == "on"
			parts = [f"Fan is {'ON' if power else 'OFF'}."]
			speed = getattr(status, "speed", None)
			if speed is not None:
				parts.append(f"Speed {speed}.")
			mode = getattr(status, "mode", None)
			if mode is not None:
				parts.append(f"Mode {getattr(mode, 'value', mode)}.")
			osc = getattr(status, "oscillate", None)
			if osc is not None:
				parts.append(f"Oscillation {'on' if osc else 'off'}.")
			return " ".join(parts)

		if action == "get_speed":
			status = fan.status()
			return str(int(getattr(status, "speed", None) or 50))

		if action == "on":
			fan.on()
			return "Fan turned ON."

		if action == "off":
			fan.off()
			return "Fan turned OFF."

		if action == "speed":
			spd = max(1, min(100, int(value)))
			fan.set_speed(spd)
			return f"Fan speed set to {spd}."

		if action == "mode":
			from miio.integrations.fan.dmaker.fan_miot import OperationMode as DmakerMode
			try:
				fan.set_mode(DmakerMode.Nature if value == "nature" else DmakerMode.Normal)
			except Exception:
				if value == "nature":
					fan.set_natural_level(50)
				else:
					fan.set_direct_level(50)
			return f"Fan mode set to {value} wind."

		if action in ("oscillate_on", "oscillate_off"):
			enable = (action == "oscillate_on")
			fan.set_oscillate(enable)
			return f"Fan oscillation {'enabled' if enable else 'disabled'}."

		if action in ("led_on", "led_off"):
			enable = (action == "led_on")
			fan.set_led(enable)
			return f"Fan LED {'turned on' if enable else 'turned off'}."

		if action in ("buzzer_on", "buzzer_off"):
			enable = (action == "buzzer_on")
			fan.set_buzzer(enable)
			return f"Fan buzzer {'enabled' if enable else 'disabled'}."

		raise ValueError(f"Unknown fan action: {action!r}")
