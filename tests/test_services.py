"""Exercise service date parsing after HA loads its datetime platform."""
import asyncio
import importlib.util
from pathlib import Path
import sys
import types
from unittest.mock import AsyncMock

import pytest


@pytest.fixture
def service(monkeypatch):
    name = "brain_zero_service_test"
    source = Path(__file__).resolve().parents[1] / "custom_components/brain_zero"

    def stub(module_name, **attributes):
        module = types.ModuleType(module_name)
        module.__dict__.update(attributes)
        monkeypatch.setitem(sys.modules, module_name, module)
        return module

    stub("probatio", Optional=lambda key: key, Coerce=lambda cls: cls,
         Schema=lambda schema: schema)
    stub("homeassistant.const", Platform=types.SimpleNamespace(**{
        key: key.lower() for key in ("SENSOR", "BINARY_SENSOR", "NUMBER", "SWITCH",
                                     "SELECT", "TIME", "DATETIME", "BUTTON")}))
    stub("homeassistant.core", SupportsResponse=types.SimpleNamespace(OPTIONAL="optional"))
    stub("homeassistant.exceptions", ConfigEntryNotReady=RuntimeError,
         HomeAssistantError=RuntimeError)
    stub("homeassistant.helpers.device_registry")
    stub("homeassistant.helpers", device_registry=sys.modules["homeassistant.helpers.device_registry"])
    stub("homeassistant")
    stub(name + ".api", ApiError=RuntimeError, BrainApi=object)
    stub(name + ".coordinator", BrainCoordinator=object, PERIODS=())
    stub(name + ".charging", ChargingAdapter=object, OPTIONS=())
    stub(name + ".models", DOMAIN="brain_zero")
    stub(name + ".mqtt_transport", MqttTransport=object)
    spec = importlib.util.spec_from_file_location(name, source / "__init__.py",
                                                 submodule_search_locations=[str(source)])
    integration = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, name, integration)
    spec.loader.exec_module(integration)
    # Importing a package child assigns it to the parent's namespace. HA loads
    # brain_zero.datetime after __init__, replacing a same-named class import.
    integration.datetime = types.ModuleType(name + ".datetime")

    controller = types.SimpleNamespace(free_power=AsyncMock(), last_command="Confirmed: saved",
                                       cached_snapshot=lambda: {})

    async def execute(_label, action):
        await action()

    controller.execute = execute
    handlers = {}
    hass = types.SimpleNamespace(data={"brain_zero": {"test-entry": controller}},
        services=types.SimpleNamespace(async_register=lambda _domain, key, handler, **_kw:
                                       handlers.__setitem__(key, handler)))
    integration.register_services(hass)
    return handlers["set_free_power"], controller


def test_free_power_service_parses_dates_after_datetime_platform_loads(service):
    handler, controller = service
    result = asyncio.run(handler(types.SimpleNamespace(service="set_free_power", data={
        "entry_id": "test-entry", "start": "2026-11-15T11:00:00+00:00",
        "end": "2026-11-15T12:00:00+00:00", "charge_w": 2500, "chargers": True})))
    controller.free_power.assert_awaited_once_with(fields={
        "start": 1794740400, "end": 1794744000, "charge_w": 2500, "chargers": True})
    assert result["result"].startswith("Confirmed:")


@pytest.mark.parametrize("start", ["2026-11-15T11:00:00", "invalid"])
def test_free_power_service_rejects_invalid_dates_before_saving(service, start):
    handler, controller = service
    with pytest.raises(ValueError):
        asyncio.run(handler(types.SimpleNamespace(service="set_free_power", data={
            "entry_id": "test-entry", "start": start, "end": "2026-11-15T12:00:00+00:00"})))
    controller.free_power.assert_not_awaited()
