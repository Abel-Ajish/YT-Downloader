import pytest
from utils import sanitize_filename, safe_join, extract_youtube_url, yt_dlp_js_opts, normalize_youtube_url


def test_sanitize_basic():
    name = 'My:Unsafe/File*Name?.mp4'
    safe = sanitize_filename(name)
    assert ':' not in safe
    assert '/' not in safe
    assert '*' not in safe
    assert '?' not in safe
    assert len(safe) > 0


def test_sanitize_unicode_and_truncation():
    long_name = '测试' * 200
    safe = sanitize_filename(long_name, max_length=50)
    assert len(safe) <= 50
    assert safe != ''


def test_sanitize_empty_replacement_does_not_crash():
    # Empty replacement should not crash; underscores remain since no collapse happens
    safe = sanitize_filename('foo___bar', replacement='')
    assert safe == 'foo___bar'
    assert safe != ''


def test_extract_youtube_url_watch():
    assert extract_youtube_url("https://www.youtube.com/watch?v=dQw4w9WgXcQ") == \
        "https://www.youtube.com/watch?v=dQw4w9WgXcQ"


def test_extract_youtube_url_short_link():
    assert extract_youtube_url("https://youtu.be/dQw4w9WgXcQ") == "https://youtu.be/dQw4w9WgXcQ"


def test_extract_youtube_url_embedded_in_text():
    text = "check this out https://www.youtube.com/shorts/abc123XYZ_- later"
    assert extract_youtube_url(text) == "https://www.youtube.com/shorts/abc123XYZ_-"


def test_extract_youtube_url_schemeless():
    assert extract_youtube_url("www.youtube.com/watch?v=abc123") == \
        "https://www.youtube.com/watch?v=abc123"


def test_extract_youtube_url_uppercase_scheme_and_m_host():
    assert extract_youtube_url("HTTPS://m.youtube.com/watch?v=abc123") == \
        "https://m.youtube.com/watch?v=abc123"


def test_extract_youtube_url_none_for_non_youtube():
    assert extract_youtube_url("https://vimeo.com/12345") is None
    assert extract_youtube_url("just some copied text") is None
    assert extract_youtube_url("https://notyoutube.com/watch?v=abc123") is None
    assert extract_youtube_url("https://youtube.com.attacker.com/watch?v=abc123") is None
    assert extract_youtube_url("") is None
    assert extract_youtube_url(None) is None


def test_normalize_youtube_url_uppercase_scheme():
    # Scheme is lowercased; host/path/query (case-sensitive IDs) untouched.
    assert normalize_youtube_url("HTTPS://www.youtube.com/watch?v=AbC123") == \
        "https://www.youtube.com/watch?v=AbC123"
    assert normalize_youtube_url("HtTp://youtu.be/AbC123") == "http://youtu.be/AbC123"


def test_normalize_youtube_url_schemeless_and_other():
    assert normalize_youtube_url("youtu.be/dQw4w9WgXcQ") == "http://youtu.be/dQw4w9WgXcQ"
    assert normalize_youtube_url("youtube.com/watch?v=x") == "http://youtube.com/watch?v=x"
    assert normalize_youtube_url("  https://www.youtube.com/watch?v=x  ") == \
        "https://www.youtube.com/watch?v=x"
    # Non-http(s) schemes pass through for the validator to reject.
    assert normalize_youtube_url("ftp://youtube.com/watch?v=x") == "ftp://youtube.com/watch?v=x"
    # "://" later in a schemeless URL's query is not a scheme.
    assert normalize_youtube_url("youtube.com/watch?v=x://evil") == \
        "http://youtube.com/watch?v=x://evil"
    assert normalize_youtube_url("") == ""
    assert normalize_youtube_url(None) is None


def test_yt_dlp_js_opts_node(monkeypatch):
    monkeypatch.setattr("utils.shutil.which", lambda x: "/usr/bin/node" if x == "node" else None)
    opts = yt_dlp_js_opts()
    assert opts["js_runtimes"] == {"node": {}}
    assert opts["remote_components"] == ["ejs:github"]


def test_yt_dlp_js_opts_deno_preferred(monkeypatch):
    monkeypatch.setattr("utils.shutil.which", lambda x: "/usr/bin/" + x)
    assert yt_dlp_js_opts()["js_runtimes"] == {"deno": {}}


def test_yt_dlp_js_opts_none_available(monkeypatch):
    monkeypatch.setattr("utils.shutil.which", lambda x: None)
    assert yt_dlp_js_opts() == {}


def test_safe_join_raises_on_traversal():
    import os
    base = os.path.join('tmp', 'base')
    with pytest.raises(ValueError):
        safe_join(base, os.path.join('..', 'etc', 'passwd'))
