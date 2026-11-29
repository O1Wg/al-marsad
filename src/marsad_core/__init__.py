"""Stable shared infrastructure for Al-Marsad agents."""

from .interface import AGENT_INTERFACE_VERSION, AgentManifest, CharacterAgent
from .models import IncomingMessage, OutgoingMessage

__all__ = [
    "AGENT_INTERFACE_VERSION",
    "AgentManifest",
    "CharacterAgent",
    "IncomingMessage",
    "OutgoingMessage",
]

