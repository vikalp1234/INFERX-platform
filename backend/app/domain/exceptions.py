"""Domain errors. Messages must never contain prompts or generated text."""


class InferxError(Exception):
    """Base class for all expected INFERX errors."""

    code = "internal_error"  # stable machine-readable code (used when persisting runs)


class InvalidModelSpecError(InferxError):
    """The model specification is not acceptable."""


class InvalidPromptError(InferxError):
    """The prompt is empty or exceeds the configured limit."""


class InvalidGenerationConfigError(InferxError):
    """The generation configuration is outside allowed bounds."""


class ModelLoadError(InferxError):
    """The model could not be loaded."""


class ModelNotLoadedError(InferxError):
    """An operation needs a loaded model."""


class InferenceFailedError(InferxError):
    """Inference failed at runtime."""

    code = "inference_failed"


class InvalidTimingError(InferxError):
    """Raised when raw timing stamps are inconsistent (non-monotonic)."""


class InvalidArchitectureError(InferxError):
    """Raised for an invalid model architecture description or KV-cache input."""


class OverloadedError(InferxError):
    """The service is at capacity; the request was not (or could not be) admitted."""


class BenchmarkJobNotFoundError(InferxError):
    """No benchmark job with that ID (it may have been evicted)."""


class ModelLoadTimeoutError(InferxError):
    """Loading the model did not finish within the configured timeout."""


class ModelUnloadTimeoutError(InferxError):
    """Unloading the model did not finish within the configured timeout."""


class RequestCancelledError(InferxError):
    """The caller went away (or the service is shutting down) before the request ran."""


class InvalidTransitionError(InferxError):
    """A lifecycle state change that the state machine does not allow."""


class ModelBusyError(InferxError):
    """The model is serving inference and cannot be loaded or unloaded now."""


class ModelLoadingError(InferxError):
    """The model is changing state (loading or unloading); try again shortly."""


class ControlDisabledError(InferxError):
    """Model load/unload control is disabled by configuration."""


class RunNotFoundError(InferxError):
    """No persisted run exists with the given request ID."""


class DuplicateRunError(InferxError):
    """A run with this request ID is already stored."""


class PersistenceUnavailableError(InferxError):
    """The run store is unavailable or failed; details are intentionally not exposed."""


class InvalidBenchmarkConfigError(InferxError):
    """The benchmark configuration (counts or label) is outside allowed bounds."""

    code = "invalid_request"


class MatrixNotFoundError(InferxError):
    """No precision matrix with that ID."""

    code = "matrix_not_found"


class MatrixRunningError(InferxError):
    """A matrix that is still measuring cannot be deleted; cancel it first."""

    code = "matrix_running"


class MatrixLimitError(InferxError):
    """The matrix store is full; delete one to start another."""

    code = "matrix_limit_reached"


class MatrixUnavailableError(InferxError):
    """Precision matrices need benchmark jobs to run in a worker process on this server."""

    code = "matrix_unavailable"


class BaselineNotFoundError(InferxError):
    """No baseline exists with that name."""

    code = "baseline_not_found"


class BenchmarkNotCompletedError(InferxError):
    """The benchmark did not complete, so it cannot be a baseline or priced."""

    code = "benchmark_not_completed"


class BenchmarkNotFoundError(InferxError):
    """No persisted benchmark exists with the given ID."""

    code = "benchmark_not_found"


class ResourcesUnavailableError(InferxError):
    """The machine could not be read; details are intentionally not exposed."""

    code = "resources_unavailable"


class InvalidExperimentError(InferxError):
    """The experiment definition or sweep request is outside allowed bounds."""

    code = "invalid_request"


class ExperimentNotFoundError(InferxError):
    """No stored experiment with the given ID."""

    code = "experiment_not_found"


class ExperimentRunNotFoundError(InferxError):
    """No stored experiment run with the given ID."""

    code = "experiment_run_not_found"


class PromptHashMismatchError(InferxError):
    """The supplied prompt is not the one the experiment was defined with."""

    code = "prompt_hash_mismatch"


class ExperimentRunningError(InferxError):
    """The experiment has an active run and cannot be changed or deleted."""

    code = "experiment_running"


class UnsupportedCapabilityError(InferxError):
    """The request needs something the configured engine does not support."""

    code = "unsupported_capability"

    def __init__(self, names: tuple[str, ...]) -> None:
        self.names = names
        super().__init__(f"this engine does not support: {', '.join(names)}")


class InvalidDatasetError(InferxError):
    """The evaluation dataset is malformed or outside limits. Never echoes dataset content."""

    code = "invalid_dataset"


class InvalidEvaluationError(InferxError):
    """The evaluation request (evaluator, sample or label) is invalid."""

    code = "invalid_request"


class EvaluationNotFoundError(InferxError):
    """No stored evaluation with the given ID."""

    code = "evaluation_not_found"


class EvaluationJobNotFoundError(InferxError):
    """No evaluation job with that ID (it may have been evicted)."""

    code = "evaluation_job_not_found"


class NotComparableError(InferxError):
    """Two evaluations cannot be compared; the message is a fixed reason."""

    code = "evaluations_not_comparable"


class WorkerCrashedError(InferxError):
    """The benchmark worker process ended without returning a result."""

    code = "worker_crashed"


class WorkerTimeoutError(InferxError):
    """The benchmark worker went silent or ran past its time limit and was stopped."""

    code = "worker_timeout"

    def __init__(self, message: str, *, retryable: bool) -> None:
        self.retryable = retryable
        super().__init__(message)


class WorkerFailedError(InferxError):
    """The benchmark worker reported an error; ``code`` is the code it reported."""

    def __init__(self, code: str) -> None:
        self.code = code
        super().__init__("benchmark worker reported an error")


class WorkerUnavailableError(InferxError):
    """No benchmark worker is connected and idle."""

    code = "worker_unavailable"


class WorkerNotFoundError(InferxError):
    """No registered benchmark worker with that ID (it may have been forgotten)."""

    code = "worker_not_found"


class ModelMismatchError(InferxError):
    """A worker's model or revision differs from the API's pinned model."""

    code = "model_mismatch"


class StaleAttemptError(InferxError):
    """The attempt is no longer current (lease lost, cancelled or finished)."""

    code = "stale_attempt"


class InvalidWorkerMessageError(InferxError):
    """A message from a worker is malformed or does not match its task. Never quotes it."""

    code = "invalid_worker_message"


class UnauthorizedWorkerError(InferxError):
    """A worker request carried no valid worker token. Never says why."""

    code = "unauthorized_worker"


class UnauthorizedApiKeyError(InferxError):
    """A request carried no valid API key. Never says why."""

    code = "unauthorized"


class ApiKeyNotFoundError(InferxError):
    """No API key has the given id."""

    code = "api_key_not_found"


class InvalidApiKeyError(InferxError):
    """The name or lifetime asked for a new API key is not allowed."""

    code = "invalid_api_key"


class RateLimitedError(InferxError):
    """An API key has used its request allowance for now."""

    code = "rate_limited"

    def __init__(self, retry_after_s: float) -> None:
        super().__init__("too many requests for this API key")
        self.retry_after_s = retry_after_s
