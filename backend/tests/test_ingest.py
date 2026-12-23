"""Ingestion boundary tests for streamed uploads and stable refusals."""
import asyncio
from concurrent.futures import ThreadPoolExecutor
from threading import Event, Lock
from types import SimpleNamespace

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from app.db.database import get_db
from app.middleware.upload_body_limit import UploadBodyLimitMiddleware
from app.routers import ingest
from app.routers.auth import get_current_user
from app.routers.rate_limit import (
    acquire_account_lease,
    get_concurrency_limiter,
    get_rate_limiter,
)
from app.services.documents import DocumentService, UploadTooLargeError
from app.services.rate_limit import ConcurrencyLimiter, SlidingWindowRateLimiter
from app.utils.network import UnsafeURLError


class OversizedPDFStream:
    """A 50 MiB+ stream that fails the test if production requests all bytes."""

    def __init__(self, size):
        """Initialize the synthetic stream.

        Args:
            size: Total number of bytes exposed by the stream.
        """
        self.remaining = size
        self.read_sizes = []

    def read(self, size=-1):
        """Return at most one requested block without allocating the full file.

        Args:
            size: Maximum bytes requested by production.

        Returns:
            The next synthetic bytes, or an empty block at EOF.
        """
        assert size == 1024 * 1024, "PDF uploads must be read in 1 MiB blocks"
        self.read_sizes.append(size)
        if not self.remaining:
            return b""
        block_size = min(size, self.remaining)
        self.remaining -= block_size
        return b"x" * block_size


def test_document_service_passes_its_pdf_adapter_to_url_downloads():
    pdf_adapter = object()
    service = DocumentService(
        chunking_service=object(),
        embedding_service=object(),
        pdf_adapter=pdf_adapter,
    )

    assert service.url_adapter.pdf_adapter is pdf_adapter


def test_oversized_pdf_stops_streaming_and_removes_the_partial_file(tmp_path, monkeypatch):
    """A 50 MiB+ body is rejected without one unbounded in-memory read."""
    stream = OversizedPDFStream(50 * 1024 * 1024 + 1)
    service = DocumentService(chunking_service=object(), embedding_service=object())
    monkeypatch.setattr("app.services.documents.UPLOAD_DIR", tmp_path)

    with pytest.raises(UploadTooLargeError):
        asyncio.run(service.process_pdf_upload(
            db=object(),
            project_id="project",
            user_id="user",
            file=stream,
            filename="large.pdf",
        ))

    assert len(stream.read_sizes) == 51
    assert list(tmp_path.iterdir()) == []


def test_upload_route_returns_413_before_calling_the_document_service(monkeypatch):
    """An oversized declared/body upload gets a stable resource-limit status."""
    app = FastAPI()
    app.include_router(ingest.router, prefix="/api")
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id="user")
    app.dependency_overrides[get_db] = lambda: object()
    app.dependency_overrides[get_rate_limiter] = lambda: SlidingWindowRateLimiter(
        enabled=False
    )
    app.dependency_overrides[get_concurrency_limiter] = lambda: ConcurrencyLimiter()
    monkeypatch.setattr(ingest, "require_project", lambda *args, **kwargs: object())
    monkeypatch.setattr(ingest.settings, "max_file_size_mb", 0)

    class MustNotRun:
        async def process_pdf_upload(self, **kwargs):
            raise AssertionError("oversized upload reached document processing")

    app.dependency_overrides[ingest.get_document_service] = MustNotRun

    response = TestClient(app).post(
        "/api/projects/project/upload",
        files={"file": ("large.pdf", b"x", "application/pdf")},
    )

    assert response.status_code == 413


def test_upload_config_reports_effective_runtime_limits(monkeypatch):
    """The client sees only formats that the current backend accepts."""
    app = FastAPI()
    app.include_router(ingest.router, prefix="/api")
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id="user")
    monkeypatch.setattr(ingest.settings, "allowed_file_types", "PDF, .txt, docx, exe")
    monkeypatch.setattr(ingest.settings, "max_file_size_mb", 23)
    monkeypatch.setattr(ingest.settings, "chunk_size", 512)
    monkeypatch.setattr(ingest.settings, "chunk_overlap", 50)
    monkeypatch.setattr(ingest.settings, "max_chunks_per_doc", 1000)
    monkeypatch.setattr(ingest.settings, "search_provider", "none")

    response = TestClient(app).get("/api/upload-config")

    assert response.status_code == 200
    assert response.json() == {
        "allowed_file_types": ["docx", "pdf", "txt"],
        "max_file_size_mb": 23,
        "max_text_characters": 462000,
        "search_enabled": False,
    }


