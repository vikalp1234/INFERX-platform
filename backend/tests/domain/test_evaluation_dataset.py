import hashlib
import json

import pytest

from app.domain.evaluation.dataset import DatasetItem, DatasetProvenance, parse_jsonl
from app.domain.exceptions import InvalidDatasetError

SENTINEL = "SENTINEL-7f3a"
KW = {
    "name": "demo",
    "source": "unit test",
    "licence": "test-only",
    "max_items": 100,
    "max_bytes": 1_000_000,
    "max_chars": 4000,
}


def line(prompt: str = "p", reference: str = "r") -> str:
    return json.dumps({"prompt": prompt, "reference": reference})


def test_parses_valid_jsonl_and_hashes_the_raw_text():
    raw = line("a", "b") + "\n" + line("c", "d") + "\n"
    ds = parse_jsonl(raw, **KW)
    assert ds.provenance.sha256 == hashlib.sha256(raw.encode()).hexdigest()
    assert ds.provenance.item_count == 2
    assert [i.prompt for i in ds.items] == ["a", "c"]
    assert ds.provenance.name == "demo"


def test_skips_blank_lines_accepts_crlf_and_strips_bom():
    raw = "﻿" + line("a", "b") + "\r\n\r\n" + line("c", "d") + "\r\n"
    ds = parse_jsonl(raw, **KW)
    assert len(ds.items) == 2


def test_duplicate_prompts_are_allowed():
    assert len(parse_jsonl(line("a") + "\n" + line("a"), **KW).items) == 2


@pytest.mark.parametrize(
    ("raw", "kw", "needle"),
    [
        (f'[1, "{SENTINEL}"]', {}, "line 1"),
        (f'{{"prompt": "{SENTINEL}", ', {}, "line 1"),
        (json.dumps({"reference": SENTINEL}), {}, "line 1"),
        (json.dumps({"prompt": SENTINEL, "reference": 5}), {}, "line 1"),
        (json.dumps({"prompt": "   ", "reference": SENTINEL}), {}, "line 1"),
        (json.dumps({"prompt": SENTINEL, "reference": "  "}), {}, "line 1"),
        ("", {}, "empty"),
        ("\n\n", {}, "empty"),
        ("\n".join(line(SENTINEL, SENTINEL) for _ in range(101)), {}, "100"),
        (line(SENTINEL, SENTINEL), {"max_bytes": 10}, "bytes"),
        (
            "\n".join([line()] * 56 + [line("x" * 4001, SENTINEL)]),
            {},
            "line 57",
        ),
        (line("p", "y" * 4001), {}, "line 1"),
    ],
)
def test_rejects_with_line_number_and_no_content(raw, kw, needle):
    with pytest.raises(InvalidDatasetError) as exc:
        parse_jsonl(raw, **{**KW, **kw})
    assert needle in str(exc.value)
    assert SENTINEL not in str(exc.value)
    assert exc.value.code == "invalid_dataset"


def test_item_repr_hides_text():
    assert "SENTINEL" not in repr(DatasetItem("SENTINEL", "SENTINEL"))


@pytest.mark.parametrize("field", ["name", "source", "licence"])
@pytest.mark.parametrize("value", ["", "   ", "x" * 201])
def test_provenance_requires_name_source_licence(field, value):
    with pytest.raises(InvalidDatasetError):
        parse_jsonl(line(), **{**KW, field: value})


def test_provenance_is_frozen_value_object():
    p = DatasetProvenance("n", "s", "l", "a" * 64, 1)
    with pytest.raises(AttributeError):
        p.name = "x"  # type: ignore[misc]
