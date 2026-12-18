"""APsystems: the ECU-R and ECU-C gateways in front of DS3, QS1, QT2 and YC micro inverters.

The ECU serves one SunSpec device per micro inverter, on the unit ids
set in EMA Manager (Workspace, Modbus Configuration), over Modbus TCP
on port 502 or over RS485. The models are 1, 101 or 103, 111 to 113
and 123 for the controls. What the SunSpec models do not carry is the
DC side of each inverter, and APsystems puts it in a block of its
own: model id 114, 48 registers of float32, DC voltage, current and
power per input (DCV1 to 8 at 40214, DCA1 to 8 at 40230, DCW1 to 8 at
40246, two registers each, 8 inputs whatever the inverter has).

That block is not a SunSpec model: it is not in sunspec/models, and in
APsystems' own allocation table it sits behind the 0xFFFF end marker,
so a scan that stops at the marker never sees it. This module reads
the block from its fixed addresses. Inputs an inverter does not have
read 0.0, so the sensors of inputs 3 to 8 are disabled by default.

Sources: APsystems "SunSpec Modbus" rev 3.3, section 3, the allocation
tables (https://global.apsystems.com/wp-content/uploads/2025/01/SunSpec-Modbus.pdf),
and the register dump of an ECU-R 2160 on firmware 1.3.23 with eight
DS3(L) in issue #109.

What the dumps show and the document does not. On that firmware the
header at 40184, where the document puts model 123 with 24 registers,
reads model 114 with 48, and the header at 40212, where the document
puts 114, reads zero; the registers behind both are as documented
(the controls body behind 40184, the floats from 40214 on). The chain
therefore ends in blank memory after 40233 instead of at the marker at
40210, which the scan handles (it stops at a header with model id 0).

The controls are read as model 123 all the same. Issue #109 has the
dump of eight units: behind the header sit the 24 registers of model
123 point by point (WMaxLimPct 300 with a scale factor of -1, the
enable at 1, the unsupported points at 0xFFFF or 0x8000), and the
0xFFFF marker follows at 40210. The profile therefore reads a 114 of
48 registers as the 123 of 24 it contains. It applies only to a
device whose manufacturer is APsystems; a deprecated MPPT extension
114 from another maker stays what it is.

What the controls do and do not do, from the same issue after a test on
eight DS3 behind one ECU-R: the limit works, writing it to one unit id
is enough because the ECU keeps one setting for all of them, and it
takes about 13 minutes to reach every inverter, the ECU polling them
over Zigbee every 5 minutes. The enable point reads back as 49 or 48
once written, the ASCII digits. The revert time and the power factor
points read 0xFFFF and 0x8000 and are not implemented. And WH of model
103 is the yield of one day, not a lifetime total.

The daily counter does not restart at midnight. The ECU keeps serving
yesterday's yield through the night and sets the counter back to zero
when the micro inverter first reports in the morning; the history in
issue #160 shows the yield flat overnight and back at zero between
07:00 and 08:30. ``lifetime_energy.py`` works with that.

How the ECU is polled. The ECU answers one request at a time, a busy
one can take close to a minute, and it goes on working on a request the
client gave up on, so every later request queues behind that one. A
client that gives up after the link's default of 10 seconds, retries
five seconds later and polls on at its interval, once per entry behind
the ECU, keeps the queue filled. Issue #160 has outages under such
polling: the ECU silent for the same half hour six times in four days,
then for a day until it was restarted. That the polling caused the
outages is not established. The profile removes the possible cause: it
waits a minute for an answer (``REQUEST_TIMEOUT``) and, after a request
that still went unanswered, leaves the ECU alone until a minute past
the first fifth minute of the clock that is at least a minute away
(``COLLECTION_ROUND_SECONDS``). The ECU's round starts about 10 seconds
past every fifth minute.

The event flags. SunSpec makes ``Evt1`` a bitfield32 over 40110 and
40111 and defines its 16 flags in the low word, the second register.
The APsystems document reads the flags from 40110 alone, one register,
and gets 0x8123 (rev 3.3, the examples for the single and the three
phase monitoring table). Read as the 32-bit value the point declares,
those flags sit in bits 16 to 31, where SunSpec defines none, and the
sensor would show "no event" for an inverter that has one. The author of
christianvaes/homeassistant-apsystems_modbus reads both registers
since version 0.6.0. No dump of an ECU with an active event is at hand,
so the profile takes the flags from either word.

The power of an inverter that is off. Once an inverter is off the grid
for the night, its voltage and frequency read 0 while the ECU goes on
showing its last power until its nightly reset: 1 W in the dump of
issue #109, "a few watts" according to the author of
christianvaes/homeassistant-apsystems_modbus (0.6.5, whose README
describes the same ECU behaviour). A power with no voltage and no
frequency behind it is not a measurement, so the profile reads it as 0 W
(``zero_off_grid_points``). A stray 0 for one of the two while the
inverter produces does not trigger it: both must read 0. Of a
three-phase inverter only the voltage of phase A is looked at.
"""

from __future__ import annotations

from dataclasses import replace
from typing import Any

