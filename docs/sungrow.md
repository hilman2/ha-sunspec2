# Sungrow

This page is for Sungrow **SH** hybrid inverters (SH-RT, SH-RS and
their relatives) with a battery. Sungrow's SunSpec data covers the
inverter only, so the integration reads the battery from Sungrow's own
registers. It recognises a Sungrow by the manufacturer name the
inverter reports, so there is nothing to select.

**Not yet checked on a real inverter.** The registers come from
Sungrow's published Modbus description and from other projects that
read them. If the values look wrong, please
[open an issue](https://github.com/hilman2/ha-sunspec2/issues) with
the diagnostics download.

## Before it works

1. Connect Home Assistant to the inverter's own **LAN port** if it has
   one. A WiNet-S dongle also works, but older dongle firmware does not
   pass on all battery values.
2. Use port `502` and unit ID `1`.
3. Give the inverter or the dongle a fixed IP address in your router.

## What you get

The usual inverter sensors, plus a **Battery** device:

| Sensor | What it shows |
|---|---|
| **Battery state of charge** | How full the battery is, in percent |
| **Power** | Positive while the battery discharges, negative while it charges |
| **Voltage**, **Current** | At the battery |
| **Temperature** | The battery's temperature |
| **Energy charged**, **Energy discharged** | Lifetime counters in kWh, for the Energy dashboard |
| **State of health** | Under Diagnostic |

The battery device appears only when a battery is connected. An SH
inverter without one gets the inverter sensors and nothing else.

## Things to know

- **Battery device missing, or no Power or Current sensor?** On a
  WiNet-S dongle, update its firmware first (see above). If that does
  not help, please open an issue with the diagnostics download.
- **The battery device has no manufacturer or serial number.**
  Sungrow's registers do not say which battery is connected.
- **A three-phase SH inverter may show up as "Inverter (Single
  Phase)".** Sungrow labels its SunSpec data that way. The values are
  still the inverter's.
- **Sungrow SG string inverters** have no battery and get the usual
  sensors only.
- **The battery cannot be controlled yet.** The integration only reads
  it.
