from tests.contract.model_execution_contract import ModelExecutionContract
from tests.fakes.reduced_model_execution import ReducedModelExecution


class TestReducedContract(ModelExecutionContract):
    def make_port(self):
        return ReducedModelExecution()

    def test_reduced_declares_fewer_capabilities(self, port):
        flags = port.capabilities().flags()
        assert [name for name, on in flags.items() if on] == [
            "streaming",
            "top_p",
            "token_timings",
            "kv_cache_estimate",
        ]
