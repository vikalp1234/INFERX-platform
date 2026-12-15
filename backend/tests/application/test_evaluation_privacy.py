import dataclasses
import json
import logging

import pytest

from app.domain.evaluation.dataset import Dataset, DatasetItem, DatasetProvenance
from tests.application.evaluation_fixtures import CONFIG, make
from tests.fakes.fake_model_execution import FakeModelExecution

S_PROMPT, S_REF, S_OUT = "SENTINEL-PROMPT-7f3a", "SENTINEL-REF-7f3a", "SENTINEL-OUT-7f3a"


class EchoExecution(FakeModelExecution):
    def _pieces(self, config):
        return [S_OUT]


def sentinel_dataset() -> Dataset:
    items = tuple(DatasetItem(S_PROMPT, S_REF) for _ in range(3))
    return Dataset(DatasetProvenance("ds", "src", "lic", "d" * 64, 3), items)


def assert_clean(text: str) -> None:
    for s in (S_PROMPT, S_REF, S_OUT):
        assert s not in text


@pytest.mark.parametrize("fail", [False, True])
def test_no_dataset_or_output_text_reaches_record_repository_or_logs(caplog, fail):
    caplog.set_level(logging.DEBUG)
    runner, _, _, _, repo = make(fake=EchoExecution(fail_generate=fail))
    rec = runner.execute(sentinel_dataset(), "token_f1", CONFIG, None)
    assert_clean(repr(rec))
    assert_clean(json.dumps(dataclasses.asdict(rec), default=str))
    stored = repo.get(rec.evaluation_id)
    assert_clean(json.dumps(dataclasses.asdict(stored), default=str))
    assert_clean(caplog.text)
    assert (rec.items[0].status == "failed") is fail
