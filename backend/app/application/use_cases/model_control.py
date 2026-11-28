from app.application.services.model_lifecycle import ModelLifecycleService
from app.application.use_cases.load_model import LoadModel
from app.application.use_cases.unload_model import UnloadModel
from app.domain.exceptions import ControlDisabledError


class ModelControl:
    """Operator-facing load/unload (HTTP). Disabled unless explicitly enabled by config."""

    def __init__(self, lifecycle: ModelLifecycleService, enabled: bool) -> None:
        self._enabled = enabled
        self._load = LoadModel(lifecycle)
        self._unload = UnloadModel(lifecycle)

    def load(self) -> None:
        self._require_enabled()
        self._load.execute()

    def unload(self) -> None:
        self._require_enabled()
        self._unload.execute()

    def _require_enabled(self) -> None:
        if not self._enabled:
            raise ControlDisabledError("model control is disabled")
