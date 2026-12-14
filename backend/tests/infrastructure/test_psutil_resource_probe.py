import threading

from app.infrastructure.runtime.psutil_resource_probe import PsutilResourceProbe


def test_first_read_has_no_cpu_and_second_does():
    probe = PsutilResourceProbe()
    first = probe.read()
    assert first.process_cpu_percent is None
    assert first.system_cpu_percent is None
    sum(i * i for i in range(200_000))  # a little work between the reads
    second = probe.read()
    assert isinstance(second.process_cpu_percent, float) and second.process_cpu_percent >= 0
    assert isinstance(second.system_cpu_percent, float) and second.system_cpu_percent >= 0
    assert second.process_rss_bytes > 0
    assert second.process_threads >= 1
    assert second.cpu_count >= 1
    assert second.system_ram_total_bytes > 0
    assert 0 < second.system_ram_available_bytes <= second.system_ram_total_bytes


def test_concurrent_reads_do_not_raise():
    probe = PsutilResourceProbe()
    probe.read()
    errors: list[BaseException] = []

    def work() -> None:
        try:
            for _ in range(50):
                probe.read()
        except BaseException as exc:  # noqa: BLE001 - collected for the assertion
            errors.append(exc)

    threads = [threading.Thread(target=work) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert errors == []
