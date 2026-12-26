"""Each precision loads and generates on the real model (needs the ml extra)."""

import pytest

from app.adapters.outbound.inference.transformers_adapter import TransformersInferenceAdapter
from app.domain.inference.generation import GenerationConfig
from app.domain.inference.precision import PRECISIONS
from app.infrastructure.config.settings import Settings

pytestmark = pytest.mark.model


@pytest.mark.parametrize("precision", [p for p in PRECISIONS if p != "checkpoint"])
def test_precision_loads_generates_and_reports_what_it_is(precision):
    adapter = TransformersInferenceAdapter()
    try:
        adapter.load(Settings(_env_file=None).to_model_spec(), precision)
        loaded = adapter.loaded_precision()
        assert loaded is not None and loaded.requested == precision and loaded.resolved
        result = adapter.generate("The capital of France is", GenerationConfig(max_new_tokens=4))
        assert result.output_tokens >= 1 and len(result.token_ids) == result.output_tokens
    finally:
        adapter.unload()
    assert adapter.loaded_precision() is None


def test_checkpoint_precision_resolves_to_the_checkpoints_dtype():
    adapter = TransformersInferenceAdapter()
    try:
        adapter.load(Settings(_env_file=None).to_model_spec())
        loaded = adapter.loaded_precision()
        assert loaded is not None and loaded.requested == "checkpoint"
        assert loaded.resolved in {"float32", "bfloat16", "float16"}
    finally:
        adapter.unload()