def test_upload_config_exposes_search_capability_without_provider_secrets(monkeypatch):
    monkeypatch.setattr(ingest.settings, "search_provider", "brave")
    monkeypatch.setattr(ingest.settings, "brave_search_api_key", "private-key")

    config = ingest.get_upload_config().model_dump()

    assert config["search_enabled"] is True
    assert "brave_search_api_key" not in config
    assert "private-key" not in str(config)


def test_discover_returns_only_results_not_already_in_the_project(monkeypatch):
    from app.routers.ingest import get_web_search_service
    from app.services.projects import ProjectService

    app = FastAPI()
    app.include_router(ingest.router, prefix="/api")
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id="user")
    app.dependency_overrides[get_db] = lambda: object()
    monkeypatch.setattr(ingest, "require_project", lambda *args, **kwargs: object())
    monkeypatch.setattr(
        ProjectService,
        "project_document_query",
        lambda *_args: SimpleNamespace(all=lambda: [
            SimpleNamespace(source_type="url", source_url="https://example.com/already"),
        ]),
    )

    class SearchService:
        enabled = True

        def search(self, query, count):
            assert query == "topic"
            assert count == 10
            return [
                {"title": "Already added", "url": "https://EXAMPLE.com/already#top", "snippet": ""},
                {"title": "New", "url": "https://example.com/new", "snippet": "Useful"},
            ]

    app.dependency_overrides[get_web_search_service] = SearchService

    response = TestClient(app).post("/api/projects/project/discover", json={"query": "topic"})

    assert response.status_code == 200
    assert response.json() == {"results": [
        {"title": "New", "url": "https://example.com/new", "snippet": "Useful"},
    ]}


def test_discover_is_hidden_when_no_provider_is_configured(monkeypatch):
    from app.routers.ingest import get_web_search_service

    app = FastAPI()
    app.include_router(ingest.router, prefix="/api")
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id="user")
    app.dependency_overrides[get_db] = lambda: object()
    monkeypatch.setattr(ingest, "require_project", lambda *args, **kwargs: object())
    monkeypatch.setattr(ingest.settings, "search_provider", "none")

    class DisabledSearchService:
        enabled = False

        def search(self, *_args):
            raise AssertionError("disabled discovery called the provider")

    app.dependency_overrides[get_web_search_service] = DisabledSearchService

    response = TestClient(app).post("/api/projects/project/discover", json={"query": "topic"})

    assert response.status_code == 404


@pytest.mark.parametrize("payload", [
    {"query": " "},
    {"query": "topic", "count": 0},
    {"query": "topic", "count": 21},
])
def test_discover_rejects_blank_queries_and_out_of_range_counts(payload):
    app = FastAPI()
    app.include_router(ingest.router, prefix="/api")
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id="user")

    response = TestClient(app).post("/api/projects/project/discover", json=payload)

    assert response.status_code == 422


def test_discover_hides_provider_errors(monkeypatch):
    from app.routers.ingest import get_web_search_service
    import requests

    app = FastAPI()
    app.include_router(ingest.router, prefix="/api")
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id="user")
    app.dependency_overrides[get_db] = lambda: object()
    monkeypatch.setattr(ingest, "require_project", lambda *args, **kwargs: object())

    class FailedSearchService:
        enabled = True

        def search(self, *_args):
            raise requests.Timeout("private provider detail")

    app.dependency_overrides[get_web_search_service] = FailedSearchService

    response = TestClient(app).post("/api/projects/project/discover", json={"query": "topic"})

    assert response.status_code == 502
    assert "private provider detail" not in response.text


