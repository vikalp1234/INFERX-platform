import pytest

from app.adapters.inbound.http.errors import describe_error
from app.domain.exceptions import (
    ExperimentNotFoundError,
    ExperimentRunningError,
    ExperimentRunNotFoundError,
    InvalidExperimentError,
    PromptHashMismatchError,
)


@pytest.mark.parametrize(
    ("exc", "status", "code"),
    [
        (ExperimentNotFoundError("x"), 404, "experiment_not_found"),
        (ExperimentRunNotFoundError("x"), 404, "experiment_run_not_found"),
        (InvalidExperimentError("bad"), 422, "invalid_request"),
        (PromptHashMismatchError("x"), 422, "prompt_hash_mismatch"),
        (ExperimentRunningError("x"), 409, "experiment_running"),
    ],
)
def test_experiment_errors_map_to_status_and_code(exc, status, code):
    got_status, got_code, message = describe_error(exc)
    assert (got_status, got_code) == (status, code)
    assert message and "secret" not in message
