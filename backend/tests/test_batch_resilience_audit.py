"""Batch comparison resilience & audit regression tests.

Designed to run both under pytest (when full backend dependencies are installed)
and standalone under Python 3.11 stdlib unittest (`python3 -m unittest`).
"""

from __future__ import annotations

import ast
import importlib
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import MagicMock

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))


def _ensure_fake_runtime_modules():
    """Install minimal fake botocore/boto3/pydantic stubs ONLY when absent in stdlib-only containers."""
    created: list[str] = []

    if "boto3" not in sys.modules or "botocore" not in sys.modules:
        botocore_mod = types.ModuleType("botocore")
        botocore_config_mod = types.ModuleType("botocore.config")
        botocore_exc_mod = types.ModuleType("botocore.exceptions")

        class FakeConfig:
            def __init__(self, **kwargs):
                self.kwargs = kwargs
                for k, v in kwargs.items():
                    setattr(self, k, v)

        class FakeConnectTimeoutError(Exception):
            pass

        class FakeReadTimeoutError(Exception):
            pass

        class FakeEndpointConnectionError(Exception):
            pass

        class FakeProxyConnectionError(Exception):
            pass

        class FakeSSLError(Exception):
            pass

        class FakeClientError(Exception):
            def __init__(self, error_response, operation_name="ListObjectsV2"):
                self.response = error_response
                self.operation_name = operation_name
                msg = error_response.get("Error", {}).get("Message", "ClientError")
                super().__init__(msg)

        botocore_config_mod.Config = FakeConfig
        botocore_exc_mod.ConnectTimeoutError = FakeConnectTimeoutError
        botocore_exc_mod.ReadTimeoutError = FakeReadTimeoutError
        botocore_exc_mod.EndpointConnectionError = FakeEndpointConnectionError
        botocore_exc_mod.ProxyConnectionError = FakeProxyConnectionError
        botocore_exc_mod.SSLError = FakeSSLError
        botocore_exc_mod.ClientError = FakeClientError

        boto3_mod = types.ModuleType("boto3")
        boto3_mod.client = MagicMock()

        for name, mod in [
            ("botocore", botocore_mod),
            ("botocore.config", botocore_config_mod),
            ("botocore.exceptions", botocore_exc_mod),
            ("boto3", boto3_mod),
        ]:
            if name not in sys.modules:
                sys.modules[name] = mod
                created.append(name)

    try:
        import pydantic  # noqa: F401
    except ImportError:
        if "app.core.config" not in sys.modules:
            cfg_mod = types.ModuleType("app.core.config")

            class StubSettings:
                pass

            cfg_mod.Settings = StubSettings
            sys.modules["app.core.config"] = cfg_mod
            created.append("app.core.config")

    return created


def _make_settings(**overrides):
    defaults = dict(
        s3_endpoint_url="https://s3zjqs.ruiinsurance.com",
        s3_access_key_id="ak_test",
        s3_secret_access_key="sk_test",
        s3_bucket="dispatchdiffservice",
        s3_region="cn-east-1",
        s3_prefix="ppf/",
        s3_force_path_style=True,
        s3_connect_timeout_seconds=8.5,
        s3_read_timeout_seconds=22.0,
        s3_max_attempts=2,
        s3_max_pool_connections=12,
        s3_verify_ssl=True,
        s3_ca_bundle="/etc/ssl/certs/custom-ca.pem",
        s3_bypass_proxy=True,
    )
    defaults.update(overrides)
    return types.SimpleNamespace(**defaults)


