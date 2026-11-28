import importlib.metadata
import platform


def _version(package: str) -> str:
    try:
        return importlib.metadata.version(package)
    except importlib.metadata.PackageNotFoundError:
        return "not installed"


class SystemEnvironmentProbe:
    """Reads installed package versions from metadata; never imports torch/transformers."""

    def __init__(self, device: str) -> None:
        self._device = device

    def snapshot(self) -> dict[str, str]:
        inferx = _version("inferx-backend")
        return {
            "inferx_version": "unknown" if inferx == "not installed" else inferx,
            "python": platform.python_version(),
            "platform": platform.platform(),
            "device": self._device,
            "torch": _version("torch"),
            "transformers": _version("transformers"),
        }
