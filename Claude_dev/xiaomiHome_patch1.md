# Xiaomi Home patch 1

Files to open before applying:
- globalPlugins/XiaomiHome/__init__.py (the main one, NOT drivers/__init__.py)
- globalPlugins/XiaomiHome/settings.py
- globalPlugins/XiaomiHome/drivers/base.py
- globalPlugins/XiaomiHome/drivers/uvlamp.py
- globalPlugins/XiaomiHome/drivers/plug.py
- globalPlugins/XiaomiHome/drivers/light.py
- globalPlugins/XiaomiHome/drivers/humidifier.py
- globalPlugins/XiaomiHome/drivers/purifier.py
- globalPlugins/XiaomiHome/drivers/android_tv.py

@@@ PATCH 1/20 | globalPlugins/XiaomiHome/__init__.py | TEMP log of command results
@@@ OLD
	finally:
		done.set()
	_say(message)
@@@ NEW
	finally:
		done.set()
	log.info(f"XiaomiHome: TEMP result {action}: {message!r}")
	_say(message)
@@@ END

@@@ PATCH 2/20 | globalPlugins/XiaomiHome/__init__.py | Escape closes the slider dialog
@@@ OLD
			sizer.Add(btnSizer, 0, wx.ALIGN_RIGHT | wx.ALL, 10)

		self.SetSizerAndFit(sizer)
@@@ NEW
			sizer.Add(btnSizer, 0, wx.ALIGN_RIGHT | wx.ALL, 10)
		self.SetEscapeId(wx.ID_CLOSE)

		self.SetSizerAndFit(sizer)
@@@ END

@@@ PATCH 3/20 | globalPlugins/XiaomiHome/__init__.py | Slider range for miIO devices
@@@ OLD
					max_val=spec["max"],
@@@ NEW
					max_val=spec.get("max_miio", spec["max"]) if dev.get("protocol") == "miio" else spec["max"],
@@@ END

@@@ PATCH 4/20 | globalPlugins/XiaomiHome/settings.py | Escape closes the diagnostics dialog
@@@ OLD
		btnSizer.Add(closeBtn, 0)
@@@ NEW
		btnSizer.Add(closeBtn, 0)
		self.SetEscapeId(wx.ID_CLOSE)
@@@ END

@@@ PATCH 5/20 | globalPlugins/XiaomiHome/drivers/base.py | Checked MIoT property read and write
@@@ OLD
	def _run_action(self, inst, protocol: str, action: str, value=None) -> str:
		raise NotImplementedError
@@@ NEW
	def _run_action(self, inst, protocol: str, action: str, value=None) -> str:
		raise NotImplementedError

	def _set_prop(self, dev, siid: int, piid: int, value):
		"""Write one MIoT property; raise if the device refused it."""
		from miio import DeviceError

		for item in dev.set_property_by(siid=siid, piid=piid, value=value) or []:
			code = item.get("code", 0)
			# 0 is done, 1 is accepted and still running.
			if code not in (0, 1):
				raise DeviceError({"code": code, "message": f"property {siid}.{piid} was not changed"})

	def _get_prop(self, dev, siid: int, piid: int):
		"""Return one MIoT property value, or None if the device could not read it."""
		res = dev.get_property_by(siid=siid, piid=piid)
		if not res or res[0].get("code", 0) != 0:
			return None
		return res[0].get("value")
@@@ END

@@@ PATCH 6/20 | globalPlugins/XiaomiHome/drivers/uvlamp.py | Time formatting helper
@@@ OLD
class UvLampDriver(MiioBaseDriver):
@@@ NEW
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
@@@ END

