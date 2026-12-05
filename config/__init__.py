"""Static configuration: MCX contract specifications and run-time settings."""
from config.contracts import CONTRACTS, UNDERLYINGS, Contract, Underlying, contracts_for
from config.settings import Settings, DEFAULT_SETTINGS

__all__ = ["CONTRACTS", "UNDERLYINGS", "Contract", "Underlying", "contracts_for",
           "Settings", "DEFAULT_SETTINGS"]
