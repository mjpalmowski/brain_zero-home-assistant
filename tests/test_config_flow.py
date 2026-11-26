"""Discovery: Home Assistant offers a brain_zero it finds on the network, and the owner confirms with its controller ID."""
import asyncio
import importlib.util
import ipaddress
import json
from pathlib import Path
import re
import sys
import types

import pytest

PACKAGE = Path(__file__).resolve().parents[1] / "custom_components" / "brain_zero"
# In the brain_zero firmware repository, beside the firmware; alone in the integration's own repository.
FIRMWARE_WEB = Path(__file__).resolve().parents[2] / "firmware" / "vebus_listener" / "src" / "web.cpp"
NAME = "brain_zero_flow_test_package"


class AbortFlow(Exception):
    def __init__(self, reason):
        super().__init__(reason)
        self.reason = reason


class Entry:
    def __init__(self, unique_id, data=None, source="user"):
        self.unique_id, self.data, self.source = unique_id, dict(data or {}), source


class ConfigFlow:
    """Only what the flow uses, with Home Assistant's rules for unique IDs, ignored entries and flows in progress."""

    def __init_subclass__(cls, domain=None, **kwargs):
        super().__init_subclass__(**kwargs)
        cls.domain = domain

    def __init__(self, entries=(), in_progress=()):
        self.context, self.unique_id = {}, None
        self.entries, self.in_progress = list(entries), set(in_progress)

    def _async_current_entries(self, include_ignore=None):
        return [e for e in self.entries if include_ignore or e.source != "ignore"]

    async def async_set_unique_id(self, unique_id, *, raise_on_progress=True):
        if raise_on_progress and unique_id in self.in_progress:
            raise AbortFlow("already_in_progress")
        self.unique_id = self.context["unique_id"] = unique_id

    def _abort_if_unique_id_configured(self, updates=None):
        for entry in self.entries:
            if entry.unique_id == self.unique_id:
                if updates and entry.source != "ignore":
                    entry.data.update(updates)
                raise AbortFlow("already_configured")

    def async_abort(self, reason):
        return {"type": "abort", "reason": reason}

    def async_show_form(self, step_id, data_schema=None, errors=None, description_placeholders=None):
        return {"type": "form", "step_id": step_id, "schema": data_schema, "errors": errors or {},
                "placeholders": description_placeholders or {}}

    def async_create_entry(self, title, data):
        return {"type": "create_entry", "title": title, "data": data, "unique_id": self.unique_id}


class Required:
    def __init__(self, key, default=None):
        self.key, self.default = key, default


def module(name, **attributes):
    m = types.ModuleType(name)
    m.__dict__.update(attributes)
    return m


@pytest.fixture
def flow_module(monkeypatch):
    stubs = {
        "probatio": module("probatio", Schema=lambda d: d, Required=Required),
        "homeassistant": module("homeassistant"),
        "homeassistant.config_entries": module("homeassistant.config_entries", ConfigFlow=ConfigFlow,
                                               OptionsFlow=type("OptionsFlow", (), {})),
        "homeassistant.core": module("homeassistant.core", callback=lambda f: f),
        "homeassistant.helpers": module("homeassistant.helpers"),
        "homeassistant.helpers.selector": module("homeassistant.helpers.selector", TextSelector=lambda *a: "text",
                                                 BooleanSelector=lambda *a: "bool"),
        NAME + ".mqtt_transport": module(NAME + ".mqtt_transport", MqttTransport=object),
    }
    package = module(NAME)
    package.__path__ = [str(PACKAGE)]
    stubs[NAME] = package
    for name, stub in stubs.items():
        monkeypatch.setitem(sys.modules, name, stub)
    for name in ("models", "api", "config_flow"):
        spec = importlib.util.spec_from_file_location(f"{NAME}.{name}", PACKAGE / f"{name}.py")
        loaded = importlib.util.module_from_spec(spec)
        monkeypatch.setitem(sys.modules, spec.name, loaded)
        spec.loader.exec_module(loaded)
    return sys.modules[NAME + ".config_flow"]


def found(hostname="brain-zero.local.", address="192.0.2.10", port=80):
    return types.SimpleNamespace(ip_address=ipaddress.ip_address(address), hostname=hostname, port=port,
                                 name="brain-zero._brain-zero._tcp.local.", type="_brain-zero._tcp.local.",
                                 properties={})


def run(coroutine):
    async def guarded():
        try:
            return await coroutine
        except AbortFlow as e:
            return {"type": "abort", "reason": e.reason}
    return asyncio.run(guarded())


def make(flow_module, entries=(), in_progress=(), known=("0011223344aa", "0011223344bb")):
    flow = flow_module.BrainZeroConfigFlow(entries, in_progress)

    async def verify(identity, data):  # stands in for the MQTT round trip
        if identity not in known:
            raise ValueError("no such controller")
        return {"host": data["host"].strip(), "port": data.get("port", 80)}
    flow._verify = verify
    return flow


