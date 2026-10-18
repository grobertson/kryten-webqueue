"""Vendored from d:\\Devel\\yt-pipe (youtube_to_mediacms.py), vendored 2026-06-09."""

import re
from urllib.parse import parse_qs, urlparse


class RetryableUploadError(Exception):
    """A MediaCMS upload failed transiently (connection broken / IncompleteRead / timeout).

    Raised only from the upload stage after an on-the-spot recovery attempt
    fails, so the fetch-queue drain can re-queue the item rather than marking it
    permanently failed. Lives here (not in ``downloader``) so importers can catch
    it without pulling in the heavy ``yt_dlp`` optional dependency.
    """


def clean_youtube_url(url: str) -> str:
    """Clean YouTube URLs by removing Mix/Radio playlist parameters.

    YouTube Mix playlists (RD prefix) are infinite/dynamic and will cause yt-dlp to hang.
    This function strips those parameters while preserving the video ID.

    Args:
        url: Original URL

    Returns:
        Cleaned URL with problematic playlist parameters removed
    """
    try:
        parsed = urlparse(url)

        # Only process YouTube URLs
        if "youtube.com" not in parsed.netloc and "youtu.be" not in parsed.netloc:
            return url

        query_params = parse_qs(parsed.query)

        # Check if this has a video ID and a Mix/Radio playlist
        if "v" in query_params and "list" in query_params:
            playlist_id = query_params.get("list", [""])[0]

            # RD = Radio/Mix, RDMM = My Mix, RDAMVM = Artist Mix, etc.
            if playlist_id.startswith("RD"):
                video_id = query_params["v"][0]
                safe_params = [f"v={video_id}"]
                if "t" in query_params:
                    safe_params.append(f"t={query_params['t'][0]}")

                new_query = "&".join(safe_params)
                return f"{parsed.scheme}://{parsed.netloc}{parsed.path}?{new_query}"

        # Check for start_radio parameter (also indicates Mix playlist)
        if "start_radio" in query_params and "v" in query_params:
            video_id = query_params["v"][0]
            safe_params = [f"v={video_id}"]
            if "t" in query_params:
                safe_params.append(f"t={query_params['t'][0]}")

            new_query = "&".join(safe_params)
            return f"{parsed.scheme}://{parsed.netloc}{parsed.path}?{new_query}"

    except Exception:
        pass

    return url


def normalize_source_url(url: str) -> str:
    """Clean and normalize video source URLs.

    Strips whitespace, URL fragments (#...), trailing '?' or '#', and cleans
    YouTube Mix playlist parameters. Ensures URLs can be matched consistently
    against stored metadata and prevents false duplicate-detection misses.

    Args:
        url: Original URL

    Returns:
        Normalized URL string
    """
    if not url:
        return ""
    clean = url.strip()
    # Strip fragment (#...)
    clean = clean.split("#")[0].strip()
    # Strip trailing ? or #
    clean = re.sub(r"[?#]+$", "", clean)
    # Clean YouTube Mix/Radio playlist params if YouTube
    clean = clean_youtube_url(clean)
    # Re-strip trailing ? or # after clean_youtube_url
    clean = re.sub(r"[?#]+$", "", clean)
    return clean
