"""Parameters of the FreeRADIUS service: server state and levels per counter."""

from typing import Any

from cmk.rulesets.v1 import Help, Title
from cmk.rulesets.v1.form_specs import (
    DefaultValue,
    DictElement,
    DictGroup,
    Dictionary,
    Float,
    Integer,
    LevelDirection,
    ServiceState,
    SimpleLevels,
    TimeMagnitude,
    TimeSpan,
)
from cmk.rulesets.v1.rule_specs import CheckParameters, HostCondition, Topic
from cmk_addons.plugins.oposs_freeradius.lib.counters import (
    GROUPS,
    LENGTH,
    PERCENT,
    PPS,
    Counter,
    Group,
    param_key,
)

_DIRECTIONS = (
    ("upper", LevelDirection.UPPER, Title("Upper levels for %s")),
    ("lower", LevelDirection.LOWER, Title("Lower levels for %s")),
)


def _levels(
    group: Group, counter: Counter, direction: LevelDirection, title: Title
) -> SimpleLevels[Any]:
    if group.rate:
        template: Any = Float(unit_symbol="/s")
        prefill: Any = DefaultValue((0.0, 0.0))
    elif counter.kind == LENGTH:
        template, prefill = Integer(), DefaultValue((0, 0))
    elif counter.kind == PPS:
        template, prefill = Integer(unit_symbol="/s"), DefaultValue((0, 0))
    elif counter.kind == PERCENT:
        template, prefill = Float(unit_symbol="%"), DefaultValue((0.0, 0.0))
    else:
        raise ValueError(counter.kind)
    return SimpleLevels(
        title=title,
        form_spec_template=template,
        level_direction=direction,
        prefill_fixed_levels=prefill,
    )


def _server_elements() -> dict[str, DictElement[Any]]:
    server = DictGroup(title=Title("Server"))
    return {
        "uptime_lower": DictElement(
            parameter_form=SimpleLevels(
                title=Title("Lower levels for the uptime"),
                help_text=Help(
                    "A short uptime means that FreeRADIUS was restarted. "
                    "Default: WARN below 10 minutes."
                ),
                form_spec_template=TimeSpan(
                    displayed_magnitudes=[
                        TimeMagnitude.DAY, TimeMagnitude.HOUR,
                        TimeMagnitude.MINUTE, TimeMagnitude.SECOND,
                    ],
                ),
                level_direction=LevelDirection.LOWER,
                prefill_fixed_levels=DefaultValue((600.0, 0.0)),
            ),
            group=server,
            required=False,
        ),
        "default_secret_state": DictElement(
            parameter_form=ServiceState(
                title=Title("State when the status server uses the default secret"),
                help_text=Help(
                    "The agent plugin reports when it reaches the status server with "
                    "\"adminsecret\", the FreeRADIUS example secret. Default: WARN."
                ),
                prefill=DefaultValue(ServiceState.WARN),
            ),
            group=server,
            required=False,
        ),
    }


def _parameter_form() -> Dictionary:
    elements: dict[str, DictElement[Any]] = _server_elements()
    for group in GROUPS:
        dict_group = DictGroup(title=Title("%s") % group.title)
        for counter in group.counters:
            label = f"{group.label} {counter.label}"
            for key, direction, title in _DIRECTIONS:
                elements[param_key(group, counter, key)] = DictElement(
                    parameter_form=_levels(group, counter, direction, title % label),
                    group=dict_group,
                    required=False,
                )
    return Dictionary(
        help_text=Help(
            "State of the FreeRADIUS server and levels on the status server counters. "
            "Rates are per second; queue lengths and packets per second are current values."
        ),
        elements=elements,
    )


rule_spec_oposs_freeradius = CheckParameters(
    name="oposs_freeradius",
    title=Title("FreeRADIUS"),
    topic=Topic.APPLICATIONS,
    condition=HostCondition(),
    parameter_form=_parameter_form,
)
