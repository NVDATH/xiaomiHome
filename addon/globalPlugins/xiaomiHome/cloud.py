# -*- coding: utf-8 -*-
"""Xiaomi account sign-in (in the browser) and the device list. Standard library only, no NVDA imports."""

import base64
import ctypes
import gzip
import hashlib
import http.cookiejar
import json
import os
import struct
import time
import urllib.parse
import urllib.request

REGIONS = ("sg", "cn", "de", "us", "ru", "in")
_ACCOUNT = "https://account.xiaomi.com"
_SID = "xiaomiio"


class CloudError(Exception):
	pass


class SignInExpired(CloudError):
	"""The saved sign-in is no longer accepted."""


def _json(body: bytes) -> dict:
	return json.loads(body.decode("utf-8", errors="replace").replace("&&&START&&&", "").strip())


def _opener():
	jar = http.cookiejar.CookieJar()
	opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
	opener.addheaders = [("User-Agent", "Android-14-9.0.700-MIHOME APP/com.xiaomi.smarthome")]
	return opener, jar


def qr_start():
	"""Return (opener, address to open in the browser, address to wait on)."""
	opener, _jar = _opener()
	with opener.open(f"{_ACCOUNT}/pass/serviceLogin?sid={_SID}&_json=true", timeout=20) as resp:
		first = _json(resp.read())
	query = urllib.parse.urlencode({
		"_qrsize": "240",
		"qs": first.get("qs") or urllib.parse.quote(f"?sid={_SID}", safe=""),
		"callback": first.get("callback") or "https://sts.api.io.mi.com/sts",
		"_hasLogo": "false",
		"sid": _SID,
		"serviceParam": first.get("serviceParam") or "",
		"_locale": "en_US",
		"_dc": str(int(time.time() * 1000)),
	})
	with opener.open(f"{_ACCOUNT}/longPolling/loginUrl?{query}", timeout=20) as resp:
		data = _json(resp.read())
	if not data.get("loginUrl") or not data.get("lp"):
		raise CloudError(f"Xiaomi did not start a sign-in: {data.get('desc') or data.get('code')}")
	return opener, data["loginUrl"], data["lp"]


def qr_wait(opener, waitUrl: str, timeout: int = 300):
	"""Block until the person signs in; return (userId, passToken)."""
	with opener.open(waitUrl, timeout=timeout) as resp:
		data = _json(resp.read())
	if data.get("code") != 0 or not data.get("userId") or not data.get("passToken"):
		raise CloudError("Sign-in was not completed in time.")
	return str(data["userId"]), str(data["passToken"])


def _rc4(key_b64: str, data: bytes) -> bytes:
	key = base64.b64decode(key_b64)
	s = list(range(256))
	j = 0
	for i in range(256):
		j = (j + s[i] + key[i % len(key)]) & 0xFF
		s[i], s[j] = s[j], s[i]
	i = j = 0
	out = bytearray()
	# The first 1024 bytes of the key stream are discarded.
	for k in range(-1024, len(data)):
		i = (i + 1) & 0xFF
		j = (j + s[i]) & 0xFF
		s[i], s[j] = s[j], s[i]
		if k >= 0:
			out.append(data[k] ^ s[(s[i] + s[j]) & 0xFF])
	return bytes(out)


def _signature(path: str, key: str, fields: dict) -> str:
	parts = ["POST", path] + [f"{k}={v}" for k, v in fields.items()] + [key]
	return base64.b64encode(hashlib.sha1("&".join(parts).encode("utf-8")).digest()).decode("ascii")


