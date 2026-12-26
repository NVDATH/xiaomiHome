# -*- coding: utf-8 -*-
import asyncio
import os
import re
import socket
import time
from logHandler import log
from ..core import ensure_lib_path, get_cached_ip, get_data_dir, save_cached_ip
from .base import BaseDeviceDriver, CommandDef

_IP_RE = re.compile(r"^\d+\.\d+\.\d+\.\d+$")

def _nudge_tv_wifi(ip: str):
	"""Send a benign UDP packet to wake the TV's Wi-Fi radio from power-save."""
	try:
		with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
			sock.sendto(b"\x00", (ip, 6466))
	except OSError:
		pass

def _wake_tv_wol(mac: str) -> bool:
	clean_mac = mac.replace(":", "").replace("-", "").strip()
	if len(clean_mac) != 12:
		return False
	try:
		packet = bytes.fromhex("FF" * 6 + clean_mac * 16)
		with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
			sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
			sock.sendto(packet, ("255.255.255.255", 9))
			sock.sendto(packet, ("255.255.255.255", 7))
		return True
	except (ValueError, OSError):
		return False

def _scan_tv_mdns(timeout: float = 4.5) -> list[tuple[str, str]]:
	ensure_lib_path()
	from zeroconf import ServiceBrowser, ServiceListener, Zeroconf

	found = []

	class _Listener(ServiceListener):
		def add_service(self, zc, type_, name):
			info = zc.get_service_info(type_, name)
			if info:
				addrs = info.parsed_addresses()
				if addrs:
					clean_name = name.replace("._androidtvremote2._tcp.local.", "")
					found.append((clean_name, addrs[0]))

		def remove_service(self, zc, type_, name):
			pass

		def update_service(self, zc, type_, name):
			pass

	zc = Zeroconf()
	try:
		ServiceBrowser(zc, "_androidtvremote2._tcp.local.", _Listener())
		time.sleep(timeout)
	finally:
		zc.close()
	return found

