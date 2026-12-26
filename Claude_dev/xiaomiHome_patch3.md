# Xiaomi Home patch 3

File to open before applying:
- globalPlugins/XiaomiHome/drivers/android_tv.py

@@@ PATCH 1/2 | globalPlugins/XiaomiHome/drivers/android_tv.py | TalkBack: clear a stale press and release in reverse order
@@@ OLD
				remote.send_key_command("BACK", "START_LONG")
				remote.send_key_command("DPAD_DOWN", "START_LONG")
				if sent_state is not None:
					sent_state["sent"] = True
				await asyncio.sleep(3.5)
				remote.send_key_command("BACK", "END_LONG")
				remote.send_key_command("DPAD_DOWN", "END_LONG")
				log.info(f"XiaomiHome: TEMP talkback keys sent to {ip}")
				await asyncio.sleep(0.3)
@@@ NEW
				# The TV may still think both keys are held from the last time, so release them first.
				remote.send_key_command("DPAD_DOWN", "END_LONG")
				remote.send_key_command("BACK", "END_LONG")
				await asyncio.sleep(0.5)
				remote.send_key_command("BACK", "START_LONG")
				remote.send_key_command("DPAD_DOWN", "START_LONG")
				if sent_state is not None:
					sent_state["sent"] = True
				await asyncio.sleep(3.5)
				remote.send_key_command("DPAD_DOWN", "END_LONG")
				remote.send_key_command("BACK", "END_LONG")
				log.info(f"XiaomiHome: TEMP talkback keys sent to {ip}, TV on: {remote.is_on}")
				# Stay connected long enough for the TV to handle the release.
				await asyncio.sleep(1.5)
@@@ END

@@@ PATCH 2/2 | globalPlugins/XiaomiHome/drivers/android_tv.py | Turn on and off use Power, guarded by the TV state
@@@ OLD
				if action == "power_on":
					remote.send_key_command("WAKEUP")
					msg = "Sent Wake (Turn ON) command to TV."
				elif action == "power_off":
					remote.send_key_command("SLEEP")
					msg = "Sent Sleep (Turn OFF) command to TV."
				else:
					key_name = str(value)
					if key_name == "POWER":
@@@ NEW
				# This TV ignores the separate wake and sleep keys, so send Power only when needed.
				is_on = remote.is_on
				if action in ("power_on", "power_off") or str(value) == "POWER":
					log.info(f"XiaomiHome: TEMP power {action}, TV on before: {is_on}")
				if action == "power_on" and is_on:
					return "TV is already on."
				if action == "power_off" and is_on is False:
					return "TV is already off."
				if action in ("power_on", "power_off"):
					remote.send_key_command("WAKEUP")
					await asyncio.sleep(0.2)
					remote.send_key_command("POWER")
					msg = "Sent Turn ON command to TV." if action == "power_on" else "Sent Turn OFF command to TV."
				else:
					key_name = str(value)
					if key_name == "POWER":
@@@ END