from .profile import ModelRelabel
from .profile import RawBlock
from .profile import RawField
from .profile import RawSensor
from .profile import VendorProfile

#: Inputs the block has room for. A DS3 uses 2, a QS1 or QT2 4, a YC1000 more.
INPUTS = 8
#: Where the block's data starts: the registers behind the 40212 header.
DC_ADDRESS = 40214
#: Eight float32 voltages, eight currents, eight powers.
DC_COUNT = 3 * INPUTS * 2
#: Inputs a micro inverter always has; the rest only some of them do.
ALWAYS_PRESENT = 2

_QUANTITIES: tuple[tuple[str, str, str, str], ...] = (
    ("dcv", "voltage", "V", "voltage"),
    ("dca", "current", "A", "current"),
    ("dcw", "power", "W", "power"),
)

RAW_BLOCKS: tuple[RawBlock, ...] = (
    RawBlock(
        key="apsystems_dc",
        address=DC_ADDRESS,
        count=DC_COUNT,
        fields=tuple(
            RawField(f"{prefix}{input_no}", (group * INPUTS + input_no - 1) * 2, "float32")
            for group, (prefix, _key, _unit, _cls) in enumerate(_QUANTITIES)
            for input_no in range(1, INPUTS + 1)
        ),
    ),
)

RAW_SENSORS: tuple[RawSensor, ...] = tuple(
    RawSensor(
        block="apsystems_dc",
        field=f"{prefix}{input_no}",
        key=f"apsystems_dc_{key}_{input_no}",
        unit=unit,
        device_class=device_class,
        state_class="measurement",
        enabled_by_default=input_no <= ALWAYS_PRESENT,
    )
    for prefix, key, unit, device_class in _QUANTITIES
    for input_no in range(1, INPUTS + 1)
)

#: The ECU-R labels the controls model 114 and declares 48 registers (#109).
MODEL_RELABELS: tuple[ModelRelabel, ...] = (ModelRelabel(114, 48, 123, 24),)

#: Not implemented by the ECU-R: these points read 0xFFFF / 0x8000 and
#: no write changes that. An entity for one of them stays "unknown".
UNSUPPORTED_CONTROLS: frozenset[str] = frozenset(
    {"123:WMaxLimPct_RvrtTms", "123:OutPFSet", "123:OutPFSet_Ena"}
)

#: The enable flag as the ECU reads it back after a write (#109).
ASCII_FLAG_POINTS: frozenset[str] = frozenset({"123:WMaxLim_Ena"})

#: The scale factor of -1 offers tenths of a percent, 0.3 W on a 300 W
#: inverter, and every step of the number is a write to a gateway that
#: needs minutes to pass it on.
CONTROL_STEPS: dict[str, float] = {"123:WMaxLimPct": 1.0}

#: The inverter models: single phase, split phase, three phase, and the
#: same three with float values. They carry ``Evt1`` and the power ``W``.
INVERTER_MODELS: tuple[int, ...] = (101, 102, 103, 111, 112, 113)
#: A 16-bit register SunSpec reserves for "not implemented".
NOT_IMPLEMENTED_WORD = 0xFFFF


def either_word(value: Any) -> Any:
    """Return the event flags, wherever in the two registers the ECU put them.

    Args:
        value: ``Evt1`` as the 32-bit value SunSpec declares. None where the
            library found it not implemented.

    Returns:
        The flags of both words combined, so they are the same whichever
        register carries them. None when either word reads 0xFFFF, so a
        half-implemented point never shows as "every event".
    """
    if not isinstance(value, int):
        return value
    high, low = value >> 16, value & 0xFFFF
    if NOT_IMPLEMENTED_WORD in (high, low):
        return None
    return high | low


#: A busy ECU takes close to a minute to answer; see the module docstring.
REQUEST_TIMEOUT = 60.0
#: The ECU collects from its micro inverters every five minutes, on the clock.
COLLECTION_ROUND_SECONDS = 300

APSYSTEMS = VendorProfile(
    slug="apsystems",
    manufacturer_prefixes=("APsystems",),
    raw_blocks=RAW_BLOCKS,
    raw_sensors=RAW_SENSORS,
    model_relabels=MODEL_RELABELS,
    unsupported_controls=UNSUPPORTED_CONTROLS,
    ascii_flag_points=ASCII_FLAG_POINTS,
    control_steps=CONTROL_STEPS,
    daily_energy_points=frozenset({"WH"}),
    point_transforms={(model, "Evt1"): either_word for model in INVERTER_MODELS},
    zero_off_grid_points=frozenset((model, "W") for model in INVERTER_MODELS),
    request_timeout=REQUEST_TIMEOUT,
    collection_round_seconds=COLLECTION_ROUND_SECONDS,
)


# OpenAPS follows the SunSpec definition of WH as a lifetime counter (#207).
# Keep the APsystems profile settings except for daily energy counting.
OPENAPS = replace(
    APSYSTEMS,
    slug="openaps",
    identifies=lambda model, option, version: (version or "").strip().lower().startswith("openaps"),
    daily_energy_points=frozenset(),
)
