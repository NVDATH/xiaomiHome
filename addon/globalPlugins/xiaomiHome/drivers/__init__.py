# -*- coding: utf-8 -*-
from .android_tv import AndroidTvDriver
from .fan import SmartFanDriver
from .humidifier import AirHumidifierDriver
from .light import SmartLightDriver
from .plug import SmartPlugDriver
from .purifier import AirPurifierDriver
from .uvlamp import UvLampDriver
from .vacuum import RobotVacuumDriver

_DRIVERS = [
	AirPurifierDriver(),
	SmartPlugDriver(),
	UvLampDriver(),
	AndroidTvDriver(),
	SmartFanDriver(),
	SmartLightDriver(),
	AirHumidifierDriver(),
	RobotVacuumDriver(),
]

DRIVER_CHOICES = [(d.device_type, d.display_name) for d in _DRIVERS]

_REGISTRY = {d.device_type: d for d in _DRIVERS}

def get_driver(device_type: str):
	return _REGISTRY.get(device_type)

def get_all_drivers() -> list:
	return list(_DRIVERS)