class Session:
	def __init__(self, userId: str, passToken: str):
		self.userId = userId
		self._opener, jar = _opener()
		for domain, dot in ((".xiaomi.com", True), ("account.xiaomi.com", False)):
			for name, value in (("userId", userId), ("passToken", passToken), ("deviceId", "wb_nvda_xiaomihome")):
				jar.set_cookie(http.cookiejar.Cookie(
					0, name, value, None, False, domain, True, dot, "/", True, True,
					None, True, None, None, {}, False))
		with self._opener.open(f"{_ACCOUNT}/pass/serviceLogin?sid={_SID}&_json=true", timeout=20) as resp:
			data = _json(resp.read())
		if not data.get("location") or not data.get("ssecurity"):
			raise SignInExpired("The saved sign-in has expired.")
		self._security = data["ssecurity"]
		sign = base64.b64encode(hashlib.sha1(f"nonce={data['nonce']}&{self._security}".encode()).digest()).decode()
		sep = "&" if "?" in data["location"] else "?"
		with self._opener.open(f"{data['location']}{sep}clientSign={urllib.parse.quote(sign, safe='')}", timeout=20):
			pass
		self._token = next(
			(c.value for c in jar if c.name == "serviceToken" and c.value not in (_SID, "EXPIRED")), None)
		if not self._token:
			raise CloudError("Xiaomi did not give a session token.")

	def call(self, region: str, path: str, payload: dict) -> dict:
		nonce = base64.b64encode(os.urandom(8) + struct.pack(">I", int(time.time() // 60))).decode("ascii")
		key = base64.b64encode(
			hashlib.sha256(base64.b64decode(self._security) + base64.b64decode(nonce)).digest()).decode("ascii")
		params = {"data": json.dumps(payload, separators=(",", ":"))}
		params["rc4_hash__"] = _signature(path, key, params)
		params = {k: base64.b64encode(_rc4(key, v.encode("utf-8"))).decode("ascii") for k, v in params.items()}
		params["signature"] = _signature(path, key, params)
		params["ssecurity"] = self._security
		params["_nonce"] = nonce
		host = "api.io.mi.com" if region == "cn" else f"{region}.api.io.mi.com"
		request = urllib.request.Request(
			f"https://{host}/app{path}",
			data=urllib.parse.urlencode(params).encode("utf-8"),
			headers={
				"Content-Type": "application/x-www-form-urlencoded",
				"Accept-Encoding": "gzip",
				"x-xiaomi-protocal-flag-cli": "PROTOCAL-HTTP2",
				"MIOT-ENCRYPT-ALGORITHM": "ENCRYPT-RC4",
				"Cookie": f"userId={self.userId}; serviceToken={self._token}; YetAnotherServiceToken={self._token}",
			},
		)
		with self._opener.open(request, timeout=20) as resp:
			raw = resp.read()
			if resp.headers.get("Content-Encoding", "").lower() == "gzip":
				raw = gzip.decompress(raw)
		return json.loads(_rc4(key, base64.b64decode(raw)).decode("utf-8", errors="replace"))

	def devices(self) -> list:
		"""All Wi-Fi devices of every region."""
		found, errors = {}, []
		for region in REGIONS:
			try:
				reply = self.call(region, "/home/device_list", {"getVirtualModel": False, "getHuamiDevices": 0})
				for item in (reply.get("result") or {}).get("list") or []:
					# Bluetooth devices have no token or address to control them with.
					if not str(item.get("did", "")).startswith("blt."):
						found.setdefault(str(item.get("did")), item)
			except Exception as e:
				errors.append(f"{region}: {e}")
		if len(errors) == len(REGIONS):
			raise CloudError("No Xiaomi server answered. " + errors[0])
		return list(found.values())


_TYPES = (
	("uvlamp", ("uvfive.", ".s_lamp.")),
	("purifier", (".airp.", ".airpurifier.")),
	("humidifier", (".humidifier.",)),
	("vacuum", (".vacuum.",)),
	("plug", (".plug.", ".powerstrip.")),
	("fan", (".fan.",)),
	("light", (".light.",)),
	("tv", (".tv.", "mitv")),
)


def guess_type(model: str) -> str:
	"""The add-on's device type for a Xiaomi model name, or "" when it is not supported."""
	model = model.lower()
	return next((kind for kind, marks in _TYPES if any(m in model for m in marks)), "")


# The sign-in is kept encrypted for this Windows user (DPAPI).

class _Blob(ctypes.Structure):
	_fields_ = [("size", ctypes.c_uint32), ("data", ctypes.POINTER(ctypes.c_char))]


def _dpapi(data: bytes, protect: bool) -> bytes:
	buffer = ctypes.create_string_buffer(data, len(data))
	source = _Blob(len(data), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_char)))
	result = _Blob()
	crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
	function = crypt32.CryptProtectData if protect else crypt32.CryptUnprotectData
	if not function(ctypes.byref(source), None, None, None, None, 0, ctypes.byref(result)):
		raise ctypes.WinError(ctypes.get_last_error())
	try:
		return ctypes.string_at(result.data, result.size)
	finally:
		kernel32 = ctypes.WinDLL("kernel32")
		kernel32.LocalFree.argtypes = [ctypes.c_void_p]
		kernel32.LocalFree(result.data)


def save_account(path: str, userId: str, passToken: str):
	with open(path, "wb") as f:
		f.write(_dpapi(json.dumps([userId, passToken]).encode("utf-8"), True))


def load_account(path: str):
	"""Return (userId, passToken), or None if there is none this Windows user can read."""
	try:
		with open(path, "rb") as f:
			userId, passToken = json.loads(_dpapi(f.read(), False))
		return userId, passToken
	except (OSError, ValueError):
		return None


def forget_account(path: str):
	try:
		os.remove(path)
	except FileNotFoundError:
		pass
