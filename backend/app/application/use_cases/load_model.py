import logging

from app.application.services.model_lifecycle import ModelLifecycleService

logger = logging.getLogger(__name__)


class LoadModel:
    """Load the configured, pinned model through the lifecycle state machine."""

    def __init__(self, lifecycle: ModelLifecycleService) -> None:
        self._lifecycle = lifecycle

    def execute(self) -> None:
        logger.info("model_load_started")
        try:
            self._lifecycle.load()
        except Exception as exc:
            logger.error("model_load_failed", extra={"error_type": type(exc).__name__})
            raise
        logger.info("model_load_succeeded")
