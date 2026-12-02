import itertools

import pytest

from app.domain.exceptions import (
    ControlDisabledError,
    InferxError,
    InvalidTransitionError,
    ModelBusyError,
    ModelLoadingError,
    RunNotFoundError,
)
from app.domain.models.lifecycle import ALLOWED_TRANSITIONS, ModelLifecycle, ModelState

S = ModelState

EXPECTED = {
    S.UNLOADED: {S.LOADING},
    S.LOADING: {S.READY, S.ERROR},
    S.READY: {S.BUSY, S.UNLOADING},
    S.BUSY: {S.READY},
    S.UNLOADING: {S.UNLOADED, S.ERROR},
    S.ERROR: {S.UNLOADING, S.UNLOADED, S.LOADING},
}


def test_state_values_are_lowercase_names():
    assert [s.value for s in ModelState] == [
        "unloaded",
        "loading",
        "ready",
        "busy",
        "unloading",
        "error",
    ]


def test_allowed_table_matches_guide_plus_error_retry():
    assert {k: set(v) for k, v in ALLOWED_TRANSITIONS.items()} == EXPECTED


@pytest.mark.parametrize(("old", "new"), list(itertools.product(ModelState, ModelState)))
def test_every_pair(old, new):
    lifecycle = ModelLifecycle(old)
    assert lifecycle.can_transition(new) is (new in EXPECTED[old])
    if new in EXPECTED[old]:
        lifecycle.transition(new)
        assert lifecycle.state is new
    else:
        with pytest.raises(InvalidTransitionError):
            lifecycle.transition(new)
        assert lifecycle.state is old


def test_default_state_is_unloaded():
    assert ModelLifecycle().state is ModelState.UNLOADED


def test_new_exceptions_are_inferx_errors():
    for exc in (
        InvalidTransitionError,
        ModelBusyError,
        ModelLoadingError,
        ControlDisabledError,
        RunNotFoundError,
    ):
        assert issubclass(exc, InferxError)
