"""Sanitized 7-agent DTC fleet: roster, gates, and router. No live sends."""

from agent_fleet.gates import GateClass, classify
from agent_fleet.roster import FLEET, load_fleet

__version__ = "0.1.0"
__all__ = ["FLEET", "GateClass", "classify", "load_fleet", "__version__"]
