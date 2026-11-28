class FakeEnvironmentProbe:
    def snapshot(self) -> dict[str, str]:
        return {"inferx_version": "test", "python": "3.12.0", "device": "cpu"}
