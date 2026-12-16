import pytest
from pydantic import ValidationError

from app.domain.exceptions import InvalidModelSpecError
from app.infrastructure.config.settings import Settings

PINNED = "a10cc1512eabd3dde888204e902eca88bddb4951"


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    for key in (
        "INFERX_ENV",
        "INFERX_LOG_LEVEL",
        "INFERX_MODEL_ID",
        "INFERX_MODEL_REVISION",
        "INFERX_MAX_PROMPT_CHARS",
        "INFERX_MAX_NEW_TOKENS",
        "INFERX_RESOURCE_SAMPLE_INTERVAL_MS",
    ):
        monkeypatch.delenv(key, raising=False)


def test_settings_defaults_use_pinned_revision():
    settings = Settings(_env_file=None)
    assert settings.model_revision == PINNED
    assert settings.to_model_spec().model_id == "HuggingFaceTB/SmolLM2-360M-Instruct"
    assert settings.to_input_limits().max_prompt_chars == 4000


def test_env_overrides(monkeypatch):
    monkeypatch.setenv("INFERX_MAX_NEW_TOKENS", "8")
    assert Settings(_env_file=None).to_input_limits().max_new_tokens == 8


def test_placeholder_revision_fails_at_to_model_spec(monkeypatch):
    monkeypatch.setenv("INFERX_MODEL_REVISION", "REPLACE_WITH_PINNED_REVISION")
    settings = Settings(_env_file=None)
    with pytest.raises(InvalidModelSpecError):
        settings.to_model_spec()


@pytest.mark.parametrize("name", ["INFERX_MAX_PROMPT_CHARS", "INFERX_MAX_NEW_TOKENS"])
@pytest.mark.parametrize("value", ["0", "-5"])
def test_non_positive_limits_rejected(monkeypatch, name, value):
    monkeypatch.setenv(name, value)
    with pytest.raises(ValidationError):
        Settings(_env_file=None)


def test_v03_defaults():
    s = Settings(_env_file=None)
    assert s.autoload_model is False
    assert (s.max_concurrent_requests, s.max_waiting_requests) == (1, 4)
    assert s.queue_wait_timeout_s == 30
    assert s.max_body_bytes == 65536
    gate = s.to_gate_config()
    assert (gate.max_concurrent, gate.max_waiting, gate.wait_timeout_s) == (1, 4, 30)


@pytest.mark.parametrize(
    "kwargs",
    [
        {"max_concurrent_requests": 0},
        {"max_waiting_requests": -1},
        {"queue_wait_timeout_s": 0},
        {"max_body_bytes": 10},
    ],
)
def test_v03_settings_bounds_rejected(kwargs):
    with pytest.raises(ValueError):
        Settings(_env_file=None, **kwargs)


def test_persistence_and_device_defaults(monkeypatch):
    monkeypatch.delenv("INFERX_DATABASE_URL", raising=False)
    s = Settings(_env_file=None)
    assert s.database_url == "sqlite:///./data/inferx.db"
    assert s.db_auto_migrate is True
    assert s.device == "cpu"


@pytest.mark.parametrize("device", ["cpu", "cuda", "cuda:0", "mps"])
def test_valid_devices(device):
    assert Settings(_env_file=None, device=device).device == device


@pytest.mark.parametrize("device", ["", "gpu", "cuda:", "cpu; rm -rf", "CUDA"])
def test_invalid_devices_rejected(device):
    with pytest.raises(ValueError):
        Settings(_env_file=None, device=device)


def test_resource_sample_interval_default_and_override(monkeypatch):
    assert Settings(_env_file=None).resource_sample_interval_ms == 200
    monkeypatch.setenv("INFERX_RESOURCE_SAMPLE_INTERVAL_MS", "0")
    assert Settings(_env_file=None).resource_sample_interval_ms == 0
    monkeypatch.setenv("INFERX_RESOURCE_SAMPLE_INTERVAL_MS", "50")
    assert Settings(_env_file=None).resource_sample_interval_ms == 50


@pytest.mark.parametrize("value", ["10", "49", "5001", "-1"])
def test_resource_sample_interval_out_of_range_rejected(monkeypatch, value):
    monkeypatch.setenv("INFERX_RESOURCE_SAMPLE_INTERVAL_MS", value)
    with pytest.raises(ValidationError):
        Settings(_env_file=None)


def test_engine_defaults_to_transformers_and_reads_the_environment(monkeypatch):
    assert Settings(_env_file=None).engine == "transformers"
    monkeypatch.setenv("INFERX_ENGINE", "other")
    assert Settings(_env_file=None).engine == "other"


def test_evaluation_limit_defaults_and_bounds():
    s = Settings(_env_file=None)
    assert (s.eval_max_items, s.eval_max_dataset_bytes) == (100, 1_048_576)
    limits = s.to_evaluation_limits()
    assert (limits.max_items, limits.max_dataset_bytes, limits.max_item_chars) == (
        100,
        1_048_576,
        s.max_prompt_chars,
    )
    for kwargs in ({"eval_max_items": 0}, {"eval_max_dataset_bytes": 10}):
        with pytest.raises(ValueError):
            Settings(_env_file=None, **kwargs)


def test_event_buffer_size_default_and_bounds():
    assert Settings(_env_file=None).event_buffer_size == 200
    for size in (9, 2001):
        with pytest.raises(ValueError):
            Settings(_env_file=None, event_buffer_size=size)
    assert Settings(_env_file=None, event_buffer_size=10).event_buffer_size == 10
