"""Horizon Agent: a local, provenance-aware reference implementation."""

from .agent import HorizonAgent
from .store import Store

__all__ = ["HorizonAgent", "Store"]
__version__ = "0.2.0"
