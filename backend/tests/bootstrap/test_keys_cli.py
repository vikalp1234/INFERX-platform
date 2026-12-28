import subprocess
import sys

from app.bootstrap import keys_cli
from app.domain.access.api_key import digest_key, parse_key_id


def _run(capsys, *argv):
    code = keys_cli.main(list(argv))
    out = capsys.readouterr()
    return code, out.out, out.err


def _create(capsys, name="laptop"):
    code, out, _ = _run(capsys, "create", "--name", name)
    assert code == 0 and len(out.splitlines()) == 1
    return out.strip()


def test_create_prints_only_the_key(capsys):
    assert parse_key_id(_create(capsys)) is not None


def test_list_shows_the_key_without_showing_it(capsys):
    presented = _create(capsys)
    code, out, _ = _run(capsys, "list")
    key_id, secret = presented.split("_", 2)[1:]
    assert code == 0 and key_id in out and "laptop" in out and "active" in out
    assert "20" in out  # the created time
    for hidden in (presented, secret, digest_key(presented)):
        assert hidden not in out


def test_revoke(capsys):
    key_id = parse_key_id(_create(capsys))
    assert _run(capsys, "revoke", key_id)[0] == 0
    assert "revoked" in _run(capsys, "list")[1]
    code, _, err = _run(capsys, "revoke", "ffffffff")
    assert code == 1 and "error:" in err


def test_a_bad_lifetime_is_refused(capsys):
    code, out, err = _run(capsys, "create", "--name", "x", "--expires-days", "0")
    assert code == 1 and out == "" and "error:" in err


def test_every_command_says_which_database_it_used(capsys, tmp_path):
    for argv in (["create", "--name", "a"], ["list"], ["revoke", "ffffffff"]):
        assert str(tmp_path / "inferx-test.db") in _run(capsys, *argv)[2]


def test_a_postgresql_url_is_never_printed():
    url = "postgresql+psycopg://someone:REPLACE_WITH_DB_PASSWORD@localhost:5432/inferx_test"
    assert keys_cli.describe_database(url) == "database: postgresql"


def test_the_command_does_not_import_torch(tmp_path):
    script = (
        "import sys; from app.bootstrap import keys_cli; keys_cli.main(['list']); "
        "sys.exit('torch' in sys.modules)"
    )
    done = subprocess.run(  # noqa: S603
        [sys.executable, "-c", script], capture_output=True, timeout=120
    )
    assert done.returncode == 0, done.stderr