def test_a_new_unit_is_offered_with_its_address(flow_module):
    flow = make(flow_module)
    result = run(flow.async_step_zeroconf(found()))
    assert result["type"] == "form" and result["step_id"] == "zeroconf_confirm"
    assert result["placeholders"] == {"host": "brain-zero.local"}
    assert flow.context["title_placeholders"] == {"name": "brain-zero.local"}
    assert flow.unique_id == "zeroconf:brain-zero.local"
    defaults = {r.key: r.default for r in result["schema"]}
    assert defaults == {"controller_id": None, "host": "brain-zero.local", "port": 80}


def test_without_a_name_the_address_stands_in(flow_module):
    flow = make(flow_module)
    result = run(flow.async_step_zeroconf(found(hostname="")))
    assert result["placeholders"] == {"host": "192.0.2.10"} and flow.unique_id == "zeroconf:192.0.2.10"


@pytest.mark.parametrize("host", ["192.0.2.10", "brain-zero.local", "Brain-Zero.local."])
def test_a_configured_unit_is_not_offered_again(flow_module, host):
    flow = make(flow_module, [Entry("0011223344aa", {"host": host, "port": 80})])
    assert run(flow.async_step_zeroconf(found())) == {"type": "abort", "reason": "already_configured"}


def test_another_configured_unit_does_not_hide_this_one(flow_module):
    flow = make(flow_module, [Entry("0011223344bb", {"host": "192.0.2.20", "port": 80})])
    assert run(flow.async_step_zeroconf(found(hostname="brain-zero-2.local.")))["type"] == "form"


def test_ignore_sticks(flow_module):
    flow = make(flow_module, [Entry("zeroconf:brain-zero.local", source="ignore")])
    assert run(flow.async_step_zeroconf(found())) == {"type": "abort", "reason": "already_configured"}


def test_the_same_unit_announced_twice_is_one_offer(flow_module):
    flow = make(flow_module, in_progress=["zeroconf:brain-zero.local"])
    assert run(flow.async_step_zeroconf(found())) == {"type": "abort", "reason": "already_in_progress"}


def test_confirmed_with_its_controller_id(flow_module):
    flow = make(flow_module)
    run(flow.async_step_zeroconf(found()))
    result = run(flow.async_step_zeroconf_confirm({"controller_id": " 00:11:22:33:44:AA ", "host": "brain-zero-3344aa.local",
                                                   "port": 80}))
    assert result["type"] == "create_entry" and result["unique_id"] == "0011223344aa"
    assert result["data"] == {"host": "brain-zero-3344aa.local", "port": 80}


@pytest.mark.parametrize("given", ["0011223344", "not-an-id", "0011223344cc"])
def test_a_wrong_controller_id_asks_again(flow_module, given):
    flow = make(flow_module)
    run(flow.async_step_zeroconf(found()))
    result = run(flow.async_step_zeroconf_confirm({"controller_id": given, "host": "brain-zero.local", "port": 80}))
    assert result["type"] == "form" and result["errors"] == {"base": "cannot_connect"}
    assert result["step_id"] == "zeroconf_confirm"


def test_a_known_controller_at_a_new_address_is_updated_not_duplicated(flow_module):
    existing = Entry("0011223344aa", {"host": "old-name.local", "port": 80})
    flow = make(flow_module, [existing])
    run(flow.async_step_zeroconf(found()))
    result = run(flow.async_step_zeroconf_confirm({"controller_id": "0011223344aa", "host": "brain-zero.local", "port": 80}))
    assert result == {"type": "abort", "reason": "already_configured"}
    assert existing.data == {"host": "brain-zero.local", "port": 80}


def test_manual_setup_still_checks_the_id(flow_module):
    flow = make(flow_module)
    bad = run(flow.async_step_user({"controller_id": "xyz", "host": "brain-zero.local", "port": 80}))
    assert bad["errors"] == {"base": "cannot_connect"}
    good = run(flow.async_step_user({"controller_id": "0011223344aa", "host": "brain-zero.local", "port": 80}))
    assert good["type"] == "create_entry" and good["unique_id"] == "0011223344aa"


def test_manifest_matches_what_the_firmware_announces():
    manifest = json.loads((PACKAGE / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["zeroconf"] == ["_brain-zero._tcp.local."]
    if not FIRMWARE_WEB.is_file():
        pytest.skip("firmware source not in this repository")
    web = FIRMWARE_WEB.read_text(encoding="utf-8")
    assert re.search(r'mdns_service_add\(HOSTNAME,\s*"_brain-zero",\s*"_tcp",\s*80,', web)


def test_the_confirm_step_has_its_words():
    strings = json.loads((PACKAGE / "translations" / "en.json").read_text(encoding="utf-8"))["config"]
    step = strings["step"]["zeroconf_confirm"]
    assert "{host}" in step["description"] and set(step["data"]) == {"controller_id", "host", "port"}
    assert "{name}" in strings["flow_title"] and "already_in_progress" in strings["abort"]
