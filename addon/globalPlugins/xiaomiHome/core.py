# -*- coding: utf-8 -*-
import ctypes
import datetime
import importlib.metadata
import json
import logging
import os
import re
import socket
import subprocess
import sys
import time
import types
import warnings
import globalVars

_PLUGIN_DIR = os.path.dirname(os.path.abspath(__file__))
_LIB_DIR = os.path.join(_PLUGIN_DIR, "lib")
_DATA_DIR = os.path.join(globalVars.appArgs.configPath, "xiaomiHome")
_CONFIG_PATH = os.path.join(_DATA_DIR, "config.json")
_CACHE_DIR = os.path.join(_DATA_DIR, "ip_cache")

_IP_RE = re.compile(r"^\d+\.\d+\.\d+\.\d+$")

def get_data_dir() -> str:
	os.makedirs(_DATA_DIR, exist_ok=True)
	return _DATA_DIR

def get_lib_dir() -> str:
	return _LIB_DIR

def ensure_lib_path():
	if os.path.isdir(_LIB_DIR) and _LIB_DIR not in sys.path:
		sys.path.insert(0, _LIB_DIR)
	if "aiofiles" not in sys.modules:
		try:
			import aiofiles  # noqa: F401
		except ImportError:
			class _AsyncFile:
				def __init__(self, f):
					self._f = f
				async def __aenter__(self):
					return self
				async def __aexit__(self, exc_type, exc, tb):
					self._f.close()
					return False
				async def read(self, *args, **kwargs):
					return self._f.read(*args, **kwargs)
				async def write(self, *args, **kwargs):
					return self._f.write(*args, **kwargs)

			async def _async_wrap(fn, *args, **kwargs):
				return fn(*args, **kwargs)

			aio_os_path = types.ModuleType("aiofiles.os.path")
			aio_os_path.exists = lambda p: _async_wrap(os.path.exists, p)
			aio_os_path.isfile = lambda p: _async_wrap(os.path.isfile, p)
			aio_os_path.isdir = lambda p: _async_wrap(os.path.isdir, p)

			aio_os = types.ModuleType("aiofiles.os")
			aio_os.path = aio_os_path
			aio_os.stat = lambda p, *a, **kw: _async_wrap(os.stat, p, *a, **kw)
			aio_os.remove = lambda p, *a, **kw: _async_wrap(os.remove, p, *a, **kw)
			aio_os.unlink = lambda p, *a, **kw: _async_wrap(os.unlink, p, *a, **kw)
			aio_os.makedirs = lambda p, *a, **kw: _async_wrap(os.makedirs, p, *a, **kw)

			aio_mod = types.ModuleType("aiofiles")
			aio_mod.open = lambda file, mode="r", *args, **kwargs: _AsyncFile(open(file, mode, *args, **kwargs))
			aio_mod.os = aio_os
			sys.modules["aiofiles"] = aio_mod
			sys.modules["aiofiles.os"] = aio_os
			sys.modules["aiofiles.os.path"] = aio_os_path