def test_upload_config_ignores_overlap_that_cannot_fit_a_next_chunk(monkeypatch):
    monkeypatch.setattr(ingest.settings, "chunk_size", 512)
    monkeypatch.setattr(ingest.settings, "chunk_overlap", 512)
    monkeypatch.setattr(ingest.settings, "max_chunks_per_doc", 1000)

    assert ingest.get_upload_config().max_text_characters == 512000


def test_upload_route_rejects_oversized_content_length_before_service(monkeypatch):
    """A declared oversized request is refused before its file is copied."""
    app = FastAPI()
    app.include_router(ingest.router, prefix="/api")
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id="user")
    app.dependency_overrides[get_db] = lambda: object()
    app.dependency_overrides[get_rate_limiter] = lambda: SlidingWindowRateLimiter(
        enabled=False
    )
    app.dependency_overrides[get_concurrency_limiter] = lambda: ConcurrencyLimiter()
    monkeypatch.setattr(ingest, "require_project", lambda *args, **kwargs: object())
    monkeypatch.setattr(ingest.settings, "max_file_size_mb", 1)

    class MustNotRun:
        async def process_pdf_upload(self, **kwargs):
            raise AssertionError("declared oversized upload reached the service")

    app.dependency_overrides[ingest.get_document_service] = MustNotRun

    response = TestClient(app).post(
        "/api/projects/project/upload",
        headers={"Content-Length": str(2 * 1024 * 1024 + 1)},
        files={"file": ("declared-large.pdf", b"x", "application/pdf")},
    )

    assert response.status_code == 413


def test_route_allows_declared_multipart_envelope_above_exact_file_cap(monkeypatch):
    """Multipart framing room is allowed while the service caps file bytes."""
    app = FastAPI()
    app.include_router(ingest.router, prefix="/api")
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id="user")
    app.dependency_overrides[get_db] = lambda: object()
    monkeypatch.setattr(ingest, "require_project", lambda *args, **kwargs: object())
    monkeypatch.setattr(ingest.settings, "max_file_size_mb", 1)

    class AcceptingService:
        async def process_pdf_upload(self, operation_lease, **kwargs):
            operation_lease.release()
            return SimpleNamespace(id="document", status="queued")

    app.dependency_overrides[ingest.get_document_service] = AcceptingService
    response = TestClient(app).post(
        "/api/projects/project/upload",
        headers={"Content-Length": str(1024 * 1024 + 512)},
        files={"file": ("within-limit.pdf", b"x", "application/pdf")},
    )

    assert response.status_code == 200


def test_upload_route_queues_supported_text_files_as_file_jobs(monkeypatch):
    """Configured non-PDF types use the durable file ingestion path."""
    app = FastAPI()
    app.include_router(ingest.router, prefix="/api")
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id="user")
    app.dependency_overrides[get_db] = lambda: object()
    monkeypatch.setattr(ingest, "require_project", lambda *args, **kwargs: object())
    monkeypatch.setattr(
        ingest.settings,
        "allowed_file_types",
        "pdf,txt,md,docx,pptx,xlsx,epub",
    )
    calls = []

    class AcceptingService:
        async def process_file_upload(self, **kwargs):
            calls.append(kwargs)
            kwargs["operation_lease"].release()
            return SimpleNamespace(id="document", status="queued")

    app.dependency_overrides[ingest.get_document_service] = AcceptingService
    response = TestClient(app).post(
        "/api/projects/project/upload",
        files={"file": ("notes.txt", b"local notes", "text/plain")},
    )

    assert response.status_code == 200
    assert calls[0]["filename"] == "notes.txt"
    assert calls[0]["file_extension"] == ".txt"


