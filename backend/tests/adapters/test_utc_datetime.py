from datetime import UTC, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from app.adapters.outbound.persistence.tables import UTCDateTime

KOLKATA = timezone(timedelta(hours=5, minutes=30))


def read(value):
    return UTCDateTime().process_result_value(value, None)


def test_aware_value_in_another_zone_is_converted_not_relabelled():
    got = read(datetime(2026, 12, 18, 14, 30, tzinfo=KOLKATA))
    assert got == datetime(2026, 12, 18, 9, 0, tzinfo=UTC)
    assert got.utcoffset() == timedelta(0)


def test_aware_value_in_a_dst_zone_is_converted():
    new_york = ZoneInfo("America/New_York")
    assert read(datetime(2026, 7, 1, 12, 0, tzinfo=new_york)) == datetime(
        2026, 7, 1, 16, 0, tzinfo=UTC
    )
    assert read(datetime(2026, 12, 1, 12, 0, tzinfo=new_york)) == datetime(
        2026, 12, 1, 17, 0, tzinfo=UTC
    )


def test_naive_value_is_taken_as_utc_and_none_stays_none():
    assert read(datetime(2026, 12, 18, 9, 0)) == datetime(2026, 12, 18, 9, 0, tzinfo=UTC)
    assert read(None) is None
