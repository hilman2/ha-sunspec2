"""Input registers of a Sungrow SH hybrid inverter with a battery, for the file-backed test client.

The SunSpec models come from tests/test_data/inverter_sungrow.json,
models 1 and 101 as an SH10RT serves them (CJNE/ha-sunspec#270). These
are Sungrow's own input registers, at the wire address, the document's
register number minus one. The values are made up within the ranges
the protocol gives; no real device has been read yet (#201).
"""

VOLTAGE_ADDRESS = 13019
BATTERY_ADDRESS = 13020
BATTERY_COUNT = 22
POWER_ADDRESS = 5213
CURRENT_ADDRESS = 5630


def _little32(value):
    """A 32-bit value as Sungrow sends it: low word first."""
    value &= 0xFFFFFFFF
    return [value & 0xFFFF, (value >> 16) & 0xFFFF]


def sh_battery_registers(
    voltage=2045,
    soc=873,
    soh=990,
    temperature=-52,
    discharged=123456,
    charged=134567,
    power=-1500,
    current=-73,
):
    """The battery blocks: raw values in the units of the protocol (0.1 V, 0.1 %, 0.1 kWh, W, 0.1 A)."""
    registers = {VOLTAGE_ADDRESS: voltage}
    battery = [0] * BATTERY_COUNT
    battery[2] = soc
    battery[3] = soh
    battery[4] = temperature & 0xFFFF
    battery[6:8] = _little32(discharged)
    battery[20:22] = _little32(charged)
    for index, word in enumerate(battery):
        registers[BATTERY_ADDRESS + index] = word
    registers[POWER_ADDRESS], registers[POWER_ADDRESS + 1] = _little32(power)
    registers[CURRENT_ADDRESS] = current & 0xFFFF
    return registers
