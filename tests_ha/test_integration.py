"""Config flow, set-up and sensors in a real Home Assistant, cloud faked."""

from __future__ import annotations

import copy
import datetime as dt
from unittest.mock import patch

import pytest
from homeassistant import config_entries
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed

from _cloud_sim import GRID_ANSWER, PHASE_BALANCE_EVENT, SYSTEM_ANSWERS

from custom_components.ferroamp_cloud_control import api, protocol, system
from custom_components.ferroamp_cloud_control.const import DOMAIN

NOW = dt.datetime(2026, 10, 27, 15, 35, 0, tzinfo=dt.UTC)


def live(battery=3570, grid=120, at="2026-10-27T15:34:30.000Z"):
    return {"facility": {
        "connectivity": {"isOnline": True, "lastSeenAt": "2026-10-27T15:34:45.000Z"},
        "maintenance": {"ongoingSystemUpgrade": False},
        "measurements": {
            "latestPower": {"timestamp": at, "batteryPower": battery, "gridPower": grid,
                            "loadPower": 3500, "pvPower": 0, "inverterPower": -3500},
            "currentStateOfCharge": {"stateOfCharge": 54.0, "timestamp": at},
        },
        "configuration": {"emsConfiguration": {"current": {
            "generation": "g7", "state": "CURRENT",
            "config": {"systemMode": "SelfConsumption",
                       "systemSettingsPv": {"pvMode": True},
                       "systemSettingsGrid": {"aceMode": True, "aceThreshold": 15},
                       "systemSettingsBattery": {"powerRefCharge": 100000, "powerRefDischarge": 100000,
                                                 "socRefLow": 10, "socRefHigh": 100}}}}},
        "optimization": {"enabled": False, "activeAction": None},
    }}


SLOW = {"facility": {
    "id": "12345", "name": "Hus", "timezone": "Europe/Stockholm", "info": {"version": "8.0.1"},
    "uiComponents": {"usesNewScheduler": True, "ferroAi": {"available": True}, "capacities": [
        {"__typename": "UIEnergyStorageRatedCapacity", "capacity": 27.5, "unit": "kWh"},
        {"__typename": "UIEnergyStorageRatedPowerCapacity", "capacity": 15, "unit": "kW"},
    ]},
    "configuration": {"configurationSchedule": {"schedules": [
        {"id": "s1", "summary": "Self-consumption", "scheduleType": "NORMAL", "origin": "USER",
         "isActive": True, "configuration": {"systemMode": "SelfConsumption"},
         "event": {"iCalendarEventJson": {"start": "2026-10-18T12:30:00.000Z",
                                          "end": "2026-10-18T21:00:00.000Z", "rruleStr": "RRULE:FREQ=DAILY"}}},
    ]}},
    "measurements": {"energy": [
        {"pvProduced": 0.0, "consumption": 4000.0, "gridImport": 2500.0, "gridExport": 0.0,
         "batteryCharged": 0.0, "batteryDischarged": 1500.0},
    ]},
}}

FACILITIES = {"facilities": [{"id": "12345", "name": "Hus", "myRelation": {"relation": "FACILITY_ADMIN"},
                              "uiComponents": {"usesNewScheduler": True}, "info": {"version": "8.0.1"}}]}


