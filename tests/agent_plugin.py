"""Load the agent plugin script (it has no .py extension) as a module."""

import importlib.machinery
import importlib.util
import pathlib

AGENT_PATH = (
    pathlib.Path(__file__).resolve().parent.parent
    / "local" / "share" / "check_mk" / "agents" / "plugins" / "oposs_freeradius"
)


def load_agent():
    loader = importlib.machinery.SourceFileLoader("oposs_freeradius_agent", str(AGENT_PATH))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module
