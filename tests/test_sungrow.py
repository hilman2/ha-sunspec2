"""The Sungrow profile: the battery of an SH hybrid inverter from Sungrow's own input registers."""

from typing import cast

from homeassistant.components.sensor import SensorStateClass
from homeassistant.helpers import device_registry as dr

from custom_components.sunspec2.api import SunSpecApiClient
from custom_components.sunspec2.const import CONF_ENABLED_MODELS
from custom_components.sunspec2.const import DOMAIN
from custom_components.sunspec2.raw_blocks import decode_block
from custom_components.sunspec2.vendor_blocks import RawBlockSensor
from custom_components.sunspec2.vendors import profile_for
from custom_components.sunspec2.vendors.sungrow import SUNGROW

from . import create_mock_sunspec_config_entry
from . import setup_mock_sunspec_config_entry
from .const import MOCK_CONFIG
from .sungrow_registers import VOLTAGE_ADDRESS
from .sungrow_registers import sh_battery_registers

CONFIG = {**MOCK_CONFIG, CONF_ENABLED_MODELS: ["101"]}


def test_the_profile_applies_to_sungrow_whatever_the_spelling():
    assert profile_for("SUNGROW", "SH10RT") is SUNGROW
    assert profile_for(" Sungrow Power Supply ") is SUNGROW
    assert profile_for("SAJ", "SH10RT") is not SUNGROW


def test_every_block_is_an_input_register_block_below_the_documented_number():
    blocks = {block.key: block for block in SUNGROW.raw_blocks}
    assert all(block.input_registers for block in blocks.values())
    # The protocol numbers registers from 1: 13020 is 13019 on the wire.
    assert blocks["sungrow_battery_voltage"].address == 13020 - 1
    assert blocks["sungrow_battery"].address == 13021 - 1
    assert blocks["sungrow_battery_power"].address == 5214 - 1
    assert blocks["sungrow_battery_current"].address == 5631 - 1


def test_sungrows_signed_no_reading_marks_are_no_value():
    blocks = {block.key: block for block in SUNGROW.raw_blocks}
    battery = sh_battery_registers(temperature=0x7FFF)
    data = b"".join(battery[13020 + i].to_bytes(2, "big") for i in range(22))
    assert decode_block(blocks["sungrow_battery"], data)["temperature"] is None
    power = b"\xff\xff\x7f\xff"  # 0x7FFFFFFF, low word first
    assert decode_block(blocks["sungrow_battery_power"], power)["power"] is None


async def _entry(hass):
    entry = create_mock_sunspec_config_entry(hass, data=CONFIG)
    client = SunSpecApiClient(host="test", port=123, unit_id=1, hass=hass)
    await setup_mock_sunspec_config_entry(hass, config_entry=entry, client=client)
    return entry


def _sensors(hass):
    component = hass.data["entity_components"]["sensor"]
    return {e.translation_key: e for e in component.entities if isinstance(e, RawBlockSensor)}


async def test_the_battery_of_an_sh_inverter_becomes_a_device(hass, sunspec_sungrow_client_mock):
    entry = await _entry(hass)

    assert entry.runtime_data.vendor is SUNGROW
    sensors = _sensors(hass)
    assert round(sensors["battery_state_of_charge"].native_value, 1) == 87.3
    assert round(sensors["battery_state_of_health"].native_value, 1) == 99.0
    assert round(sensors["battery_voltage"].native_value, 1) == 204.5
    assert round(sensors["battery_temperature"].native_value, 1) == -5.2
    # Charging: the power in 5214 is negative while the battery charges.
    assert sensors["battery_power"].native_value == -1500
    assert round(sensors["battery_current"].native_value, 1) == -7.3
    assert round(sensors["battery_energy_discharged"].native_value, 1) == 12345.6
    assert round(sensors["battery_energy_charged"].native_value, 1) == 13456.7
    assert sensors["battery_energy_charged"].state_class == SensorStateClass.TOTAL_INCREASING

    identifier = cast(tuple[str, str], (DOMAIN, entry.entry_id, "raw:battery"))
    battery = dr.async_get(hass).async_get_device_by_identifier(identifier, entry.entry_id)
    assert battery is not None
    assert battery.name == "SH10RT Battery"
    assert battery.manufacturer is None


async def test_an_sh_inverter_without_a_battery_gets_no_battery_device(
    hass, sunspec_sungrow_client_mock
):
    sunspec_sungrow_client_mock.input_registers[VOLTAGE_ADDRESS] = 0
    entry = await _entry(hass)

    assert set(entry.runtime_data.raw_blocks) == {"sungrow_battery_voltage"}
    assert _sensors(hass) == {}


async def test_an_inverter_that_refuses_the_registers_gets_no_battery_device(
    hass, sunspec_sungrow_client_mock
):
    sunspec_sungrow_client_mock.input_registers = {}
    entry = await _entry(hass)

    assert entry.runtime_data.raw_blocks == {}
    assert _sensors(hass) == {}
