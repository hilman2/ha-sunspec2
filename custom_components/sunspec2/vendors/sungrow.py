"""Sungrow: the battery behind an SH hybrid inverter, from Sungrow's own registers.

Sungrow's SunSpec map stops at the inverter. An SH10RT with a battery
and a smart meter serves models 1 and 101 and nothing else
(CJNE/ha-sunspec#270), so the battery is not in any SunSpec model. It
is in Sungrow's register map for its hybrid inverters, on the same
port and unit id. This module reads it.

What differs from SunSpec, and how it is handled here:

* The measurements are input registers, read with Modbus function 04
  (``RawBlock.input_registers``). SunSpec uses holding registers.
* The protocol numbers registers from 1. Register 13020 in the
  document is address 13019 on the wire, so every address below is the
  document's number minus one.
* A 32-bit value comes with its low word first ("little-endian for
  double-word data").
* A register without a reading holds 0xFFFF in a U16, as in SunSpec,
  but the largest positive value in a signed one: 0x7FFF in an S16,
  0x7FFFFFFF in an S32 (``RawField.missing``).

The battery is there when its voltage, register 13020, reads above
zero. An SH inverter without a battery answers the same registers with
zeros. Every other battery block is gated on that voltage, so such an
inverter gets no battery device.

Sungrow recommends 5214-5215 for the battery power and 5631 for the
current, over 13022 and 13021. The power in 13022 is unsigned and says
nothing about the direction. The current in 13021 is listed as
unsigned, with a note that it is signed on the SH-RS. The power in 5214 is positive while the battery
discharges and negative while it charges, as the community-maintained
mkaiser configuration found on real inverters. The protocol itself
gives no sign.

Sources: Sungrow, "Communication Protocol of Residential Hybrid
Inverter", V1.1.11 of 2025-11-17, table 3 (running information, input
registers). The community configuration that reads the same registers
on SH-RT and SH-RS inverters:
https://github.com/mkaiser/Sungrow-SHx-Inverter-Modbus-Home-Assistant
Not checked against a real device yet (#201).
"""

from __future__ import annotations

from typing import Any

from .profile import RawBlock
from .profile import RawDevice
from .profile import RawField
from .profile import RawSensor
from .profile import VendorProfile

#: Sungrow's 32-bit registers carry the low word first.
LITTLE = "little"

#: "No reading" in Sungrow's signed registers.
S16_MISSING = 0x7FFF
S32_MISSING = 0x7FFFFFFF

RAW_BLOCKS: tuple[RawBlock, ...] = (
    # 13020. The voltage decides whether a battery is there at all.
    RawBlock(
        key="sungrow_battery_voltage",
        address=13019,
        count=1,
        input_registers=True,
        fields=(RawField("voltage", 0, "uint16", scale=0.1),),
    ),
    # 13021 to 13042. Offsets count from 13021. The unsigned power and
    # current at the start, and the grid and meter values in the middle,
    # are read along but not used.
    RawBlock(
        key="sungrow_battery",
        address=13020,
        count=22,
        word_order=LITTLE,
        input_registers=True,
        gate=("sungrow_battery_voltage", "voltage"),
        fields=(
            RawField("state_of_charge", 2, "uint16", scale=0.1),
            RawField("state_of_health", 3, "uint16", scale=0.1),
            RawField("temperature", 4, "int16", scale=0.1, missing=S16_MISSING),
            RawField("energy_discharged", 6, "uint32", scale=0.1),
            RawField("energy_charged", 20, "uint32", scale=0.1),
        ),
    ),
    # 5214 to 5215.
    RawBlock(
        key="sungrow_battery_power",
        address=5213,
        count=2,
        word_order=LITTLE,
        input_registers=True,
        gate=("sungrow_battery_voltage", "voltage"),
        fields=(RawField("power", 0, "int32", missing=S32_MISSING),),
    ),
    # 5631.
    RawBlock(
        key="sungrow_battery_current",
        address=5630,
        count=1,
        input_registers=True,
        gate=("sungrow_battery_voltage", "voltage"),
        fields=(RawField("current", 0, "int16", scale=0.1, missing=S16_MISSING),),
    ),
)

RAW_DEVICES: tuple[RawDevice, ...] = (
    # The protocol has no manufacturer, model or serial number of the
    # battery, so the device carries only its name. ``sungrow_battery``
    # is gated on the voltage and answers only where a battery is there.
    RawDevice(key="battery", info_block="sungrow_battery", name="Battery"),
)


def _battery(block: str, field: str, key: str, **kwargs: Any) -> RawSensor:
    return RawSensor(block=block, field=field, key=key, device="battery", **kwargs)


RAW_SENSORS: tuple[RawSensor, ...] = (
    _battery(
        "sungrow_battery",
        "state_of_charge",
        "battery_state_of_charge",
        unit="%",
        device_class="battery",
        state_class="measurement",
    ),
    _battery(
        "sungrow_battery_power",
        "power",
        "battery_power",
        unit="W",
        device_class="power",
        state_class="measurement",
    ),
    _battery(
        "sungrow_battery_voltage",
        "voltage",
        "battery_voltage",
        unit="V",
        device_class="voltage",
        state_class="measurement",
    ),
    _battery(
        "sungrow_battery_current",
        "current",
        "battery_current",
        unit="A",
        device_class="current",
        state_class="measurement",
    ),
    _battery(
        "sungrow_battery",
        "temperature",
        "battery_temperature",
        unit="°C",
        device_class="temperature",
        state_class="measurement",
    ),
    _battery(
        "sungrow_battery",
        "state_of_health",
        "battery_state_of_health",
        unit="%",
        state_class="measurement",
        diagnostic=True,
    ),
    _battery(
        "sungrow_battery",
        "energy_charged",
        "battery_energy_charged",
        unit="kWh",
        device_class="energy",
        state_class="total_increasing",
    ),
    _battery(
        "sungrow_battery",
        "energy_discharged",
        "battery_energy_discharged",
        unit="kWh",
        device_class="energy",
        state_class="total_increasing",
    ),
)

SUNGROW = VendorProfile(
    slug="sungrow",
    manufacturer_prefixes=("Sungrow",),
    raw_blocks=RAW_BLOCKS,
    raw_devices=RAW_DEVICES,
    raw_sensors=RAW_SENSORS,
)
