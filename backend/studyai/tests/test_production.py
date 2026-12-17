"""Production-config regression tests (no network, no real providers).

Covers: DATABASE_URL parsing (Postgres/Supabase), local-vs-Supabase
source storage roundtrip (mocked HTTP), and that the local path stays
the default when Supabase storage is not configured.
"""
import os
import tempfile
from unittest import mock

from django.test import Client, SimpleTestCase, override_settings

from config.settings import parse_database_url
from studyai import source_storage


class SlashlessRouteTests(SimpleTestCase):
    """Vercel trailingSlash:false makes proxied requests slashless."""

    def test_health_ping_no_auth_no_cache(self):
        # Keep-alive contract: external monitors + the frontend connecting
        # probe rely on it staying free of auth/DB work and caching.
        client = Client()
        for url in ("/api/health/", "/api/health"):
            resp = client.get(url)
            self.assertEqual(resp.status_code, 200, url)
            self.assertEqual(resp.json(), {"status": "ok"})
            self.assertIn("no-store", resp.headers.get("Cache-Control", ""))
        # UptimeRobot rechecks with HEAD: must also be 200, not 405.
        self.assertEqual(client.head("/api/health/").status_code, 200)

    def test_worker_recycles_between_jobs_to_bound_memory(self):
        # Regression (2026-12-17 Render OOM at 512Mi): the long-lived
        # worker process (shared container with gunicorn) accumulated
        # arenas/caches until the cgroup killed the instance. It must
        # exit between jobs (supervisor restarts it; checkpoints in DB
        # make the restart lossless) by job count or RSS.
        from studyai.management.commands.process_ai_jobs import (
            _RECYCLE_AFTER_JOBS, _RECYCLE_RSS_MB, _should_recycle,
        )

        self.assertFalse(_should_recycle(0, 100))
        self.assertFalse(_should_recycle(_RECYCLE_AFTER_JOBS - 1, 100))
        self.assertTrue(_should_recycle(_RECYCLE_AFTER_JOBS, 100))
        self.assertTrue(_should_recycle(1, _RECYCLE_RSS_MB + 1))
        self.assertLess(_RECYCLE_RSS_MB, 512)

    def test_status_and_me_without_trailing_slash(self):
        client = Client()
        self.assertEqual(client.get("/api/status").status_code, 200)
        self.assertEqual(client.get("/api/auth/me").status_code, 200)
        self.assertEqual(client.get("/api/status/").status_code, 200)


class DatabaseUrlParsingTests(SimpleTestCase):
    def test_postgres_url_parses_with_ssl(self):
        cfg = parse_database_url(
            "postgresql://postgres.abcdefgh:secret@aws-1-eu-west-1.pooler.supabase.com:5432/postgres")
        self.assertEqual(cfg["ENGINE"], "django.db.backends.postgresql")
        self.assertEqual(cfg["USER"], "postgres.abcdefgh")
        self.assertEqual(cfg["HOST"], "aws-1-eu-west-1.pooler.supabase.com")
        self.assertEqual(cfg["PORT"], "5432")
        self.assertEqual(cfg["NAME"], "postgres")
        self.assertEqual(cfg["OPTIONS"]["sslmode"], "require")

    def test_non_postgres_url_rejected(self):
        with self.assertRaises(ValueError):
            parse_database_url("sqlite:///db.sqlite3")


class LocalSourceStorageTests(SimpleTestCase):
    def test_local_roundtrip_when_supabase_unconfigured(self):
        with tempfile.TemporaryDirectory() as tmp:
            with override_settings(UPLOAD_DIR=tmp, SUPABASE_URL="",
                                   SUPABASE_SERVICE_ROLE_KEY=""):
                self.assertFalse(source_storage.remote_enabled())
                ref = source_storage.store_source(b"%PDF-fake", ".pdf")
                self.assertTrue(os.path.isfile(ref))
                self.assertEqual(source_storage.read_source_bytes(ref), b"%PDF-fake")
                path, cleanup = source_storage.materialize(ref)
                self.assertEqual(path, ref)
                cleanup()
                source_storage.delete_source(ref)
                self.assertFalse(os.path.exists(ref))


class RemoteSourceStorageTests(SimpleTestCase):
    @override_settings(SUPABASE_URL="https://proj.supabase.co",
                       SUPABASE_SERVICE_ROLE_KEY="test-service-key",
                       SUPABASE_STORAGE_BUCKET="course-uploads",
                       SUPABASE_STORAGE_ENABLED=True)
    def test_remote_store_materialize_delete_mocked(self):
        stored = {}

        def fake_post(url, data=None, headers=None, timeout=None):
            stored["url"] = url
            stored["data"] = data
            resp = mock.Mock(status_code=200)
            resp.raise_for_status = lambda: None
            return resp

        def fake_get(url, headers=None, timeout=None):
            resp = mock.Mock(status_code=200, content=b"%PDF-remote")
            resp.raise_for_status = lambda: None
            return resp

        with mock.patch.object(source_storage.requests, "post", fake_post):
            ref = source_storage.store_source(b"%PDF-remote", ".pdf")
        self.assertTrue(source_storage.is_remote(ref))
        self.assertTrue(stored["url"].startswith(
            "https://proj.supabase.co/storage/v1/object/course-uploads/"))
        self.assertEqual(stored["data"], b"%PDF-remote")

        with mock.patch.object(source_storage.requests, "get", fake_get):
            self.assertEqual(source_storage.read_source_bytes(ref), b"%PDF-remote")
            path, cleanup = source_storage.materialize(ref)
            try:
                with open(path, "rb") as fh:
                    self.assertEqual(fh.read(), b"%PDF-remote")
            finally:
                cleanup()
            self.assertFalse(os.path.exists(path))

        deleted = {}
        with mock.patch.object(source_storage.requests, "delete",
                               lambda url, headers=None, timeout=None: deleted.update(url=url)):
            source_storage.delete_source(ref)
        self.assertIn("/storage/v1/object/course-uploads/", deleted["url"])
