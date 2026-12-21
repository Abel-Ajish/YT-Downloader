import re
import os
import shutil

def sanitize_filename(name: str, replacement: str = "_", max_length: int = 200) -> str:
    """Return a filesystem-safe filename derived from `name`.

    - Removes control characters and characters forbidden on Windows and most filesystems.
    - Replaces path separators with `replacement` and collapses runs of replacements.
    - Strips leading/trailing whitespace and leading dots to avoid hidden files or traversal.
    - Truncates to `max_length` (preserves extension handling should be done by caller).
    """
    if not isinstance(name, str):
        name = str(name)

    # Normalize whitespace
    name = name.strip()

    # Remove control characters
    name = re.sub(r"[\x00-\x1f\x7f]+", "", name)

    # Replace forbidden characters with replacement
    forbidden_pattern = r"[<>:\"/\\|?*]"
    name = re.sub(forbidden_pattern, replacement, name)

    # Replace any remaining path separators
    name = name.replace(os.path.sep, replacement)

    # Collapse multiple replacements into one
    if replacement:
        rep_escaped = re.escape(replacement)
        name = re.sub(rf"{rep_escaped}+", replacement, name)

    # Remove leading dots (avoid hidden files or relative paths)
    name = re.sub(r"^\.+", "", name)

    # Trim to max length
    if len(name) > max_length:
        name = name[:max_length].rstrip()

    # If name becomes empty, return a safe default
    if not name:
        return "untitled"

    return name

_YOUTUBE_URL_RE = re.compile(
    r"\b(?:https?://)?(?:(?:www|m)\.)?(?:youtube\.com/(?:watch[^\s]*|shorts/|live/|embed/|playlist[^\s]*|v)[^\s]*|youtu\.be/[^\s]*)",
    re.IGNORECASE,
)


def extract_youtube_url(text) -> str | None:
    """Return the first YouTube URL found in *text*, or None.

    Used by clipboard auto-detection so arbitrary copied text (chat
    messages, docs, ...) yields just the link, normalized to https://.
    """
    if not text or not isinstance(text, str):
        return None
    match = _YOUTUBE_URL_RE.search(text.strip())
    if not match:
        return None
    url = match.group(0)
    scheme, separator, rest = url.partition("://")
    if separator:
        url = scheme.lower() + "://" + rest
    else:
        url = "https://" + url
    # Validate the hostname is an allowed YouTube domain (prevents matches
    # inside lookalike hosts such as notyoutu.be or notyoutube.com).
    from urllib.parse import urlparse
    parsed = urlparse(url)
    hostname = parsed.hostname or ""
    allowed_hostnames = {
        "youtube.com", "m.youtube.com", "www.youtube.com", "youtu.be",
    }
    if hostname not in allowed_hostnames:
        return None
    return url.rstrip(".,)")  # punctuation often glued on in copied text


def normalize_youtube_url(url) -> str:
    """Canonicalize the scheme of a user-entered URL for validation/download.

    Lowercases an http/https scheme (``HTTPS://`` -> ``https://``) without
    touching host, path, or query (video IDs are case-sensitive), and adds
    ``http://`` to schemeless input (``youtu.be/...``). Non-http(s)
    schemes are returned unchanged so validation can reject them.
    """
    if not url or not isinstance(url, str):
        return url
    url = url.strip()
    if not url:
        return url
    scheme, separator, rest = url.partition("://")
    # Only a leading scheme counts: "://" later in a schemeless URL's
    # path/query (before any /, ?, # there is no scheme) must not stop
    # us from adding one.
    if separator and not any(c in scheme for c in "/?#"):
        if scheme.lower() in ("http", "https"):
            return scheme.lower() + "://" + rest
        return url
    return "http://" + url


def yt_dlp_js_opts() -> dict:
    """yt-dlp options enabling its JS challenge solver when available.

    Current YouTube extraction needs a JS runtime (node or deno) plus the
    ejs solver components, otherwise media streams fail with HTTP 403.
    Returns {} when no runtime is present so older setups keep working.
    """
    if shutil.which("deno"):
        return {"js_runtimes": {"deno": {}}, "remote_components": ["ejs:github"]}
    if shutil.which("node"):
        return {"js_runtimes": {"node": {}}, "remote_components": ["ejs:github"]}
    return {}


def safe_join(base_dir: str, filename: str) -> str:
    """Join base_dir and filename ensuring the result is inside base_dir.

    Raises ValueError if the resolved path escapes base_dir.
    """
    base_dir = os.path.realpath(base_dir)
    candidate = os.path.realpath(os.path.join(base_dir, filename))
    if os.path.commonpath([base_dir, candidate]) != base_dir:
        raise ValueError("Attempted path traversal in filename")
    return candidate
