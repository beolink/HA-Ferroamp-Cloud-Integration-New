# Ferroamp Cloud Control for Home Assistant

A Home Assistant driver for **Ferroamp EnergyHub systems that only the cloud
can reach**, the sibling of
[ha-ferroamp-control](https://github.com/beolink/ha-ferroamp-control), which
uses the hub's local MQTT ExtAPI.

An EnergyHub with an ESO 15 kW battery optimizer needs EnergyHub OS 7 or
later, and OS 7 has neither the MQTT ExtAPI nor Modbus (Ferroamp has said
an ExtAPI for OS 7 is planned for Q1 2027). **A system that has the local
MQTT ExtAPI or Modbus should use it** (ha-ferroamp-control): local sources
always come first. This driver can still run beside it under another
prefix, for the information only the cloud has, but EMS binds to the local
one. The web portal does not manage
these systems either; only the Ferroamp app does. This driver talks to the
same cloud API as the app.

## Status: 0.5, control tested on a live facility and in production

- Telemetry under the names [EMS Steward](https://github.com/beolink/ha-ems)
  reads, so EMS finds them on its own: `sensor.ferroamp_soc`,
  `_battery_power`, `_grid_power`, `_solar_power`, `_consumption_power`,
  `_battery_capacity`, `_max_charge_power`.
- Today's energy: solar, consumption, grid import and export, battery
  charged and discharged (kWh, resets at midnight).
- What the system does: the configuration in force (`sensor.ferroamp_system_mode`
  with its settings as attributes), the active schedule, FerroAI's action,
  whether FerroAI is on, whether the system is online and when it was last
  heard from.
- The system itself, as the Ferroamp app shows it: the software version and
  the latest update, the system's state and its active alarms, the alarms of
  the last 30 days with when each came and went, the grid's
  voltage, current and power per phase, the consumption per phase, phase
  balancing and its correction per phase, the battery's health, state and cell
  temperatures, and how many solar strings are running.
- FerroAI and the price: the spot price the system is optimised against,
  FerroAI's forecast of the state of charge, solar and consumption, FerroAI's
  settings, and whether an outside service (a flexibility provider) is active.

### The Ferroamp page

The integration adds a page to the sidebar, **Ferroamp**, with three tabs:
Overview, Control and System (software, state and alarms, the grid, the
battery and the solar panels). Every value and option on it has a blue "i" that
writes out what it is, where it comes from and how often it is read, and a way
into Home Assistant's own dialog for the entity, where a control is changed. The
page is built afresh each time it is opened, in Swedish on a Swedish Home
Assistant and in English otherwise, and stores nothing.

The Overview tab opens with the house: the system in cross-section, live. The
solar strings sit on the roof under their names, with conduits down to the
EnergyHub; the battery cabinet shows its level, the grid comes in from a pole
to the meter, and the house's loads light up after the consumption. Energy runs
as moving dashes, brighter and faster the more power flows, in the direction it
flows; the sun and the moon follow `sun.sun`. The cloud gives no power per
string, so the solar is shared evenly over the strings that run, and a string
that is down stands dark. Under the picture stand the figures of now, each
with its blue "i" and a way into Home Assistant's dialog for it (a tap on the
figure), today's energy bought and sold, whether FerroAI steers, and a warning
while the EnergyHub stands in measurement mode. Beside the house stand today's
energy and the last day's power. The animation stops when the card is out of
sight, and the dashes stand still where the device asks for reduced motion.

The integration's options (*Configure*) have a switch for whether the system is
on the page, and *Build the Ferroamp page anew*, which takes the page out of the
sidebar and puts it back with a new address for its cards, so that every
browser loads them afresh after an update.

### Control

On OS 7 and later the app does not command the battery directly; it lays out
*configuration schedules* that the system follows. The driver takes the EMS
inverter contract's setpoint and writes it that way, so EMS Steward needs no
change to use it:

| Entity | Purpose |
|--------|---------|
| `switch.ferroamp_control_enabled` | The gate, **off** after install. Off, nothing is written. Turning it off hands the system back at once. |
| `number.ferroamp_battery_power_setpoint` | W, signed: positive charges, negative discharges, 0 hands the system back to the owner's configuration. EMS writes it every tick. |
| `select.ferroamp_mode` | `self_consumption`, `peak_shaving`, `forced_charge`, `forced_discharge` or `idle`, as in ha-ferroamp-control. `idle` hands the battery back whatever the setpoint says; the other modes follow the setpoint. |
| `number.ferroamp_grid_power_limit` | W, an import cap. Kept and reported, never sent: the cloud has no import-cap command here, as in ha-ferroamp-control. Writing the maximum releases it. |
| `binary_sensor.ferroamp_following` | On when the cloud took the latest write, off when it refused it. `last_nak` says why. |
| `binary_sensor.ferroamp_measurement_mode` | A problem while the EnergyHub stands in measurement mode (Mätläge: it only measures; the cloud's system state reads idle). With the option ticked under Settings (off by default), five minutes in it raise a Repairs issue that asks the owner to start it again in the Ferroamp portal or app. `times_30d` says how many times it stood so in the last 30 days, from Ferroamp's alarm log. |
| `sensor.ferroamp_last_command` | `idle`, `pending`, `ack` or `nak`, with the command and the reason as attributes. |

A command is a one-off *manual* schedule that starts at the next whole minute
and runs ten minutes, followed by a *return* schedule that starts when that
window ends and gives the owner's configuration back. A command stands only
while it is renewed, every five minutes, by EMS or by the driver's own timer.
If Home Assistant stops, or the renewals stop, the return starts and the system
goes back to what the owner set. The driver removes only schedules whose name
starts with `EMS control:`, and never the one in force.

The mode is restored after a restart without a write, like the setpoint. The cloud's own
self-consumption and peak-shaving configurations are not used yet: those modes follow the
setpoint, as they do in ha-ferroamp-control.

Writes are refused, and the reason is shown, while FerroAI is on (the cloud
refuses owner schedules then), on a system without configuration schedules, and
until the owner's configuration has been seen once. After a restart no command
is sent until EMS writes again, and a command still standing from before the
restart ends on its own: its return starts when the window does.

Known side effects:

- While a command stands, the owner's recurring schedules wait behind it. The
  cloud moves them (PROTOCOL.md, the schedule test), so they resume at their
  next start after control ends.
- If EMS stops writing while the switch is on, the driver keeps renewing the
  last command. Turn the switch off to hand back.

### Verify on your system first

The write path is tested against a simulated cloud, and all the checks below
have been run on the 0.3.0 beta on a live ESO 15 facility, where the driver
now runs in production. On another system, where a short charge or discharge
is harmless, check in this order:

1. Switch control on and set the setpoint to 100 W (EMS's hold).
   `sensor.ferroamp_last_command` should read `ack`, the app should list
   `EMS control: charge 100 W` and `EMS control: return to normal`, and the
   battery should stay near 0 W.
2. Set -500 W and check that the battery discharges.
3. Turn the switch off. The return should give the owner's configuration back,
   and no `EMS control:` schedule should remain in force.

### Signs and units

Power is in W in Ferroamp's own signs, the same as the Ferroamp MQTT
integration: `battery_power` is **positive while discharging** (EMS's
"Invert battery sign" default, which stays on), `grid_power` positive for
import. The cloud reports a new sample every 15 s; the driver polls every
30 s by default (15 s at the least). The power sensors go unavailable when
the cloud's latest sample is more than 10 minutes old, so EMS reads a lost
link as stale telemetry.

## Install

With HACS: *HACS, the three dots, Custom repositories*, add
`https://github.com/beolink/HA-Ferroamp-Cloud-Integration-New` as type
*Integration*, then install *Ferroamp Cloud Control* and restart Home
Assistant. Without HACS, copy `custom_components/ferroamp_cloud_control`
into your configuration directory and restart.

Then *Settings, Devices and services, Add integration, Ferroamp Cloud
Control*.

Log in with the account you use in the Ferroamp app. The password is sent
to Ferroamp's login page once and is **not stored**: Home Assistant keeps
the login token Ferroamp hands out (an offline token, as the app's), the
system id and the e-mail. When Ferroamp stops accepting the token, Home
Assistant asks you to log in again. An account that signs in with Apple or
Google only has no password for this login.

The entity prefix (default `ferroamp`) must match the one EMS reads. If the
Ferroamp MQTT integration runs on the same Home Assistant for another
system, give this one another prefix.

## How it works

[PROTOCOL.md](PROTOCOL.md) describes the API: the login, the GraphQL
queries, the schedule model and what has been seen on a live ESO 15
system. Nothing of it is documented by Ferroamp; it was read out of the
Ferroamp app and checked against a live system, and Ferroamp can change it
without notice.

`tools/probe.py` (one read of everything) and `tools/monitor.py` (a running
log while schedules are tried in the app) read a system from the command
line, and `tools/cloudapi_probe.py` reads it through Ferroamp's official,
read-only Cloud API with a key from Ferroamp support. None of them writes
anything.

## Development

```bash
pytest                                   # protocol and client, no Home Assistant needed
pytest -c tests_ha/pytest.ini tests_ha   # with pytest-homeassistant-custom-component installed
```

`tests/_cloud_sim.py` stands in for the cloud and keeps configuration schedules
the way PROTOCOL.md describes them; the control tests run against it.

## Disclaimer

Not affiliated with Ferroamp AB. Ferroamp says that third-party control
affects the system's own control and FerroAI.

## Versions

Releases are numbered by the calendar as `YY.M.N`: the year's last two
digits, the month without a leading zero, and a running number that starts
at 0 every month. `26.12.0` is the first release of December 2026, `26.12.1`
the next one, and `27.1.0` the first of January 2027. The number tells when
a release came out, not how large the change is: the changelog says what
changed. The last version numbered the old way was 0.7.0, and HACS and Home
Assistant rank every calendar version above it.

## License

Apache License 2.0, see [LICENSE](LICENSE).
