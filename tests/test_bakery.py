"""The bakery plugin turns the agent rule into the agent plugin and its config."""

import json
import sys
import types
from pathlib import Path

import pytest
from cmk.rulesets.v1.form_specs import (
    BooleanChoice,
    Float,
    Integer,
    Password,
    String,
    TimeSpan,
)
from cmk.rulesets.v1.rule_specs import AgentConfig

from cmk.base.cee.plugins.bakery import oposs_freeradius as bakery
from cmk_addons.plugins.oposs_freeradius.rulesets import bakery as bakery_rules


def bake(conf):
    artifacts = list(bakery.get_oposs_freeradius_files(conf))
    plugins = [a for a in artifacts if "source" in a.kwargs]
    configs = [a for a in artifacts if "lines" in a.kwargs]
    assert len(plugins) + len(configs) == len(artifacts)
    return plugins, configs


def config_json(config):
    assert config.kwargs["target"] == Path("oposs_freeradius.json")
    assert config.kwargs["include_header"] is False
    return json.loads("\n".join(config.kwargs["lines"]))


@pytest.fixture
def password_store(monkeypatch):
    """A fake cmk.utils.password_store holding one entry, "pw_id" -> "stored"."""
    store = {"pw_id": "stored"}

    def lookup_for_bakery(pw_id):
        try:
            return store[pw_id]
        except KeyError:
            raise ValueError("Password '%s' not found in /x/stored_passwords" % pw_id)

    utils = types.ModuleType("cmk.utils")
    module = types.ModuleType("cmk.utils.password_store")
    module.lookup_for_bakery = lookup_for_bakery
    utils.password_store = module
    monkeypatch.setitem(sys.modules, "cmk.utils", utils)
    monkeypatch.setitem(sys.modules, "cmk.utils.password_store", module)
    return store


@pytest.mark.parametrize("conf", [None, {"deploy": False}])
def test_bakery_disabled_yields_nothing(conf):
    assert list(bakery.get_oposs_freeradius_files(conf)) == []


def test_bakery_defaults():
    plugins, configs = bake({"deploy": True})
    assert len(plugins) == 1 and len(configs) == 1
    plugin = plugins[0].kwargs
    assert plugin["source"] == Path("oposs_freeradius")
    assert plugin["interval"] is None
    assert plugin["base_os"] == bakery.OS.LINUX
    assert configs[0].kwargs["base_os"] == bakery.OS.LINUX
    assert config_json(configs[0]) == {
        "host": "127.0.0.1", "port": 18121, "timeout": 2.0, "retries": 1}


def test_bakery_all_values():
    _, configs = bake({"deploy": True, "host": "::1", "port": 18120,
                       "timeout": 5, "retries": 3})
    data = config_json(configs[0])
    assert data == {"host": "::1", "port": 18120, "timeout": 5.0, "retries": 3}
    assert isinstance(data["timeout"], float)


def test_bakery_explicit_password():
    secret = ("cmk_postprocessed", "explicit_password", ("uuid-1", "s3cr3t"))
    _, configs = bake({"deploy": True, "secret": secret})
    assert config_json(configs[0])["secret"] == "s3cr3t"


def test_bakery_stored_password(password_store):
    secret = ("cmk_postprocessed", "stored_password", ("pw_id", ""))
    _, configs = bake({"deploy": True, "secret": secret})
    assert config_json(configs[0])["secret"] == "stored"


def test_bakery_interval():
    plugins, _ = bake({"deploy": True, "interval": 300.0})
    assert plugins[0].kwargs["interval"] == 300
    assert isinstance(plugins[0].kwargs["interval"], int)


def test_secret_plain_string():
    assert bakery.secret_from_conf("plain") == "plain"
    assert bakery.secret_from_conf(None) is None


def test_secret_stored_password_missing_raises(password_store):
    with pytest.raises(ValueError, match="password store entry nope not found"):
        bakery.secret_from_conf(("cmk_postprocessed", "stored_password", ("nope", "")))


def test_secret_unknown_shape_raises():
    with pytest.raises(ValueError) as info:
        bakery.secret_from_conf(("something", "else", ("id", "s3cr3t")))
    assert "s3cr3t" not in str(info.value)


def test_bakery_ruleset_name_matches():
    spec = bakery_rules.rule_spec_oposs_freeradius_bakery
    assert isinstance(spec, AgentConfig)
    assert spec.name == "oposs_freeradius"


def test_bakery_ruleset_form():
    elements = bakery_rules.rule_spec_oposs_freeradius_bakery.parameter_form().elements
    assert set(elements) == {"deploy", "host", "port", "secret", "timeout", "retries", "interval"}
    assert isinstance(elements["deploy"].parameter_form, BooleanChoice)
    assert elements["deploy"].required
    assert isinstance(elements["host"].parameter_form, String)
    assert isinstance(elements["port"].parameter_form, Integer)
    assert isinstance(elements["secret"].parameter_form, Password)
    assert isinstance(elements["timeout"].parameter_form, Float)
    assert isinstance(elements["retries"].parameter_form, Integer)
    assert isinstance(elements["interval"].parameter_form, TimeSpan)
    assert not elements["interval"].required