class TestS3TransportAndDiagnostics(unittest.TestCase):
    def setUp(self):
        self._injected = _ensure_fake_runtime_modules()
        import app.services.s3_client as s3_client_mod

        self.s3_mod = importlib.reload(s3_client_mod)

    def tearDown(self):
        if self._injected:
            for name in reversed(self._injected):
                sys.modules.pop(name, None)

    def test_boto_s3_storage_applies_bounded_timeouts_retries_ssl_and_proxy_bypass(self):
        import boto3

        captured = {}

        def fake_client(*args, **kwargs):
            captured["service"] = args[0] if args else kwargs.get("service_name")
            captured["kwargs"] = kwargs
            mock_cli = MagicMock()
            mock_cli.list_objects_v2.return_value = {"Contents": [], "IsTruncated": False}
            return mock_cli

        boto3.client = fake_client

        storage = self.s3_mod.BotoS3Storage(_make_settings())
        cli = storage._get_client()
        self.assertIsNotNone(cli)
        self.assertEqual(captured["service"], "s3")
        kwargs = captured["kwargs"]
        self.assertEqual(kwargs["endpoint_url"], "https://s3zjqs.ruiinsurance.com")
        self.assertEqual(kwargs["verify"], "/etc/ssl/certs/custom-ca.pem")
        cfg = kwargs["config"]
        self.assertEqual(cfg.connect_timeout, 8.5)
        self.assertEqual(cfg.read_timeout, 22.0)
        self.assertEqual(cfg.retries, {"max_attempts": 2, "mode": "standard"})
        self.assertEqual(cfg.max_pool_connections, 12)
        self.assertEqual(cfg.s3, {"addressing_style": "path"})
        self.assertEqual(cfg.proxies, {"http": None, "https": None})

    def test_classify_screenshot_connect_timeout_error(self):
        screenshot_msg = (
            'Connect timeout on endpoint URL: '
            '"https://s3zjqs.ruiinsurance.com/dispatchdiffservice'
            '?list-type=2&prefix=ppf%2Fnew%2F12%2F08%2F&encoding-type=url"'
        )
        err = RuntimeError(screenshot_msg)
        code, summary, is_conn = self.s3_mod.classify_s3_error(
            err,
            endpoint="https://s3zjqs.ruiinsurance.com",
            bucket="dispatchdiffservice",
        )
        self.assertEqual(code, "S3_CONNECT_TIMEOUT")
        self.assertTrue(is_conn)
        self.assertTrue(self.s3_mod.is_s3_connectivity_error(err))
        self.assertIn("s3zjqs.ruiinsurance.com", summary)
        self.assertIn("ppf%2Fnew%2F12%2F08%2F", summary)

    def test_classify_other_s3_error_categories(self):
        cases = [
            (RuntimeError("Read timeout on endpoint URL: https://s3.example"), "S3_READ_TIMEOUT", True),
            (RuntimeError("ProxyConnectionError: cannot connect to proxy"), "S3_PROXY_ERROR", True),
            (RuntimeError("SSL validation failed: certificate verify failed"), "S3_SSL_ERROR", True),
            (RuntimeError("Could not connect to the endpoint URL: https://s3.example"), "S3_ENDPOINT_UNREACHABLE", True),
            (RuntimeError("AccessDenied: Access Denied"), "S3_AUTH_ERROR", False),
            (RuntimeError("NoSuchBucket: The specified bucket does not exist"), "S3_BUCKET_NOT_FOUND", False),
        ]
        for exc, expected_code, expected_conn in cases:
            code, _summary, is_conn = self.s3_mod.classify_s3_error(exc)
            self.assertEqual(code, expected_code, f"Failed for {exc}")
            self.assertEqual(is_conn, expected_conn, f"Failed connectivity flag for {exc}")

    def test_test_connection_reports_ok_and_timeout_structured_diagnostics(self):
        import boto3

        mock_cli = MagicMock()
        mock_cli.list_objects_v2.return_value = {"Contents": [], "IsTruncated": False}
        boto3.client = lambda *_a, **_kw: mock_cli

        storage = self.s3_mod.BotoS3Storage(
            _make_settings(s3_connect_timeout_seconds=5.0, s3_max_attempts=2)
        )
        ok_probe = storage.test_connection("ppf/new/12/08/")
        self.assertTrue(ok_probe["ok"])
        self.assertEqual(ok_probe["bucket"], "dispatchdiffservice")
        self.assertEqual(ok_probe["connectTimeoutSeconds"], 5.0)
        self.assertEqual(ok_probe["maxAttempts"], 2)

        mock_cli.list_objects_v2.side_effect = RuntimeError(
            'Connect timeout on endpoint URL: "https://s3zjqs.ruiinsurance.com/dispatchdiffservice?list-type=2&prefix=ppf%2Fnew%2F12%2F08%2F"'
        )
        fail_probe = storage.test_connection("ppf/new/12/08/")
        self.assertFalse(fail_probe["ok"])
        self.assertEqual(fail_probe["errorCode"], "S3_CONNECT_TIMEOUT")
        self.assertIn("s3zjqs.ruiinsurance.com", fail_probe["error"])