class FakeCloud:
    """Stands in for api.FerroampCloud: answers by document."""

    def __init__(self, session, refresh_token, on_refresh_token=None, **_):
        self.refresh_token = refresh_token
        self.on_refresh_token = on_refresh_token
        FakeCloud.instance = self

    live_answer = live()
    fail_with: Exception | None = None
    rotate_to: str | None = None
    grid_answer = GRID_ANSWER
    stream_event: dict | None = None
    refused_fields: dict = {}      # part name -> error text the cloud gives with null data
    last_errors: list = []

    async def subscribe_once(self, document, variables, wait_s=8.0):
        assert document is system.PHASE_BALANCE and variables == {"facilityId": "12345"}
        return copy.deepcopy(FakeCloud.stream_event)

    async def query(self, document, variables=None):
        if FakeCloud.fail_with is not None:
            raise FakeCloud.fail_with
        if FakeCloud.rotate_to and self.on_refresh_token:
            self.refresh_token = FakeCloud.rotate_to
            self.on_refresh_token(FakeCloud.rotate_to)
            FakeCloud.rotate_to = None
        if document is protocol.FACILITIES:
            return copy.deepcopy(FACILITIES)
        if document is protocol.LIVE:
            return copy.deepcopy(FakeCloud.live_answer)
        if document is protocol.SLOW:
            return copy.deepcopy(SLOW)
        if document is protocol.SCHEDULES:
            return {"facility": {"configuration": {"configurationSchedule": {"schedules": []}}}}
        self.last_errors = []
        for name, part in system.PARTS.items():
            if document is part:
                if name in FakeCloud.refused_fields:
                    self.last_errors = [FakeCloud.refused_fields[name]]
                    return {"facility": None}
                return copy.deepcopy(SYSTEM_ANSWERS[name])
        if document is system.GRID:
            return copy.deepcopy(FakeCloud.grid_answer)
        raise AssertionError("unexpected document")


@pytest.fixture(autouse=True)
def fake_cloud(freezer):
    freezer.move_to(NOW)
    FakeCloud.live_answer = live()
    FakeCloud.fail_with = None
    FakeCloud.rotate_to = None
    FakeCloud.grid_answer = GRID_ANSWER
    FakeCloud.stream_event = None
    FakeCloud.refused_fields = {}
    with patch("custom_components.ferroamp_cloud_control.FerroampCloud", FakeCloud), \
         patch("custom_components.ferroamp_cloud_control.config_flow.FerroampCloud", FakeCloud):
        yield


def entry_for(hass: HomeAssistant) -> MockConfigEntry:
    entry = MockConfigEntry(domain=DOMAIN, unique_id="12345", title="Hus", data={
        "facility_id": 12345, "refresh_token": "offline-1", "email": "a@example.com", "prefix": "ferroamp",
    })
    entry.add_to_hass(hass)
    return entry


async def test_config_flow_keeps_the_token_never_the_password(hass: HomeAssistant):
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    assert result["type"] is FlowResultType.FORM
    with patch("custom_components.ferroamp_cloud_control.config_flow.login",
               return_value={"refresh_token": "offline-1", "access_token": "a"}):
        result = await hass.config_entries.flow.async_configure(result["flow_id"], {
            "email": "a@example.com", "password": "secret", "prefix": "ferroamp"})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Hus"
    assert result["data"] == {"facility_id": 12345, "refresh_token": "offline-1",
                              "email": "a@example.com", "prefix": "ferroamp"}
    assert "secret" not in str(result["data"])
    await hass.async_block_till_done()


async def test_config_flow_wrong_password(hass: HomeAssistant):
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    with patch("custom_components.ferroamp_cloud_control.config_flow.login",
               side_effect=api.AuthError("Invalid username or password.")):
        result = await hass.config_entries.flow.async_configure(result["flow_id"], {
            "email": "a@example.com", "password": "wrong", "prefix": "ferroamp"})
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "invalid_auth"}