def test_upload_route_queues_supported_audio_files_as_file_jobs(monkeypatch):
    """Configured audio files enter the same durable file-job route."""
    app = FastAPI()
    app.include_router(ingest.router, prefix="/api")
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id="user")
    app.dependency_overrides[get_db] = lambda: object()
    monkeypatch.setattr(ingest, "require_project", lambda *args, **kwargs: object())
    monkeypatch.setattr(
        ingest.settings,
        "allowed_file_types",
        "pdf,txt,md,docx,pptx,xlsx,epub,png,jpg,jpeg,webp,mp3,m4a,wav,ogg,webm,flac",
    )
    calls = []

    class AcceptingService:
        async def process_file_upload(self, **kwargs):
            calls.append(kwargs)
            kwargs["operation_lease"].release()
            return SimpleNamespace(id="document", status="queued")

    app.dependency_overrides[ingest.get_document_service] = AcceptingService
    response = TestClient(app).post(
        "/api/projects/project/upload",
        files={"file": ("lecture.mp3", b"audio", "audio/mpeg")},
    )

    assert response.status_code == 200
    assert calls[0]["filename"] == "lecture.mp3"
    assert calls[0]["file_extension"] == ".mp3"


def test_upload_route_queues_supported_image_files_as_file_jobs(monkeypatch):
    """Configured raster images use the same durable file ingestion path."""
    app = FastAPI()
    app.include_router(ingest.router, prefix="/api")
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id="user")
    app.dependency_overrides[get_db] = lambda: object()
    app.dependency_overrides[get_rate_limiter] = lambda: SlidingWindowRateLimiter(
        enabled=False
    )
    app.dependency_overrides[get_concurrency_limiter] = lambda: ConcurrencyLimiter()
    monkeypatch.setattr(ingest, "require_project", lambda *args, **kwargs: object())
    monkeypatch.setattr(
        ingest.settings,
        "allowed_file_types",
        "pdf,txt,md,docx,pptx,xlsx,epub,png,jpg,jpeg,webp",
    )
    calls = []

    class AcceptingService:
        async def process_file_upload(self, **kwargs):
            calls.append(kwargs)
            kwargs["operation_lease"].release()
            return SimpleNamespace(id="document", status="queued")

    app.dependency_overrides[ingest.get_document_service] = AcceptingService
    response = TestClient(app).post(
        "/api/projects/project/upload",
        files={"file": ("scan.png", b"image bytes", "image/png")},
    )

    assert response.status_code == 200
    assert calls[0]["filename"] == "scan.png"
    assert calls[0]["file_extension"] == ".png"


def test_invalid_image_content_has_a_stable_400_response(monkeypatch):
    """An image decoder refusal is returned as a client error."""
    from app.services.documents import InvalidUploadFileError

    app = FastAPI()
    app.include_router(ingest.router, prefix="/api")
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id="user")
    app.dependency_overrides[get_db] = lambda: object()
    app.dependency_overrides[get_rate_limiter] = lambda: SlidingWindowRateLimiter(
        enabled=False
    )
    app.dependency_overrides[get_concurrency_limiter] = lambda: ConcurrencyLimiter()
    monkeypatch.setattr(ingest, "require_project", lambda *args, **kwargs: object())

    class RefusingService:
        async def process_file_upload(self, **kwargs):
            kwargs["operation_lease"].release()
            raise InvalidUploadFileError("The uploaded file is not a valid image")

    app.dependency_overrides[ingest.get_document_service] = RefusingService
    response = TestClient(app).post(
        "/api/projects/project/upload",
        files={"file": ("renamed.png", b"not an image", "image/png")},
    )

    assert response.status_code == 400
    assert "valid image" in response.json()["detail"]


def test_upload_route_refuses_extensions_outside_the_configured_allowlist(monkeypatch):
    """An unsupported extension is refused before a service or lease is used."""
    app = FastAPI()
    app.include_router(ingest.router, prefix="/api")
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id="user")
    app.dependency_overrides[get_db] = lambda: object()
    monkeypatch.setattr(ingest, "require_project", lambda *args, **kwargs: object())
    monkeypatch.setattr(ingest.settings, "allowed_file_types", "pdf,txt,md")

    class MustNotRun:
        async def process_pdf_upload(self, **kwargs):
            raise AssertionError("unsupported extension reached document service")

        async def process_file_upload(self, **kwargs):
            raise AssertionError("unsupported extension reached document service")

    app.dependency_overrides[ingest.get_document_service] = MustNotRun
    response = TestClient(app).post(
        "/api/projects/project/upload",
        files={"file": ("payload.exe", b"MZ", "application/octet-stream")},
    )

    assert response.status_code == 400
    assert "not supported" in response.json()["detail"]


