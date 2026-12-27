"""Precision handling of the Transformers adapter, with torch and transformers replaced by fakes."""

import importlib.util
import sys
import types

import pytest

from app.adapters.outbound.inference.transformers_adapter import TransformersInferenceAdapter
from app.domain.exceptions import ModelLoadError
from app.domain.inference.precision import PRECISIONS
from app.domain.models.model_spec import ModelSpec

SPEC = ModelSpec("owner/name", "a" * 40)


class _Model:
    def __init__(self, dtype: str) -> None:
        self.dtype = f"torch.{dtype}"
        self.moved_to = None

    def to(self, device):
        self.moved_to = device
        return self

    def eval(self):
        return self


def _install(monkeypatch, engines=("qnnpack",), checkpoint_dtype="bfloat16"):
    calls: dict = {"from_pretrained": [], "quantize": []}
    torch = types.ModuleType("torch")
    torch.float32, torch.bfloat16, torch.float16 = "T.float32", "T.bfloat16", "T.float16"
    torch.qint8 = "T.qint8"
    torch.nn = types.SimpleNamespace(Linear=type("Linear", (), {}))
    quantized = types.SimpleNamespace(supported_engines=list(engines), engine="none")
    torch.backends = types.SimpleNamespace(quantized=quantized)

    def quantize_dynamic(model, layers, dtype):
        calls["quantize"].append((layers, dtype, quantized.engine))
        return model

    torch.ao = types.SimpleNamespace(
        quantization=types.SimpleNamespace(quantize_dynamic=quantize_dynamic)
    )
    transformers = types.ModuleType("transformers")

    def model_from_pretrained(model_id, **kwargs):
        calls["from_pretrained"].append(kwargs)
        dtype = {"T.float32": "float32", "T.bfloat16": "bfloat16", "T.float16": "float16"}.get(
            kwargs.get("dtype"), checkpoint_dtype
        )
        return _Model(dtype)

    transformers.AutoModelForCausalLM = types.SimpleNamespace(from_pretrained=model_from_pretrained)
    transformers.AutoTokenizer = types.SimpleNamespace(from_pretrained=lambda *a, **k: object())
    monkeypatch.setitem(sys.modules, "torch", torch)
    monkeypatch.setitem(sys.modules, "transformers", transformers)
    return calls, quantized


def test_checkpoint_passes_no_dtype_and_resolves_to_the_models_own(monkeypatch):
    calls, _ = _install(monkeypatch)
    adapter = TransformersInferenceAdapter()
    adapter.load(SPEC)  # the default precision is checkpoint
    assert "dtype" not in calls["from_pretrained"][0]
    loaded = adapter.loaded_precision()
    assert (loaded.requested, loaded.resolved) == ("checkpoint", "bfloat16")


@pytest.mark.parametrize("name", ["float32", "bfloat16", "float16"])
def test_an_explicit_dtype_is_passed_and_resolved(monkeypatch, name):
    calls, _ = _install(monkeypatch)
    adapter = TransformersInferenceAdapter()
    adapter.load(SPEC, name)
    assert calls["from_pretrained"][0]["dtype"] == f"T.{name}"
    loaded = adapter.loaded_precision()
    assert (loaded.requested, loaded.resolved) == (name, name)


def test_int8_dynamic_loads_float32_selects_an_engine_and_quantizes_linear_layers(monkeypatch):
    calls, quantized = _install(monkeypatch)
    adapter = TransformersInferenceAdapter()
    adapter.load(SPEC, "int8_dynamic")
    assert calls["from_pretrained"][0]["dtype"] == "T.float32"
    layers, dtype, engine = calls["quantize"][0]
    assert dtype == "T.qint8" and engine == "qnnpack" and len(layers) == 1
    assert quantized.engine == "qnnpack"
    loaded = adapter.loaded_precision()
    assert loaded.resolved == "int8 dynamic (Linear layers), qnnpack"


def test_int8_without_a_quantization_engine_fails_visibly_and_stays_unloaded(monkeypatch):
    _install(monkeypatch, engines=("none",))
    adapter = TransformersInferenceAdapter()
    with pytest.raises(ModelLoadError, match="int8_dynamic"):
        adapter.load(SPEC, "int8_dynamic")
    assert adapter.is_loaded() is False and adapter.loaded_precision() is None


def test_int8_on_a_device_other_than_cpu_is_refused(monkeypatch):
    _install(monkeypatch)
    adapter = TransformersInferenceAdapter(device="cuda")
    with pytest.raises(ModelLoadError, match="int8_dynamic"):
        adapter.load(SPEC, "int8_dynamic")
    assert adapter.is_loaded() is False


def test_an_unknown_precision_is_refused_without_loading(monkeypatch):
    calls, _ = _install(monkeypatch)
    adapter = TransformersInferenceAdapter()
    with pytest.raises(ModelLoadError, match="fp8"):
        adapter.load(SPEC, "fp8")
    assert calls["from_pretrained"] == []


def test_unloaded_adapter_has_no_loaded_precision_and_unload_clears_it(monkeypatch):
    _install(monkeypatch)
    adapter = TransformersInferenceAdapter()
    assert adapter.loaded_precision() is None
    adapter.load(SPEC, "float32")
    adapter.unload()
    assert adapter.loaded_precision() is None


def _torch_installed(monkeypatch, installed=True):
    """``capabilities`` asks whether torch is installed; answer without needing it (CI has none)."""
    real = importlib.util.find_spec
    monkeypatch.setattr(
        importlib.util,
        "find_spec",
        lambda name, *a, **k: (object() if installed else None) if name == "torch" else real(name),
    )


def test_without_torch_no_precision_is_listed(monkeypatch):
    _torch_installed(monkeypatch, False)
    assert TransformersInferenceAdapter().capabilities().precisions == ()


def test_capabilities_list_every_precision_and_quantization(monkeypatch):
    _torch_installed(monkeypatch)
    caps = TransformersInferenceAdapter().capabilities()
    assert caps.quantization is True
    assert set(caps.precisions) <= set(PRECISIONS) and "float32" in caps.precisions


def test_int8_is_not_advertised_on_a_device_where_it_cannot_load(monkeypatch):
    _torch_installed(monkeypatch)
    precisions = TransformersInferenceAdapter(device="cuda").capabilities().precisions
    assert "float32" in precisions and "int8_dynamic" not in precisions


@pytest.mark.parametrize(
    "engines,expected",
    [
        (("qnnpack", "onednn", "x86", "fbgemm"), "x86"),
        (("none", "qnnpack", "fbgemm"), "fbgemm"),
        (("none", "qnnpack"), "qnnpack"),
    ],
)
def test_int8_prefers_the_native_backend_over_the_mobile_one(monkeypatch, engines, expected):
    _install(monkeypatch, engines=engines)
    adapter = TransformersInferenceAdapter()
    adapter.load(SPEC, "int8_dynamic")
    assert adapter.loaded_precision().resolved.endswith(expected)
