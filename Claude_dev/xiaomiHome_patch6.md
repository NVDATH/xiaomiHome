# Xiaomi Home patch 6

Files to open before applying:
- globalPlugins/XiaomiHome/cloudimport.py
- globalPlugins/XiaomiHome/settings.py

@@@ PATCH 1/3 | globalPlugins/XiaomiHome/cloudimport.py | Offer devices of the chosen type
@@@ OLD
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
@@@ NEW
def pick_device(parent, kind: str, onPicked):
	"""Let the person choose a device of the account for the type kind; onPicked gets its settings.

	The type is guessed from the model name, so all devices can still be listed.
	"""
	driver = get_driver(kind)

	def choose(prompt, labels):
		with wx.SingleChoiceDialog(parent, prompt, _TITLE, labels) as dialog:
			return dialog.GetSelection() if dialog.ShowModal() == wx.ID_OK else None

	def pick(found):
		usable = [item for item in found if item.get("token") or not driver.requires_token]
		if not usable:
			gui.messageBox("No usable Wi-Fi device in this account.", _TITLE, wx.OK, parent)
			return
		entries = [item for item in usable if cloud.guess_type(item.get("model", "")) == kind]
		if entries:
			labels = [item.get("name", "") for item in entries]
			index = choose(f"{driver.display_name}:", labels + ["Show all devices..."])
			if index is None:
				return
			prompt = "All devices:"
		else:
			index = None
			prompt = f"No device was recognised as {driver.display_name}. All devices:"
		if index is None or index == len(entries):
			entries = usable
			index = choose(prompt, [f"{item.get('name')}, {item.get('model')}" for item in entries])
			if index is None:
				return
		item = entries[index]
		onPicked({
			"type": kind,
			"name": item.get("name", ""),
			"ip": item.get("localip", ""),
			"mac": item.get("mac", ""),
			"token": item.get("token", ""),
			"model": item.get("model", ""),
		})

	fetch_devices(parent, pick)
@@@ END

@@@ PATCH 2/3 | globalPlugins/XiaomiHome/settings.py | Remove the button above the type
@@@ OLD
		fillBtn = sHelper.addItem(wx.Button(self, label="Fill from &account..."))
		fillBtn.Bind(wx.EVT_BUTTON, lambda evt: pick_device(self, self._fill))

		type_labels
@@@ NEW
		type_labels
@@@ END

@@@ PATCH 3/3 | globalPlugins/XiaomiHome/settings.py | Put the button after the type
@@@ OLD
		self.typeChoice.Bind(wx.EVT_CHOICE, self._onTypeChange)
@@@ NEW
		self.typeChoice.Bind(wx.EVT_CHOICE, self._onTypeChange)

		# Placed after the type, which decides the devices that are offered.
		fillBtn = sHelper.addItem(wx.Button(self, label="Fill from &account..."))
		fillBtn.Bind(wx.EVT_BUTTON, lambda evt: pick_device(self, self._selectedType(), self._fill))
@@@ END

