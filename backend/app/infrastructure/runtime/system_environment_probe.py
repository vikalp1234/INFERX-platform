import importlib.metadata
import platform
import tomllib
from pathlib import Path

import psutil


def _version(package: str) -> str:
    try:
        return importlib.metadata.version(package)
    except importlib.metadata.PackageNotFoundError:
        return "not installed"


def _inferx_version() -> str:
    """Installed metadata first; a source checkout (not installed) reads backend/pyproject.toml."""
    installed = _version("inferx-backend")
    if installed != "not installed":
        return installed
    try:
        pyproject = Path(__file__).resolve().parents[3] / "pyproject.toml"
        return str(tomllib.loads(pyproject.read_text())["project"]["version"])
    except (OSError, KeyError, tomllib.TOMLDecodeError):
        return "unknown"


class SystemEnvironmentProbe:
    """Reads installed package versions from metadata; never imports torch/transformers."""

    def __init__(
        self, device: str, engine: str = "unknown", engine_version: str = "unknown"
    ) -> None:
        self._device = device
        self._engine = engine
        self._engine_version = engine_version

    def snapshot(self) -> dict[str, str]:
        return {
            "inferx_version": _inferx_version(),
            "python": platform.python_version(),
            "platform": platform.platform(),
            "device": self._device,
            "torch": _version("torch"),
            "transformers": _version("transformers"),
            "cpu_count": str(psutil.cpu_count() or 1),
            "ram_total_mb": str(psutil.virtual_memory().total // (1024 * 1024)),
            "engine": self._engine,
            "engine_version": self._engine_version,
        }
