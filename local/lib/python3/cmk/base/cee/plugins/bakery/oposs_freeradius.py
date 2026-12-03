#!/usr/bin/env python3
"""Agent bakery plugin: deploys the FreeRADIUS agent plugin and its JSON config.

The rule is "FreeRADIUS status server (Linux)" (rulesets/bakery.py of the
oposs_freeradius plugin). The agent plugin reads
$MK_CONFDIR/oposs_freeradius.json; keys left out fall back to its defaults.
"""

import json
from pathlib import Path
from typing import Any, Dict, Iterator, Mapping, Optional, Union

from cmk.base.plugins.bakery.bakery_api.v1 import (
    OS,
    Plugin,
    PluginConfig,
    register,
)

_DEFAULTS = {
    "host": "127.0.0.1",
    "port": 18121,
    "timeout": 2.0,
    "retries": 1,
}  # type: Dict[str, Any]


def secret_from_conf(value: Any) -> Optional[str]:
    """Return the plain secret for a value of the rule's Password field.

    Checkmk 2.4.0 cmk-rulesets, form_specs/_preconfigured.py: Password is a
    FormSpec[tuple[Literal["cmk_postprocessed"],
                   Literal["explicit_password", "stored_password"],
                   tuple[str, str]]].
    migrate_to_password (_migrations.py) documents the two shapes:
      ("cmk_postprocessed", "explicit_password", (<password-id>, <password>))
      ("cmk_postprocessed", "stored_password", (<password-store-id>, ""))
    A stored password is resolved with cmk.utils.password_store
    .lookup_for_bakery(id) (2.4.0 _pwstore.py), which reads the password store
    of the configuration being baked and raises ValueError when the id is
    missing. A plain str is accepted as well (hand-written rule values).
    The error messages never contain the secret.
    """
    if value is None:
        return None
    if isinstance(value, str):
        return value
    if (
        isinstance(value, tuple)
        and len(value) == 3
        and value[0] == "cmk_postprocessed"
        and isinstance(value[2], tuple)
        and len(value[2]) == 2
    ):
        kind, (pw_id, password) = value[1], value[2]
        if kind == "explicit_password":
            return str(password)
        if kind == "stored_password":
            return _lookup_stored_password(str(pw_id))
    raise ValueError("unsupported secret value in the FreeRADIUS agent rule")


def _lookup_stored_password(pw_id: str) -> str:
    # Imported here: cmk.utils only exists on a Checkmk site.
    from cmk.utils.password_store import lookup_for_bakery

    try:
        return lookup_for_bakery(pw_id)
    except ValueError:
        raise ValueError("password store entry %s not found" % pw_id) from None


def _agent_config(conf: Mapping[str, Any]) -> Dict[str, Any]:
    cfg = {
        "host": str(conf.get("host", _DEFAULTS["host"])),
        "port": int(conf.get("port", _DEFAULTS["port"])),
        "timeout": float(conf.get("timeout", _DEFAULTS["timeout"])),
        "retries": int(conf.get("retries", _DEFAULTS["retries"])),
    }
    secret = secret_from_conf(conf.get("secret"))
    if secret is not None:
        cfg["secret"] = secret
    return cfg


def get_oposs_freeradius_files(
    conf: Optional[Mapping[str, Any]],
) -> Iterator[Union[Plugin, PluginConfig]]:
    if conf is None or not conf.get("deploy", True):
        return
    interval = conf.get("interval")
    yield Plugin(
        base_os=OS.LINUX,
        source=Path("oposs_freeradius"),
        interval=None if interval is None else int(interval),
    )
    yield PluginConfig(
        base_os=OS.LINUX,
        lines=json.dumps(_agent_config(conf), indent=2).splitlines(),
        target=Path("oposs_freeradius.json"),
        include_header=False,
    )


register.bakery_plugin(
    name="oposs_freeradius",
    files_function=get_oposs_freeradius_files,
)