def test_invalid_office_content_has_a_stable_400_response(monkeypatch):
    """A content validator refusal is returned as a client error."""
    from app.services.documents import InvalidUploadFileError

    app = FastAPI()
    app.include_router(ingest.router, prefix="/api")
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id="user")
    app.dependency_overrides[get_db] = lambda: object()
    app.dependency_overrides[get_rate_limiter] = lambda: SlidingWindowRateLimiter(
        enabled=False
    )
    app.dependency_overrides[get_concurrency_limiter] = lambda: ConcurrencyLimiter()
    monkeypatch.setattr(ingest, "require_project", lambda *args, **kwargs: object())

    class RefusingService:
        async def process_file_upload(self, **kwargs):
            kwargs["operation_lease"].release()
            raise InvalidUploadFileError("The DOCX file is not a valid Office document")

    app.dependency_overrides[ingest.get_document_service] = RefusingService
    response = TestClient(app).post(
        "/api/projects/project/upload",
        files={"file": ("renamed.docx", b"MZ", "application/octet-stream")},
    )

    assert response.status_code == 400
    assert "valid Office document" in response.json()["detail"]


def test_document_status_reports_transcribing_progress(monkeypatch):
    """The status endpoint treats active Whisper work as in progress."""
    app = FastAPI()
    app.include_router(ingest.router, prefix="/api")
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id="user")
    app.dependency_overrides[get_db] = lambda: object()
    monkeypatch.setattr(
        ingest,
        "require_document",
        lambda *args: SimpleNamespace(
            id="document",
            status="transcribing",
            meta_json={},
            error_message=None,
        ),
    )

    response = TestClient(app).get("/api/docs/document/status")

    assert response.status_code == 200
    assert response.json()["status"] == "transcribing"
    assert response.json()["progress"] == 0.5


def test_asgi_cap_rejects_actual_upload_before_auth_and_form_route(monkeypatch):
    """Actual multipart bytes are capped before auth, form parsing, and service."""
    auth_calls = []
    app = FastAPI()
    app.add_middleware(
        UploadBodyLimitMiddleware,
        max_file_size_bytes=8,
        multipart_overhead_bytes=64,
        configured_limit_mb=50,
        is_signed_in=lambda authorization: True,
    )
    app.include_router(ingest.router, prefix="/api")

    def authenticate():
        auth_calls.append(True)
        return SimpleNamespace(id="user")

    app.dependency_overrides[get_current_user] = authenticate
    app.dependency_overrides[get_db] = lambda: object()

    class MustNotRun:
        async def process_pdf_upload(self, **kwargs):
            raise AssertionError("ASGI-capped upload reached document service")

    app.dependency_overrides[ingest.get_document_service] = MustNotRun
    response = TestClient(app).post(
        "/api/projects/project/upload",
        files={"file": ("large.pdf", b"x" * 1024, "application/pdf")},
    )

    assert response.status_code == 413
    assert response.json()["detail"] == "File size exceeds maximum of 50MB"
    assert auth_calls == []


def test_url_upload_route_returns_400_for_a_fetch_boundary_refusal(monkeypatch):
    """SSRF and response caps have a stable client-visible status code."""
    app = FastAPI()
    app.include_router(ingest.router, prefix="/api")
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id="user")
    app.dependency_overrides[get_db] = lambda: object()
    app.dependency_overrides[get_rate_limiter] = lambda: SlidingWindowRateLimiter(
        enabled=False
    )
    app.dependency_overrides[get_concurrency_limiter] = lambda: ConcurrencyLimiter()
    monkeypatch.setattr(ingest, "require_project", lambda *args, **kwargs: object())

    class RefusingService:
        async def process_url(self, **kwargs):
            raise UnsafeURLError("URL destination must be globally routable")

    app.dependency_overrides[ingest.get_document_service] = RefusingService

    response = TestClient(app).post(
        "/api/projects/project/upload-url",
        json={"url": "http://127.0.0.1/admin"},
    )

    assert response.status_code == 400
    assert "globally routable" in response.json()["detail"]


