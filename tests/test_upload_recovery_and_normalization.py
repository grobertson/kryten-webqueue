"""Tests for MediaCMS upload timeout, error classification, and URL normalization.

Covers:
  - normalize_source_url: cleans trailing '?' / '#', spaces, and YouTube Mix parameters
  - check_media_already_imported: robust duplicate detection matching by video ID in
    descriptions, domain+path without query, and titles with/without year suffixes
  - upload_to_mediacms: generous write timeout for multi-GB media and accurate error classification
"""

from unittest.mock import MagicMock
import pytest

from kryten_webqueue.integrations.ytpipe import (
    normalize_source_url,
    RetryableUploadError,
)
from kryten_webqueue.integrations.ytpipe.downloader import (
    MediaDownloaderToMediaCMS,
)

# --- 1. URL Normalization ---


@pytest.mark.parametrize(
    "raw,expected",
    [
        (
            "https://tubitv.com/movies/100065191/the-human-centipede-first-sequence?",
            "https://tubitv.com/movies/100065191/the-human-centipede-first-sequence",
        ),
        (
            "https://tubitv.com/movies/100065191/the-human-centipede-first-sequence???",
            "https://tubitv.com/movies/100065191/the-human-centipede-first-sequence",
        ),
        (
            "  https://tubitv.com/movies/100065191/the-human-centipede-first-sequence#section  ",
            "https://tubitv.com/movies/100065191/the-human-centipede-first-sequence",
        ),
        (
            "https://www.youtube.com/watch?v=dQw4w9WgXcQ&list=RDMMdQw4w9WgXcQ",
            "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
        ),
        (
            "https://www.youtube.com/watch?v=dQw4w9WgXcQ?",
            "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
        ),
        ("", ""),
    ],
)
def test_normalize_source_url(raw, expected):
    assert normalize_source_url(raw) == expected


# --- 2. Duplicate Detection & Search Matching ---


def test_search_mediacms_for_url_matches_normalized_and_video_id():
    uploader = MediaDownloaderToMediaCMS(
        api_url="https://mock.cms/api/v1",
        api_token="test-token",
    )

    # Mock response from MediaCMS search for video_id "100065191"
    mock_item = {
        "friendly_token": "AbCd1234",
        "title": "The Human Centipede (First Sequence)",
        "url": "https://mock.cms/view?m=AbCd1234",
        "description": (
            "Original Description: A mad scientist kidnaps tourists...\n\n"
            "Original URL: https://tubitv.com/movies/100065191/the-human-centipede-first-sequence"
        ),
    }

    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.json.return_value = {"results": [mock_item]}
    uploader.session.get = MagicMock(return_value=mock_resp)

    # Input URL has trailing '?' — previously caused false negative
    input_url = (
        "https://tubitv.com/movies/100065191/the-human-centipede-first-sequence?"
    )
    match = uploader.check_media_already_imported(input_url)

    assert match is not None
    assert match["friendly_token"] == "AbCd1234"
    assert match["title"] == "The Human Centipede (First Sequence)"


def test_search_mediacms_by_title_ignores_release_year_suffix():
    uploader = MediaDownloaderToMediaCMS(
        api_url="https://mock.cms/api/v1",
        api_token="test-token",
    )

    mock_item = {
        "friendly_token": "XyZ987",
        "title": "The Human Centipede (First Sequence)",
        "url": "https://mock.cms/view?m=XyZ987",
        "description": "Some description",
    }

    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.json.return_value = {"results": [mock_item]}
    uploader.session.get = MagicMock(return_value=mock_resp)

    # Input title has release year appended by clean_title
    match = uploader._search_mediacms_by_title(
        "The Human Centipede (First Sequence) (2009)"
    )

    assert match is not None
    assert match["friendly_token"] == "XyZ987"


# --- 3. Error Classification ---


def test_upload_error_classification_write_timeout(monkeypatch):
    import requests

    uploader = MediaDownloaderToMediaCMS(
        api_url="https://mock.cms/api/v1",
        api_token="test-token",
    )

    # Mock duplicate check to return None (item not recovered)
    uploader.check_media_already_imported = MagicMock(return_value=None)
    uploader.check_tags_availability = MagicMock(return_value=([], []))
    uploader.clean_title = MagicMock(return_value="Test Video")
    uploader.create_description = MagicMock(return_value="Desc")

    # Simulate TimeoutError('The write operation timed out') wrapped in ConnectionError
    write_timeout = requests.exceptions.ConnectionError(
        "Connection aborted.", TimeoutError("The write operation timed out")
    )

    mock_session = MagicMock()
    mock_session.post.side_effect = write_timeout
    monkeypatch.setattr(requests, "Session", lambda: mock_session)

    # Mock open
    from unittest.mock import mock_open

    monkeypatch.setattr("builtins.open", mock_open(read_data=b"fake-bytes"))

    with pytest.raises(RetryableUploadError) as exc_info:
        uploader.upload_to_mediacms(
            file_path="fake.mp4",
            info={"title": "Test Video"},
            original_url="https://tubitv.com/movies/12345/test",
        )

    # Must accurately identify upload timeout rather than generic broken response
    msg = str(exc_info.value)
    assert "upload timed out" in msg
    assert "item not recovered" in msg
    # Verify timeout was set to generous (1800, 1800)
    mock_session.post.assert_called_once()
    assert mock_session.post.call_args.kwargs.get("timeout") == (1800, 1800)
