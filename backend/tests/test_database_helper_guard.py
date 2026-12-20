import pytest

from tests.database import reset_postgres_schema


@pytest.mark.parametrize(
    "url",
    [
        "postgresql+psycopg://u@h/inferx",
        "postgresql+psycopg://u@h/production",
        "postgresql+psycopg://u:SECRETPW@h/postgres",
    ],
)
def test_the_reset_refuses_a_database_that_is_not_marked_as_a_test_database(url):
    with pytest.raises(RuntimeError) as info:
        reset_postgres_schema(url)  # refuses before any connection is made
    assert "SECRETPW" not in str(info.value) and "test" in str(info.value)