async def test_sensors_under_the_ems_names_in_ferroamps_signs(hass: HomeAssistant):
    entry = entry_for(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    def state(entity_id):
        st = hass.states.get(entity_id)
        assert st is not None, entity_id
        return st

    assert state("sensor.ferroamp_soc").state == "54.0"
    battery = state("sensor.ferroamp_battery_power")
    assert battery.state == "3570.0" and battery.attributes["unit_of_measurement"] == "W"
    assert state("sensor.ferroamp_grid_power").state == "120.0"
    assert state("sensor.ferroamp_consumption_power").state == "3500.0"
    assert state("sensor.ferroamp_solar_power").state == "0.0"
    assert state("sensor.ferroamp_battery_capacity").state == "27.5"
    assert state("sensor.ferroamp_max_charge_power").state == "15000.0"
    assert state("sensor.ferroamp_grid_import_energy_today").state == "2.5"
    assert state("sensor.ferroamp_battery_discharged_energy_today").state == "1.5"
    assert state("sensor.ferroamp_system_mode").state == "self_consumption"
    assert state("sensor.ferroamp_active_schedule").state == "Self-consumption"
    assert state("binary_sensor.ferroamp_online").state == "on"
    assert state("binary_sensor.ferroamp_ferroai").state == "off"


async def test_the_system_information_sensors(hass: HomeAssistant):
    entry = entry_for(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    def state(entity_id):
        st = hass.states.get(entity_id)
        assert st is not None, entity_id
        return st

    firmware = state("sensor.ferroamp_firmware_version")
    assert firmware.state == "8.0.1"
    assert firmware.attributes["last_update_from"] == "8.0.0"
    assert firmware.attributes["hostname"] == "eh-12345"
    system_state = state("sensor.ferroamp_system_state")
    assert system_state.state == "running"
    assert system_state.attributes["phases"] == "three" and system_state.attributes["main_fuse_a"] == 20
    alarms = state("sensor.ferroamp_active_alarms")
    assert alarms.state == "1" and alarms.attributes["alarms"][0]["code"] == "SSO_OFFLINE"
    log = state("sensor.ferroamp_alarm_log")
    assert log.state == "4" and log.attributes["by_code"] == {"SYSTEM_IDLE": 2, "SSO_OFFLINE": 2}
    assert log.attributes["log"][2]["minutes"] == 150 and log.attributes["log"][0]["resolved_at"] is None
    measurement = state("binary_sensor.ferroamp_measurement_mode")
    assert measurement.attributes["times_30d"] == 2
    assert measurement.attributes["last_started_at"] == "2026-11-22T15:22:00+00:00"
    assert measurement.attributes["last_minutes"] is None
    assert state("sensor.ferroamp_grid_voltage_l2").state == "229.8"
    assert state("sensor.ferroamp_grid_current_l3").state == "7.4"
    assert state("binary_sensor.ferroamp_phase_balancing_active").state == "off"
    health = state("sensor.ferroamp_battery_health")
    assert health.state == "98.0" and health.attributes["manufacturer"] == "Pylontech"
    battery_state = state("sensor.ferroamp_battery_state")
    assert battery_state.state == "running"
    assert battery_state.attributes["reasons"] == ["bat_soc_power_derating"]
    assert state("sensor.ferroamp_battery_cell_temperature_max").state == "21.0"
    assert state("sensor.ferroamp_battery_cell_temperature_min").state == "17.0"
    strings = state("sensor.ferroamp_solar_strings")
    assert strings.state == "1" and strings.attributes["total"] == 2
    assert state("sensor.ferroamp_grid_power_l2").state == "313.34"
    assert state("sensor.ferroamp_consumption_power_l3").state == "269.64"
    balancing = state("binary_sensor.ferroamp_phase_balancing_active")
    assert balancing.attributes["ace_correction_l1"] == 0.0 and balancing.attributes["ace_before_l3"] == 7.4
    assert system_state.attributes["active_services"] == []
    price = state("sensor.ferroamp_spot_price")
    assert price.state == "0.84" and price.attributes["unit_of_measurement"] == "SEK/kWh"
    assert [p["price"] for p in price.attributes["prices"]] == [0.84, 0.91]
    forecast = state("sensor.ferroamp_forecast_soc")
    assert forecast.state == "54.0" and len(forecast.attributes["forecast"]) == 2
    ferroai = state("binary_sensor.ferroamp_ferroai")
    assert ferroai.attributes["variant"] == "spot_price_optimization_v1"
    assert ferroai.attributes["bidding_zone"] == "SE3"


async def test_a_system_part_that_fails_leaves_the_rest(hass: HomeAssistant):
    original = FakeCloud.query

    async def no_alarms(self, document, variables=None):
        if document is system.ALARMS or document is system.GRID:
            raise api.CloudError("INTERNAL_SERVER_ERROR")
        return await original(self, document, variables)

    with patch.object(FakeCloud, "query", no_alarms):
        entry = entry_for(hass)
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    assert hass.states.get("sensor.ferroamp_firmware_version").state == "8.0.1"
    assert hass.states.get("sensor.ferroamp_active_alarms").state == "unknown"
    diagnostics_errors = entry.runtime_data.data.system.raw["errors"]
    assert set(diagnostics_errors) == {"alarms"}
    assert hass.states.get("sensor.ferroamp_grid_voltage_l1").state in ("unknown", "unavailable")
    assert hass.states.get("sensor.ferroamp_battery_power").state == "3570.0"


async def test_a_refused_field_is_kept_for_the_diagnostics(hass: HomeAssistant):
    FakeCloud.refused_fields = {"controller": "facility.singleBoardComputer: Not authorised"}
    entry = entry_for(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    errors = entry.runtime_data.data.system.raw["errors"]
    assert errors == {"controller": "facility.singleBoardComputer: Not authorised"}
    firmware = hass.states.get("sensor.ferroamp_firmware_version")
    assert firmware.state == "8.0.1" and firmware.attributes["controller_version"] is None


async def test_without_grid_data_the_phase_balance_stream_gives_the_phases(hass: HomeAssistant, freezer):
    FakeCloud.grid_answer = {"facility": {"measurements": {
        "latestGridData": None, "latestPower": GRID_ANSWER["facility"]["measurements"]["latestPower"]}}}
    event = copy.deepcopy(PHASE_BALANCE_EVENT)
    event["newPhaseBalanceData"]["timestamp"] = "2026-10-27T15:34:58.000Z"
    FakeCloud.stream_event = event
    entry = entry_for(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get("sensor.ferroamp_grid_voltage_l2").state == "231.4"
    assert hass.states.get("sensor.ferroamp_grid_current_l1").state == "6.2"
    assert hass.states.get("binary_sensor.ferroamp_phase_balancing_active").state == "on"


async def test_a_system_answer_the_driver_cannot_read_leaves_the_live_values(hass: HomeAssistant):
    with patch.object(system, "parse_system", side_effect=AttributeError("surprise")):
        entry = entry_for(hass)
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    assert entry.state is config_entries.ConfigEntryState.LOADED
    assert hass.states.get("sensor.ferroamp_battery_power").state == "3570.0"
    assert hass.states.get("sensor.ferroamp_system_state").state == "unknown"


async def test_stale_power_goes_unavailable(hass: HomeAssistant, freezer):
    entry = entry_for(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get("sensor.ferroamp_battery_power").state == "3570.0"

    freezer.move_to(NOW + dt.timedelta(minutes=11))       # no new sample from the cloud
    async_fire_time_changed(hass, dt_util.utcnow())
    await hass.async_block_till_done()
    assert hass.states.get("sensor.ferroamp_battery_power").state == "unavailable"
    assert hass.states.get("sensor.ferroamp_soc").state == "54.0"   # SoC is not a power sample


async def test_rotated_token_is_stored_without_a_reload(hass: HomeAssistant, freezer):
    entry = entry_for(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    FakeCloud.rotate_to = "offline-2"
    with patch.object(hass.config_entries, "async_reload") as reload:
        freezer.move_to(NOW + dt.timedelta(seconds=31))
        async_fire_time_changed(hass, dt_util.utcnow())
        await hass.async_block_till_done()
    assert entry.data["refresh_token"] == "offline-2"
    reload.assert_not_called()


async def test_a_refused_token_starts_reauth(hass: HomeAssistant, freezer):
    entry = entry_for(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    FakeCloud.fail_with = api.AuthError("Offline session not active")
    freezer.move_to(NOW + dt.timedelta(seconds=31))
    async_fire_time_changed(hass, dt_util.utcnow())
    await hass.async_block_till_done()
    flows = hass.config_entries.flow.async_progress()
    assert any(f["context"]["source"] == config_entries.SOURCE_REAUTH for f in flows)


async def test_cloud_down_at_start_retries(hass: HomeAssistant):
    FakeCloud.fail_with = api.CloudError("unreachable")
    entry = entry_for(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is config_entries.ConfigEntryState.SETUP_RETRY
