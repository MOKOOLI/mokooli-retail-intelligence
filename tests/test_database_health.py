from mokooli.database_health import check_database_health


class FakeConnection:
    def __init__(self, row):
        self.row = row
        self.query = None

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def execute(self, query, params):
        self.query = (query, params)
        return self

    def fetchone(self):
        return self.row


def test_database_health_reports_missing_configuration(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    result = check_database_health(connect=lambda _dsn: None)
    assert not result.configured
    assert not result.connected


def test_database_health_reports_runtime_role_and_forced_rls():
    connection = FakeConnection(("retail_intelligence", "retail_app", 7))
    result = check_database_health(dsn="postgresql://not-a-real-secret", connect=lambda _dsn: connection)
    assert result.configured
    assert result.connected
    assert result.database == "retail_intelligence"
    assert result.role == "retail_app"
    assert result.forced_rls_tables == 7
    assert "not-a-real-secret" not in result.detail


def test_database_health_fails_closed_without_exposing_connection_string():
    def fail(_dsn):
        raise OSError("connection refused")

    result = check_database_health(dsn="postgresql://private", connect=fail)
    assert result.configured
    assert not result.connected
    assert "OSError" in result.detail
    assert "private" not in result.detail
