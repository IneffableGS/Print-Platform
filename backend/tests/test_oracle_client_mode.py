from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from time import sleep
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from pydantic import ValidationError

from app.core.config import Settings
from app.services import oracle_client

oracledb = pytest.importorskip("oracledb")


def _provider(**options):
    return oracle_client.OracleDBPolicyProvider(
        Settings(
            oracle_host="oracle.example.invalid",
            oracle_service_name="policies",
            oracle_user="test-reader",
            oracle_password="test-password",
            **options,
        )
    )


def test_oracle_client_mode_defaults_to_thin_and_loads_env(monkeypatch):
    monkeypatch.delenv("ORACLE_CLIENT_MODE", raising=False)
    monkeypatch.delenv("ORACLE_LIB_DIR", raising=False)
    assert Settings().oracle_client_mode == "thin"
    assert Settings().oracle_lib_dir == ""

    monkeypatch.setenv("ORACLE_CLIENT_MODE", "thick")
    monkeypatch.setenv("ORACLE_LIB_DIR", r"C:\oracle\instantclient_19")
    assert Settings().oracle_client_mode == "thick"
    assert Settings().oracle_lib_dir == r"C:\oracle\instantclient_19"

    monkeypatch.setenv("ORACLE_CLIENT_MODE", "auto")
    with pytest.raises(ValidationError, match="oracle_client_mode"):
        Settings()


def test_oracle_thin_keeps_existing_connection_options(monkeypatch):
    connect = Mock(return_value=SimpleNamespace())
    initialize = Mock()
    monkeypatch.setattr(oracledb, "connect", connect)
    monkeypatch.setattr(oracledb, "init_oracle_client", initialize)

    connection = _provider(
        oracle_client_mode="thin", oracle_lib_dir=r"C:\oracle\instantclient_19",
        oracle_connect_timeout_seconds=8, oracle_query_timeout_seconds=12,
    )._connect()

    initialize.assert_not_called()
    connect.assert_called_once_with(
        user="test-reader", password="test-password",
        dsn="oracle.example.invalid:1521/policies", tcp_connect_timeout=8,
    )
    assert connection.call_timeout == 12000


@pytest.mark.parametrize(
    ("platform", "sid", "expected_arguments"),
    [
        ("win32", "", {"lib_dir": r"C:\oracle\instantclient_19"}),
        ("linux", "ORCL", {}),
    ],
)
def test_oracle_thick_initializes_once_before_concurrent_connections(
    monkeypatch, platform, sid, expected_arguments,
):
    start = Barrier(4)
    thin = True

    def load_client(**kwargs):
        nonlocal thin
        sleep(0.02)
        thin = False

    def connect(**kwargs):
        assert not thin
        assert "(TRANSPORT_CONNECT_TIMEOUT=8)" in kwargs["dsn"]
        assert ("(SID=ORCL)" if sid else "(SERVICE_NAME=policies)") in kwargs["dsn"]
        return SimpleNamespace()

    initialize = Mock(side_effect=load_client)
    monkeypatch.setattr(oracle_client, "sys", SimpleNamespace(platform=platform), raising=False)
    monkeypatch.setattr(oracledb, "is_thin_mode", lambda: thin)
    monkeypatch.setattr(oracledb, "init_oracle_client", initialize)
    monkeypatch.setattr(oracledb, "connect", connect)

    def open_connection(_):
        provider = _provider(
            oracle_client_mode="thick", oracle_lib_dir=r"C:\oracle\instantclient_19",
            oracle_sid=sid, oracle_connect_timeout_seconds=8,
        )
        start.wait(timeout=5)
        return provider._connect()

    with ThreadPoolExecutor(max_workers=4) as pool:
        connections = list(pool.map(open_connection, range(4)))

    initialize.assert_called_once_with(**expected_arguments)
    assert all(connection.call_timeout == 30000 for connection in connections)


def test_oracle_thick_leaves_custom_dsn_to_oracle_net(monkeypatch):
    connect = Mock(return_value=SimpleNamespace())
    monkeypatch.setattr(oracledb, "is_thin_mode", lambda: False)
    monkeypatch.setattr(oracledb, "connect", connect)

    _provider(oracle_client_mode="thick", oracle_dsn="ORACLE_TNS_ALIAS")._connect()

    assert connect.call_args.kwargs["dsn"] == "ORACLE_TNS_ALIAS"


def test_oracle_thick_missing_library_reports_configuration_and_stops(monkeypatch):
    initialize = Mock(side_effect=oracledb.DatabaseError("DPI-1047: Cannot load Oracle Client"))
    connect = Mock()
    monkeypatch.setattr(oracledb, "is_thin_mode", lambda: True)
    monkeypatch.setattr(oracledb, "init_oracle_client", initialize)
    monkeypatch.setattr(oracledb, "connect", connect)

    result = _provider(oracle_client_mode="thick").test_connection()

    assert result["ok"] is False
    assert "DPI-1047" in result["error"]
    assert "Instant Client" in result["error"]
    assert "ORACLE_LIB_DIR" in result["error"]
    assert "LD_LIBRARY_PATH" in result["error"]
    connect.assert_not_called()


def test_oracle_thin_version_error_points_connection_check_and_lookup_to_thick(monkeypatch):
    driver_error = oracledb.OperationalError("DPY-6005: cannot connect\nDPY-3010: unsupported")
    monkeypatch.setattr(oracledb, "is_thin_mode", lambda: True)
    monkeypatch.setattr(oracledb, "connect", Mock(side_effect=driver_error))
    provider = _provider(oracle_client_mode="thin")

    result = provider.test_connection()
    assert result["ok"] is False
    assert "DPY-3010" in result["error"]
    assert "ORACLE_CLIENT_MODE=thick" in result["error"]

    with pytest.raises(RuntimeError, match="ORACLE_CLIENT_MODE=thick") as error:
        provider.lookup_policies(["P123"])
    assert error.value.__cause__ is driver_error


def test_oracle_thin_other_login_errors_are_preserved(monkeypatch):
    driver_error = oracledb.DatabaseError("ORA-01017: invalid username/password")
    monkeypatch.setattr(oracledb, "connect", Mock(side_effect=driver_error))

    with pytest.raises(oracledb.DatabaseError) as error:
        _provider(oracle_client_mode="thin")._connect()
    assert error.value is driver_error
