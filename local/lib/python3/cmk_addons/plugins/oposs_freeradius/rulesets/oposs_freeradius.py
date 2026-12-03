"""Levels for the FreeRADIUS service: optional upper/lower levels per counter."""

from typing import Any, Dict

from cmk.rulesets.v1 import Help, Title
from cmk.rulesets.v1.form_specs import (
    DefaultValue,
    DictElement,
    DictGroup,
    Dictionary,
    Float,
    Integer,
    LevelDirection,
    SimpleLevels,
)
from cmk.rulesets.v1.rule_specs import CheckParameters, HostCondition, Topic

from cmk_addons.plugins.oposs_freeradius.lib.counters import (
    LENGTH,
    PERCENT,
    PPS,
    GROUPS,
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


def _parameter_form() -> Dictionary:
    elements: Dict[str, DictElement[Any]] = {}
    for group in GROUPS:
        dict_group = DictGroup(title=Title("%s") % group.title)
        for counter in group.counters:
            label = "%s %s" % (group.label, counter.label)
            for key, direction, title in _DIRECTIONS:
                elements[param_key(group, counter, key)] = DictElement(
                    parameter_form=_levels(group, counter, direction, title % label),
                    group=dict_group,
                    required=False,
                )
    return Dictionary(
        help_text=Help(
            "Levels on the FreeRADIUS status server counters. Rates are per second; "
            "queue lengths and packets per second are current values."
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
