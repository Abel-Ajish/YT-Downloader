import argparse
import os
import sys
try:
    import yt_dlp
except ImportError:
    # Handled by the dependency preflight in main() instead of crashing.
    yt_dlp = None
from utils import sanitize_filename, yt_dlp_js_opts


def main():
    p = argparse.ArgumentParser(description="YT-Downloader CLI (headless)")
    p.add_argument('url', help='YouTube video or playlist URL')
    p.add_argument('--output-dir', '-o', default=os.path.join(os.path.expanduser('~'), 'Downloads'))
    p.add_argument('--audio', action='store_true', help='Download audio only')
    p.add_argument('--thumbnail', action='store_true', help='Download thumbnail only')
    p.add_argument('--retries', type=int, default=2, help='Number of attempts before failing')
    p.add_argument('--install-deps', action='store_true',
                   help='Install missing dependencies (yt-dlp via pip, FFmpeg via your package manager)')

    args = p.parse_args()
    args.retries = max(1, args.retries)

    # --- Dependency preflight (yt-dlp is critical; FFmpeg only warns) ---
    global yt_dlp
    from dependency_manager import collect_report, ensure_headless_dependencies, load_yt_dlp
    if yt_dlp is None and not args.install_deps:
        print("yt-dlp is not installed. Install it with:\n"
              "  pip install -r requirements.txt\n"
              "or re-run with --install-deps to install automatically.")
        sys.exit(2)
    if yt_dlp is None or args.install_deps:
        report = ensure_headless_dependencies(install=True)
        if yt_dlp is None:
            yt_dlp = load_yt_dlp()
        if yt_dlp is None:
            print("yt-dlp is still not importable after installation. "
                  "Try: pip install -r requirements.txt")
            sys.exit(2)
    else:
        report = collect_report()
        ffmpeg = report.get("ffmpeg")
        if ffmpeg is not None and not ffmpeg.installed:
            print("Warning: FFmpeg not found - audio conversion/merging will "
                  "fail; re-run with --install-deps to install it.")

    url = args.url
    out_dir = os.path.abspath(args.output_dir)
    os.makedirs(out_dir, exist_ok=True)

    # First extract metadata
    meta_opts = {'quiet': True, 'no_warnings': True, 'skip_download': True, **yt_dlp_js_opts()}
    try:
        with yt_dlp.YoutubeDL(meta_opts) as ydl:
            info = ydl.extract_info(url, download=False)
    except Exception as e:
        print(f"Failed to fetch metadata: {e}")
        sys.exit(2)

    title = info.get('title', 'untitled')
    safe_title = sanitize_filename(title)

    # Build download options
    is_playlist = bool(info.get('entries'))
    # Escape literal '%' so yt-dlp does not parse e.g. '%(id)s' in a title as a field.
    tmpl_title = safe_title.replace('%', '%%')
    outtmpl_template = tmpl_title + '.%(playlist_index)s-%(id)s.%(ext)s' if is_playlist else tmpl_title + '.%(ext)s'
    ydl_opts = {
        'outtmpl': os.path.join(out_dir, outtmpl_template),
        'noplaylist': not is_playlist,
        **yt_dlp_js_opts(),
    }

    if args.thumbnail:
        ydl_opts.update({'skip_download': True, 'writethumbnail': True})
    elif args.audio:
        ydl_opts.update({'format': 'bestaudio/best', 'postprocessors': [{'key':'FFmpegExtractAudio','preferredcodec':'mp3','preferredquality':'192'}]})

    attempt = 1
    while attempt <= args.retries:
        try:
            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                ydl.download([url])
            # Basic verification: a non-empty matching file counts even if a
            # previous run already completed it (yt-dlp keeps completed files).
            found = False
            for f in os.listdir(out_dir):
                if f.startswith(safe_title):
                    path = os.path.join(out_dir, f)
                    if os.path.isfile(path) and os.path.getsize(path) > 0:
                        print(f"Downloaded: {path}")
                        found = True
                        break
            if not found:
                raise IOError("Downloaded file missing or empty")
            sys.exit(0)
        except Exception as e:
            print(f"Attempt {attempt} failed: {e}")
            attempt += 1

    print(f"All {args.retries} attempts failed.")
    sys.exit(1)


if __name__ == '__main__':
    main()
