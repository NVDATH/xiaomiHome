# -*- coding: utf-8 -*-
from dataclasses import dataclass
import re
from ..core import get_cached_ip, load_miio, save_cached_ip, scan_ip_by_mac

_IP_RE = re.compile(r"^\d+\.\d+\.\d+\.\d+$")

class Failure(str):
	"""A message saying a command did not work, recognisable in any language."""

@dataclass
class CommandDef:
	label: str
	action: str
	value: object = None
	default_shortcut: bool = False

class BaseDeviceDriver:
	device_type: str = ""
	display_name: str = ""
	requires_token: bool = True

	def get_menu_entries(self) -> list:
		"""Return nested menu tree: (label, action, value_or_sublist)."""
		raise NotImplementedError

	def get_flat_commands(self) -> list[CommandDef]:
		"""Return flat list of CommandDef for CustomCheckListBox and Input Gestures."""
		raise NotImplementedError

	def get_command_label(self, action: str, value=None) -> str | None:
		for cmd in self.get_flat_commands():
			if cmd.action == action and cmd.value == value:
				return cmd.label
		return None

	# Hooks for a driver with behaviour of its own, such as a window or monitoring.

	def bind(self, find_device, say, start_command):
		"""Receive the plugin functions a driver may need."""

	def open_action(self, dev_id: str, action: str) -> bool:
		"""Handle an action that opens something; return False for an ordinary command."""
		return False

	def run(self, device: dict, action: str, value, execute) -> str:
		"""Run a command; execute() sends it to the device."""
		return execute()

	def shutdown(self):
		"""Release what the driver started."""

	def get_slider_spec(self, dialog_action: str) -> dict | None:
		"""Return dict with keys: title, label, get_action, set_action, min, max, default."""
		return None

	def execute(self, device: dict, action: str, value=None, say_cb=None, ask_cb=None, on_detected_cb=None) -> str:
		raise NotImplementedError

	def diagnose(self, device: dict, on_detected_cb=None) -> str:
		raise NotImplementedError

