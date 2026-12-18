"""BSEE data package.

This package provides data loading and processing functionality for BSEE data.

Subpackages:
- loaders: Data loaders by identifier type (api, block, lease, infrastructure)
- sources: Data source handlers (bin files, zip files)
"""

from importlib import import_module

# The standalone refresh imports data.refresh.url_registry before any data
# exists. Only load the analysis dependencies when a public class is requested.
_LOADERS = [
    "WellRouter",
    "WellData",
    "BlockRouter",
    "BlockDataFromLocalFiles",
    "WARDataFromBin",
    "LeaseRouter",
    "LeaseDataFromLocalFiles",
    "InfrastructureRouter",
    "PlatformLoader",
    "PipelineLoader",
]
_SOURCES = [
    "APIData",
    "BlockData",
    "LeaseData",
    "GetProdDataFromZip",
    "WellDataFromZip",
    "PlatformDataFromZip",
    "PipelinePermitDataFromZip",
    "DeepwaterStructureDataFromZip",
    "PipelineLocationDataFromZip",
]
__all__ = _LOADERS + _SOURCES


def __getattr__(name: str):
    if name in ("loaders", "sources"):
        return import_module(f".{name}", __name__)
    if name not in __all__:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")

    module = ".loaders" if name in _LOADERS else ".sources"
    value = getattr(import_module(module, __name__), name)
    globals()[name] = value
    return value
