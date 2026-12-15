from app.application.dto.model_status import ModelStatus
from app.application.services.model_lifecycle import ModelLifecycleService
from app.domain.inference.capabilities import EngineCapabilities
from app.domain.models.lifecycle import ModelState
from app.domain.models.model_spec import ModelSpec


class GetModelStatus:
    def __init__(
        self,
        lifecycle: ModelLifecycleService,
        spec: ModelSpec,
        control_enabled: bool,
        engine: EngineCapabilities,
    ) -> None:
        self._engine = engine
        self._lifecycle = lifecycle
        self._spec = spec
        self._control_enabled = control_enabled

    def execute(self) -> ModelStatus:
        state = self._lifecycle.state
        return ModelStatus(
            loaded=state in (ModelState.READY, ModelState.BUSY),
            state=state.value,
            model_id=self._spec.model_id,
            revision=self._spec.revision,
            control_enabled=self._control_enabled,
            engine=self._engine,
        )
