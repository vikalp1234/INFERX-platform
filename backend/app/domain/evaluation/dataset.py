"""Evaluation datasets: JSON Lines parsing and provenance. Pure domain code.

A dataset is held in memory for the length of one run and is never persisted. Items carry the
prompt and the reference answer; both are excluded from ``repr`` so a stray log line or
traceback cannot print them. Error messages name a line number and a rule, never a value.
"""

import hashlib
import json
from dataclasses import dataclass, field

from app.domain.exceptions import InvalidDatasetError

_MAX_PROVENANCE_CHARS = 200


@dataclass(frozen=True)
class DatasetProvenance:
    """Where a dataset came from. ``licence`` is what the supplier states, not verified."""

    name: str
    source: str
    licence: str
    sha256: str  # SHA-256 (hex) of the dataset text exactly as supplied
    item_count: int

    def __post_init__(self) -> None:
        for label, value in (
            ("name", self.name),
            ("source", self.source),
            ("licence", self.licence),
        ):
            if not value.strip() or len(value) > _MAX_PROVENANCE_CHARS:
                raise InvalidDatasetError(
                    f"dataset {label} must be 1 to {_MAX_PROVENANCE_CHARS} characters"
                )
        if self.item_count < 1:
            raise InvalidDatasetError("dataset has no items")


@dataclass(frozen=True)
class DatasetItem:
    prompt: str = field(repr=False)
    reference: str = field(repr=False)


@dataclass(frozen=True)
class Dataset:
    provenance: DatasetProvenance
    items: tuple[DatasetItem, ...] = field(repr=False)


def _text_field(obj: dict[str, object], key: str, line_no: int, max_chars: int) -> str:
    value = obj.get(key)
    if not isinstance(value, str) or not value.strip():
        raise InvalidDatasetError(f"line {line_no}: '{key}' must be a non-empty string")
    if len(value) > max_chars:
        raise InvalidDatasetError(f"line {line_no}: {key} exceeds {max_chars} characters")
    return value


def parse_jsonl(
    raw: str,
    *,
    name: str,
    source: str,
    licence: str,
    max_items: int,
    max_bytes: int,
    max_chars: int,
) -> Dataset:
    """Parse JSON Lines (one object per line with string ``prompt`` and ``reference``).

    Blank lines are skipped, CRLF is accepted and a leading BOM is stripped; unknown fields are
    ignored. The hash covers the text as supplied.
    """
    if len(raw.encode("utf-8")) > max_bytes:
        raise InvalidDatasetError(f"dataset exceeds {max_bytes} bytes")
    sha256 = hashlib.sha256(raw.encode("utf-8")).hexdigest()
    items: list[DatasetItem] = []
    for line_no, text in enumerate(raw.removeprefix("﻿").split("\n"), start=1):
        text = text.rstrip("\r")
        if not text.strip():
            continue
        try:
            obj = json.loads(text)
        except ValueError:
            raise InvalidDatasetError(f"line {line_no}: not valid JSON") from None
        if not isinstance(obj, dict):
            raise InvalidDatasetError(f"line {line_no}: not a JSON object")
        items.append(
            DatasetItem(
                _text_field(obj, "prompt", line_no, max_chars),
                _text_field(obj, "reference", line_no, max_chars),
            )
        )
        if len(items) > max_items:
            raise InvalidDatasetError(f"dataset has more than {max_items} items")
    if not items:
        raise InvalidDatasetError("dataset is empty")
    provenance = DatasetProvenance(name, source, licence, sha256, len(items))
    return Dataset(provenance, tuple(items))
