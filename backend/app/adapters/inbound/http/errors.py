"""Stable error envelope: {"error": {"code", "message", "request_id"}}.

Messages are fixed strings or domain messages; they never echo user input.
"""

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.adapters.inbound.http.request_id import new_request_id
from app.domain.exceptions import (
    ApiKeyNotFoundError,
    BaselineNotFoundError,
    BenchmarkJobNotFoundError,
    BenchmarkNotCompletedError,
    BenchmarkNotFoundError,
    ControlDisabledError,
    EvaluationJobNotFoundError,
    EvaluationNotFoundError,
    ExperimentNotFoundError,
    ExperimentRunningError,
    ExperimentRunNotFoundError,
    InferenceFailedError,
    InferxError,
    InvalidApiKeyError,
    InvalidBenchmarkConfigError,
    InvalidDatasetError,
    InvalidEvaluationError,
    InvalidExperimentError,
    InvalidGenerationConfigError,
    InvalidPromptError,
    InvalidWorkerMessageError,
    MatrixLimitError,
    MatrixNotFoundError,
    MatrixRunningError,
    MatrixUnavailableError,
    ModelBusyError,
    ModelLoadError,
    ModelLoadingError,
    ModelLoadTimeoutError,
    ModelMismatchError,
    ModelNotLoadedError,
    ModelUnloadTimeoutError,
    NotComparableError,
    OverloadedError,
    PersistenceUnavailableError,
    PromptHashMismatchError,
    RateLimitedError,
    RequestCancelledError,
    ResourcesUnavailableError,
    RunNotFoundError,
    StaleAttemptError,
    UnauthorizedApiKeyError,
    UnauthorizedWorkerError,
    UnsupportedCapabilityError,
    WorkerNotFoundError,
    WorkerUnavailableError,
)


def envelope_body(code: str, message: str, request_id: str) -> dict:
    return {"error": {"code": code, "message": message, "request_id": request_id}}


def request_id_of(request: Request) -> str:
    return getattr(request.state, "request_id", None) or new_request_id()


def error_response(
    status: int,
    code: str,
    message: str,
    request_id: str,
    extra_headers: dict[str, str] | None = None,
) -> JSONResponse:
    headers = {"X-Request-ID": request_id, **(extra_headers or {})}
    return JSONResponse(envelope_body(code, message, request_id), status, headers)


