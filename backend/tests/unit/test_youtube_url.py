"""A YouTube import may only ever reach YouTube."""
import http.server
import threading

import pytest
from pydantic import ValidationError
from youtube_transcript_api._errors import TranscriptsDisabled

from app.adapters.youtube import YouTubeAdapter
from app.adapters.youtube_audio import YouTubeAudioTranscriber
from app.schemas import YouTubeUploadRequest
from app.services.youtube_playlist import expand_youtube_playlist
from app.utils.youtube import youtube_video_id

NOT_YOUTUBE = [
    "http://127.0.0.1:8000/admin?youtube.com/watch?v=abcdefghijk",
    "http://internal.example/?next=https://youtu.be/abcdefghijk",
    "https://youtube.com.internal.example/watch?v=abcdefghijk",
    "https://youtube.com@internal.example/watch?v=abcdefghijk",
    "file:///etc/passwd?youtube.com/watch?v=abcdefghijk",
    "javascript:alert(1)//youtube.com/watch?v=abcdefghijk",
    "https://www.youtube.com/watch",
    "https://www.youtube.com/watch?v=../../etc",
    "https://[youtube.com/watch?v=abcdefghijk",
]


@pytest.fixture
def private_server():
    """Serve loopback HTTP and record every request that reaches it."""
    requested = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            requested.append(self.path)
            self.send_response(404)
            self.end_headers()

        do_HEAD = do_GET

        def log_message(self, *args):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield "http://127.0.0.1:%d" % server.server_address[1], requested
    finally:
        server.shutdown()
        server.server_close()


class RecordingTranscriber:
    """Record the address handed to the audio fallback."""

    def __init__(self):
        self.calls = []

    def transcribe(self, url):
        self.calls.append(url)
        return {"text": "spoken"}


def captionless_adapter(monkeypatch, transcriber):
    """Build an adapter for which YouTube always answers "no captions"."""
    adapter = YouTubeAdapter(audio_transcriber=transcriber)

    def no_captions(video_id):
        raise TranscriptsDisabled(video_id)

    monkeypatch.setattr(adapter, "_list_transcripts", no_captions)
    return adapter


@pytest.mark.parametrize(
    "url",
    [
        "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
        "http://youtube.com/watch?feature=share&v=dQw4w9WgXcQ&t=10",
        "https://m.youtube.com/watch?v=dQw4w9WgXcQ#t=1",
        "https://music.youtube.com/watch?v=dQw4w9WgXcQ",
        "https://www.youtube.com/embed/dQw4w9WgXcQ?start=3",
        "https://youtu.be/dQw4w9WgXcQ?t=5",
        "https://WWW.YouTube.com/watch?v=dQw4w9WgXcQ",
        " youtube.com/watch?v=dQw4w9WgXcQ ",
        "youtu.be/dQw4w9WgXcQ",
    ],
)
def test_ordinary_video_addresses_are_understood(url):
    """Every form the importer accepted before keeps working."""
    assert youtube_video_id(url) == "dQw4w9WgXcQ"
    assert YouTubeUploadRequest(youtube_url=url)


@pytest.mark.parametrize("url", NOT_YOUTUBE)
def test_an_address_elsewhere_is_refused_at_the_api_boundary(url):
    """Mentioning YouTube somewhere in an address does not make it YouTube."""
    assert youtube_video_id(url) is None
    with pytest.raises(ValidationError):
        YouTubeUploadRequest(youtube_url=url)


@pytest.mark.parametrize("url", NOT_YOUTUBE)
def test_a_stored_address_elsewhere_never_reaches_the_downloader(monkeypatch, url):
    """Sources saved before the API check existed can still be re-synced."""
    transcriber = RecordingTranscriber()
    adapter = captionless_adapter(monkeypatch, transcriber)

    with pytest.raises(ValueError, match="video ID"):
        adapter.extract_transcript(url)

    assert transcriber.calls == []


def test_the_downloader_gets_an_address_built_from_the_video_id(monkeypatch):
    """Nothing the caller typed other than the id is passed on."""
    transcriber = RecordingTranscriber()
    adapter = captionless_adapter(monkeypatch, transcriber)

    adapter.extract_transcript("http://youtu.be/dQw4w9WgXcQ?x=http://127.0.0.1/")

    assert transcriber.calls == ["https://www.youtube.com/watch?v=dQw4w9WgXcQ"]


def test_the_audio_downloader_refuses_other_sites(tmp_path, private_server):
    """The real yt-dlp has a generic extractor that would fetch any page."""
    base_url, requested = private_server
    transcriber = YouTubeAudioTranscriber(
        model_name="base", max_duration_seconds=60, cache_dir=str(tmp_path)
    )

    with pytest.raises(Exception, match="extractor"):
        transcriber.transcribe(base_url + "/admin")

    assert requested == []


def test_the_playlist_reader_refuses_other_sites(private_server):
    """Playlist expansion runs the same downloader inside the request."""
    base_url, requested = private_server

    with pytest.raises(ValueError):
        expand_youtube_playlist(base_url + "/playlist?list=x")

    assert requested == []