def url_ingest_client(monkeypatch, service, request_limiter=None, concurrency=None):
    """Build a URL-ingestion client with external work isolated.

    Args:
        monkeypatch: Pytest monkeypatch fixture.
        service: Document service double used by the production route.
        request_limiter: Optional request-rate limiter.
        concurrency: Optional active-operation limiter.

    Returns:
        TestClient serving the real ingestion route.
    """
    app = FastAPI()
    app.include_router(ingest.router, prefix="/api")
    request_limiter = request_limiter or SlidingWindowRateLimiter(enabled=False)
    concurrency = concurrency or ConcurrencyLimiter(max_concurrent=2)
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id="user")
    app.dependency_overrides[get_db] = lambda: object()
    app.dependency_overrides[get_rate_limiter] = lambda: request_limiter
    app.dependency_overrides[get_concurrency_limiter] = lambda: concurrency
    monkeypatch.setattr(ingest, "require_project", lambda *args, **kwargs: object())
    app.dependency_overrides[ingest.get_document_service] = lambda: service
    return TestClient(app)


@pytest.mark.parametrize(
    "url",
    [
        "file:///etc/passwd",
        "http://localhost/admin",
        "http://127.0.0.1/admin",
        "http://0x7f000001/admin",
        "http://[::1]/admin",
    ],
)
def test_url_upload_rejects_local_destinations_before_enqueue(monkeypatch, url):
    """No-network URL refusals return 400 before a failed job is created."""
    class MustNotEnqueue:
        async def process_url(self, **kwargs):
            raise AssertionError("invalid URL reached the document service")

    response = url_ingest_client(monkeypatch, MustNotEnqueue()).post(
        "/api/projects/project/upload-url",
        json={"url": url},
    )

    assert response.status_code == 400


def test_eleventh_ingestion_for_one_account_returns_429(monkeypatch):
    """Document creation is limited to ten operations per account per minute."""
    class FastService:
        async def process_url(self, operation_lease, **kwargs):
            operation_lease.release()
            return SimpleNamespace(id="document", status="queued")

    client = url_ingest_client(
        monkeypatch,
        FastService(),
        request_limiter=SlidingWindowRateLimiter(),
    )

    responses = [
        client.post(
            "/api/projects/project/upload-url",
            json={"url": "https://example.com/%s" % index},
        )
        for index in range(11)
    ]

    assert [response.status_code for response in responses[:10]] == [200] * 10
    assert responses[-1].status_code == 429
    assert responses[-1].headers["Retry-After"] == "60"


def test_third_concurrent_ingestion_for_one_account_returns_429(monkeypatch):
    """A third active import cannot consume another worker slot."""
    started = Event()
    release = Event()
    lock = Lock()
    active = 0

    class BlockingService:
        async def process_url(self, operation_lease, **kwargs):
            nonlocal active
            with lock:
                active += 1
                if active == 2:
                    started.set()
            await asyncio.get_running_loop().run_in_executor(
                None, release.wait, 5
            )
            with lock:
                active -= 1
            operation_lease.release()
            return SimpleNamespace(id="document", status="queued")

    client = url_ingest_client(monkeypatch, BlockingService())
    path = "/api/projects/project/upload-url"
    with ThreadPoolExecutor(max_workers=2) as executor:
        first = executor.submit(client.post, path, json={"url": "https://example.com/1"})
        second = executor.submit(client.post, path, json={"url": "https://example.com/2"})
        assert started.wait(timeout=5), "two ingestion operations never became active"

        third = client.post(path, json={"url": "https://example.com/3"})
        release.set()

        assert first.result(timeout=5).status_code == 200
        assert second.result(timeout=5).status_code == 200

    assert third.status_code == 429
    assert third.headers["Retry-After"] == "1"


