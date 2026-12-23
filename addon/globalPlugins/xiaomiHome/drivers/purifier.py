# -*- coding: utf-8 -*-
from .base import CommandDef, MiioBaseDriver

_LED_LEVELS = {"bright": 0, "dim": 1, "off": 2}
_PURIFIER_MODES = ("auto", "silent", "favorite")

class AirPurifierDriver(MiioBaseDriver):
	device_type = "purifier"
	display_name = "Air Purifier"
	requires_token = True

	def get_menu_entries(self) -> list:
		return [
			("&Check air quality", "check", None),
			("&Status", "status", None),
			("Turn &on", "on", None),
			("Turn o&ff", "off", None),
			("&Mode", None, [
				("&Auto", "mode", "auto"),
				("&Silent", "mode", "silent"),
				("&Favorite", "mode", "favorite"),
			]),
			("Fan &level...", "fan_dialog", None),
			("L&ED", None, [
				("&Bright", "led", "bright"),
				("&Dim", "led", "dim"),
				("&Off", "led", "off"),
			]),
			("&Buzzer", None, [
				("&Enable", "buzzer_on", None),
				("&Disable", "buzzer_off", None),
			]),
			("Child loc&k", None, [
				("&Enable", "child_lock_on", None),
				("&Disable", "child_lock_off", None),
			]),
		]

	def get_flat_commands(self) -> list[CommandDef]:
		return [
			CommandDef("Check air quality (PM2.5 & temp)", "check", None, default_shortcut=True),
			CommandDef("Full status", "status", None, default_shortcut=False),
			CommandDef("Turn ON", "on", None, default_shortcut=True),
			CommandDef("Turn OFF", "off", None, default_shortcut=True),
			CommandDef("Mode: Auto", "mode", "auto", default_shortcut=False),
			CommandDef("Mode: Silent", "mode", "silent", default_shortcut=False),
			CommandDef("Mode: Favorite", "mode", "favorite", default_shortcut=False),
			CommandDef("Fan level slider...", "fan_dialog", None, default_shortcut=False),
			CommandDef("LED: Bright", "led", "bright", default_shortcut=False),
			CommandDef("LED: Dim", "led", "dim", default_shortcut=False),
			CommandDef("LED: Off", "led", "off", default_shortcut=False),
			CommandDef("Buzzer: Enable", "buzzer_on", None, default_shortcut=False),
			CommandDef("Buzzer: Disable", "buzzer_off", None, default_shortcut=False),
			CommandDef("Child lock: Enable", "child_lock_on", None, default_shortcut=False),
			CommandDef("Child lock: Disable", "child_lock_off", None, default_shortcut=False),
		]

	def get_slider_spec(self, dialog_action: str) -> dict | None:
		if dialog_action == "fan_dialog":
			return {
				"title": "Fan Speed",
				"label": "&Fan speed (0 to 14/16, switches to Favorite mode):",
				"get_action": "get_fan_level",
				"set_action": "fan_level",
				"min": 0,
				"max": 14,
				"max_miio": 16,
				"default": 7,
			}
		return None

	def _create_instance(self, miio, ip: str, token: str, protocol: str, model: str):
		if protocol == "miot":
			from miio.integrations.airpurifier.zhimi.airpurifier_miot import AirPurifierMiot
			return AirPurifierMiot(ip=ip, token=token, model=model or None)
		return miio.AirPurifier(ip=ip, token=token, model=model or None)

	def _run_action(self, purifier, protocol: str, action: str, value=None) -> str:
		is_miot = (protocol == "miot")

		if action == "check":
			status = purifier.status()
			lines = [f"PM2.5: {status.aqi} µg/m³"]
			temp = getattr(status, "temperature", None)
			if temp is None and not is_miot:
				try:
					raw = purifier.raw_command("get_prop", ["temp_dec"])
					if raw and raw[0] is not None:
						temp = raw[0] / 10.0
				except Exception:
					pass
			if temp is not None:
				lines.append(f"Temperature: {temp} °C")
			humidity = getattr(status, "humidity", None)
			if humidity is not None:
				lines.append(f"Humidity: {humidity}%")
			return "\n".join(lines)

		if action == "status":
			status = purifier.status()
			power = getattr(status, "is_on", None)
			if power is None:
				power = getattr(status, "power", None) == "on"
			parts = [f"Air purifier is {'ON' if power else 'OFF'}."]
			mode = getattr(status, "mode", None)
			if mode is not None:
				parts.append(f"Mode {getattr(mode, 'value', mode)}.")
			fav_level = getattr(status, "favorite_level", None)
			if fav_level is not None:
				parts.append(f"Fan level {fav_level}.")
			parts.append(f"PM2.5 {status.aqi}.")
			temp = getattr(status, "temperature", None)
			if temp is not None:
				parts.append(f"Temperature {temp} °C.")
			filter_life = getattr(status, "filter_life_remaining", None)
			if filter_life is not None:
				parts.append(f"Filter life remaining {filter_life} percent.")
			return " ".join(parts)

		if action == "get_fan_level":
			status = purifier.status()
			fav_level = getattr(status, "favorite_level", None)
			if fav_level is None and not is_miot:
				raw = purifier.raw_command("get_prop", ["favorite_level"])
				fav_level = raw[0] if raw else 0
			return str(int(fav_level or 0))

		if action == "on":
			purifier.on()
			return "Air purifier turned ON."

		if action == "off":
			purifier.off()
			return "Air purifier turned OFF."

		if action == "mode":
			if value not in _PURIFIER_MODES:
				raise ValueError(f"Unknown purifier mode: {value!r}")
			if is_miot:
				from miio.integrations.airpurifier.zhimi.airpurifier_miot import OperationMode
				mode_map = {
					"auto": OperationMode.Auto,
					"silent": OperationMode.Silent,
					"favorite": OperationMode.Favorite,
				}
				purifier.set_mode(mode_map[value])
			else:
				purifier.send("set_mode", [value])
			return f"Air purifier mode set to {value}."

		if action == "fan_level":
			max_lvl = 14 if is_miot else 16
			level = max(0, min(max_lvl, int(value)))
			if is_miot:
				from miio.integrations.airpurifier.zhimi.airpurifier_miot import OperationMode
				purifier.set_mode(OperationMode.Favorite)
				purifier.set_favorite_level(level)
			else:
				purifier.send("set_mode", ["favorite"])
				purifier.send("set_level_favorite", [level])
			return f"Fan speed set to {level}."

		if action == "led":
			if value not in _LED_LEVELS:
				raise ValueError(f"Unknown LED setting: {value!r}")
			if is_miot:
				from miio.integrations.airpurifier.zhimi.airpurifier_miot import LedBrightness
				led_map = {
					"bright": LedBrightness.Bright,
					"dim": LedBrightness.Dim,
					"off": LedBrightness.Off,
				}
				purifier.set_led_brightness(led_map[value])
			else:
				purifier.send("set_led_b", [_LED_LEVELS[value]])
			return f"Air purifier LED set to {value}."

		if action in ("buzzer_on", "buzzer_off"):
			purifier.set_buzzer(action == "buzzer_on")
			return f"Air purifier buzzer {'enabled' if action == 'buzzer_on' else 'disabled'}."

		if action in ("child_lock_on", "child_lock_off"):
			purifier.set_child_lock(action == "child_lock_on")
			return f"Air purifier child lock {'enabled' if action == 'child_lock_on' else 'disabled'}."

		raise ValueError(f"Unknown air purifier action: {action!r}")
