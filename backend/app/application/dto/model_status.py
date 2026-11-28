from dataclasses import dataclass


@dataclass(frozen=True)
class ModelStatus:
    loaded: bool
    state: str
    model_id: str
    revision: str
    control_enabled: bool