def test_waiting_for_a_slot_does_not_spend_the_import_allowance(monkeypatch):
    """A client retrying while both slots are busy must still have its ten
    imports a minute once a slot frees (#224)."""
    leases = []

    class DeferredService:
        async def process_url(self, operation_lease, **kwargs):
            leases.append(operation_lease)
            return SimpleNamespace(id="document", status="queued")

    client = url_ingest_client(
        monkeypatch,
        DeferredService(),
        request_limiter=SlidingWindowRateLimiter(),
    )
    path = "/api/projects/project/upload-url"

    def post(index):
        return client.post(path, json={"url": "https://example.com/%s" % index})

    assert [post(index).status_code for index in range(2)] == [200, 200]
    waiting = [post(index) for index in range(2, 14)]
    assert {response.status_code for response in waiting} == {429}
    assert {response.json()["detail"] for response in waiting} == {
        "Too many concurrent operations",
    }

    statuses = []
    for index in range(14, 23):
        for lease in leases:
            lease.release()
        statuses.append(post(index).status_code)

    # Two imports were spent before the wait, so eight remain in the minute.
    assert statuses == [200] * 8 + [429]


def test_a_rate_limited_ingestion_gives_its_slot_back(monkeypatch):
    """The slot is taken first now, so a refusal for rate must not keep it."""
    concurrency = ConcurrencyLimiter(max_concurrent=2)

    class FastService:
        async def process_url(self, operation_lease, **kwargs):
            operation_lease.release()
            return SimpleNamespace(id="document", status="queued")

    client = url_ingest_client(
        monkeypatch,
        FastService(),
        request_limiter=SlidingWindowRateLimiter(),
        concurrency=concurrency,
    )
    path = "/api/projects/project/upload-url"
    for index in range(10):
        client.post(path, json={"url": "https://example.com/%s" % index})

    refused = [
        client.post(path, json={"url": "https://example.com/x%s" % index})
        for index in range(3)
    ]

    assert {response.json()["detail"] for response in refused} == {"Too many requests"}
    concurrency.acquire("ingest:user").release()


def test_background_ingestion_keeps_its_slot_after_response(monkeypatch):
    """Queued extraction/indexing stays active after the upload response."""
    leases = []

    class DeferredService:
        async def process_url(self, operation_lease, **kwargs):
            leases.append(operation_lease)
            return SimpleNamespace(id="document", status="queued")

    client = url_ingest_client(monkeypatch, DeferredService())
    path = "/api/projects/project/upload-url"

    first = client.post(path, json={"url": "https://example.com/1"})
    second = client.post(path, json={"url": "https://example.com/2"})
    third = client.post(path, json={"url": "https://example.com/3"})

    assert first.status_code == second.status_code == 200
    assert third.status_code == 429
    assert len(leases) == 2

    for lease in leases:
        lease.release()


def test_disabled_controls_ignore_an_occupied_ingestion_slot(monkeypatch):
    """RATE_LIMIT_ENABLED=false bypasses both ingest abuse controls."""
    concurrency = ConcurrencyLimiter(max_concurrent=1)
    occupied = concurrency.acquire("ingest:user")

    class FastService:
        async def process_url(self, operation_lease, **kwargs):
            operation_lease.release()
            return SimpleNamespace(id="document", status="queued")

    monkeypatch.setattr(ingest.settings, "rate_limit_enabled", False)
    try:
        response = url_ingest_client(
            monkeypatch,
            FastService(),
            concurrency=concurrency,
        ).post(
            "/api/projects/project/upload-url",
            json={"url": "https://example.com"},
        )
    finally:
        occupied.release()

    assert response.status_code == 200


def test_asgi_cap_rejects_oversized_pasted_text_before_the_route():
    """A pasted-text JSON body is capped before it is parsed into memory."""
    auth_calls = []
    app = FastAPI()
    app.add_middleware(
        UploadBodyLimitMiddleware,
        max_file_size_bytes=8,
        multipart_overhead_bytes=64,
        configured_limit_mb=50,
        is_signed_in=lambda authorization: True,
    )
    app.include_router(ingest.router, prefix="/api")

    def authenticate():
        auth_calls.append(True)
        return SimpleNamespace(id="user")

    app.dependency_overrides[get_current_user] = authenticate
    app.dependency_overrides[get_db] = lambda: object()

    class MustNotRun:
        async def process_text(self, **kwargs):
            raise AssertionError("ASGI-capped text reached document service")

    app.dependency_overrides[ingest.get_document_service] = MustNotRun
    response = TestClient(app).post(
        "/api/projects/project/upload-text",
        json={"title": "Too long", "text": "x" * 1024},
    )

    assert response.status_code == 413
    assert auth_calls == []