class AndroidTvDriver(BaseDeviceDriver):
	device_type = "tv"
	display_name = "Xiaomi TV / Android TV"
	requires_token = False

	def get_menu_entries(self) -> list:
		return [
			("Turn &on (Wake)", "power_on", None),
			("Turn o&ff (Sleep)", "power_off", None),
			("&Power (Toggle)", "key", "POWER"),
			("&TalkBack (Toggle)", "talkback", None),
			("&Mute", "key", "MUTE"),
			("Volume &Up", "key", "VOLUME_UP"),
			("Volume &Down", "key", "VOLUME_DOWN"),
			("&Navigation", None, [
				("&Up", "key", "DPAD_UP"),
				("&Down", "key", "DPAD_DOWN"),
				("&Left", "key", "DPAD_LEFT"),
				("&Right", "key", "DPAD_RIGHT"),
				("&OK / Select", "key", "DPAD_CENTER"),
			]),
			("&Home", "key", "HOME"),
			("&Back", "key", "BACK"),
			("&Scan for TV", "scan", None),
			("P&air TV", "pair", None),
		]

	def get_flat_commands(self) -> list[CommandDef]:
		return [
			CommandDef("Turn ON (Wake)", "power_on", None, default_shortcut=True),
			CommandDef("Turn OFF (Sleep)", "power_off", None, default_shortcut=True),
			CommandDef("Power (Toggle)", "key", "POWER", default_shortcut=False),
			CommandDef("TalkBack (Toggle)", "talkback", None, default_shortcut=True),
			CommandDef("Mute", "key", "MUTE", default_shortcut=False),
			CommandDef("Volume Up", "key", "VOLUME_UP", default_shortcut=False),
			CommandDef("Volume Down", "key", "VOLUME_DOWN", default_shortcut=False),
			CommandDef("DPAD Up", "key", "DPAD_UP", default_shortcut=False),
			CommandDef("DPAD Down", "key", "DPAD_DOWN", default_shortcut=False),
			CommandDef("DPAD Left", "key", "DPAD_LEFT", default_shortcut=False),
			CommandDef("DPAD Right", "key", "DPAD_RIGHT", default_shortcut=False),
			CommandDef("OK / Select", "key", "DPAD_CENTER", default_shortcut=False),
			CommandDef("Home", "key", "HOME", default_shortcut=False),
			CommandDef("Back", "key", "BACK", default_shortcut=False),
			CommandDef("Scan for TV", "scan", None, default_shortcut=False),
			CommandDef("Pair TV", "pair", None, default_shortcut=False),
		]

	def _cert_paths(self, dev_id: str) -> tuple[str, str, str]:
		data_dir = get_data_dir()
		safe_id = re.sub(r"[^a-zA-Z0-9_-]", "_", dev_id or "tv")
		return (
			os.path.join(data_dir, f"tv_cert_{safe_id}.pem"),
			os.path.join(data_dir, f"tv_key_{safe_id}.pem"),
			os.path.join(data_dir, f"tv_paired_{safe_id}.flag"),
		)

	async def _async_exec(self, dev_id: str, ip: str, action: str, value, ask_cb=None, sent_state: dict | None = None) -> str:
		from androidtvremote2 import AndroidTVRemote, InvalidAuth

		cert_file, key_file, paired_flag = self._cert_paths(dev_id)
		remote = AndroidTVRemote(
			client_name="NVDA XiaomiHome",
			certfile=cert_file,
			keyfile=key_file,
			host=ip,
		)
		if not os.path.exists(cert_file) or not os.path.exists(key_file):
			await remote.async_generate_cert_if_missing()

		if action == "pair":
			if not ask_cb:
				return "Pairing requires interactive input."
			await remote.async_start_pairing()
			loop = asyncio.get_running_loop()
			prompt = "Enter the code shown on your TV screen."
			for _attempt in range(3):
				code = await loop.run_in_executor(None, ask_cb, prompt)
				if not code:
					return "Pairing cancelled."
				try:
					await remote.async_finish_pairing(code)
				except InvalidAuth:
					prompt = "That code was not accepted. Enter the code shown on your TV screen."
					continue
				with open(paired_flag, "w", encoding="utf-8") as f:
					f.write("ok")
				return "TV paired successfully."
			return "Pairing failed: the code was not accepted three times. Choose Pair TV to try again."

		if not os.path.exists(paired_flag):
			return "TV is not paired yet. Choose Pair TV in the menu first."

		if action == "talkback":
			await asyncio.wait_for(remote.async_connect(), timeout=5.0)
			try:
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
			finally:
				remote.disconnect()
			return "Toggled TalkBack shortcut on TV."

		if action in ("key", "power_on", "power_off"):
			_nudge_tv_wifi(ip)
			await asyncio.wait_for(remote.async_connect(), timeout=5.0)
			try:
				await asyncio.sleep(0.1)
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
			finally:
				remote.disconnect()
			return msg

		raise ValueError(f"Unknown TV action: {action!r}")

	def _try_connect_and_send(self, dev_id: str, ip: str, action: str, value, ask_cb=None) -> tuple[bool, str]:
		"""Return (is_final, message). Only retries connection phase; never re-sends once key was transmitted."""
		from androidtvremote2 import CannotConnect, ConnectionClosed, InvalidAuth

		not_paired = "The TV does not accept this computer. Choose Pair TV in the menu."
		sent_state = {"sent": False}
		for attempt in range(2):
			try:
				res = asyncio.run(self._async_exec(dev_id, ip, action, value, ask_cb=ask_cb, sent_state=sent_state))
				save_cached_ip(dev_id, ip)
				return True, res
			except InvalidAuth:
				return True, not_paired
			except (CannotConnect, ConnectionClosed, OSError, asyncio.TimeoutError):
				if sent_state["sent"]:
					save_cached_ip(dev_id, ip)
					label = "Wake" if action == "power_on" else "Sleep" if action == "power_off" else str(value or action)
					return True, f"Sent {label} command to TV."
				if attempt == 0:
					time.sleep(0.5)
			except Exception as e:
				return True, f"TV error ({ip}): {e}"
		return False, ""

	def execute(self, device: dict, action: str, value=None, say_cb=None, ask_cb=None, on_detected_cb=None) -> str:
		ensure_lib_path()
		dev_id = device.get("id", "tv")
		static_ip = device.get("ip", "").strip()
		mac = device.get("mac", "").strip()

		if action == "scan":
			if say_cb:
				say_cb("Scanning network for Android TV...")
			devices = _scan_tv_mdns(timeout=4.5)
			if not devices:
				return "No Android TV found on the network. Make sure TV is on and on the same Wi-Fi."
			tv_name, tv_ip = devices[0]
			save_cached_ip(dev_id, tv_ip)
			if len(devices) == 1:
				return f"Found {tv_name} at {tv_ip}. IP saved."
			summary = ", ".join(f"{n} ({i})" for n, i in devices)
			return f"Found {len(devices)} TVs: {summary}. Saved {tv_ip}."

		if action != "pair" and not os.path.exists(self._cert_paths(dev_id)[2]):
			return "TV is not paired yet. Choose Pair TV in the menu first."

		wakes = action == "power_on" or (action == "key" and value == "POWER")
		wol_sent = False
		if wakes and mac:
			wol_sent = _wake_tv_wol(mac)

		candidate_ips = []
		if static_ip and _IP_RE.match(static_ip):
			candidate_ips.append(static_ip)
		cached_ip = get_cached_ip(dev_id)
		if cached_ip and cached_ip not in candidate_ips:
			candidate_ips.append(cached_ip)

		for ip in candidate_ips:
			is_final, msg = self._try_connect_and_send(dev_id, ip, action, value, ask_cb=ask_cb)
			if is_final:
				return msg

		if say_cb:
			say_cb("Searching for TV...")
		devices = _scan_tv_mdns(timeout=4.5)
		if not devices:
			if wakes and mac:
				if wol_sent:
					return "TV is sleeping; sent Wake-on-LAN magic packet."
				return "TV not found, and MAC address format is invalid."
			if action == "power_off":
				return "TV is already offline or in deep sleep."
			return "TV not found on the network."

		ip = devices[0][1]
		save_cached_ip(dev_id, ip)
		is_final, msg = self._try_connect_and_send(dev_id, ip, action, value, ask_cb=ask_cb)
		if is_final:
			return msg
		return f"Could not connect to TV ({ip}) after retries."

	def diagnose(self, device: dict, on_detected_cb=None) -> str:
		ensure_lib_path()
		dev_id = device.get("id", "tv")
		dev_name = device.get("name", self.display_name)
		static_ip = device.get("ip", "").strip()
		mac = device.get("mac", "").strip()
		cert_file, key_file, paired_flag = self._cert_paths(dev_id)

		lines = [
			"=== Xiaomi Home Diagnostic Report ===",
			f"Device Type: {self.display_name}",
			f"Nickname: {dev_name}",
			f"Configured IP: {static_ip or '(none)'}",
			f"Configured MAC: {mac or '(none)'}",
			f"Paired Flag Exists: {os.path.exists(paired_flag)}",
			f"Cert/Key Exists: {os.path.exists(cert_file)} / {os.path.exists(key_file)}",
			"",
		]

		try:
			import androidtvremote2  # noqa: F401
			import zeroconf  # noqa: F401
			lines.append("[OK] androidtvremote2 & zeroconf loaded successfully.")
		except Exception as e:
			lines.append(f"[FAIL] Library load error: {e!r}")
			return "\n".join(lines)

		target_ip = static_ip if (static_ip and _IP_RE.match(static_ip)) else get_cached_ip(dev_id)
		if not target_ip:
			lines.append("[INFO] Scanning mDNS for Android TV Remote v2 devices...")
			found = _scan_tv_mdns(timeout=4.5)
			if found:
				lines.append(f"[OK] mDNS discovered: {found}")
				target_ip = found[0][1]
				save_cached_ip(dev_id, target_ip)
			else:
				lines.append("[WARN] No TV responded to mDNS scan.")

		if not target_ip:
			lines.append("[FAIL] Could not determine TV IP address.")
			return "\n".join(lines)

		lines.append(f"[OK] Target TV IP: {target_ip}")
		try:
			with socket.create_connection((target_ip, 6466), timeout=3.0):
				lines.append("[OK] TCP port 6466 (Android TV Remote) is open and reachable.")
		except Exception as e:
			lines.append(f"[FAIL] Could not connect to TCP port 6466: {e!r}")

		return "\n".join(lines)
