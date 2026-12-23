"""Recognition of YouTube addresses supplied by users."""
import re
from typing import Optional
from urllib.parse import SplitResult, parse_qs, urlsplit

_SHORT_LINK_HOSTS = frozenset({"youtu.be", "www.youtu.be"})
_YOUTUBE_HOSTS = _SHORT_LINK_HOSTS | {
    "youtube.com",
    "www.youtube.com",
    "m.youtube.com",
    "music.youtube.com",
}
_VIDEO_ID = re.compile(r"[A-Za-z0-9_-]{1,64}")


def _split_youtube_url(url: str) -> Optional[SplitResult]:
    """Split an address when its host really is YouTube.

    The host decides, not the text: the name can appear anywhere in the address
    of another server, and these addresses are fetched from the backend's own
    network.

    Args:
        url: Candidate address, with or without its scheme.

    Returns:
        The parsed address, or None when it points anywhere else.
    """
    url = url.strip()
    if "://" not in url:
        url = "https://" + url
    try:
        parsed = urlsplit(url)
        hostname = parsed.hostname
    except ValueError:
        return None
    if parsed.scheme not in {"http", "https"} or hostname not in _YOUTUBE_HOSTS:
        return None
    return parsed


def is_youtube_url(url: str) -> bool:
    """Return whether a URL points to YouTube or its short-link host.

    Args:
        url: Candidate source URL.

    Returns:
        True for a YouTube video or playlist host.
    """
    return _split_youtube_url(url) is not None


def youtube_video_id(url: str) -> Optional[str]:
    """Read the video id out of a YouTube address.

    Args:
        url: Candidate video address.

    Returns:
        The id, or None when the address is not a YouTube video.
    """
    parsed = _split_youtube_url(url)
    if parsed is None:
        return None

    if parsed.hostname in _SHORT_LINK_HOSTS:
        candidate = parsed.path.lstrip("/")
    elif parsed.path.startswith("/embed/"):
        candidate = parsed.path[len("/embed/"):]
    else:
        candidate = parse_qs(parsed.query).get("v", [""])[0]
    candidate = candidate.rstrip("/")
    return candidate if _VIDEO_ID.fullmatch(candidate) else None
