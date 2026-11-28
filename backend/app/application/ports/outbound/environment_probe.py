from typing import Protocol


class EnvironmentProbePort(Protocol):
    def snapshot(self) -> dict[str, str]:
        """Software/hardware facts needed to reproduce a run. Must not import ML libraries."""
        ...
