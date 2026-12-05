"""Global fixtures for SunSpec integration."""

import logging
from typing import Any
from unittest.mock import AsyncMock
from unittest.mock import MagicMock
from unittest.mock import Mock
from unittest.mock import PropertyMock
from unittest.mock import patch

import pytest

from custom_components.sunspec2.api import SunSpecApiClient
from custom_components.sunspec2.errors import TransientError
from custom_components.sunspec2.errors import TransportError
from custom_components.sunspec2.pysunspec2.modbus.modbus import FUNC_READ_HOLDING
from custom_components.sunspec2.pysunspec2.modbus.modbus import FUNC_READ_INPUT
from custom_components.sunspec2.pysunspec2.modbus.modbus import ModbusClientException
from custom_components.sunspec2.pysunspec2.modbus.modbus import ModbusClientTimeout

from . import file_client as modbus_client
from .apsystems_registers import ds3_registers
from .blueprint_helpers import repository_blueprints  # noqa: F401
from .kostal_registers import no_battery_registers
from .kostal_registers import plenticore_g1_registers
from .kostal_registers import plenticore_registers
from .saj_registers import r6_registers
from .sma_registers import smart_energy_registers
from .solaredge_registers import home_hub_registers
from .sungrow_registers import sh_battery_registers

pytest_plugins = "pytest_homeassistant_custom_component"
_LOGGER: logging.Logger = logging.getLogger(__package__)


class MockFileClientDeviceNotConnected(modbus_client.FileClientDevice):
    def is_connected(self):
        return False

    def connect(self):
        return True