def describe_error(exc: Exception) -> tuple[int, str, str]:
    """Map an exception to (status, code, message). Never includes user input."""
    if isinstance(
        exc,
        InvalidPromptError
        | InvalidGenerationConfigError
        | InvalidBenchmarkConfigError
        | InvalidExperimentError
        | InvalidEvaluationError,
    ):
        return 422, "invalid_request", str(exc)
    if isinstance(exc, InvalidDatasetError):
        return 422, "invalid_dataset", str(exc)
    if isinstance(exc, UnauthorizedApiKeyError):
        return 401, "unauthorized", "API key missing or not accepted"
    if isinstance(exc, RateLimitedError):
        return 429, "rate_limited", "too many requests for this API key"
    if isinstance(exc, ApiKeyNotFoundError):
        return 404, "api_key_not_found", "API key not found"
    if isinstance(exc, InvalidApiKeyError):
        return 422, "invalid_api_key", str(exc)
    if isinstance(exc, UnauthorizedWorkerError):
        return 401, "unauthorized_worker", "worker token missing or not accepted"
    if isinstance(exc, InvalidWorkerMessageError):
        return 422, "invalid_worker_message", str(exc)
    if isinstance(exc, ModelMismatchError):
        return 409, "model_mismatch", "worker model or revision differs from the API's"
    if isinstance(exc, StaleAttemptError):
        return 409, "stale_attempt", "attempt is no longer current"
    if isinstance(exc, WorkerNotFoundError):
        return 404, "worker_not_found", "worker not found"
    if isinstance(exc, WorkerUnavailableError):
        return 503, "worker_unavailable", "no benchmark worker is connected and idle"
    if isinstance(exc, NotComparableError):
        return 422, "evaluations_not_comparable", str(exc)
    if isinstance(exc, EvaluationNotFoundError):
        return 404, "evaluation_not_found", "evaluation not found"
    if isinstance(exc, EvaluationJobNotFoundError):
        return 404, "evaluation_job_not_found", "evaluation job not found"
    if isinstance(exc, UnsupportedCapabilityError):
        return 422, "unsupported_capability", str(exc)
    if isinstance(exc, PromptHashMismatchError):
        return 422, "prompt_hash_mismatch", "prompt does not match the experiment"
    if isinstance(exc, ExperimentNotFoundError):
        return 404, "experiment_not_found", "experiment not found"
    if isinstance(exc, ExperimentRunNotFoundError):
        return 404, "experiment_run_not_found", "experiment run not found"
    if isinstance(exc, ExperimentRunningError):
        return 409, "experiment_running", "experiment has an active run"
    if isinstance(exc, ModelNotLoadedError):
        return 409, "model_not_loaded", "model is not loaded"
    if isinstance(exc, ModelBusyError):
        return 409, "model_busy", "model is serving inference"
    if isinstance(exc, ModelLoadingError):
        return 409, "model_loading", "model is changing state"
    if isinstance(exc, ControlDisabledError):
        return 403, "control_disabled", "model control is disabled"
    if isinstance(exc, ModelLoadError):
        return 500, "model_load_failed", "model could not be loaded"
    if isinstance(exc, RunNotFoundError):
        return 404, "run_not_found", "run not found"
    if isinstance(exc, BenchmarkNotFoundError):
        return 404, "benchmark_not_found", "benchmark not found"
    if isinstance(exc, MatrixNotFoundError):
        return 404, "matrix_not_found", "matrix not found"
    if isinstance(exc, MatrixRunningError):
        return 409, "matrix_running", "cancel the matrix before deleting it"
    if isinstance(exc, MatrixLimitError):
        return 409, "matrix_limit_reached", "too many stored matrices; delete one to start another"
    if isinstance(exc, MatrixUnavailableError):
        return 422, "matrix_unavailable", str(exc)
    if isinstance(exc, BaselineNotFoundError):
        return 404, "baseline_not_found", "baseline not found"
    if isinstance(exc, BenchmarkNotCompletedError):
        return 422, "benchmark_not_completed", "only a completed benchmark can be used"
    if isinstance(exc, BenchmarkJobNotFoundError):
        return 404, "benchmark_job_not_found", "benchmark job not found"
    if isinstance(exc, PersistenceUnavailableError):
        return 503, "persistence_unavailable", "run store unavailable"
    if isinstance(exc, ResourcesUnavailableError):
        return 503, "resources_unavailable", "resource readings unavailable"
    if isinstance(exc, ModelLoadTimeoutError):
        return 504, "model_load_timeout", "model load timed out"
    if isinstance(exc, ModelUnloadTimeoutError):
        return 504, "model_unload_timeout", "model unload timed out"
    if isinstance(exc, RequestCancelledError):
        return 499, "request_cancelled", "request cancelled"
    if isinstance(exc, OverloadedError):
        return 429, "overloaded", "server is at capacity"
    if isinstance(exc, InferenceFailedError):
        return 500, "inference_failed", "inference failed"
    return 500, "internal_error", "internal error"


def note_error(request: Request, code: str) -> None:
    """Remember the stable error code for the access log (no request content)."""
    request.state.error_code = code


def _domain_response(exc: InferxError, request: Request) -> JSONResponse:
    request_id = request_id_of(request)
    status, code, message = describe_error(exc)
    note_error(request, code)
    headers = {"Retry-After": "1"} if status == 429 else None
    return error_response(status, code, message, request_id, headers)


_HTTP_CODES = {404: "not_found", 405: "method_not_allowed", 413: "payload_too_large"}


def register_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(RequestValidationError)
    async def _validation(request: Request, exc: RequestValidationError) -> JSONResponse:
        fields = sorted(
            {str(part) for e in exc.errors() for part in e["loc"][-1:] if isinstance(part, str)}
        )
        detail = f" (fields: {', '.join(fields)})" if fields else ""
        note_error(request, "invalid_request")
        return error_response(
            422, "invalid_request", f"request validation failed{detail}", request_id_of(request)
        )

    @app.exception_handler(InferxError)
    async def _domain(request: Request, exc: InferxError) -> JSONResponse:
        return _domain_response(exc, request)

    @app.exception_handler(StarletteHTTPException)
    async def _http(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        code = _HTTP_CODES.get(exc.status_code, "http_error")
        message = "payload too large" if exc.status_code == 413 else code.replace("_", " ")
        note_error(request, code)
        return error_response(exc.status_code, code, message, request_id_of(request))

    @app.exception_handler(Exception)
    async def _unexpected(request: Request, exc: Exception) -> JSONResponse:
        note_error(request, "internal_error")
        return error_response(500, "internal_error", "internal error", request_id_of(request))
