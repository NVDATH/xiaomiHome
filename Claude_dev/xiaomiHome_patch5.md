# Xiaomi Home patch 5

Files to open before applying:
- globalPlugins/XiaomiHome/cloudimport.py
- globalPlugins/XiaomiHome/settings.py

@@@ PATCH 1/5 | globalPlugins/XiaomiHome/cloudimport.py | Share the fetch step and add a single device picker
@@@ OLD
def import_devices(parent, devices: list, onDone):
	"""Fetch the account's devices and add the chosen ones to the list devices.

	onDone(added, updated) runs on the main thread when something changed.
	"""
	cancelled = threading.Event()
@@@ NEW
def import_devices(parent, devices: list, onDone):
	"""Fetch the account's devices and add the chosen ones to the list devices.

	onDone(added, updated) runs on the main thread when something changed.
	"""
	fetch_devices(parent, lambda found: _choose(parent, devices, found, onDone))


def pick_device(parent, onPicked):
	"""Let the person choose one device of the account; onPicked gets its settings."""

	def pick(found):
		entries = []
		for item in found:
			kind = cloud.guess_type(item.get("model", ""))
			if kind and (item.get("token") or not get_driver(kind).requires_token):
				entries.append((kind, item))
		if not entries:
			gui.messageBox("No supported Wi-Fi device in this account.", _TITLE, wx.OK, parent)
			return
		labels = [f"{item.get('name')}, {get_driver(kind).display_name}" for kind, item in entries]
		with wx.SingleChoiceDialog(parent, "Device:", _TITLE, labels) as dialog:
			if dialog.ShowModal() != wx.ID_OK:
				return
			kind, item = entries[dialog.GetSelection()]
		onPicked({
			"type": kind,
			"name": item.get("name", ""),
			"ip": item.get("localip", ""),
			"mac": item.get("mac", ""),
			"token": item.get("token", ""),
			"model": item.get("model", ""),
		})

	fetch_devices(parent, pick)


def fetch_devices(parent, onFound):
	"""Sign in if needed and read the device list; onFound(list) runs on the main thread."""
	cancelled = threading.Event()
@@@ END

@@@ PATCH 2/5 | globalPlugins/XiaomiHome/cloudimport.py | Hand the list to the caller
@@@ OLD
			_choose(parent, devices, found, onDone)

	threading.Thread
@@@ NEW
			onFound(found)

	threading.Thread
@@@ END

@@@ PATCH 3/5 | globalPlugins/XiaomiHome/settings.py | Import the picker
@@@ OLD
from .cloudimport import import_devices
@@@ NEW
from .cloudimport import import_devices, pick_device
@@@ END

@@@ PATCH 4/5 | globalPlugins/XiaomiHome/settings.py | Button in the Add and Edit dialog
@@@ OLD
		type_labels = [label for _, label in DRIVER_CHOICES]
@@@ NEW
		fillBtn = sHelper.addItem(wx.Button(self, label="Fill from &account..."))
		fillBtn.Bind(wx.EVT_BUTTON, lambda evt: pick_device(self, self._fill))

		type_labels = [label for _, label in DRIVER_CHOICES]
@@@ END

@@@ PATCH 5/5 | globalPlugins/XiaomiHome/settings.py | Fill the fields
@@@ OLD
	def _selectedType(self) -> str:
@@@ NEW
	def _fill(self, values: dict):
		index = next((i for i, (t, _) in enumerate(DRIVER_CHOICES) if t == values["type"]), wx.NOT_FOUND)
		if index != wx.NOT_FOUND:
			self.typeChoice.SetSelection(index)
			self._updateFieldStates()
		# A nickname the person already typed is kept.
		if not self.nameText.GetValue().strip():
			self.nameText.SetValue(values["name"])
		for control, key in (
			(self.ipText, "ip"), (self.macText, "mac"), (self.tokenText, "token"), (self.modelText, "model")):
			control.SetValue(values[key])
		self.nameText.SetFocus()
		ui.message("Filled from your account. Check the fields, then press OK.")

	def _selectedType(self) -> str:
@@@ END