class MockFileClientDevice(modbus_client.FileClientDevice):
    """The file-backed device, plus registers outside the models.

    ``registers`` maps a register address to its 16-bit value, for the
    raw blocks a vendor profile reads; a block with an address missing
    from it answers Modbus exception 2, like an inverter without the
    feature. An address in ``hang`` answers nothing, like a SolarEdge
    on recent firmware.
    """

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.registers: dict[int, int] = {}
        # Input registers (function 04), a separate address space from
        # the holding registers, for a vendor such as Sungrow.
        self.input_registers: dict[int, int] = {}
        self.hang: set[int] = set()
        # Registers of other units on the same connection, keyed by
        # unit id, for a vendor that keeps its own profile under
        # another id. Writes there are accepted at any address, like
        # a write-only setpoint register.
        self.unit_registers: dict[int, dict[int, int]] = {}

    def is_connected(self):
        return True

    def scan(self, progress=None):
        print(progress)
        if progress is not None and not progress("Mock scan"):
            return None
        return super().scan()

    def connect(self):
        return True

    def read(self, addr=None, count=None, op=FUNC_READ_HOLDING):
        if addr is None:
            return super().read()
        if addr in self.hang:
            raise ModbusClientTimeout("Response timeout")
        registers = self.input_registers if op == FUNC_READ_INPUT else self.registers
        addresses = range(addr, addr + count)
        if any(address not in registers for address in addresses):
            raise ModbusClientException("Modbus exception 2")
        return b"".join(registers[address].to_bytes(2, "big") for address in addresses)

    def write(self, addr=None, data=None):
        if addr is None:
            return super().write()
        if addr not in self.registers:
            raise ModbusClientException("Modbus exception 2")
        for index in range(len(data) // 2):
            self.registers[addr + index] = int.from_bytes(data[index * 2 : index * 2 + 2], "big")
        return None

    def read_unit(self, unit_id, addr, count):
        registers = self.unit_registers.get(unit_id, {})
        if addr in self.hang:
            raise ModbusClientTimeout("Response timeout")
        addresses = range(addr, addr + count)
        if any(address not in registers for address in addresses):
            raise ModbusClientException("Modbus exception 2")
        return b"".join(registers[address].to_bytes(2, "big") for address in addresses)

    def write_unit(self, unit_id, addr, data):
        registers = self.unit_registers.setdefault(unit_id, {})
        for index in range(len(data) // 2):
            registers[addr + index] = int.from_bytes(data[index * 2 : index * 2 + 2], "big")

    # The api client reads and writes through the async twins a device
    # over modbus-connection has; a file answers at once.

    async def async_connect(self):
        return self.connect()

    async def async_disconnect(self):
        return None

    async def async_read(self, addr, count, op=FUNC_READ_HOLDING):
        return self.read(addr, count, op)

    async def async_write(self, addr, data):
        return self.write(addr, data)

    async def async_read_unit(self, unit_id, addr, count, op=FUNC_READ_HOLDING):
        # ``unit_registers`` holds holding registers only. A profile that
        # reads input registers on another unit needs them added here.
        if op != FUNC_READ_HOLDING:
            raise NotImplementedError("input registers of another unit are not mocked")
        return self.read_unit(unit_id, addr, count)

    async def async_write_unit(self, unit_id, addr, data):
        return self.write_unit(unit_id, addr, data)


# This fixture is used to prevent HomeAssistant from attempting to create and dismiss persistent
# notifications. These calls would fail without this fixture since the persistent_notification
# integration is never loaded during a test.
@pytest.fixture(name="skip_notifications", autouse=True)
def skip_notifications_fixture():
    """Skip notification calls."""
    with (
        patch("homeassistant.components.persistent_notification.async_create"),
        patch("homeassistant.components.persistent_notification.async_dismiss"),
    ):
        yield


@pytest.fixture(autouse=True)
def no_model_read_pacing():
    """Skip polling pauses for file clients; timing tests can stop the patch."""
    patcher = patch("custom_components.sunspec2.api.SunSpecApiClient._pace_model_read")
    patcher.start()
    yield patcher
    patcher.stop()


@pytest.fixture(name="auto_enable_custom_integrations", autouse=True)
def auto_enable_custom_integrations(
    hass: Any,
    enable_custom_integrations: Any,  # noqa: F811
) -> None:
    """Enable custom integrations defined in the test dir."""


@pytest.fixture(autouse=True)
def clear_sunspec_client_cache():
    """No-op since Phase 4: each SunSpecApiClient owns its own client.

    Kept as an autouse fixture so any test that grew to depend on it as
    a synchronisation point still has the hook. The body is empty -
    cross-test isolation now comes for free from instance-scoped state.
    """
    yield


# This fixture, when used, will result in calls to async_get_data to return None. To have the call
# return a value, we would add the `return_value=<VALUE_TO_RETURN>` parameter to the patch call.
@pytest.fixture(name="bypass_get_device_info")
def bypass_get_device_info_fixture():
    """Skip calls to get data from API."""
    with patch("custom_components.sunspec2.SunSpecApiClient.async_get_device_info"):
        yield


# This fixture, when used, will result in calls to async_get_data to return None. To have the call
# return a value, we would add the `return_value=<VALUE_TO_RETURN>` parameter to the patch call.
@pytest.fixture(name="bypass_get_data")
def bypass_get_data_fixture():
    """Skip calls to get data from API."""
    with patch("custom_components.sunspec2.SunSpecApiClient.async_get_data"):
        yield


@pytest.fixture
def sunspec_client_mock():
    """Skip calls to get data from API."""
    client = MockFileClientDevice("./tests/test_data/inverter.json")
    client.scan()
    with (
        patch("custom_components.sunspec2.SunSpecApiClient.modbus_connect", return_value=client),
    ):
        yield


@pytest.fixture
def sunspec_storage_capacity_client_mock():
    """The standard inverter plus a DER storage capacity model (713)."""
    client = MockFileClientDevice("./tests/test_data/inverter_storage_capacity.json")
    client.scan()
    with (
        patch("custom_components.sunspec2.SunSpecApiClient.modbus_connect", return_value=client),
    ):
        yield


# In this fixture, we are forcing calls to async_get_data to raise an Exception. This is useful
# for exception handling.
@pytest.fixture
def sunspec_write_client_mock():
    """Device file exposing model 123, for the write platforms.

    Separate from ``sunspec_client_mock`` because inverter.json's
    model 103 has Evt1 bits set, which renders as a comma-joined
    bitfield string that fails HA's strict ENUM validation on any
    refresh after setup. The write tests drive refreshes constantly
    (every write triggers one), so they need a device file without
    that trap. Models here: 1 (device info), 160 (a harmless
    measurement model) and 123 with realistic scale factors -
    WMaxLimPct_SF -2 and a raw 11000, i.e. the 110 % a real KACO
    shipped with in #17.
    """
    client = MockFileClientDevice("./tests/test_data/inverter_writecontrols.json")
    client.scan()
    with (
        patch("custom_components.sunspec2.SunSpecApiClient.modbus_connect", return_value=client),
    ):
        yield client


@pytest.fixture
def sunspec_fronius_client_mock():
    """A Fronius GEN24 with a battery: model 1 says Fronius, 124 has WChaMax 5000.

    Model 160 carries the four modules a GEN24 with storage reports,
    two MPPT strings and the "ST CHA" / "ST DISCHA" battery channels,
    and 124 the scale factors the GEN24 uses (rates in 0.01 %).
    """
    client = MockFileClientDevice("./tests/test_data/inverter_fronius.json")
    client.scan()
    with (
        patch("custom_components.sunspec2.SunSpecApiClient.modbus_connect", return_value=client),
    ):
        yield client


@pytest.fixture
def sunspec_symo_hybrid_client_mock():
    """A Fronius Symo Hybrid 5.0-3-S on Hybridmanager 1.31.1-5, discharging its battery.

    Model 160 has "String 1" (PV, 1500 W) and "String 2" (the battery,
    800 W unsigned); model 124 says ChaSt 3, discharging, and WChaMax
    11520, the battery's Wh capacity reported as a rate, the way
    evcc-io/evcc#19078 dumped it.
    """
    client = MockFileClientDevice("./tests/test_data/inverter_fronius_symo_hybrid.json")
    client.scan()
    with (
        patch("custom_components.sunspec2.SunSpecApiClient.modbus_connect", return_value=client),
    ):
        yield client


@pytest.fixture
def sunspec_solaredge_client_mock():
    """A SolarEdge Home Hub: models 1 and 103, and SolarEdge's own registers.

    See tests/solaredge_registers.py for what the registers hold. The
    battery in slot 1 is real, slot 2 is the phantom firmware 4.18
    shows, slot 3 answers a Modbus exception.
    """
    client = MockFileClientDevice("./tests/test_data/inverter_solaredge.json")
    client.scan()
    client.registers = home_hub_registers()
    with (
        patch("custom_components.sunspec2.SunSpecApiClient.modbus_connect", return_value=client),
    ):
        yield client


@pytest.fixture
def sunspec_kostal_client_mock():
    """A Kostal PLENTICORE plus with a BYD battery.

    Models 1, 103, 113 and 802, so the device serves both halves of
    the inverter pair the way Kostal's interface description says it
    does, plus Kostal's own registers from tests/kostal_registers.py.
    """
    client = MockFileClientDevice("./tests/test_data/inverter_kostal.json")
    client.scan()
    client.registers = plenticore_registers()
    with (
        patch("custom_components.sunspec2.SunSpecApiClient.modbus_connect", return_value=client),
    ):
        yield client


@pytest.fixture
def sunspec_kostal_g1_client_mock():
    """A Kostal below SW 03.05: no battery limitation block at 1280."""
    client = MockFileClientDevice("./tests/test_data/inverter_kostal.json")
    client.scan()
    client.registers = plenticore_g1_registers()
    with (
        patch("custom_components.sunspec2.SunSpecApiClient.modbus_connect", return_value=client),
    ):
        yield client


@pytest.fixture
def sunspec_kostal_no_battery_client_mock():
    """The same inverter with no battery: register 588 reads 0."""
    client = MockFileClientDevice("./tests/test_data/inverter_kostal.json")
    client.scan()
    client.registers = no_battery_registers()
    with (
        patch("custom_components.sunspec2.SunSpecApiClient.modbus_connect", return_value=client),
    ):
        yield client


@pytest.fixture
def sunspec_sma_client_mock():
    """An SMA Tripower Smart Energy: models 1, 103 and 123 on unit 126, SMA's own registers on 3.

    See tests/sma_registers.py for what the registers hold. The api
    client has to be built with unit id 126 for the offset of -123 to
    land on unit 3; tests/test_sma.py does that.
    """
    client = MockFileClientDevice("./tests/test_data/inverter_sma.json")
    client.scan()
    client.unit_registers = {3: smart_energy_registers()}
    with (
        patch("custom_components.sunspec2.SunSpecApiClient.modbus_connect", return_value=client),
    ):
        yield client


@pytest.fixture
def sunspec_apsystems_client_mock():
    """An APsystems DS3 behind an ECU-R: models 1 and 103, the DC floats at 40214."""
    client = MockFileClientDevice("./tests/test_data/inverter_apsystems.json")
    client.scan()
    client.registers = ds3_registers()
    with (
        patch("custom_components.sunspec2.SunSpecApiClient.modbus_connect", return_value=client),
    ):
        yield client


@pytest.fixture
def sunspec_saj_client_mock():
    """A SAJ R6 behind an eSolar AIO3: models 1 and 103, SAJ's energy and DC blocks."""
    client = MockFileClientDevice("./tests/test_data/inverter_saj.json")
    client.scan()
    client.registers = r6_registers()
    with (
        patch("custom_components.sunspec2.SunSpecApiClient.modbus_connect", return_value=client),
    ):
        yield client


@pytest.fixture
def sunspec_sungrow_client_mock():
    """A Sungrow SH10RT with a battery: models 1 and 101, the battery in Sungrow's input registers."""
    client = MockFileClientDevice("./tests/test_data/inverter_sungrow.json")
    client.scan()
    client.input_registers = sh_battery_registers()
    with (
        patch("custom_components.sunspec2.SunSpecApiClient.modbus_connect", return_value=client),
    ):
        yield client


@pytest.fixture
def sunspec_apsystems_controls_client_mock():
    """The same DS3 with the controls block as issue #109 dumped it.

    Limit 30.0 % (scale factor -1), enable read back as 49, the revert
    time and the power factor points not implemented.
    """
    client = MockFileClientDevice("./tests/test_data/inverter_apsystems_controls.json")
    client.scan()
    client.registers = ds3_registers()
    with (
        patch("custom_components.sunspec2.SunSpecApiClient.modbus_connect", return_value=client),
    ):
        yield client


@pytest.fixture(autouse=True)
def clear_gateway_locks():
    """Drop the class-level per-gateway locks between tests.

    ``SunSpecDataUpdateCoordinator._GATEWAY_LOCKS`` is keyed by
    ``(host, port)`` and lives for the whole process, so a lock created
    in one test's event loop would be handed to a coordinator running
    in the next test's loop. An uncontended ``asyncio.Lock.acquire``
    never touches its loop reference, so this only bites when two tests
    actually contend the same key - which the write tests do.
    """
    from custom_components.sunspec2.coordinator import SunSpecDataUpdateCoordinator

    SunSpecDataUpdateCoordinator._GATEWAY_LOCKS.clear()
    # The gateway rests are class-level too, and one left over would skip
    # every poll of the next test that uses the same host and port.
    SunSpecDataUpdateCoordinator._GATEWAY_RESTS.clear()
    # Likewise the timeouts the connections asked their links for.
    from custom_components.sunspec2 import connection

    connection._ASKED_TIMEOUTS.clear()
    yield
    SunSpecDataUpdateCoordinator._GATEWAY_LOCKS.clear()


@pytest.fixture
def sunspec_client_mock_connect_error():
    """Simulate connection error when retrieving data from API."""
    client = MockFileClientDevice("./tests/test_data/inverter.json")
    with (
        patch("custom_components.sunspec2.SunSpecApiClient.modbus_connect", return_value=client),
        patch(
            "custom_components.sunspec2.SunSpecApiClient.async_get_models",
            side_effect=TransportError,
        ),
    ):
        yield


@pytest.fixture
def sunspec_client_mock_not_connected():
    """Skip calls to get data from API."""
    client = MockFileClientDeviceNotConnected("./tests/test_data/inverter.json")
    client.scan()
    with (
        patch("custom_components.sunspec2.SunSpecApiClient.modbus_connect", return_value=client),
    ):
        yield


@pytest.fixture(name="sunspec_modbus_client_mock")
def sunspec_modbus_client_mock():
    """A unit device stub that connects, scans and reports no models."""
    mock = MagicMock()
    mock.async_connect = AsyncMock()
    mock.async_disconnect = AsyncMock()
    mock.async_scan = AsyncMock()
    mock.async_read = AsyncMock(return_value=b"")
    mock.is_connected.return_value = True
    mock.models = {}
    mock.base_addr = 40000
    with patch("custom_components.sunspec2.api.SunSpecModbusClientDeviceUnit", return_value=mock):
        yield mock


# In this fixture, we are forcing calls to async_get_data to raise an Exception. This is useful
# for exception handling.
@pytest.fixture(name="error_on_get_device_info")
def error_get_device_info_fixture():
    """Simulate error when retrieving data from API."""
    with (
        patch(
            "custom_components.sunspec2.SunSpecApiClient.async_get_device_info",
            side_effect=Exception,
        ),
    ):
        yield


@pytest.fixture(name="timeout_on_get_device_info")
def timeout_get_device_info_fixture():
    """Simulate timeout when retrieving data from API."""
    with (
        patch(
            "custom_components.sunspec2.SunSpecApiClient.async_get_device_info",
            side_effect=TransientError,
        ),
    ):
        yield


@pytest.fixture(name="device_info_without_serial")
def device_info_without_serial_fixture():
    """Return device info without an SN point."""
    device_info = Mock()

    def get_value(point_name, model_index=0):
        if point_name == "SN":
            raise KeyError(point_name)
        return None

    device_info.getValue.side_effect = get_value
    type(device_info).num_models = PropertyMock(return_value=1)
    yield device_info


# In this fixture, we are forcing calls to async_get_data to raise an Exception. This is useful
# for exception handling.
@pytest.fixture
def error_on_get_data():
    """Simulate error when retrieving data from API."""
    client = MockFileClientDevice("./tests/test_data/inverter.json")
    client.scan()
    with (
        patch("custom_components.sunspec2.SunSpecApiClient.modbus_connect", return_value=client),
        patch(
            "custom_components.sunspec2.SunSpecApiClient.async_get_data",
            side_effect=TransportError,
        ),
    ):
        yield


# In this fixture, we are forcing calls to async_get_data to raise an Exception. This is useful
# for exception handling.
@pytest.fixture
def timeout_error_on_get_data():
    """Simulate timeout error when retrieving data from API."""
    client = MockFileClientDevice("./tests/test_data/inverter.json")
    client.scan()
    with (
        patch("custom_components.sunspec2.SunSpecApiClient.async_get_client", return_value=client),
        patch(
            "custom_components.sunspec2.SunSpecApiClient.async_get_data",
            side_effect=TransientError,
        ),
    ):
        yield


# In this fixture, we are forcing calls to async_get_data to raise an Exception. This is useful
# for exception handling.
@pytest.fixture
def connect_error_on_get_data():
    """Simulate connection error when retrieving data from API."""
    client = MockFileClientDevice("./tests/test_data/inverter.json")
    client.scan()
    with (
        patch("custom_components.sunspec2.SunSpecApiClient.modbus_connect", return_value=client),
        patch(
            "custom_components.sunspec2.SunSpecApiClient.async_get_data",
            side_effect=TransportError,
        ),
    ):
        yield


@pytest.fixture
def overflow_error_dca():
    """Simulate overflow error for getValue from API."""

    def my_side_effect(*args, **kwargs):
        if args[0] == "DCA":
            raise OverflowError()
        # Pass-through for the common-block fields the SunSpecEntity
        # device_info reads: without these the device-name would be
        # the integer 1 (from the catch-all return) and HA would
        # build a different entity_id slug, making the assertion in
        # test_sensor_overflow_error miss the entity entirely.
        if args[0] in ("Md", "Mn", "Vr"):
            return "Test-1547-1" if args[0] == "Md" else "TestVendor"
        return 1

    with patch(
        "custom_components.sunspec2.models.SunSpecModelWrapper.getValue",
        side_effect=my_side_effect,
    ):
        yield