@@@ PATCH 7/20 | globalPlugins/XiaomiHome/drivers/uvlamp.py | Unknown state and remaining time in correct units
@@@ OLD
			return lamp.get_property_by(siid=2, piid=piid)[0].get("value")

		if action in ("status", "countdown"):
			is_on, status_code, target_time, left_time = prop(2), prop(3), prop(6), prop(7)
			if action == "status":
				if is_on:
					state = "counting down" if status_code == 2 else "sterilizing"
					return f"UV-C lamp is ON and {state}. {left_time} of {target_time} minutes remaining."
				return f"UV-C lamp is OFF. Timer is set to {target_time} minutes."
			if is_on:
				if status_code == 2:
					return f"Safety countdown before turning on. {target_time} minutes scheduled."
				return f"{left_time} minutes remaining out of {target_time} minutes."
@@@ NEW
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
@@@ END

@@@ PATCH 8/20 | globalPlugins/XiaomiHome/drivers/uvlamp.py | Report refused commands
@@@ OLD
			lamp.set_property_by(siid=2, piid=2, value=True)
			return "UV-C lamp turned ON. Please leave the room immediately."

		if action == "off":
			lamp.set_property_by(siid=2, piid=2, value=False)
			return "UV-C lamp turned OFF."

		if action == "time":
			minutes = int(value)
			lamp.set_property_by(siid=2, piid=6, value=minutes)
			return f"UV-C lamp timer set to {minutes} minutes."

		if action == "lock":
			lamp.set_property_by(siid=4, piid=1, value=True)
			return "Child lock enabled."

		if action == "unlock":
			lamp.set_property_by(siid=4, piid=1, value=False)
			return "Child lock disabled."

		if action == "radar_on":
			lamp.set_property_by(siid=5, piid=1, value=True)
			return "Human presence radar enabled."

		if action == "radar_off":
			lamp.set_property_by(siid=5, piid=1, value=False)
			return "Human presence radar disabled."
@@@ NEW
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
@@@ END

@@@ PATCH 9/20 | globalPlugins/XiaomiHome/drivers/plug.py | Unknown MIoT state is not OFF
@@@ OLD
			res = plug.get_property_by(siid=2, piid=1)
			power = bool(res[0].get("value")) if res else None
@@@ NEW
			raw = self._get_prop(plug, 2, 1)
			power = None if raw is None else bool(raw)
@@@ END

@@@ PATCH 10/20 | globalPlugins/XiaomiHome/drivers/plug.py | Report refused commands
@@@ OLD
		if action == "on":
			if is_miot:
				plug.set_property_by(siid=2, piid=1, value=True)
			else:
				plug.on()
			return "Smart plug turned ON."

		if action == "off":
			if is_miot:
				plug.set_property_by(siid=2, piid=1, value=False)
			else:
				plug.off()
			return "Smart plug turned OFF."

		if action == "toggle":
			power, _ = self._read_state(plug, is_miot)
			if power:
				if is_miot:
					plug.set_property_by(siid=2, piid=1, value=False)
				else:
					plug.off()
				return "Smart plug was ON, turned OFF."
			if is_miot:
				plug.set_property_by(siid=2, piid=1, value=True)
			else:
				plug.on()
@@@ NEW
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
@@@ END

@@@ PATCH 11/20 | globalPlugins/XiaomiHome/drivers/light.py | Unknown MIoT state is not OFF
@@@ OLD
			res = light.get_property_by(siid=2, piid=1)
			power = bool(res[0].get("value")) if res else None
@@@ NEW
			raw = self._get_prop(light, 2, 1)
			power = None if raw is None else bool(raw)
@@@ END

@@@ PATCH 12/20 | globalPlugins/XiaomiHome/drivers/light.py | Report refused commands
@@@ OLD
		if action == "on":
			if is_miot:
				light.set_property_by(siid=2, piid=1, value=True)
			else:
				light.on()
			return "Light turned ON."

		if action == "off":
			if is_miot:
				light.set_property_by(siid=2, piid=1, value=False)
			else:
				light.off()
			return "Light turned OFF."

		if action == "toggle":
			power, _ = self._read_state(light, is_miot)
			if power:
				if is_miot:
					light.set_property_by(siid=2, piid=1, value=False)
				else:
					light.off()
				return "Light was ON, turned OFF."
			if is_miot:
				light.set_property_by(siid=2, piid=1, value=True)
			else:
				light.on()
			return "Light was OFF, turned ON."

		if action == "brightness":
			bri = max(1, min(100, int(value)))
			if is_miot:
				light.set_property_by(siid=2, piid=2, value=bri)
