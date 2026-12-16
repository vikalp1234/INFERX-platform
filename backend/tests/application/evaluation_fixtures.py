from app.application.dto.limits import InputLimits
from app.application.services.capability_guard import CapabilityGuard
from app.application.services.model_lifecycle import ModelLifecycleService
from app.application.services.request_gate import GateConfig, RequestGate
from app.application.use_cases.run_evaluation import RunEvaluation
from app.domain.evaluation.dataset import Dataset, DatasetItem, DatasetProvenance
from app.domain.inference.generation import GenerationConfig
from app.domain.models.model_spec import ModelSpec
from tests.fakes.fake_environment_probe import FakeEnvironmentProbe
from tests.fakes.fake_model_execution import FakeModelExecution
from tests.fakes.in_memory_evaluation_repository import InMemoryEvaluationRepository

SPEC = ModelSpec("HuggingFaceTB/SmolLM2-360M-Instruct", "a" * 40)
CONFIG = GenerationConfig(max_new_tokens=3)
LIMITS = InputLimits(1000, 8)
OUTPUT = "fake output text"  # what FakeModelExecution generates for max_new_tokens=3


def dataset(*references: str, prompt: str = "q") -> Dataset:
    items = tuple(DatasetItem(prompt, r) for r in references)
    return Dataset(DatasetProvenance("ds", "unit test", "test-only", "c" * 64, len(items)), items)


def make(fake=None, load=True, guarded=True, metrics=None, **fake_kwargs):
    fake = fake or FakeModelExecution(**fake_kwargs)
    lifecycle = ModelLifecycleService(fake, SPEC)
    if load:
        lifecycle.load()
    gate = RequestGate(GateConfig(1, 0, 0.5))
    repo = InMemoryEvaluationRepository()
    runner = RunEvaluation(
        fake,
        LIMITS,
        gate,
        lifecycle,
        repo,
        FakeEnvironmentProbe(),
        SPEC,
        guard=CapabilityGuard(fake) if guarded else None,
        metrics=metrics,
    )
    return runner, fake, lifecycle, gate, repo