class MiioBaseDriver(BaseDeviceDriver):
	"""Shared IP resolution, MAC auto-discovery, and miIO/MIoT fallback execution for Xiaomi miIO devices."""
	requires_token: bool = True

	def _guess_protocol(self, model: str) -> str:
		m = model.lower()
		if ".miot" in m or any(k in m for k in ("mb1", "mb3", "mb4", "mb5", "vb2", "va2", "ma4", "p5", "1c", "mjjsq", "jsq")):
			return "miot"
		return "miio"

	def _create_instance(self, miio, ip: str, token: str, protocol: str, model: str):
		raise NotImplementedError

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

	def _exec_with_auto_protocol(self, miio, ip: str, token: str, device: dict, action: str, value=None, on_detected_cb=None) -> str:
		protocol = device.get("protocol", "").strip()
		model = device.get("model", "").strip()

		if protocol in ("miio", "miot"):
			inst = self._create_instance(miio, ip, token, protocol, model)
			return self._run_action(inst, protocol, action, value)

		preferred = self._guess_protocol(model)
		fallback = "miio" if preferred == "miot" else "miot"
		last_err = None

		for proto in (preferred, fallback):
			try:
				inst = self._create_instance(miio, ip, token, proto, model)
				res = self._run_action(inst, proto, action, value)
				device["protocol"] = proto
				if on_detected_cb:
					on_detected_cb(device)
				return res
			except miio.DeviceException as e:
				msg = str(e).lower()
				if "checksum" in msg or "unable to discover" in msg or "timeout" in msg:
					raise
				last_err = e
			except Exception as e:
				last_err = e

		if last_err:
			raise last_err
		raise RuntimeError(f"Could not communicate with {self.display_name} using either miIO or MIoT protocol.")

	def execute(self, device: dict, action: str, value=None, say_cb=None, ask_cb=None, on_detected_cb=None) -> str:
		dev_id = device.get("id", "default")
		dev_name = device.get("name", self.display_name)
		token = device.get("token", "").strip()
		if not token:
			return Failure(f"{dev_name}: token is missing. Please configure it in NVDA Settings > Xiaomi Home.")

		static_ip = device.get("ip", "").strip()
		mac = device.get("mac", "").strip()

		try:
			miio = load_miio()
		except Exception as e:
			return Failure(f"Failed to load python-miio library: {e}")

		no_answer = miio.DeviceException
		rejected = getattr(miio, "DeviceError", ())

		candidate_ips = []
		if static_ip and _IP_RE.match(static_ip):
			candidate_ips.append(static_ip)
		cached_ip = get_cached_ip(dev_id)
		if cached_ip and cached_ip not in candidate_ips:
			candidate_ips.append(cached_ip)

		for ip in candidate_ips:
			try:
				res = self._exec_with_auto_protocol(miio, ip, token, device, action, value, on_detected_cb=on_detected_cb)
				save_cached_ip(dev_id, ip)
				return res
			except rejected as e:
				return Failure(f"{dev_name} rejected the command: {e}")
			except no_answer:
				pass

		if not mac:
			return Failure(f"{dev_name} not reachable at configured IP and MAC address is missing for scan.")

		if say_cb:
			say_cb(f"Searching the network for {dev_name}...")

		fresh_ip = scan_ip_by_mac(mac, dev_id)
		if not fresh_ip:
			return Failure(f"{dev_name} not found on the network. Please check power and Wi-Fi connection.")

		try:
			return self._exec_with_auto_protocol(miio, fresh_ip, token, device, action, value, on_detected_cb=on_detected_cb)
		except rejected as e:
			return Failure(f"{dev_name} rejected the command: {e}")
		except no_answer as e:
			return Failure(f"Connection failed: {e}")

	def diagnose(self, device: dict, on_detected_cb=None) -> str:
		dev_id = device.get("id", "default")
		dev_name = device.get("name", self.display_name)
		static_ip = device.get("ip", "").strip()
		mac = device.get("mac", "").strip()
		token = device.get("token", "").strip()
		saved_model = device.get("model", "").strip()
		saved_proto = device.get("protocol", "").strip()

		lines = [
			"=== Xiaomi Home Diagnostic Report ===",
			f"Device Type: {self.display_name} ({self.device_type})",
			f"Nickname: {dev_name}",
			f"Configured IP: {static_ip or '(none)'}",
			f"Configured MAC: {mac or '(none)'}",
			f"Saved Model: {saved_model or '(auto)'}",
			f"Saved Protocol: {saved_proto or '(auto)'}",
			f"Token Length: {len(token)} chars",
			"",
		]

		try:
			miio = load_miio()
			lines.append("[OK] python-miio & pycryptodome loaded successfully.")
		except Exception as e:
			lines.append(f"[FAIL] Library load error: {e!r}")
			return "\n".join(lines)

		target_ip = static_ip if (static_ip and _IP_RE.match(static_ip)) else get_cached_ip(dev_id)
		if not target_ip and mac:
			lines.append(f"[INFO] Scanning network for MAC {mac}...")
			target_ip = scan_ip_by_mac(mac, dev_id)

		if not target_ip:
			lines.append("[FAIL] Could not determine device IP address. Check power, Wi-Fi, or IP/MAC.")
			return "\n".join(lines)

		lines.append(f"[OK] Target IP resolved: {target_ip}")

		detected_model = saved_model
		try:
			info = miio.Device(ip=target_ip, token=token).info()
			detected_model = getattr(info, "model", None) or detected_model
			fw = getattr(info, "firmware_version", "unknown")
			hw = getattr(info, "hardware_version", "unknown")
			lines.append(f"[OK] Handshake & miIO.info succeeded! Model={detected_model or 'unknown'}, FW={fw}, HW={hw}")
			if detected_model and detected_model != saved_model:
				device["model"] = detected_model
		except Exception as e:
			lines.append(f"[WARN] miIO.info failed: {e!r}")

		preferred = self._guess_protocol(detected_model)
		fallback = "miio" if preferred == "miot" else "miot"
		working_proto = None

		for proto in (preferred, fallback):
			try:
				inst = self._create_instance(miio, target_ip, token, proto, detected_model)
				status_text = self._run_action(inst, proto, "status", None)
				lines.append(f"[OK] Protocol '{proto.upper()}' succeeded: {status_text}")
				working_proto = proto
				break
			except Exception as e:
				lines.append(f"[INFO] Protocol '{proto.upper()}' test: {e!r}")

		if working_proto:
			device["protocol"] = working_proto
			if on_detected_cb:
				on_detected_cb(device)
			lines.append(f"\n[SUCCESS] Bound device to protocol '{working_proto.upper()}'. Ready to use!")
		else:
			lines.append("\n[FAIL] Neither miIO nor MIoT status command succeeded. Check token or firewall.")

		return "\n".join(lines)
