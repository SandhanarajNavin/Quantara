from typing import Any, Dict, List, Optional
from datetime import datetime, timezone


class ModelRegistryManager:
    """Manages active models, versioning, artifacts, and parameters."""

    def __init__(self):
        self._models: Dict[str, Dict[str, Any]] = {}
        self._active_version: Optional[str] = None

    def register_model(
        self,
        name: str,
        version: str,
        algorithm: str,
        model_artifact: Any,
        metrics: Dict[str, Any],
        parameters: Dict[str, Any]
    ) -> str:
        key = f"{name}:{version}"
        self._models[key] = {
            "name": name,
            "version": version,
            "algorithm": algorithm,
            "artifact": model_artifact,
            "metrics": metrics,
            "parameters": parameters,
            "registered_at": datetime.now(timezone.utc),
        }
        if self._active_version is None:
            self._active_version = key
        return key

    def set_active_model(self, name: str, version: str) -> None:
        key = f"{name}:{version}"
        if key not in self._models:
            raise ValueError(f"Model {key} not found in registry")
        self._active_version = key

    def get_active_model(self) -> Optional[Dict[str, Any]]:
        if not self._active_version:
            return None
        return self._models.get(self._active_version)


model_registry = ModelRegistryManager()
