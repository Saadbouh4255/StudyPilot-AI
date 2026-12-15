"""Persistent storage for queued course source files (PDF/image uploads).

Local development keeps files under UPLOAD_DIR exactly as before. In
production (Supabase configured) the bytes live in a private Supabase
Storage bucket so a queued course survives Render restarts/sleep; the
``source_pdf_path`` DB field then holds ``supabase:<bucket>/<name>``.
Workers materialize remote files to a temp path for pypdf, which needs
a real filesystem path. Service-role key is backend-only (settings).
"""
import logging
import os
import tempfile
import uuid

import requests
from django.conf import settings

log = logging.getLogger(__name__)
REMOTE_PREFIX = "supabase:"


def remote_enabled():
    return bool(
        getattr(settings, "SUPABASE_STORAGE_ENABLED", False)
        and getattr(settings, "SUPABASE_URL", "")
        and getattr(settings, "SUPABASE_SERVICE_ROLE_KEY", "")
        and getattr(settings, "SUPABASE_STORAGE_BUCKET", "")
    )


def is_remote(ref):
    return bool(ref) and str(ref).startswith(REMOTE_PREFIX)


def _parse_remote(ref):
    rest = str(ref)[len(REMOTE_PREFIX):]
    bucket, _, name = rest.partition("/")
    return bucket, name


def _headers():
    key = settings.SUPABASE_SERVICE_ROLE_KEY
    return {"apikey": key, "Authorization": f"Bearer {key}"}


def store_source(data, ext):
    """Store upload bytes; return the reference for source_pdf_path."""
    name = f"{uuid.uuid4()}{ext}"
    if remote_enabled():
        bucket = settings.SUPABASE_STORAGE_BUCKET
        url = f"{settings.SUPABASE_URL.rstrip('/')}/storage/v1/object/{bucket}/{name}"
        resp = requests.post(
            url, data=data,
            headers={**_headers(), "Content-Type": "application/octet-stream",
                     "x-upsert": "false"},
            timeout=120,
        )
        resp.raise_for_status()
        return f"{REMOTE_PREFIX}{bucket}/{name}"
    upload_dir = settings.UPLOAD_DIR
    os.makedirs(upload_dir, exist_ok=True)
    path = os.path.join(upload_dir, name)
    with open(path, "wb") as fh:
        fh.write(data)
    return path


def read_source_bytes(ref):
    if is_remote(ref):
        bucket, name = _parse_remote(ref)
        url = f"{settings.SUPABASE_URL.rstrip('/')}/storage/v1/object/{bucket}/{name}"
        resp = requests.get(url, headers=_headers(), timeout=120)
        resp.raise_for_status()
        return resp.content
    with open(ref, "rb") as fh:
        return fh.read()


def materialize(ref):
    """Return (local_path, cleanup). Local refs are used in place."""
    if not is_remote(ref):
        return ref, lambda: None
    _, name = _parse_remote(ref)
    suffix = os.path.splitext(name)[1] or ".pdf"
    fd, path = tempfile.mkstemp(suffix=suffix, prefix="studypilot-src-")
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(read_source_bytes(ref))
    except Exception:
        try:
            os.unlink(path)
        except OSError:
            pass
        raise

    def cleanup():
        try:
            os.unlink(path)
        except OSError:
            pass

    return path, cleanup


def delete_source(ref):
    if not ref:
        return
    if is_remote(ref):
        if not remote_enabled():
            log.warning("Remote source delete skipped: storage not configured")
            return
        bucket, name = _parse_remote(ref)
        url = f"{settings.SUPABASE_URL.rstrip('/')}/storage/v1/object/{bucket}/{name}"
        try:
            requests.delete(url, headers=_headers(), timeout=60)
        except Exception:
            log.exception("Failed to delete remote source object")
        return
    try:
        os.unlink(ref)
    except OSError:
        pass
