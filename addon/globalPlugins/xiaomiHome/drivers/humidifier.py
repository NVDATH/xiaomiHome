# -*- coding: utf-8 -*-
from .base import CommandDef, MiioBaseDriver

_HUMIDIFIER_MODES = ("auto", "low", "medium", "high")

class AirHumidifierDriver(MiioBaseDriver):
	device_type = "humidifier"
	display_name = "Smart Air Humidifier"
	requires_token = True

	def get_menu_entries(self) -> list:
		return [
			("&Status", "status", None),
			("Turn &on", "on", None),
			("Turn o&ff", "off", None),
			("&Mode", None, [
				("&Auto", "mode", "auto"),
				("&Low", "mode", "low"),
				("&Medium", "mode", "medium"),
				("&High", "mode", "high"),
			]),
			("Target &humidity...", "humidity_dialog", None),
			("&LED", None, [
				("&Bright", "led", "bright"),
				("&Dim", "led", "dim"),
				("&Off", "led", "off"),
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
			CommandDef("Mode: Auto", "mode", "auto", default_shortcut=False),
			CommandDef("Mode: Low", "mode", "low", default_shortcut=False),
			CommandDef("Mode: Medium", "mode", "medium", default_shortcut=False),
			CommandDef("Mode: High", "mode", "high", default_shortcut=False),
			CommandDef("Target humidity slider...", "humidity_dialog", None, default_shortcut=False),
			CommandDef("LED: Bright", "led", "bright", default_shortcut=False),
			CommandDef("LED: Dim", "led", "dim", default_shortcut=False),
			CommandDef("LED: Off", "led", "off", default_shortcut=False),
			CommandDef("Buzzer: Enable", "buzzer_on", None, default_shortcut=False),
			CommandDef("Buzzer: Disable", "buzzer_off", None, default_shortcut=False),
		]

	def get_slider_spec(self, dialog_action: str) -> dict | None:
		if dialog_action == "humidity_dialog":
			return {
				"title": "Target Humidity",
				"label": "&Target humidity (30 to 80 percent):",
				"get_action": "get_target_humidity",
				"set_action": "target_humidity",
				"min": 30,
				"max": 80,
				"default": 55,
			}
		return None

	def _guess_protocol(self, model: str) -> str:
		m = model.lower()
		if ".miot" in m or any(k in m for k in ("jsq", "ca4", "cb1", "mjjsq")):
			return "miot"
		return "miio"

	def _create_instance(self, miio, ip: str, token: str, protocol: str, model: str):
		m = model.lower()
		if protocol == "miot":
			if "mjsjsq" in m or "jsq1" in m:
				from miio.integrations.humidifier.deerma.airhumidifier_mjsjsq import AirHumidifierMjsjsq
				return AirHumidifierMjsjsq(ip=ip, token=token, model=model or None)
			from miio.integrations.humidifier.zhimi.airhumidifier_miot import AirHumidifierMiot
			return AirHumidifierMiot(ip=ip, token=token, model=model or None)
		return miio.AirHumidifier(ip=ip, token=token, model=model or None)

	def _run_action(self, hum, protocol: str, action: str, value=None) -> str:
		if action == "status":
			status = hum.status()
			power = getattr(status, "is_on", None)
			if power is None:
				power = getattr(status, "power", None) == "on"
			parts = [f"Humidifier is {'ON' if power else 'OFF'}."]
			mode = getattr(status, "mode", None)
			if mode is not None:
				parts.append(f"Mode {getattr(mode, 'value', mode)}.")
			humidity = getattr(status, "humidity", None)
			if humidity is not None:
				parts.append(f"Humidity {humidity} percent.")
			target = getattr(status, "target_humidity", None)
			if target is not None:
				parts.append(f"Target {target} percent.")
			temp = getattr(status, "temperature", None)
			if temp is not None:
				parts.append(f"Temperature {temp} °C.")
			depth = getattr(status, "water_level", None) or getattr(status, "depth", None)
			if depth is not None:
				parts.append(f"Water level {depth} percent.")
			return " ".join(parts)

		if action == "get_target_humidity":
			status = hum.status()
			return str(int(getattr(status, "target_humidity", None) or 55))

		if action == "on":
			hum.on()
			return "Humidifier turned ON."

		if action == "off":
			hum.off()
			return "Humidifier turned OFF."

		if action == "mode":
			if value not in _HUMIDIFIER_MODES:
				raise ValueError(f"Unknown humidifier mode: {value!r}")
			if protocol == "miot":
				from miio.integrations.humidifier.zhimi.airhumidifier_miot import OperationMode as MiotMode
				mode_map = {
					"auto": MiotMode.Auto,
					"low": MiotMode.Low,
					"medium": MiotMode.Mid,
					"high": MiotMode.High,
				}
				hum.set_mode(mode_map[value])
				return f"Humidifier mode set to {value}."
			from miio.integrations.humidifier.zhimi.airhumidifier import OperationMode as HumMode
			mode_map = {
				"auto": HumMode.Auto,
				"low": HumMode.Silent,
				"medium": HumMode.Medium,
				"high": HumMode.High,
			}
			try:
				hum.set_mode(mode_map[value])
			except Exception:
				hum.send("set_mode", ["silent" if value == "low" else value])
			return f"Humidifier mode set to {value}."

		if action == "target_humidity":
			target = max(30, min(80, int(value)))
			hum.set_target_humidity(target)
			return f"Target humidity set to {target} percent."

		if action == "led":
			if protocol == "miot":
				from miio.integrations.humidifier.zhimi.airhumidifier_miot import LedBrightness
			else:
				from miio.integrations.humidifier.zhimi.airhumidifier import LedBrightness
			led_map = {
				"bright": LedBrightness.Bright,
				"dim": LedBrightness.Dim,
				"off": LedBrightness.Off,
			}
			try:
				hum.set_led_brightness(led_map[value])
			except Exception:
				hum.set_led(value != "off")
			return f"Humidifier LED set to {value}."

		if action in ("buzzer_on", "buzzer_off"):
			enable = (action == "buzzer_on")
			hum.set_buzzer(enable)
			return f"Humidifier buzzer {'enabled' if enable else 'disabled'}."

		raise ValueError(f"Unknown humidifier action: {action!r}")
