"""Public dataset API. Load storage and parsing only when those exports are used.

Header checks in isolated table readers need only the column policy. Loading
persistence and model validation for every preview added avoidable startup work.
"""

from importlib import import_module


_EXPORTS = {
    "models": ("Column", "Dataset", "FileSpec", "ParseSettings"),
    "parser": ("ParseFailure",),
    "service": ("parse_file", "preview"),
    "persistence": ("PrivateDatasetPersistenceService",),
    "persistence_models": ("DatasetPersistenceSettings", "PersistenceFailure"),
    "private_storage": ("PrivateLocalBlobStore",),
    "lifecycle": ("PrivateDatasetLifecycleService",),
    "lifecycle_models": ("DatasetLifecycleSettings", "LifecycleOperationResult", "MaintenanceResult"),
}
__all__ = [name for exports in _EXPORTS.values() for name in exports]


def __getattr__(name):
    for module, exports in _EXPORTS.items():
        if name in exports:
            value = getattr(import_module("." + module, __name__), name)
            globals()[name] = value
            return value
    raise AttributeError(name)
