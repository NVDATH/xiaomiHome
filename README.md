# Xiaomi Home for NVDA

Xiaomi Home is a self-contained NVDA add-on that lets you check the status and control your Xiaomi smart home devices and Android TVs directly over your local Wi-Fi network—with no extra software or Python installation required.

---

## Key Features

* **Ready to Use Out of the Box**: Works directly inside NVDA without needing to install external Python environments.
* **Control Multiple Devices**: Add as many smart devices as you like, give each a friendly nickname (like *Bedroom Purifier* or *Living Room TV*), and manage them all in one place.
* **Automatic Network Discovery**: Automatically finds your devices on your Wi-Fi network and detects how to communicate with them, even if your router changes their IP addresses.
* **Clutter-Free Keyboard Shortcuts**: Choose only the specific device commands you want to expose to NVDA's Input Gestures dialog, keeping your shortcut list clean and organized.
* **Accessible Menus & Sliders**:
  * Control devices via **NVDA menu > Tools > Xiaomi Home** or by assigning a hotkey to open a quick pop-up devices menu anywhere.
  * Use accessible sliders to smoothly adjust fan speeds, suction power, brightness, and target humidity in real time.
* **Built-in Setup & Troubleshooting Tools**:
  * **Download & Install Mi Home Toolkit...** automatically downloads and launches the helper tool so you can easily look up your device Tokens and MAC addresses.
  * **Run Diagnostics...** tests your device connection in one click and generates a report if you ever need to troubleshoot.

---

## Supported Devices

1. **Air Purifier**: Check air quality (PM2.5, temperature, humidity), turn ON/OFF, switch modes (Auto, Silent, Favorite), adjust fan speed, and toggle LED brightness, buzzer, or child lock.
2. **Smart Plug / Power Strip**: Check status (including temperature and power usage if supported), turn ON/OFF, or toggle power.
3. **UV-C Sterilizer Lamp**: Check status and countdown timer, turn ON/OFF, set sterilization timers (15, 30, or 45 minutes), and toggle child lock or human presence radar.
4. **Xiaomi TV / Android TV**: Turn ON/OFF, toggle TalkBack, adjust volume, mute, and navigate using directional arrows, Select/OK, Home, and Back.
5. **Smart Standing Fan**: Check status, turn ON/OFF, switch between Straight and Natural wind, adjust fan speed (1–100), and toggle oscillation, LED, or buzzer.
6. **Smart Light / Lamp / Bulb**: Check status, turn ON/OFF, adjust brightness (1–100%), and switch color temperature presets (Warm, Neutral, Daylight).
7. **Smart Air Humidifier**: Check humidity, temperature, and water level, turn ON/OFF, change mist modes, set target humidity (30–80%), and toggle LED or buzzer.
8. **Robot Vacuum Cleaner**: Check cleaning status, battery level, and error alerts, start/pause/stop cleaning, return to dock, locate the robot, and adjust suction power.

---

## Quick Setup Guide

### 1. Get Your Device Information
*(Skip this step if you are only adding a Xiaomi TV / Android TV)*

1. Open **NVDA menu > Preferences > Settings > Xiaomi Home**.
2. Click **Download & Install Mi Home Toolkit...** to automatically download and open the helper app.
3. Sign in to your Xiaomi account inside the toolkit to copy each device's **IP address**, **MAC address**, and **32-character Token**.

### 2. Add Your Devices
1. In the **Xiaomi Home** settings panel, click **Add...**.
2. Choose your **Device type**, enter a **Nickname**, and paste in the required network details (for Xiaomi TV, only a Nickname and IP or MAC address are needed).
3. Select your new device in the list and click **Run Diagnostics...** to confirm everything connects properly.

### 3. Pair Your TV *(For TVs Only)*
1. Make sure your TV is turned on and connected to the same Wi-Fi network as your computer.
2. Go to **NVDA menu > Tools > Xiaomi Home > [Your TV] > Pair TV**.
3. Read the PIN code shown on your TV screen and enter it into the NVDA prompt.
   * *Tip:* To wake your TV from sleep over Wi-Fi, enable **Wake on LAN** or **Network Standby** in your TV's Network or Developer settings.

### 4. Set Up Custom Hotkeys *(Optional)*
1. In the **Xiaomi Home** settings panel, select a device and click **Manage This Device Shortcuts...**.
2. Check the actions you want to assign keyboard shortcuts to and click **OK** to save.
3. Open **NVDA menu > Preferences > Input Gestures**, expand the **Xiaomi Home** category, and assign your preferred keys.

---

## Credits & Disclaimer

* **Development & Collaboration**: This add-on was created through a collaborative effort—conceived, designed, and tested by the add-on creator, with the vast majority of the code written by **Google's AI (Gemini)** and additional coding assistance from **Claude**.
* **Third-Party Libraries**: Special thanks to the open-source developers behind `python-miio` and `androidtvremote2`, whose libraries power the local device communication in this add-on.
* **Disclaimer**: This is an independent, community-developed NVDA add-on and is not affiliated with, endorsed by, or officially supported by Xiaomi Inc. or Google LLC.