class TestS3LayoutHelpers(unittest.TestCase):
    def test_qingcloud_dated_pdf_key_and_object_identity(self):
        from app.services import s3_layout

        parsed = s3_layout.parse_qingcloud_dated_pdf_key(
            "ppf/new/12/08/POL20261208001.pdf",
            root="ppf/new/",
            default_yyyy="2026",
            default_mm="12",
            default_dd="08",
        )
        self.assertIsNotNone(parsed)
        self.assertEqual(parsed.policy_no, "POL20261208001")
        self.assertEqual((parsed.yyyy, parsed.mm, parsed.dd), ("2026", "12", "08"))

        id1 = s3_layout.compute_qingcloud_object_identity(
            bucket="dispatchdiffservice",
            object_key="ppf/new/12/08/POL1.pdf",
            etag='"etag123"',
            file_size=4096,
        )
        id2 = s3_layout.compute_qingcloud_object_identity(
            bucket="dispatchdiffservice",
            object_key="ppf/new/12/08/POL1.pdf",
            etag="etag123",
            file_size=4096,
        )
        id3 = s3_layout.compute_qingcloud_object_identity(
            bucket="dispatchdiffservice",
            object_key="ppf/new/12/08/POL1.pdf",
            etag="etag999",
            file_size=4096,
        )
        self.assertEqual(id1, id2)
        self.assertNotEqual(id1, id3)


class TestBackendBatchContractAudit(unittest.TestCase):
    """Static AST & contract checks verifying all audited wiring invariants across backend modules."""

    def _parse(self, rel_path: str) -> ast.Module:
        source = (BACKEND_ROOT / rel_path).read_text(encoding="utf-8")
        return ast.parse(source, filename=rel_path)

    def _get_func_args(self, tree: ast.Module, func_name: str) -> set[str]:
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == func_name:
                names = {a.arg for a in node.args.args}
                names.update(a.arg for a in node.args.kwonlyargs)
                return names
        self.fail(f"Function {func_name} not found")

    def test_run_batch_and_resume_accept_pub_email_provider(self):
        runner_ast = self._parse("app/services/batch_runner.py")
        run_args = self._get_func_args(runner_ast, "run_batch")
        resume_args = self._get_func_args(runner_ast, "resume_batch_job")
        self.assertIn("pub_email_provider", run_args)
        self.assertIn("pub_email_provider", resume_args)

    def test_recover_interrupted_jobs_accepts_settings_and_main_passes_it(self):
        audit_ast = self._parse("app/services/batch_audit.py")
        recover_args = self._get_func_args(audit_ast, "recover_interrupted_jobs")
        self.assertIn("settings", recover_args)

        main_src = (BACKEND_ROOT / "app/main.py").read_text(encoding="utf-8")
        self.assertIn("recover_interrupted_jobs", main_src)
        self.assertIn("settings=resolved", main_src)

    def test_batch_api_exposes_downloads_and_passes_interval_minutes(self):
        batch_api_src = (BACKEND_ROOT / "app/api/v1/batch.py").read_text(encoding="utf-8")
        self.assertIn('"/downloads"', batch_api_src)
        self.assertIn("interval_minutes=", batch_api_src)
        self.assertIn("get_pub_email_provider", batch_api_src)
        self.assertIn("qingcloudObjectIdentity", batch_api_src)
        self.assertIn("s3ConnectTimeoutSeconds", batch_api_src)

    def test_config_declares_all_s3_transport_settings(self):
        cfg_src = (BACKEND_ROOT / "app/core/config.py").read_text(encoding="utf-8")
        for field_name in [
            "s3_connect_timeout_seconds",
            "s3_read_timeout_seconds",
            "s3_max_attempts",
            "s3_max_pool_connections",
            "s3_verify_ssl",
            "s3_ca_bundle",
            "s3_bypass_proxy",
        ]:
            self.assertIn(field_name, cfg_src, f"Missing setting {field_name} in config.py")

    def test_pipeline_supports_mysql_url_and_skips_cascading_s3_error_upload(self):
        pipe_src = (BACKEND_ROOT / "app/services/batch_pipeline.py").read_text(encoding="utf-8")
        self.assertIn("MYSQL_URL", pipe_src)
        self.assertIn("_upsert_qingcloud_download_record", pipe_src)
        self.assertIn("is_s3_connectivity_error", pipe_src)

    def test_runner_supports_zero_item_resume_and_heartbeat_during_slot_wait(self):
        runner_src = (BACKEND_ROOT / "app/services/batch_runner.py").read_text(encoding="utf-8")
        self.assertIn("_scan_and_execute_job", runner_src)
        self.assertIn("_run_qingcloud_mysql_scan", runner_src)
        self.assertIn("_touch_heartbeat", runner_src)
        self.assertIn("_normalize_prefix", runner_src)


if __name__ == "__main__":
    unittest.main()
