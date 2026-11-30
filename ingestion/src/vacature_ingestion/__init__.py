"""Policy-free bulk vacancy ingestion."""

from .models import OBSERVATION_CONTRACT_VERSION, SourceSpec

__all__ = ["OBSERVATION_CONTRACT_VERSION", "SourceSpec", "IngestionRunner"]
__version__ = "0.13.0"


def __getattr__(name):
    # The stdlib-only coverage planner/reader must not import HTML extraction
    # dependencies until the legacy ingestion runner is actually requested.
    if name == "IngestionRunner":
        from .runner import IngestionRunner
        return IngestionRunner
    raise AttributeError(name)