@@@ NEW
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
@@@ END

@@@ PATCH 13/20 | globalPlugins/XiaomiHome/drivers/light.py | Report refused color temperature
@@@ OLD
				light.set_property_by(siid=2, piid=3, value=kelvin)
@@@ NEW
				self._set_prop(light, 2, 3, kelvin)
@@@ END

@@@ PATCH 14/20 | globalPlugins/XiaomiHome/drivers/humidifier.py | MIoT mode and LED values
@@@ OLD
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
			from miio.integrations.humidifier.zhimi.airhumidifier import LedBrightness
@@@ NEW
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
@@@ END

@@@ PATCH 15/20 | globalPlugins/XiaomiHome/drivers/purifier.py | Restore fan level 16 on miIO purifiers
@@@ OLD
				"max": 14,
@@@ NEW
				"max": 14,
				"max_miio": 16,
@@@ END

@@@ PATCH 16/20 | globalPlugins/XiaomiHome/drivers/android_tv.py | Import NVDA log
@@@ OLD
import time
from ..core import ensure_lib_path, get_cached_ip, get_data_dir, save_cached_ip
@@@ NEW
import time
from logHandler import log
from ..core import ensure_lib_path, get_cached_ip, get_data_dir, save_cached_ip
@@@ END

@@@ PATCH 17/20 | globalPlugins/XiaomiHome/drivers/android_tv.py | Restore original Power and Home sequence
@@@ OLD
					key_name = str(value)
					remote.send_key_command(key_name)
					msg = f"Sent {key_name} command to TV."
				if sent_state is not None:
					sent_state["sent"] = True
				await asyncio.sleep(0.35)
@@@ NEW
					key_name = str(value)
					if key_name == "POWER":
						# WAKEUP first, as in the original script, so a sleeping TV reacts quickly.
						remote.send_key_command("WAKEUP")
						await asyncio.sleep(0.2)
					remote.send_key_command(key_name)
					msg = f"Sent {key_name} command to TV."
				if sent_state is not None:
					sent_state["sent"] = True
				if action == "key" and str(value) == "HOME":
					# HOME is safe to repeat and guards against loss on weak Wi-Fi.
					await asyncio.sleep(0.15)
					remote.send_key_command("HOME")
				await asyncio.sleep(0.8)
@@@ END

@@@ PATCH 18/20 | globalPlugins/XiaomiHome/drivers/android_tv.py | Say at once that the TV is not paired
@@@ OLD
		wol_sent = False
		if action == "power_on" and mac:
@@@ NEW
		if action != "pair" and not os.path.exists(self._cert_paths(dev_id)[2]):
			return "TV is not paired yet. Choose Pair TV in the menu first."

		wakes = action == "power_on" or (action == "key" and value == "POWER")
		wol_sent = False
		if wakes and mac:
@@@ END

@@@ PATCH 19/20 | globalPlugins/XiaomiHome/drivers/android_tv.py | Wake message for Power toggle
@@@ OLD
			if action == "power_on" and mac:
				if wol_sent:
@@@ NEW
			if wakes and mac:
				if wol_sent:
@@@ END

@@@ PATCH 20/20 | globalPlugins/XiaomiHome/drivers/android_tv.py | TEMP log of TalkBack timing
@@@ OLD
				remote.send_key_command("DPAD_DOWN", "END_LONG")
				await asyncio.sleep(0.3)
@@@ NEW
				remote.send_key_command("DPAD_DOWN", "END_LONG")
				log.info(f"XiaomiHome: TEMP talkback keys sent to {ip}")
				await asyncio.sleep(0.3)
@@@ END
