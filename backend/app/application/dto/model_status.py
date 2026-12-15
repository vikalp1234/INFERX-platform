from dataclasses import dataclass

from app.domain.inference.capabilities import EngineCapabilities


@dataclass(frozen=True)
class ModelStatus:
    loaded: bool
    state: str
    model_id: str
    revision: str
    control_enabled: bool
    engine: EngineCapabilities