def _aes_cbc(key: bytes, iv: bytes, data: bytes, encrypt: bool) -> bytes:
	"""AES-CBC on whole blocks, using Windows CNG (bcrypt.dll)."""
	if len(data) % 16 or len(iv) != 16:
		raise ValueError("Data and IV must be whole AES blocks.")
	bcrypt = ctypes.WinDLL("bcrypt")
	handle, ulong = ctypes.c_void_p, ctypes.c_ulong
	bcrypt.BCryptOpenAlgorithmProvider.argtypes = [ctypes.POINTER(handle), ctypes.c_wchar_p, ctypes.c_wchar_p, ulong]
	bcrypt.BCryptSetProperty.argtypes = [handle, ctypes.c_wchar_p, ctypes.c_void_p, ulong, ulong]
	bcrypt.BCryptGenerateSymmetricKey.argtypes = [
		handle, ctypes.POINTER(handle), ctypes.c_void_p, ulong, ctypes.c_char_p, ulong, ulong]
	function = bcrypt.BCryptEncrypt if encrypt else bcrypt.BCryptDecrypt
	function.argtypes = [
		handle, ctypes.c_char_p, ulong, ctypes.c_void_p, ctypes.c_void_p, ulong,
		ctypes.c_void_p, ulong, ctypes.POINTER(ulong), ulong]
	bcrypt.BCryptDestroyKey.argtypes = [handle]
	bcrypt.BCryptCloseAlgorithmProvider.argtypes = [handle, ulong]

	def check(status):
		if status:
			raise OSError(f"Windows AES failed, status 0x{status & 0xFFFFFFFF:08X}")

	algorithm, keyHandle = handle(), handle()
	check(bcrypt.BCryptOpenAlgorithmProvider(ctypes.byref(algorithm), "AES", None, 0))
	try:
		mode = ctypes.create_unicode_buffer("ChainingModeCBC")
		check(bcrypt.BCryptSetProperty(algorithm, "ChainingMode", mode, ctypes.sizeof(mode), 0))
		check(bcrypt.BCryptGenerateSymmetricKey(algorithm, ctypes.byref(keyHandle), None, 0, key, len(key), 0))
		try:
			# Windows writes into the IV buffer, so it gets its own copy.
			vector = ctypes.create_string_buffer(iv, 16)
			output = ctypes.create_string_buffer(len(data) or 1)
			size = ulong()
			check(function(keyHandle, data, len(data), None, vector, 16, output, len(data), ctypes.byref(size), 0))
			return output.raw[:size.value]
		finally:
			bcrypt.BCryptDestroyKey(keyHandle)
	finally:
		bcrypt.BCryptCloseAlgorithmProvider(algorithm, 0)

def _pkcs7_pad(data: bytes, block: int) -> bytes:
	count = block - len(data) % block
	return data + bytes([count]) * count

def _pkcs7_unpad(data: bytes, block: int) -> bytes:
	count = data[-1] if data else 0
	if len(data) % block or not 1 <= count <= block or data[-count:] != bytes([count]) * count:
		raise ValueError("Padding is incorrect.")
	return data[:-count]

def _install_crypto_shims():
	"""Shim the cryptography/dateutil parts NVDA does not ship."""
	if "dateutil.relativedelta" not in sys.modules:
		try:
			import dateutil.relativedelta  # noqa: F401
		except ImportError:
			du_mod = sys.modules.get("dateutil") or types.ModuleType("dateutil")
			rd_mod = types.ModuleType("dateutil.relativedelta")

			class relativedelta(datetime.timedelta):
				def __new__(cls, dt1=None, dt2=None, years=0, months=0, days=0, leapdays=0, weeks=0, hours=0, minutes=0, seconds=0, microseconds=0, **kwargs):
					total_days = days + years * 365 + months * 30
					return super().__new__(cls, days=total_days, weeks=weeks, hours=hours, minutes=minutes, seconds=seconds, microseconds=microseconds)

			rd_mod.relativedelta = relativedelta
			du_mod.relativedelta = rd_mod
			sys.modules["dateutil"] = du_mod
			sys.modules["dateutil.relativedelta"] = rd_mod

	import cryptography.hazmat.primitives as primitives
	import cryptography.hazmat.backends as backends

	if not hasattr(backends, "default_backend"):
		backends.default_backend = lambda: None

	if not hasattr(primitives, "padding"):
		padding_mod = types.ModuleType("cryptography.hazmat.primitives.padding")

		class _PKCS7Context:
			def __init__(self, block_size, pad_mode=True):
				self.block_bytes = block_size // 8
				self.pad_mode = pad_mode
				self.buf = b""

			def update(self, data: bytes) -> bytes:
				self.buf += data
				return b""

			def finalize(self) -> bytes:
				if self.pad_mode:
					return _pkcs7_pad(self.buf, self.block_bytes)
				return _pkcs7_unpad(self.buf, self.block_bytes)

		class PKCS7:
			def __init__(self, block_size: int):
				self.block_size = block_size

			def padder(self):
				return _PKCS7Context(self.block_size, pad_mode=True)

			def unpadder(self):
				return _PKCS7Context(self.block_size, pad_mode=False)

		padding_mod.PKCS7 = PKCS7
		primitives.padding = padding_mod
		sys.modules["cryptography.hazmat.primitives.padding"] = padding_mod

	if "cryptography.hazmat.primitives.ciphers" not in sys.modules:
		ciphers_mod = types.ModuleType("cryptography.hazmat.primitives.ciphers")
		alg_mod = types.ModuleType("cryptography.hazmat.primitives.ciphers.algorithms")
		modes_mod = types.ModuleType("cryptography.hazmat.primitives.ciphers.modes")

		class AES:
			def __init__(self, key: bytes):
				self.key = key

		class CBC:
			def __init__(self, iv: bytes):
				self.iv = iv

		class _CipherContext:
			def __init__(self, key: bytes, iv: bytes, encrypt: bool):
				self.key = key
				self.iv = iv
				self.encrypt = encrypt
				self.buf = b""

			def update(self, data: bytes) -> bytes:
				self.buf += data
				return b""

			def finalize(self) -> bytes:
				return _aes_cbc(self.key, self.iv, self.buf, self.encrypt)

		class Cipher:
			def __init__(self, algorithm, mode, backend=None):
				self.key = algorithm.key
				self.iv = mode.iv

			def encryptor(self):
				return _CipherContext(self.key, self.iv, encrypt=True)

			def decryptor(self):
				return _CipherContext(self.key, self.iv, encrypt=False)

		alg_mod.AES = AES
		modes_mod.CBC = CBC
		ciphers_mod.Cipher = Cipher
		ciphers_mod.algorithms = alg_mod
		ciphers_mod.modes = modes_mod
		primitives.ciphers = ciphers_mod
		sys.modules["cryptography.hazmat.primitives.ciphers"] = ciphers_mod
		sys.modules["cryptography.hazmat.primitives.ciphers.algorithms"] = alg_mod
		sys.modules["cryptography.hazmat.primitives.ciphers.modes"] = modes_mod

