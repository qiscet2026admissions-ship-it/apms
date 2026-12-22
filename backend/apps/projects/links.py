"""How the review screen shows a submitted link: a YouTube video plays in place; any other site gets a card."""

import re
from urllib.parse import parse_qs, urlsplit

# YouTube's privacy-enhanced player sets no cookies until the video is played.
PLAYER = "https://www.youtube-nocookie.com/embed/"
_VIDEO = re.compile(r"[A-Za-z0-9_-]{11}")
_PLAYLIST = re.compile(r"[A-Za-z0-9_-]{2,80}")
_TIME = re.compile(r"(?:(\d+)h)?(?:(\d+)m)?(?:(\d+)s?)?")
_YOUTUBE = {
    "youtube.com",
    "www.youtube.com",
    "m.youtube.com",
    "music.youtube.com",
    "youtube-nocookie.com",
    "www.youtube-nocookie.com",
}
_SHORT = {"youtu.be", "www.youtu.be"}
_VIDEO_PATHS = {"embed", "shorts", "live", "v", "e"}


def _parts(url):
    """The link split up, and its host in lower case; (None, "") unless it is a readable http(s) link."""
    try:
        parts = urlsplit((url or "").strip())
        host = (parts.hostname or "").lower()
    except ValueError:
        return None, ""
    if parts.scheme.lower() not in ("http", "https") or not host:
        return None, ""
    return parts, host


def _seconds(value):
    """A YouTube start time such as 90, 90s, 1m30s or 1h2m3s, in seconds; 0 when there is none."""
    match = _TIME.fullmatch(value or "")
    if match is None:
        return 0
    hours, minutes, seconds = (int(part or 0) for part in match.groups())
    return hours * 3600 + minutes * 60 + seconds


def youtube_player(url):
    """The player address for a YouTube video or playlist link, starting where the link says; "" for other links."""
    parts, host = _parts(url)
    if parts is None or host not in _YOUTUBE | _SHORT:
        return ""
    query = parse_qs(parts.query)
    fragment = parse_qs(parts.fragment)

    def first(key):
        return (query.get(key) or fragment.get(key) or [""])[0]

    steps = [step for step in parts.path.split("/") if step]
    if host in _YOUTUBE and steps in (["playlist"], ["embed", "videoseries"]):
        playlist = first("list")
        return f"{PLAYER}videoseries?list={playlist}" if _PLAYLIST.fullmatch(playlist) else ""
    if host in _SHORT:
        video = steps[0] if len(steps) == 1 else ""
    elif steps == ["watch"]:
        video = first("v")
    elif len(steps) == 2 and steps[0] in _VIDEO_PATHS:
        video = steps[1]
    else:
        return ""
    if not _VIDEO.fullmatch(video):
        return ""
    start = _seconds(first("t") or first("start"))
    return f"{PLAYER}{video}?start={start}" if start else f"{PLAYER}{video}"


def site(url):
    """The site a link goes to, such as github.com."""
    _, host = _parts(url)
    return host.removeprefix("www.")


def shown(url):
    """The link as people read it, without http(s):// or www."""
    parts, _ = _parts(url)
    if parts is None:
        return url or ""
    text = url.strip().split("://", 1)[1]
    if text.lower().startswith("www."):
        text = text[4:]
    return text.rstrip("/")
