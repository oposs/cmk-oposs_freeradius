"""Agent bakery rule: deploy and configure the FreeRADIUS agent plugin."""

from cmk.rulesets.v1 import Help, Label, Message, Title
from cmk.rulesets.v1.form_specs import (
    BooleanChoice,
    DefaultValue,
    DictElement,
    Dictionary,
    Float,
    Integer,
    Password,
    String,
    TimeMagnitude,
    TimeSpan,
    validators,
)
from cmk.rulesets.v1.rule_specs import AgentConfig, Topic


def _parameter_form() -> Dictionary:
    return Dictionary(
        help_text=Help(
            "Deploys the agent plugin oposs_freeradius, which queries the FreeRADIUS "
            "status virtual server with a RADIUS Status-Server request. The status "
            "server must be enabled in FreeRADIUS (sites-enabled/status)."
        ),
        elements={
            "deploy": DictElement(
                required=True,
                parameter_form=BooleanChoice(
                    title=Title("Deploy the FreeRADIUS plugin"),
                    label=Label("Deploy"),
                    prefill=DefaultValue(True),
                ),
            ),
            "host": DictElement(
                parameter_form=String(
                    title=Title("Status server address"),
                    help_text=Help("IP address of the status virtual server. Default 127.0.0.1."),
                    prefill=DefaultValue("127.0.0.1"),
                    custom_validate=(validators.LengthInRange(min_value=1),),
                ),
            ),
            "port": DictElement(
                parameter_form=Integer(
                    title=Title("Status server port"),
                    help_text=Help("UDP port of the status virtual server. Default 18121."),
                    prefill=DefaultValue(18121),
                    custom_validate=(validators.NetworkPort(),),
                ),
            ),
            "secret": DictElement(
                parameter_form=Password(
                    title=Title("Shared secret"),
                    help_text=Help(
                        "Secret of the client that the status server accepts. "
                        "Without it the plugin uses \"adminsecret\", the FreeRADIUS example."
                    ),
                ),
            ),
            "timeout": DictElement(
                parameter_form=Float(
                    title=Title("Timeout per try"),
                    unit_symbol="s",
                    prefill=DefaultValue(2.0),
                    custom_validate=(
                        validators.NumberInRange(
                            min_value=0.1,
                            max_value=30.0,
                            error_msg=Message("The timeout must be between 0.1 and 30 seconds."),
                        ),
                    ),
                ),
            ),
            "retries": DictElement(
                parameter_form=Integer(
                    title=Title("Retries"),
                    help_text=Help("Further tries after the first one got no reply. Default 1."),
                    prefill=DefaultValue(1),
                    custom_validate=(validators.NumberInRange(min_value=0, max_value=5),),
                ),
            ),
            "interval": DictElement(
                parameter_form=TimeSpan(
                    title=Title("Run asynchronously"),
                    help_text=Help(
                        "Run the plugin at most once per interval and cache its output. "
                        "Without this setting it runs at every agent run."
                    ),
                    displayed_magnitudes=[TimeMagnitude.MINUTE, TimeMagnitude.SECOND],
                    prefill=DefaultValue(300.0),
                    custom_validate=(validators.NumberInRange(min_value=60.0),),
                ),
            ),
        },
    )


rule_spec_oposs_freeradius_bakery = AgentConfig(
    name="oposs_freeradius",
    title=Title("FreeRADIUS status server (Linux)"),
    topic=Topic.APPLICATIONS,
    parameter_form=_parameter_form,
)
