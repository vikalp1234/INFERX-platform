import logging

from app.application.services.model_lifecycle import ModelLifecycleService

logger = logging.getLogger(__name__)


class UnloadModel:
    def __init__(self, lifecycle: ModelLifecycleService) -> None:
        self._lifecycle = lifecycle

    def execute(self) -> None:
        try:
            self._lifecycle.unload()
        except Exception as exc:
            logger.error("model_unload_failed", extra={"error_type": type(exc).__name__})
            raise
        logger.info("model_unloaded")
