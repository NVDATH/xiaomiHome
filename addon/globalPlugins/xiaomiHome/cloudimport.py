# -*- coding: utf-8 -*-
"""Settings flow: sign in to Xiaomi, choose devices, and hand them back to the panel."""

import os
import re
import threading
import uuid
import webbrowser

import gui
import ui
import wx
from gui import guiHelper
from logHandler import log

from . import cloud
from .core import get_data_dir
from .drivers import get_driver

_TITLE = "Xiaomi account"


def _account_path() -> str:
	return os.path.join(get_data_dir(), "account.bin")


def _mac(text: str) -> str:
	return re.sub(r"[^0-9a-f]", "", (text or "").lower())


def import_devices(parent, devices: list, onDone):
	"""Fetch the account's devices and add the chosen ones to the list devices.

	onDone(added, updated) runs on the main thread when something changed.
	"""
	fetch_devices(parent, lambda found: _choose(parent, devices, found, onDone))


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


def fetch_devices(parent, onFound):
	"""Sign in if needed and read the device list; onFound(list) runs on the main thread."""
	cancelled = threading.Event()
	progress = wx.ProgressDialog(
		_TITLE, "Contacting Xiaomi...", maximum=100, parent=parent,
		style=wx.PD_APP_MODAL | wx.PD_CAN_ABORT | wx.PD_ELAPSED_TIME)
	timer = wx.Timer(progress)
	status = ["Contacting Xiaomi..."]

	def pulse(evt):
		keepGoing, _skip = progress.Pulse(status[0])
		if not keepGoing:
			cancelled.set()
			close()

	def close():
		timer.Stop()
		if progress:
			progress.Destroy()

	progress.Bind(wx.EVT_TIMER, pulse, timer)
	timer.Start(250)

	def signIn():
		opener, loginUrl, waitUrl = cloud.qr_start()
		if cancelled.is_set():
			return None
		status[0] = "Sign in to Xiaomi in your web browser, then return here."
		wx.CallAfter(ui.message, status[0])
		webbrowser.open(loginUrl)
		account = cloud.qr_wait(opener, waitUrl)
		if cancelled.is_set():
			return None
		cloud.save_account(_account_path(), *account)
		return account

	def fetch():
		account = cloud.load_account(_account_path())
		if account:
			try:
				return cloud.Session(*account).devices()
			except cloud.SignInExpired:
				cloud.forget_account(_account_path())
		account = signIn()
		if account is None:
			return None
		status[0] = "Reading your devices..."
		return cloud.Session(*account).devices()

	def work():
		try:
			result, error = fetch(), None
		except Exception as e:
			# The exception text holds no token; the traceback is for diagnosis.
			log.error("XiaomiHome: cannot read devices from the Xiaomi account", exc_info=True)
			result, error = None, str(e)
		wx.CallAfter(finish, result, error)

	def finish(found, error):
		if cancelled.is_set():
			return
		close()
		if error:
			gui.messageBox(f"Could not get the devices: {error}", _TITLE, wx.OK | wx.ICON_ERROR, parent)
		elif found is not None and parent:
			onFound(found)

	threading.Thread(target=work, name="XiaomiHomeCloud", daemon=True).start()


def _choose(parent, devices: list, found: list, onDone):
	supported = []
	for item in found:
		kind = cloud.guess_type(item.get("model", ""))
		if kind and (item.get("token") or not get_driver(kind).requires_token):
			known = next((d for d in devices if _mac(d.get("mac")) and _mac(d.get("mac")) == _mac(item.get("mac"))), None)
			supported.append((kind, item, known))
	if not supported:
		if gui.messageBox(
			f"No supported Wi-Fi device in this account ({len(found)} devices seen). Sign out of the account?",
			_TITLE, wx.YES_NO | wx.NO_DEFAULT, parent) == wx.YES:
			cloud.forget_account(_account_path())
		return
	with _ImportDialog(parent, supported) as dialog:
		if dialog.ShowModal() != wx.ID_OK:
			return
		chosen = [entry for i, entry in enumerate(supported) if dialog.list.IsChecked(i)]
	added = updated = 0
	for kind, item, known in chosen:
		values = {
			"ip": item.get("localip", ""),
			"mac": item.get("mac", ""),
			"token": item.get("token", "") if get_driver(kind).requires_token else "",
		}
		if known is not None:
			known.update({k: v for k, v in values.items() if v})
			updated += 1
		else:
			devices.append(dict(
				values, id=uuid.uuid4().hex[:8], type=kind, name=item.get("name") or kind,
				model=item.get("model", ""), protocol=""))
			added += 1
	if chosen:
		onDone(added, updated)


class _ImportDialog(wx.Dialog):
	def __init__(self, parent, entries: list):
		super().__init__(parent, title="Devices in your Xiaomi account")
		helper = guiHelper.BoxSizerHelper(self, orientation=wx.VERTICAL)
		labels = []
		for kind, item, known in entries:
			note = ", already added: update address and token" if known else ""
			state = "" if item.get("isOnline") else ", offline"
			labels.append(f"{item.get('name')}, {get_driver(kind).display_name}{state}{note}")
		self.list = helper.addLabeledControl(
			"&Devices to add:", gui.nvdaControls.CustomCheckListBox, choices=labels, size=(560, 220))
		for i, (kind, item, known) in enumerate(entries):
			self.list.Check(i, known is None)
		self.list.SetSelection(0)
		signOut = helper.addItem(wx.Button(self, label="Sign &out of Xiaomi"))
		signOut.Bind(wx.EVT_BUTTON, self._onSignOut)
		helper.addDialogDismissButtons(self.CreateButtonSizer(wx.OK | wx.CANCEL))
		sizer = wx.BoxSizer(wx.VERTICAL)
		sizer.Add(helper.sizer, border=guiHelper.BORDER_FOR_DIALOGS, flag=wx.ALL)
		self.SetSizerAndFit(sizer)
		self.CentreOnScreen()
		self.list.SetFocus()

	def _onSignOut(self, evt):
		cloud.forget_account(_account_path())
		ui.message("Signed out. The saved sign-in was deleted.")
