import importlib.metadata
import sys

from app.infrastructure.runtime.system_environment_probe import SystemEnvironmentProbe

KEYS = {
    "inferx_version",
    "python",
    "platform",
    "device",
    "torch",
    "transformers",
    "cpu_count",
    "ram_total_mb",
    "engine",
    "engine_version",
}


def test_snapshot_has_expected_keys_and_device():
    snap = SystemEnvironmentProbe(device="cuda:0").snapshot()
    assert set(snap) == KEYS
    assert snap["device"] == "cuda:0"
    assert snap["python"].startswith("3.")
    assert all(isinstance(v, str) for v in snap.values())


def test_missing_package_reports_not_installed(monkeypatch):
    real = importlib.metadata.version

    def fake_version(name):
        if name in {"torch", "transformers"}:
            raise importlib.metadata.PackageNotFoundError(name)
        return real(name)

    monkeypatch.setattr(importlib.metadata, "version", fake_version)
    snap = SystemEnvironmentProbe(device="cpu").snapshot()
    assert snap["torch"] == "not installed"
    assert snap["transformers"] == "not installed"


def test_probe_does_not_import_torch():
    already = "torch" in sys.modules
    SystemEnvironmentProbe(device="cpu").snapshot()
    assert already or "torch" not in sys.modules


def test_inferx_version_falls_back_to_pyproject_when_not_installed(monkeypatch):
    real = importlib.metadata.version

    def fake_version(name):
        if name == "inferx-backend":
            raise importlib.metadata.PackageNotFoundError(name)
        return real(name)

    monkeypatch.setattr(importlib.metadata, "version", fake_version)
    version = SystemEnvironmentProbe(device="cpu").snapshot()["inferx_version"]
    assert version != "unknown"
    assert version[0].isdigit()


def test_snapshot_reports_machine_size_as_digit_strings():
    snap = SystemEnvironmentProbe(device="cpu").snapshot()
    assert snap["cpu_count"].isdigit() and int(snap["cpu_count"]) >= 1
    assert snap["ram_total_mb"].isdigit() and int(snap["ram_total_mb"]) > 0


def test_probe_records_the_engine_it_was_given_and_defaults_to_unknown():
    snap = SystemEnvironmentProbe("cpu", engine="transformers", engine_version="5.1").snapshot()
    assert (snap["engine"], snap["engine_version"]) == ("transformers", "5.1")
    plain = SystemEnvironmentProbe("cpu").snapshot()
    assert (plain["engine"], plain["engine_version"]) == ("unknown", "unknown")
