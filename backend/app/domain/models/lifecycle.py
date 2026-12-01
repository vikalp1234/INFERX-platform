"""Model lifecycle state machine (guide section 6).

``ERROR -> LOADING`` is added to the guide's diagram so a failed load can be retried, and
``UNLOADING -> ERROR`` so an unload that times out is not reported as unloaded.
"""

from collections.abc import Mapping
from enum import StrEnum

from app.domain.exceptions import InvalidTransitionError


class ModelState(StrEnum):
    UNLOADED = "unloaded"
    LOADING = "loading"
    READY = "ready"
    BUSY = "busy"
    UNLOADING = "unloading"
    ERROR = "error"


S = ModelState

ALLOWED_TRANSITIONS: Mapping[ModelState, frozenset[ModelState]] = {
    S.UNLOADED: frozenset({S.LOADING}),
    S.LOADING: frozenset({S.READY, S.ERROR}),
    S.READY: frozenset({S.BUSY, S.UNLOADING}),
    S.BUSY: frozenset({S.READY}),
    S.UNLOADING: frozenset({S.UNLOADED, S.ERROR}),
    S.ERROR: frozenset({S.UNLOADING, S.UNLOADED, S.LOADING}),
}


class ModelLifecycle:
    def __init__(self, state: ModelState = ModelState.UNLOADED) -> None:
        self.state = state

    def can_transition(self, new: ModelState) -> bool:
        return new in ALLOWED_TRANSITIONS[self.state]

    def transition(self, new: ModelState) -> None:
        if not self.can_transition(new):
            raise InvalidTransitionError(f"cannot go from {self.state} to {new}")
        self.state = new
