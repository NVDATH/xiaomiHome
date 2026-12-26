# Xiaomi Home patch 8 (AES from Windows instead of lib/Crypto)

File to open before applying:
- globalPlugins/XiaomiHome/core.py

After applying and testing, delete the folder globalPlugins/XiaomiHome/lib/Crypto.

@@@ PATCH 1/5 | globalPlugins/XiaomiHome/core.py | Import ctypes
@@@ OLD
import datetime
import importlib.metadata
@@@ NEW
import ctypes
import datetime
import importlib.metadata
@@@ END

@@@ PATCH 2/5 | globalPlugins/XiaomiHome/core.py | AES-CBC and PKCS7 without a library
@@@ OLD
def _install_crypto_shims():
	"""Shim missing cryptography/dateutil modules using pycryptodome (Crypto) from lib."""
@@@ NEW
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
@@@ END

@@@ PATCH 3/5 | globalPlugins/XiaomiHome/core.py | Stop importing pycryptodome
@@@ OLD
	from Crypto.Cipher import AES as _PyCryptoAES
	from Crypto.Util.Padding import pad as _pkcs7_pad, unpad as _pkcs7_unpad
	import cryptography.hazmat.primitives as primitives
@@@ NEW
	import cryptography.hazmat.primitives as primitives
@@@ END

@@@ PATCH 4/5 | globalPlugins/XiaomiHome/core.py | Keep key and IV in the cipher context
@@@ OLD
				self.cipher = _PyCryptoAES.new(key, _PyCryptoAES.MODE_CBC, iv=iv)
				self.encrypt = encrypt
@@@ NEW
				self.key = key
				self.iv = iv
				self.encrypt = encrypt
@@@ END

@@@ PATCH 5/5 | globalPlugins/XiaomiHome/core.py | Encrypt and decrypt with Windows
@@@ OLD
				return self.cipher.encrypt(self.buf) if self.encrypt else self.cipher.decrypt(self.buf)
@@@ NEW
				return _aes_cbc(self.key, self.iv, self.buf, self.encrypt)
@@@ END
