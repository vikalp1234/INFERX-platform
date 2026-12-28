from typing import Annotated, Literal

from pydantic import Field, SecretStr, StringConstraints, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.application.dto.evaluation_limits import EvaluationLimits
from app.application.dto.limits import InputLimits
from app.application.services.request_gate import GateConfig
from app.domain.models.model_spec import ModelSpec


class Settings(BaseSettings):
    """Environment-driven configuration. Secrets are never defaulted here."""

    model_config = SettingsConfigDict(env_prefix="INFERX_", env_file=".env", extra="ignore")

    env: Literal["development", "test", "production"] = "development"
    log_level: str = "INFO"
    model_id: str = "HuggingFaceTB/SmolLM2-360M-Instruct"
    model_revision: str = "a10cc1512eabd3dde888204e902eca88bddb4951"
    model_precision: Literal["checkpoint", "float32", "bfloat16", "float16", "int8_dynamic"] = (
        "checkpoint"
    )
    max_prompt_chars: int = Field(default=4000, ge=1)
    max_new_tokens: int = Field(default=256, ge=1)
    engine: str = "transformers"
    autoload_model: bool = False
    database_url: str = "sqlite:///./data/inferx.db"
    db_auto_migrate: bool = True
    device: Annotated[str, StringConstraints(pattern=r"^(cpu|cuda(:\d+)?|mps)$")] = "cpu"
    model_control_enabled: bool = False
    max_concurrent_requests: int = Field(default=1, ge=1)
    max_waiting_requests: int = Field(default=4, ge=0)
    queue_wait_timeout_s: float = Field(default=30.0, gt=0)
    model_load_timeout_s: float = Field(default=600.0, gt=0)
    model_unload_timeout_s: float = Field(default=60.0, gt=0)
    shutdown_grace_s: float = Field(default=10.0, ge=0)
    max_body_bytes: int = Field(default=65536, ge=1024)
    resource_sample_interval_ms: int = Field(default=200, ge=0, le=5000)
    eval_max_items: int = Field(default=100, ge=1)
    eval_max_dataset_bytes: int = Field(default=1_048_576, ge=1024)
    event_buffer_size: int = Field(default=200, ge=10, le=2000)
    benchmark_execution: Literal["process", "inline", "remote"] = "process"
    worker_heartbeat_s: float = Field(default=2.0, gt=0)
    worker_heartbeat_timeout_s: float = Field(default=30.0, gt=0)
    worker_job_timeout_s: float = Field(default=1800.0, gt=0)
    worker_max_attempts: int = Field(default=2, ge=1, le=5)
    worker_token: SecretStr | None = None  # shared secret between the API and standalone workers
    worker_api_url: str = "http://127.0.0.1:8000"
    worker_name: str = ""
    worker_drain_timeout_s: float = Field(default=60.0, gt=0)
    worker_allow_insecure: bool = False
    worker_claim_wait_s: float = Field(default=10.0, gt=0, le=60)
    api_key_auth: bool = False  # require an API key on every route except /health
    api_key_requests_per_minute: int = Field(default=600, ge=0)  # per key; 0 = no limit

    @model_validator(mode="after")
    def _heartbeat_timeout_exceeds_interval(self) -> "Settings":
        if self.worker_heartbeat_timeout_s <= self.worker_heartbeat_s:
            raise ValueError("worker_heartbeat_timeout_s must exceed worker_heartbeat_s")
        return self

    @field_validator("resource_sample_interval_ms")
    @classmethod
    def _interval_off_or_at_least_50(cls, value: int) -> int:
        if 0 < value < 50:
            raise ValueError("must be 0 (sampling off) or between 50 and 5000")
        return value

    def to_model_spec(self) -> ModelSpec:
        return ModelSpec(model_id=self.model_id, revision=self.model_revision)

    def to_input_limits(self) -> InputLimits:
        return InputLimits(
            max_prompt_chars=self.max_prompt_chars, max_new_tokens=self.max_new_tokens
        )

    def to_evaluation_limits(self) -> EvaluationLimits:
        return EvaluationLimits(
            max_items=self.eval_max_items,
            max_dataset_bytes=self.eval_max_dataset_bytes,
            max_item_chars=self.max_prompt_chars,
        )

    def to_gate_config(self) -> GateConfig:
        return GateConfig(
            max_concurrent=self.max_concurrent_requests,
            max_waiting=self.max_waiting_requests,
            wait_timeout_s=self.queue_wait_timeout_s,
        )
