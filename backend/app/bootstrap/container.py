from dataclasses import dataclass

from app.adapters.outbound.inference.transformers_adapter import TransformersInferenceAdapter
from app.application.ports.outbound.model_execution import ModelExecutionPort
from app.application.services.model_lifecycle import ModelLifecycleService
from app.application.services.request_gate import RequestGate
from app.application.use_cases.estimate_kv_cache import EstimateKvCache
from app.application.use_cases.generate_text import GenerateText
from app.application.use_cases.get_model_status import GetModelStatus
from app.application.use_cases.load_model import LoadModel
from app.application.use_cases.model_control import ModelControl
from app.application.use_cases.stream_generation import StreamGeneration
from app.application.use_cases.tokenize_prompt import TokenizePrompt
from app.application.use_cases.unload_model import UnloadModel
from app.infrastructure.config.settings import Settings


@dataclass
class Container:
    settings: Settings
    execution: ModelExecutionPort
    lifecycle: ModelLifecycleService
    load_model: LoadModel
    unload_model: UnloadModel
    model_control: ModelControl
    tokenize_prompt: TokenizePrompt
    generate_text: GenerateText
    estimate_kv_cache: EstimateKvCache
    gate: RequestGate
    stream_generation: StreamGeneration
    get_model_status: GetModelStatus


def build_container(settings: Settings, execution: ModelExecutionPort | None = None) -> Container:
    """Composition root: the only place concrete adapters are chosen."""
    execution = execution or TransformersInferenceAdapter()
    limits = settings.to_input_limits()
    gate = RequestGate(settings.to_gate_config())
    lifecycle = ModelLifecycleService(execution, settings.to_model_spec())
    return Container(
        settings=settings,
        execution=execution,
        lifecycle=lifecycle,
        load_model=LoadModel(lifecycle),
        unload_model=UnloadModel(lifecycle),
        model_control=ModelControl(lifecycle, settings.model_control_enabled),
        tokenize_prompt=TokenizePrompt(execution, limits),
        generate_text=GenerateText(execution, limits, gate, lifecycle),
        estimate_kv_cache=EstimateKvCache(execution),
        gate=gate,
        stream_generation=StreamGeneration(execution, limits, gate, lifecycle),
        get_model_status=GetModelStatus(lifecycle, settings.to_model_spec()),
    )