_miio = None

def load_miio():
	global _miio
	if _miio is not None:
		return _miio
	ensure_lib_path()
	_install_crypto_shims()
	orig_version = importlib.metadata.version

	def fake_version(name):
		try:
			return orig_version(name)
		except importlib.metadata.PackageNotFoundError:
			return "0.5.12"

	importlib.metadata.version = fake_version
	try:
		with warnings.catch_warnings():
			warnings.simplefilter("ignore")
			import miio
		logging.getLogger("miio").setLevel(logging.ERROR)
		_miio = miio
		return miio
	finally:
		importlib.metadata.version = orig_version

def _cache_file_for(dev_id: str) -> str:
	safe_id = re.sub(r"[^a-zA-Z0-9_-]", "_", dev_id or "default")
	return os.path.join(_CACHE_DIR, f"{safe_id}.txt")

def get_cached_ip(dev_id: str) -> str | None:
	path = _cache_file_for(dev_id)
	if os.path.exists(path):
		try:
			with open(path, "r", encoding="utf-8") as f:
				ip = f.read().strip()
			if _IP_RE.match(ip):
				return ip
		except OSError:
			pass
	return None

def save_cached_ip(dev_id: str, ip: str):
	if not ip or ip.startswith("169.254."):
		return
	try:
		os.makedirs(_CACHE_DIR, exist_ok=True)
		with open(_cache_file_for(dev_id), "w", encoding="utf-8") as f:
			f.write(ip)
	except OSError:
		pass

def scan_ip_by_mac(target_mac: str, dev_id: str = "default") -> str | None:
	helo = bytes.fromhex("21310020ffffffffffffffffffffffffffffffffffffffffffffffffffffffff")
	try:
		with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
			sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
			sock.settimeout(2.0)
			sock.sendto(helo, ("255.255.255.255", 54321))
			try:
				while True:
					sock.recvfrom(1024)
			except socket.timeout:
				pass
	except OSError:
		pass

	raw_hex = re.sub(r"[^0-9a-fA-F]", "", target_mac).lower()
	if len(raw_hex) != 12:
		return None
	clean_mac = "-".join(raw_hex[i:i + 2] for i in range(0, 12, 2))

	try:
		output = subprocess.check_output(
			["arp", "-a"],
			stdin=subprocess.DEVNULL,
			stderr=subprocess.DEVNULL,
			creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
			text=True,
			errors="replace",
			timeout=10,
		)
	except (OSError, subprocess.SubprocessError):
		return None

	for line in output.splitlines():
		if clean_mac in line.lower().replace(":", "-"):
			match = re.search(r"(\d+\.\d+\.\d+\.\d+)", line)
			if match:
				ip = match.group(1)
				save_cached_ip(dev_id, ip)
				return ip
	return None

