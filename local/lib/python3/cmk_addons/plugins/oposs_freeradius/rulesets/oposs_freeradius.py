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
    validators,
)
from cmk.rulesets.v1.rule_specs import CheckParameters, HostCondition, Topic
from cmk_addons.plugins.oposs_freeradius.lib.oposs_freeradius_counters import (
    DEFAULT_LEVELS,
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
    group: Group, counter: Counter, key: str, direction: LevelDirection, title: Title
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
    default = DEFAULT_LEVELS.get(param_key(group, counter, key))
    if default is not None:
        prefill = DefaultValue(default[1])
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
        "threads_busy_upper": DictElement(
            parameter_form=SimpleLevels(
                title=Title("Upper levels for busy threads"),
                help_text=Help(
                    "Active threads in percent of the maximum number of threads "
                    "(max_servers). Default: WARN at 80 %, CRIT at 95 %."
                ),
                form_spec_template=Float(unit_symbol="%"),
                level_direction=LevelDirection.UPPER,
                prefill_fixed_levels=DefaultValue((80.0, 95.0)),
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


def _ratio_elements() -> dict[str, DictElement[Any]]:
    ratios = DictGroup(title=Title("Response ratios"))

    def percent_levels(title: Title, help_text: Help, direction: LevelDirection,
                       prefill: tuple[float, float]) -> SimpleLevels[float]:
        return SimpleLevels(
            title=title,
            help_text=help_text,
            form_spec_template=Float(unit_symbol="%"),
            level_direction=direction,
            prefill_fixed_levels=DefaultValue(prefill),
        )

    def min_rate(title: Title, help_text: Help, prefill: float) -> Float:
        return Float(
            title=title,
            help_text=help_text,
            unit_symbol="/s",
            prefill=DefaultValue(prefill),
            custom_validate=(validators.NumberInRange(min_value=0.0),),
        )

    return {
        "ratio_average_minutes": DictElement(
            parameter_form=Integer(
                title=Title("Averaging horizon of the response ratios"),
                help_text=Help(
                    "The rates behind both ratios are averaged exponentially; the values "
                    "of this horizon carry half the weight. Default: 5 minutes."
                ),
                unit_symbol="min",
                prefill=DefaultValue(5),
                custom_validate=(validators.NumberInRange(min_value=1),),
            ),
            group=ratios,
            required=False,
        ),
        "auth_reject_ratio_upper": DictElement(
            parameter_form=percent_levels(
                Title("Upper levels for the auth reject ratio"),
                Help(
                    "Access-Rejects as a share of all authentication responses, averaged. "
                    "Default: WARN at 90 %, CRIT at 97 %."
                ),
                LevelDirection.UPPER, (90.0, 97.0),
            ),
            group=ratios,
            required=False,
        ),
        "auth_reject_ratio_min_rate": DictElement(
            parameter_form=min_rate(
                Title("Minimum auth request rate for the reject ratio levels"),
                Help(
                    "Below this averaged rate of authentication requests the reject "
                    "ratio is shown without levels. Default: 0.3/s."
                ),
                0.3,
            ),
            group=ratios,
            required=False,
        ),
        "acct_response_ratio_lower": DictElement(
            parameter_form=percent_levels(
                Title("Lower levels for the acct response ratio"),
                Help(
                    "Accounting responses as a share of accounting requests, averaged. "
                    "Default: WARN below 80 %, CRIT below 50 %."
                ),
                LevelDirection.LOWER, (80.0, 50.0),
            ),
            group=ratios,
            required=False,
        ),
        "acct_response_ratio_min_rate": DictElement(
            parameter_form=min_rate(
                Title("Minimum acct request rate for the response ratio levels"),
                Help(
                    "Below this averaged rate of accounting requests the response "
                    "ratio is shown without levels. Default: 0.05/s."
                ),
                0.05,
            ),
            group=ratios,
            required=False,
        ),
    }


def _parameter_form() -> Dictionary:
    elements: dict[str, DictElement[Any]] = _server_elements()
    elements.update(_ratio_elements())
    for group in GROUPS:
        dict_group = DictGroup(title=Title("%s") % group.title)
        for counter in group.counters:
            label = f"{group.label} {counter.label}"
            for key, direction, title in _DIRECTIONS:
                elements[param_key(group, counter, key)] = DictElement(
                    parameter_form=_levels(group, counter, key, direction, title % label),
                    group=dict_group,
                    required=False,
                )
    return Dictionary(
        help_text=Help(
            "State of the FreeRADIUS server and levels on the status server counters. "
            "Rates are per second; queue lengths and packets per second are current values. "
            "Dropped, duplicate, malformed and invalid requests, unknown packet types, "
            "conflicts, queue lengths, queue use, busy threads and the response ratios "
            "have default levels; \"No levels\" turns one off. Traffic rates have no "
            "default levels."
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
