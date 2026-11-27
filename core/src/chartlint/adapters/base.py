"""The input-adapter interface. Every input format lowers into a ChartSpec."""

from __future__ import annotations

from typing import Protocol

from chartlint.spec import DEFAULT_MAX_ROWS, ChartSpec, Notice, SourceKind
from chartlint.spec._base import StrictModel


class AdapterError(ValueError):
    """The input can't be represented. ``code`` is machine-readable, e.g. ``"unsupported"``."""

    def __init__(self, code: str, message: str, *, path: str = "") -> None:
        super().__init__(f"{path}: {message}" if path else message)
        self.code = code
        self.message = message
        self.path = path  # JSON-ish location in the input, e.g. "encoding.y.bin"


class AdapterResult(StrictModel):
    spec: ChartSpec
    notices: tuple[Notice, ...] = ()  # things that were ignored or only rendered


class InputAdapter(Protocol):
    @property
    def kind(self) -> SourceKind: ...

    def parse(self, source: object, *, max_rows: int = DEFAULT_MAX_ROWS) -> AdapterResult: ...