def load_config() -> dict:
	"""Load multi-device config and exposed_shortcuts list."""
	default = {"devices": [], "exposed_shortcuts": None}
	if not os.path.exists(_CONFIG_PATH):
		return default
	try:
		with open(_CONFIG_PATH, "r", encoding="utf-8") as f:
			data = json.load(f)
		if not isinstance(data, dict):
			raise ValueError("config.json does not hold an object")
		devices = data.get("devices")
		if not isinstance(devices, list):
			devices = []
		exposed = data.get("exposed_shortcuts")
		if exposed is not None and not isinstance(exposed, list):
			exposed = None
		return {"devices": devices, "exposed_shortcuts": exposed}
	except ValueError:
		# Damaged content: move it away so that the next save cannot destroy the tokens in it.
		backup = f"{_CONFIG_PATH}.{int(time.time())}.bad"
		logging.getLogger(__name__).error(f"XiaomiHome: config.json is damaged, kept as {backup}", exc_info=True)
		try:
			os.replace(_CONFIG_PATH, backup)
		except OSError:
			pass
		return default
	except Exception:
		logging.getLogger(__name__).error("XiaomiHome: cannot read config.json", exc_info=True)
		return default

def save_config(cfg: dict):
	try:
		os.makedirs(_DATA_DIR, exist_ok=True)
		temp_path = _CONFIG_PATH + ".tmp"
		with open(temp_path, "w", encoding="utf-8") as f:
			json.dump(cfg, f, indent=2, ensure_ascii=False)
		os.replace(temp_path, _CONFIG_PATH)
	except OSError:
		logging.getLogger(__name__).error("XiaomiHome: cannot save config.json", exc_info=True)

def update_device_metadata(updated_dev: dict):
	"""Persist auto-detected protocol/model back to config.json safely."""
	cfg = load_config()
	dev_id = updated_dev.get("id")
	changed = False
	for dev in cfg.get("devices", []):
		if dev.get("id") == dev_id:
			if updated_dev.get("protocol") and dev.get("protocol") != updated_dev["protocol"]:
				dev["protocol"] = updated_dev["protocol"]
				changed = True
			if updated_dev.get("model") and dev.get("model") != updated_dev["model"]:
				dev["model"] = updated_dev["model"]
				changed = True
			break
	if changed:
		save_config(cfg)

def make_shortcut_key(dev_id: str, action: str, value=None) -> str:
	val_part = "" if value is None else f":{value}"
	return f"{dev_id}:{action}{val_part}"

def parse_shortcut_key(key: str):
	parts = key.split(":", 2)
	dev_id = parts[0]
	action = parts[1] if len(parts) > 1 else ""
	value = parts[2] if len(parts) > 2 else None
	if value is not None and value.isdigit():
		value = int(value)
	return dev_id, action, value

def get_effective_exposed_shortcuts(cfg: dict | None = None) -> set[str]:
	"""Return the set of shortcut keys that should be registered in NVDA Input Gestures."""
	if cfg is None:
		cfg = load_config()
	explicit = cfg.get("exposed_shortcuts")
	if explicit is not None:
		return set(explicit)
	return set()

def execute_device_command(device: dict, action: str, value=None, say_cb=None, ask_cb=None) -> str:
	from .drivers import get_driver
	if not device:
		return "Device not found."
	drv = get_driver(device.get("type", ""))
	if not drv:
		return f"Unsupported device type: {device.get('type')!r}"
	return drv.execute(
		device,
		action,
		value,
		say_cb=say_cb,
		ask_cb=ask_cb,
		on_detected_cb=update_device_metadata,
	)

def run_device_diagnostics(device: dict) -> str:
	from .drivers import get_driver
	if not device:
		return "No device selected."
	drv = get_driver(device.get("type", ""))
	if not drv:
		return f"Unsupported device type: {device.get('type')!r}"
	return drv.diagnose(device, on_detected_cb=update_device_metadata)
