from bot import parse

assert parse("https://t.me/c/1234567/89") == (-1001234567, 89)
assert parse("https://t.me/c/1234567/5/89") == (-1001234567, 89)  # topic/thread link
assert parse("https://t.me/somechannel/89?single") == ("somechannel", 89)
assert parse("t.me/b/somebot/89") == ("somebot", 89)
assert parse("https://t.me/cats/7") == ("cats", 7)  # username starting with c
assert parse("https://t.me/+AbCdEf") is None
assert parse("hello") is None
assert parse(None) is None

from telethon.tl.types import (RichMessage, PageBlockParagraph, PageBlockPhoto, PageBlockList, PageListItemText,
                               PageCaption, TextPlain, TextBold, TextConcat, TextEmpty)
from bot import rich_walk
rm = RichMessage(blocks=[
    PageBlockPhoto(photo_id=7, caption=PageCaption(text=TextPlain("cap"), credit=TextEmpty())),
    PageBlockParagraph(text=TextConcat(texts=[TextPlain("a "), TextBold(text=TextPlain("b"))])),
    PageBlockList(items=[PageListItemText(text=TextPlain("x")), PageListItemText(text=TextPlain("y"))]),
], photos=[], documents=[])
out, ids = [], []
rich_walk(rm, out, ids)
assert ids == [7], ids
assert "".join(out).split() == ["cap", "a", "b", "x", "y"], out

import glob, json, os, shutil
en = json.load(open("i18n/en.json", encoding="utf-8"))
for f in glob.glob("i18n/*.json"):
    d = json.load(open(f, encoding="utf-8"))
    assert d.keys() == en.keys(), f"{f}: keys differ from en.json"
    assert "{}" in d["private"], f"{f}: private must contain {{}}"
from bot import ig_parse
assert ig_parse("https://www.instagram.com/p/C1a2B3c4D5e/") == "C1a2B3c4D5e"
assert ig_parse("https://www.instagram.com/reel/C1a2B3c4D5e/?igsh=abc") == "C1a2B3c4D5e"
assert ig_parse("instagram.com/reels/C1a2B3c4D5e") == "C1a2B3c4D5e"
assert ig_parse("https://www.instagram.com/someuser/p/C1a2B3c4D5e/") == "C1a2B3c4D5e"
assert ig_parse("https://www.instagram.com/stories/someuser/123/") is None
assert ig_parse("https://t.me/cats/7") is None

# A saved Instagram login must download photos, reels and mixed albums even when
# the anonymous GraphQL endpoint rejects the request. Only network I/O is replaced.
import copy
from io import BytesIO
from tempfile import TemporaryDirectory
from unittest.mock import patch
import instaloader
import requests
import bot

media = {
    "pk": "4009085925228593700", "code": "DejImhvRMIk", "media_type": 1,
    "taken_at": 1730000000, "caption": {"text": "A caption #with_tags"},
    "has_liked": False, "like_count": 3, "comment_count": 0,
    "image_versions2": {"candidates": [{"url": "https://cdn.example/photo.jpg"}]},
    "user": {"pk": "123", "username": "example", "is_private": False,
             "full_name": "Example", "profile_pic_url": "https://cdn.example/avatar.jpg"},
}
reel = {**media, "media_type": 2, "video_duration": 3.0, "view_count": 1,
        "video_versions": [{"url": "https://cdn.example/video.mp4"}]}
album = {**media, "media_type": 8, "carousel_media": [media, reel]}
blocked = instaloader.ConnectionException(
    'JSON Query to graphql/query: 401 Unauthorized - "fail" status, '
    'message "Please wait a few minutes before you try again."')
# What the production loader (fatal_status_codes) raises for a real 401/403/429; this class inherits
# straight from Exception, so a fallback that catches only InstaloaderException misses it.
abort = instaloader.AbortDownloadException(
    'Query to https://i.instagram.com/api/v1/media/4009085925228593700/info/ '
    'responded with "401 Unauthorized"')

def ig_response(url):
    assert url in ("https://cdn.example/photo.jpg", "https://cdn.example/video.mp4"), url
    response = requests.Response()
    response.status_code = 200
    response.raw = BytesIO(b"downloaded media")
    return response

def anonymous_page(data):
    # Instaloader 4.16.1 reads an anonymous post from this structure on its public page.
    return [{"xig_polaris_media": {"if_not_gated_logged_out": copy.deepcopy(data)}}]

old_cwd = os.getcwd()
with TemporaryDirectory() as tmp:
    session = os.path.join(tmp, "instagram.session")
    saved = instaloader.Instaloader(quiet=True)
    saved.load_session("example", {"csrftoken": "test", "sessionid": "test", "ds_user_id": "123"})
    saved.save_session_to_file(session)
    saved.close()
    try:
        os.chdir(tmp)
        for data, extensions in ((media, [".jpg"]), (reel, [".mp4"]), (album, [".jpg", ".mp4"])):
            loader = instaloader.Instaloader(dirname_pattern="dl/{target}", save_metadata=False,
                                            download_video_thumbnails=False, post_metadata_txt_pattern="", quiet=True)
            def ig_info(path, params):
                assert path == "api/v1/media/4009085925228593700/info/", path
                assert params == {}, params
                assert loader.context.is_logged_in, "media query must use the saved login"
                return {"items": [copy.deepcopy(data)]}

            with patch.object(bot, "IG_LOADER", loader), patch.object(bot, "HERE", tmp), \
                    patch.dict(os.environ, IG_USERNAME="example", IG_SESSIONFILE="instagram.session"), \
                    patch.object(loader.context, "doc_id_graphql_query", side_effect=blocked), \
                    patch.object(loader.context, "get_iphone_json", side_effect=ig_info), \
                    patch.object(loader.context, "get_raw", side_effect=ig_response):
                try:
                    folder, caption = bot.ig_download("DejImhvRMIk")
                except instaloader.ConnectionException as e:
                    raise AssertionError("Saved Instagram login still uses the rejected GraphQL query") from e
                assert caption == "A caption #with_tags", caption
                files = sorted(os.listdir(folder))
                assert sorted(os.path.splitext(f)[1] for f in files) == extensions, files
                assert all(open(os.path.join(folder, f), "rb").read() == b"downloaded media" for f in files)
                shutil.rmtree(folder)
            loader.close()

        # A refused saved session retries the public page for a public post. Only the metadata
        # fetch falls back; the download still runs and reports success.
        loader = instaloader.Instaloader(dirname_pattern="dl/{target}", save_metadata=False,
                                        download_video_thumbnails=False, post_metadata_txt_pattern="", quiet=True,
                                        fatal_status_codes=[401, 403, 429])  # matches bot.IG_LOADER
        with patch.object(bot, "IG_LOADER", loader), patch.object(bot, "HERE", tmp), \
                patch.dict(os.environ, IG_USERNAME="example", IG_SESSIONFILE="instagram.session"), \
                patch.object(loader.context, "get_iphone_json", side_effect=blocked) as iphone, \
                patch.object(loader.context, "get_page_data", return_value=anonymous_page(album)), \
                patch.object(loader.context, "doc_id_graphql_query",
                             side_effect=AssertionError("the fallback must use the public page, not GraphQL")), \
                patch.object(loader.context, "get_raw", side_effect=ig_response):
            folder, caption = bot.ig_download("DejImhvRMIk")
            assert iphone.call_count == 1, iphone.call_count
            assert caption == "A caption #with_tags", caption
            files = sorted(os.listdir(folder))
            assert sorted(os.path.splitext(f)[1] for f in files) == [".jpg", ".mp4"], files
            assert all(open(os.path.join(folder, f), "rb").read() == b"downloaded media" for f in files)
            shutil.rmtree(folder)
            assert loader.context.is_logged_in, "anonymous fallback must restore the saved session"

        # The production loader's fatal_status_codes turn a real 401 into AbortDownloadException,
        # which is not an InstaloaderException; the same anonymous fallback must handle it.
        with patch.object(bot, "IG_LOADER", loader), patch.object(bot, "HERE", tmp), \
                patch.dict(os.environ, IG_USERNAME="example", IG_SESSIONFILE="instagram.session"), \
                patch.object(loader.context, "get_iphone_json", side_effect=abort) as iphone, \
                patch.object(loader.context, "get_page_data", return_value=anonymous_page(album)), \
                patch.object(loader.context, "doc_id_graphql_query",
                             side_effect=AssertionError("the fallback must use the public page, not GraphQL")) as graphql, \
                patch.object(loader.context, "get_raw", side_effect=ig_response):
            folder, caption = bot.ig_download("DejImhvRMIk")
            assert iphone.call_count == 1, iphone.call_count
            assert graphql.call_count == 0, graphql.call_count
            assert caption == "A caption #with_tags", caption
            files = sorted(os.listdir(folder))
            assert sorted(os.path.splitext(f)[1] for f in files) == [".jpg", ".mp4"], files
            assert all(open(os.path.join(folder, f), "rb").read() == b"downloaded media" for f in files)
            shutil.rmtree(folder)
            assert loader.context.is_logged_in, "anonymous fallback must restore the saved session"

        # A gated page still needs the session, so the original refusal is reported.
        with patch.object(bot, "IG_LOADER", loader), patch.object(bot, "HERE", tmp), \
                patch.dict(os.environ, IG_USERNAME="example", IG_SESSIONFILE="instagram.session"), \
                patch.object(loader.context, "get_iphone_json", side_effect=blocked), \
                patch.object(loader.context, "get_page_data",
                             return_value=[{"xig_polaris_media": {"code": "DejImhvRMIk"}}]), \
                patch.object(loader.context, "doc_id_graphql_query",
                             side_effect=AssertionError("the fallback must use the public page, not GraphQL")), \
                patch.object(loader.context, "get_raw", side_effect=ig_response):
            try:
                bot.ig_download("DejImhvRMIk")
                raise AssertionError("a gated post must still raise the saved-session refusal")
            except instaloader.ConnectionException as e:
                assert e is blocked and str(e) == str(blocked), e
            assert loader.context.is_logged_in, "anonymous fallback must restore the saved session"

        # The same gated page with the production refusal type: identity and message are preserved.
        with patch.object(bot, "IG_LOADER", loader), patch.object(bot, "HERE", tmp), \
                patch.dict(os.environ, IG_USERNAME="example", IG_SESSIONFILE="instagram.session"), \
                patch.object(loader.context, "get_iphone_json", side_effect=abort), \
                patch.object(loader.context, "get_page_data",
                             return_value=[{"xig_polaris_media": {"code": "DejImhvRMIk"}}]), \
                patch.object(loader.context, "doc_id_graphql_query",
                             side_effect=AssertionError("the fallback must use the public page, not GraphQL")), \
                patch.object(loader.context, "get_raw", side_effect=ig_response):
            try:
                bot.ig_download("DejImhvRMIk")
                raise AssertionError("a gated post must still raise the saved-session refusal")
            except instaloader.AbortDownloadException as e:
                assert e is abort and str(e) == str(abort), e
            assert not os.path.exists(os.path.join("dl", "DejImhvRMIk"))
            assert loader.context.is_logged_in, "anonymous fallback must restore the saved session"

        # HTTP 200 with no items is our own synthetic BadResponseException, not a refusal. If the
        # page then refuses, report that accurate page refusal so the owner sees the refused message.
        with patch.object(bot, "IG_LOADER", loader), patch.object(bot, "HERE", tmp), \
                patch.dict(os.environ, IG_USERNAME="example", IG_SESSIONFILE="instagram.session"), \
                patch.object(loader.context, "get_iphone_json", return_value={"items": []}), \
                patch.object(loader.context, "get_page_data",
                             return_value=[{"xig_polaris_media": {"code": "DejImhvRMIk"}}]), \
                patch.object(loader.context, "doc_id_graphql_query",
                             side_effect=AssertionError("the fallback must use the public page, not GraphQL")), \
                patch.object(loader.context, "get_raw", side_effect=ig_response):
            try:
                bot.ig_download("DejImhvRMIk")
                raise AssertionError("a gated post with no authenticated media must raise")
            except instaloader.LoginRequiredException as e:
                assert bot.ig_error(e) == bot.T['ig_blocked'], bot.ig_error(e)
            assert loader.context.is_logged_in, "anonymous fallback must restore the saved session"

        # A download failure inside the anonymous retry must propagate, not be masked as a refusal.
        with patch.object(bot, "IG_LOADER", loader), patch.object(bot, "HERE", tmp), \
                patch.dict(os.environ, IG_USERNAME="example", IG_SESSIONFILE="instagram.session"), \
                patch.object(loader.context, "get_iphone_json", side_effect=blocked), \
                patch.object(loader.context, "get_page_data", return_value=anonymous_page(album)), \
                patch.object(loader, "download_post", side_effect=RuntimeError("disk full")):
            try:
                bot.ig_download("DejImhvRMIk")
                raise AssertionError("a download failure must propagate")
            except RuntimeError as e:
                assert str(e) == "disk full", e
        assert loader.context.is_logged_in, "anonymous fallback must restore the saved session"
        loader.close()
    finally:
        os.chdir(old_cwd)

# Missing session files must offer setup instructions without making anonymous requests.
with patch.dict(os.environ, IG_USERNAME="example", IG_SESSIONFILE="/missing/instagram.session"):
    try:
        bot.ig_download("DejImhvRMIk")
        raise AssertionError("A configured but missing Instagram session must be reported")
    except RuntimeError as e:
        assert "instaloader --login" in str(e) and "IG_SESSIONFILE" in str(e), e

# Without a configured session, public images, reels and carousels come from the public
# post page that Instaloader 4.16.1 embeds in its HTML; the GraphQL query is never used.
with TemporaryDirectory() as tmp:
    old_cwd = os.getcwd()
    try:
        os.chdir(tmp)
        for data, extensions in ((media, [".jpg"]), (reel, [".mp4"]), (album, [".jpg", ".mp4"])):
            loader = instaloader.Instaloader(dirname_pattern="dl/{target}", save_metadata=False,
                                            download_video_thumbnails=False, post_metadata_txt_pattern="", quiet=True)
            with patch.object(bot, "IG_LOADER", loader), \
                    patch.dict(os.environ, IG_USERNAME="", IG_SESSIONFILE=""), \
                    patch.object(loader.context, "get_page_data", return_value=anonymous_page(data)), \
                    patch.object(loader.context, "doc_id_graphql_query",
                                 side_effect=AssertionError("anonymous posts must use the public page, not GraphQL")), \
                    patch.object(loader.context, "get_raw", side_effect=ig_response):
                folder, caption = bot.ig_download("DejImhvRMIk")
                assert folder == os.path.join("dl", "DejImhvRMIk"), folder
                assert caption == "A caption #with_tags", caption
                files = sorted(os.listdir(folder))
                assert sorted(os.path.splitext(f)[1] for f in files) == extensions, files
                assert all(open(os.path.join(folder, f), "rb").read() == b"downloaded media" for f in files)
                shutil.rmtree(folder)
            loader.close()
    finally:
        os.chdir(old_cwd)

# A gated page has xig_polaris_media but no if_not_gated_logged_out: a login is required.
with TemporaryDirectory() as tmp:
    old_cwd = os.getcwd()
    try:
        os.chdir(tmp)
        loader = instaloader.Instaloader(dirname_pattern="dl/{target}", save_metadata=False,
                                        download_video_thumbnails=False, post_metadata_txt_pattern="", quiet=True)
        with patch.object(bot, "IG_LOADER", loader), \
                patch.dict(os.environ, IG_USERNAME="", IG_SESSIONFILE=""), \
                patch.object(loader.context, "get_page_data",
                             return_value=[{"xig_polaris_media": {"code": "DejImhvRMIk"}}]), \
                patch.object(loader.context, "doc_id_graphql_query",
                             side_effect=AssertionError("gated posts must not query GraphQL")), \
                patch.object(loader.context, "get_raw", side_effect=ig_response):
            try:
                bot.ig_download("DejImhvRMIk")
                raise AssertionError("a gated post must raise LoginRequiredException")
            except instaloader.LoginRequiredException as e:
                assert bot.ig_error(e) == bot.T['ig_blocked'], bot.ig_error(e)
        assert not os.path.exists(os.path.join("dl", "DejImhvRMIk"))
        loader.close()
    finally:
        os.chdir(old_cwd)

# A page without xig_polaris_media means the metadata request was refused.
with TemporaryDirectory() as tmp:
    old_cwd = os.getcwd()
    try:
        os.chdir(tmp)
        loader = instaloader.Instaloader(dirname_pattern="dl/{target}", save_metadata=False,
                                        download_video_thumbnails=False, post_metadata_txt_pattern="", quiet=True)
        with patch.object(bot, "IG_LOADER", loader), \
                patch.dict(os.environ, IG_USERNAME="", IG_SESSIONFILE=""), \
                patch.object(loader.context, "get_page_data", return_value=[]), \
                patch.object(loader.context, "doc_id_graphql_query",
                             side_effect=AssertionError("a refused page must not query GraphQL")), \
                patch.object(loader.context, "get_raw", side_effect=ig_response):
            try:
                bot.ig_download("DejImhvRMIk")
                raise AssertionError("missing page data must raise BadResponseException")
            except instaloader.BadResponseException as e:
                assert bot.ig_error(e) == bot.T['ig_blocked'], bot.ig_error(e)
        assert not os.path.exists(os.path.join("dl", "DejImhvRMIk"))
        loader.close()
    finally:
        os.chdir(old_cwd)

# Only the metadata refusal is blocked; an unparseable media type stays a raw error.
assert bot.ig_error(instaloader.BadResponseException("Fetching Post metadata failed.")) == bot.T['ig_blocked']
assert bot.ig_error(instaloader.BadResponseException("Unknown media_type in metadata")) == \
    "BadResponseException: Unknown media_type in metadata"
assert bot.ig_error(ValueError("unrelated failure")) == "ValueError: unrelated failure"
assert "IG_USERNAME" in bot.ig_error(instaloader.QueryReturnedForbiddenException("403 Forbidden"))
assert "IG_USERNAME" in bot.ig_error(instaloader.AbortDownloadException("feedback_required"))

# Refused requests must abort on the first response, without sleeping through retries.
for status in (401, 403, 429):
    response = requests.Response()
    response.status_code = status
    response._content = b'{"status":"fail","message":"Please wait a few minutes before you try again."}'
    with patch.object(bot.IG_LOADER.context._session, "get", return_value=response) as get, \
            patch.object(bot.IG_LOADER.context, "do_sleep"), \
            patch.object(bot.IG_LOADER.context._rate_controller, "wait_before_query"):
        try:
            bot.IG_LOADER.context.get_json("graphql/query", {})
            raise AssertionError(f"HTTP {status} should stop Instagram requests")
        except instaloader.AbortDownloadException as e:
            assert "IG_USERNAME" in bot.ig_error(e), e
        assert get.call_count == 1, get.call_count

from bot import yt_parse, yt_choices, yt_name, human_size, human_time
import yt_dlp as _yt_dlp
assert yt_parse("https://www.youtube.com/watch?v=dQw4w9WgXcQ") == "dQw4w9WgXcQ"
assert yt_parse("https://youtu.be/dQw4w9WgXcQ?t=43") == "dQw4w9WgXcQ"
assert yt_parse("https://www.youtube.com/shorts/dQw4w9WgXcQ") == "dQw4w9WgXcQ"
assert yt_parse("https://www.youtube.com/watch?v=dQw4w9WgXcQ&list=PL123&index=2") == "dQw4w9WgXcQ"
assert yt_parse("https://m.youtube.com/watch?feature=share&v=dQw4w9WgXcQ") == "dQw4w9WgXcQ"
assert yt_parse("https://www.instagram.com/p/C1a2B3c4D5e/") is None
assert yt_parse("https://t.me/cats/7") is None
assert yt_parse("hello") is None

assert human_size(0) == "?" and human_size(None) == "?"
assert human_size(512) == "512 B" and human_size(2048) == "2.0 kB"
assert human_size(1536 * 1024) == "1.5 MB" and human_size(3 * 1024 ** 3) == "3.0 GB"
assert human_time(213) == "3:33" and human_time(None) == ""
assert yt_name('a/b:c*d?"e', "mp4") == "abcde.mp4"  # forbidden characters dropped, extension kept
assert yt_name("", "mp3") == "video.mp3"
assert yt_name("100% hit", "mp4") == "100 hit.mp4"  # % is a placeholder in yt-dlp's output template

# choices are built offline from a captured format list: mp4 video up to YT_MAX_H, then mp3 audio
INFO = {"duration": 213, "formats": [
    {"format_id": "sb0", "ext": "mhtml", "height": 180, "vcodec": "none", "acodec": "none", "protocol": "mhtml"},
    {"format_id": "160", "ext": "mp4", "height": 144, "vcodec": "avc1.4D400C", "acodec": "none", "protocol": "https", "filesize": 2000, "tbr": 77},
    {"format_id": "313", "ext": "webm", "height": 2160, "vcodec": "vp9", "acodec": "none", "protocol": "https", "filesize": 999, "tbr": 9999},
    {"format_id": "399", "ext": "mp4", "height": 1080, "vcodec": "av01.0.08M.08", "acodec": "none", "protocol": "https", "filesize": 300, "tbr": 1142},
    {"format_id": "137", "ext": "mp4", "height": 1080, "vcodec": "avc1.640028", "acodec": "none", "protocol": "https", "filesize": 1000, "tbr": 3038},
    {"format_id": "137h", "ext": "mp4", "height": 1080, "vcodec": "avc1.640028", "acodec": "none", "protocol": "m3u8_native", "filesize": 9000, "tbr": 9000},
    {"format_id": "140", "ext": "m4a", "vcodec": "none", "acodec": "mp4a.40.2", "protocol": "https", "filesize": 100, "abr": 130},
    {"format_id": "251", "ext": "webm", "vcodec": "none", "acodec": "opus", "protocol": "https", "filesize": 100, "abr": 129},
]}
choices = yt_choices(INFO)
assert [c[0] for c in choices] == ["🎬 1080p · mp4 · 1.1 kB", "🎬 144p · mp4 · 2.1 kB",
                                  "🎵 audio · mp3 320kbps · 8.1 MB", "🎵 audio · mp3 192kbps · 4.9 MB",
                                  "🎵 audio · mp3 128kbps · 3.3 MB"], [c[0] for c in choices]
assert [c[3] for c in choices[-3:]] == [213 * k * 125 for k in (320, 192, 128)]  # seconds x kbps over 8
assert choices[0][1].startswith("bv*[vcodec^=avc1][height<=1080][ext=mp4]+ba[ext=m4a]")  # H.264, as sized
assert "137" not in choices[0][1] and "140" not in choices[0][1]  # never bake in ids from the menu's extraction
assert choices[0][3] == 1100  # 1000 video + 100 audio
assert choices[-1][2] == [{"key": "FFmpegExtractAudio", "preferredcodec": "mp3", "preferredquality": 128}]
assert yt_choices({"formats": [{"format_id": "x", "ext": "mhtml", "vcodec": "none", "acodec": "none"}]}) == []
assert yt_choices({}) == []  # a missing formats key is treated as no formats

# Some YouTube clients hand back only a ready-made merged stream: no video-only or audio-only entries to
# pair. The menu must still fill with that merged mp4 and mp3 tiers re-extracted from it.
COMBINED = {"duration": 213, "formats": [
    {"format_id": "18", "ext": "mp4", "height": 360, "vcodec": "avc1.42001E",
     "acodec": "mp4a.40.2", "protocol": "https", "filesize": 1500000, "tbr": 500},
]}
cc = yt_choices(COMBINED)
assert cc, "a merged-only format list must still produce a menu"
assert [c[0] for c in cc] == ["🎬 360p · mp4 · 1.4 MB",
                              "🎵 audio · mp3 320kbps · 8.1 MB", "🎵 audio · mp3 192kbps · 4.9 MB",
                              "🎵 audio · mp3 128kbps · 3.3 MB"], [c[0] for c in cc]
assert cc[0][1] == ("b[vcodec^=avc1][height<=360][ext=mp4][acodec!=none]"
                    "/b[height<=360][ext=mp4][acodec!=none]") and cc[0][1].startswith("b[")  # merged stream, no merge
assert "+" not in cc[0][1] and cc[0][2] is None and cc[0][3] == 1500000
assert cc[1][1] == "ba[ext=m4a]/ba/b[acodec!=none]"  # falls back to the merged stream's audio
assert cc[1][2] == [{"key": "FFmpegExtractAudio", "preferredcodec": "mp3", "preferredquality": 320}]

# a merged stream plus a separate audio-only stream: there is no video-only pair, so the merged 360p is
# still offered as video, while the audio buttons use the audio-only stream (best_a exists).
COMBINED_PLUS_AUDIO = {"duration": 213, "formats": [
    {"format_id": "18", "ext": "mp4", "height": 360, "vcodec": "avc1.42001E",
     "acodec": "mp4a.40.2", "protocol": "https", "filesize": 1500000, "tbr": 500},
    {"format_id": "140", "ext": "m4a", "vcodec": "none", "acodec": "mp4a.40.2",
     "protocol": "https", "filesize": 100, "abr": 130},
]}
ca = yt_choices(COMBINED_PLUS_AUDIO)
assert [c[0] for c in ca if c[0].startswith("🎬")] == ["🎬 360p · mp4 · 1.4 MB"]
assert ca[0][1] == ("b[vcodec^=avc1][height<=360][ext=mp4][acodec!=none]"
                    "/b[height<=360][ext=mp4][acodec!=none]")
assert [c[1] for c in ca if c[0].startswith("🎵")] == ["ba[ext=m4a]/ba/b"] * 3

# one button per height, highest first, avc1 preferred at each height even when av01 has a higher bitrate
COMBINED_TWO = {"duration": 100, "formats": [
    {"format_id": "18", "ext": "mp4", "height": 360, "vcodec": "avc1.42001E",
     "acodec": "mp4a.40.2", "protocol": "https", "filesize": 2048, "tbr": 500},
    {"format_id": "22", "ext": "mp4", "height": 720, "vcodec": "avc1.64001F",
     "acodec": "mp4a.40.2", "protocol": "https", "filesize": 4096, "tbr": 1500},
    {"format_id": "av01", "ext": "mp4", "height": 720, "vcodec": "av01.0.08M.08",
     "acodec": "mp4a.40.2", "protocol": "https", "filesize": 8192, "tbr": 2000},
]}
vids2 = [c for c in yt_choices(COMBINED_TWO) if c[0].startswith("🎬")]
assert [c[0] for c in vids2] == ["🎬 720p · mp4 · 4.0 kB", "🎬 360p · mp4 · 2.0 kB"], [c[0] for c in vids2]
assert [c[1] for c in vids2] == ["b[vcodec^=avc1][height<=720][ext=mp4][acodec!=none]"
                                 "/b[height<=720][ext=mp4][acodec!=none]",
                                 "b[vcodec^=avc1][height<=360][ext=mp4][acodec!=none]"
                                 "/b[height<=360][ext=mp4][acodec!=none]"]
assert [c[3] for c in vids2] == [4096, 2048]
# the 720p merged selector prefers avc1, so it must resolve to format 22 (avc1), not the av01 stream
# whose higher tbr the default sort would otherwise rank first.
with _yt_dlp.YoutubeDL({"quiet": True}) as _y:
    _ctx = {"formats": COMBINED_TWO["formats"], "has_merged_format": True, "incomplete_formats": False}
    assert [f["format_id"] for f in _y.build_format_selector(vids2[0][1])(_ctx)] == ["22"]

# a merged stream above YT_MAX_H is not offered as video; its audio is still extractable
cc3 = yt_choices({"duration": 10, "formats": [
    {"format_id": "272", "ext": "mp4", "height": 1440, "vcodec": "avc1.640032",
     "acodec": "mp4a.40.2", "protocol": "https", "filesize": 9999, "tbr": 9000},
]})
assert not any(c[0].startswith("🎬") for c in cc3), "height above YT_MAX_H must not be offered"
assert any(c[0].startswith("🎵") for c in cc3)

# adaptive video and a merged stream together: the existing menu is unchanged, no extra 360p button
MIXED = {"duration": INFO["duration"], "formats": INFO["formats"] + [
    {"format_id": "18", "ext": "mp4", "height": 360, "vcodec": "avc1.42001E",
     "acodec": "mp4a.40.2", "protocol": "https", "filesize": 1500000, "tbr": 500},
]}
assert [c[0] for c in yt_choices(MIXED)] == [c[0] for c in choices]
assert [c[1] for c in yt_choices(MIXED)] == [c[1] for c in choices]

# no audio at all: video-only adaptive cannot be muxed, so only a merged stream can save the menu
VIDEO_ONLY = {"duration": 213, "formats": [
    {"format_id": "137", "ext": "mp4", "height": 1080, "vcodec": "avc1.640028",
     "acodec": "none", "protocol": "https", "filesize": 1000, "tbr": 3000},
]}
assert yt_choices(VIDEO_ONLY) == []
VIDEO_ONLY_PLUS_COMBINED = {"duration": 213, "formats": VIDEO_ONLY["formats"] + [
    {"format_id": "18", "ext": "mp4", "height": 360, "vcodec": "avc1.42001E",
     "acodec": "mp4a.40.2", "protocol": "https", "filesize": 1500000, "tbr": 500},
]}
vc = yt_choices(VIDEO_ONLY_PLUS_COMBINED)
assert [c[0] for c in vc if c[0].startswith("🎬")] == ["🎬 360p · mp4 · 1.4 MB"]
assert any(c[0].startswith("🎵") for c in vc)

# the menu promises mp4, so a merged webm is never a video button; its audio can still become mp3
COMBINED_WEBM = {"duration": 213, "formats": [
    {"format_id": "43", "ext": "webm", "height": 360, "vcodec": "vp8", "acodec": "vorbis",
     "protocol": "https", "filesize": 1200, "tbr": 500},
]}
wc = yt_choices(COMBINED_WEBM)
assert not any(c[0].startswith("🎬") for c in wc)
assert [c[0] for c in wc] == ["🎵 audio · mp3 320kbps · 8.1 MB", "🎵 audio · mp3 192kbps · 4.9 MB",
                              "🎵 audio · mp3 128kbps · 3.3 MB"]
assert wc[0][1] == "ba[ext=m4a]/ba/b[acodec!=none]"

# the merged selector must resolve offline to the merged format itself
with _yt_dlp.YoutubeDL({"quiet": True}) as _y:
    _ctx = {"formats": COMBINED["formats"], "has_merged_format": True, "incomplete_formats": False}
    assert [f["format_id"] for f in _y.build_format_selector(cc[0][1])(_ctx)] == ["18"]
    # `ba` matches no audio-only stream here, so the trailing /b[acodec!=none] re-extracts from merged 18
    assert [f["format_id"] for f in _y.build_format_selector(cc[1][1])(_ctx)] == ["18"]

# regression: the merged button must resolve to the merged format, never a higher-bitrate video-only
# stream at the same height. Bare `b` already prefers merged formats when one matches, but its
# incomplete-formats fallback (used when a later extraction has no merged match) can pick a video-only
# stream; the explicit [acodec!=none] filter is what keeps that fallback from producing a silent mp4.
VIDEO_ONLY_AND_COMBINED_SAME_HEIGHT = {"duration": 213, "formats": [
    {"format_id": "137", "ext": "mp4", "height": 360, "vcodec": "avc1.64001E",
     "acodec": "none", "protocol": "https", "filesize": 1000, "tbr": 3000},
    {"format_id": "18", "ext": "mp4", "height": 360, "vcodec": "avc1.42001E",
     "acodec": "mp4a.40.2", "protocol": "https", "filesize": 1500000, "tbr": 500},
]}
sc = [c for c in yt_choices(VIDEO_ONLY_AND_COMBINED_SAME_HEIGHT) if c[0].startswith("🎬")]
assert [c[0] for c in sc] == ["🎬 360p · mp4 · 1.4 MB"], [c[0] for c in sc]
assert sc[0][1] == ("b[vcodec^=avc1][height<=360][ext=mp4][acodec!=none]"
                    "/b[height<=360][ext=mp4][acodec!=none]")
with _yt_dlp.YoutubeDL({"quiet": True}) as _y:
    _ctx = {"formats": VIDEO_ONLY_AND_COMBINED_SAME_HEIGHT["formats"],
            "has_merged_format": True, "incomplete_formats": False}
    assert [f["format_id"] for f in _y.build_format_selector(sc[0][1])(_ctx)] == ["18"], \
        "the merged button must not download the higher-bitrate silent 137 stream"
    # and the same button must not fall back to a video-only stream when a later extraction only has
    # that one: `b`'s incomplete-formats fallback would otherwise resolve to 137 and drop the audio.
    _ctx = {"formats": VIDEO_ONLY_AND_COMBINED_SAME_HEIGHT["formats"][:1],
            "has_merged_format": False, "incomplete_formats": True}
    assert [f["format_id"] for f in _y.build_format_selector(sc[0][1])(_ctx)] == [], \
        "a video-only fallback is a silent mp4 and must not be selected"

from bot import yt_cookies, yt_error, T
import os
os.environ.pop("YT_COOKIES", None)
assert yt_cookies() == {}
os.environ["YT_COOKIES"] = "firefox"  # browser name
assert yt_cookies() == {"cookiesfrombrowser": ("firefox", None, None, None)}
os.environ["YT_COOKIES"] = "firefox:work"  # optional firefox container
assert yt_cookies() == {"cookiesfrombrowser": ("firefox", "work", None, None)}
open("cookies.txt", "w").write("# Netscape HTTP Cookie File\n")
os.environ["YT_COOKIES"] = "cookies.txt"  # an exported file wins over being read as a browser name
assert yt_cookies() == {"cookiefile": "cookies.txt"}
os.remove("cookies.txt")
# a Windows path that does not exist must be reported, not mistaken for a browser named "C"
os.environ["YT_COOKIES"] = r"C:\tgsave\cookies.txt"
try:
    yt_cookies()
    raise AssertionError("a bad path should raise")
except RuntimeError as e:
    assert "neither a readable file nor one of" in str(e), e
os.environ.pop("YT_COOKIES", None)

# yt-dlp colours its errors for a terminal; the owner should see plain words and the fix
assert yt_error(Exception("ERROR: \x1b[0;31m[x] \x1b[0m [youtube] abc: Sign in to confirm you\u2019re not a bot.")) == T['yt_botcheck']
assert yt_error(ValueError("no such format")) == "ValueError: no such format"
assert yt_error(Exception("ERROR: Failed to decrypt with DPAPI. See ... for more info")) == T['yt_dpapi']

# yt-dlp 2026.12 enables deno only by default, so a node-only host must be enabled explicitly.
# PATH detection is offline: shutil.which is replaced, nothing is executed.
from bot import yt_js_runtime, yt_opts, yt_has_runtime, yt_info, yt_download

_saved_runtime = os.environ.pop("YT_JS_RUNTIME", None)


def _which_only(*names):
    return lambda exe: f"/usr/bin/{exe}" if exe in names else None


try:
    with patch.object(bot.shutil, "which", side_effect=_which_only("node")):
        assert yt_js_runtime() == {"js_runtimes": {"node": {}}}, yt_js_runtime()
    with patch.object(bot.shutil, "which", side_effect=_which_only("deno")):
        assert yt_js_runtime() == {"js_runtimes": {"deno": {}}}, yt_js_runtime()
    with patch.object(bot.shutil, "which", side_effect=_which_only("deno", "node")):
        assert yt_js_runtime() == {"js_runtimes": {"deno": {}, "node": {}}}, yt_js_runtime()
    with patch.object(bot.shutil, "which", return_value=None):
        assert yt_js_runtime() == {}, yt_js_runtime()
        assert "js_runtimes" not in yt_opts()  # nothing found: let yt-dlp's own default stand
    with patch.object(bot.shutil, "which", side_effect=_which_only("node")):
        # yt_info and yt_download both build their options through yt_opts
        assert yt_opts()["js_runtimes"] == {"node": {}}, yt_opts()["js_runtimes"]

    # ...and both must forward that mapping, not merely leave it in yt_opts. Capture the options they
    # actually hand to YoutubeDL, with the network calls replaced.
    captured = []

    class RecordingYDL:
        def __init__(self, opts):
            captured.append(opts)

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def extract_info(self, url, download=False):
            assert (url, download) == ("https://www.youtube.com/watch?v=abc", False)
            return {"title": "Title"}

        def download(self, urls):
            assert urls == ["https://www.youtube.com/watch?v=abc"]
            open(os.path.join(os.path.dirname(captured[-1]["outtmpl"]), "Title.mp4"), "w").close()

    with TemporaryDirectory() as d, patch.object(bot.shutil, "which", side_effect=_which_only("node")), \
            patch.object(bot.yt_dlp, "YoutubeDL", RecordingYDL), patch.object(bot, "yt_ffmpeg", return_value={}):
        assert yt_info("abc") == {"title": "Title"}
        assert yt_download("abc", ("", "bv*+ba", None, 0), d, "Title") == os.path.join(d, "Title.mp4")
    assert len(captured) == 2, captured
    assert captured[0]["js_runtimes"] == {"node": {}}, captured[0].get("js_runtimes")
    assert captured[1]["js_runtimes"] == {"node": {}}, captured[1].get("js_runtimes")

    # YT_JS_RUNTIME still wins and names the runtime from the executable's basename
    with TemporaryDirectory() as d:
        deno = os.path.join(d, "deno.exe")
        node = os.path.join(d, "node.exe")
        open(deno, "w").close()
        open(node, "w").close()
        os.environ["YT_JS_RUNTIME"] = deno
        assert yt_js_runtime() == {"js_runtimes": {"deno": {"path": deno}}}, yt_js_runtime()
        # an explicit YT_JS_RUNTIME wins even when PATH also finds another runtime
        with patch.object(bot.shutil, "which", side_effect=_which_only("node")):
            assert yt_js_runtime() == {"js_runtimes": {"deno": {"path": deno}}}, yt_js_runtime()
        os.environ["YT_JS_RUNTIME"] = node
        assert yt_js_runtime() == {"js_runtimes": {"node": {"path": node}}}, yt_js_runtime()
        os.environ["YT_JS_RUNTIME"] = os.path.join(d, "missing-node.exe")
        try:
            yt_js_runtime()
            raise AssertionError("a missing YT_JS_RUNTIME should raise")
        except RuntimeError as e:
            assert "not a file" in str(e), e
        assert yt_has_runtime() is False  # error formatting must not raise on a bad path
    os.environ.pop("YT_JS_RUNTIME", None)

    # yt_has_runtime follows yt-dlp's version support check, not merely executable presence
    class _Info:
        def __init__(self, supported):
            self.supported = supported

    class _Runtime:
        def __init__(self, info):
            self.info = info

    def _fake_ydl(*runtimes):
        class FakeYDL:
            def __init__(self, opts):
                self._js_runtimes = dict(enumerate(runtimes))

            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

        return FakeYDL

    with patch.object(bot.yt_dlp, "YoutubeDL", _fake_ydl(_Runtime(_Info(True)))):
        assert yt_has_runtime() is True
    with patch.object(bot.yt_dlp, "YoutubeDL", _fake_ydl(_Runtime(_Info(False)))):
        assert yt_has_runtime() is False  # found, but too old for yt-dlp
    with patch.object(bot.yt_dlp, "YoutubeDL", _fake_ydl(_Runtime(None))):
        assert yt_has_runtime() is False
    with patch.object(bot.yt_dlp, "YoutubeDL", _fake_ydl()):
        assert yt_has_runtime() is False

    # The real yt-dlp JsRuntimeInfo version gate, not a fake: which() decides what the bot enables,
    # and yt-dlp's own executable probe is replaced so nothing is executed. bot.shutil is the shutil
    # module, so the same which() patch is visible to yt-dlp as well.
    jsruntime = bot.yt_dlp.utils._jsruntime

    def _version_output(versions):
        def probe(exe, args, ignore_return_code=False):
            name = "deno" if "deno" in exe.lower() else "node" if "node" in exe.lower() else None
            return versions.get(name)
        return probe

    # The minimums come from the installed yt-dlp: they differ between the requirements floor
    # (2025.11.12, node 20+) and current releases (node 22+), so derive them instead of hardcoding.
    def _version_text(parts):
        return ".".join(str(part) for part in parts)

    node_min = jsruntime.NodeJsRuntime.MIN_SUPPORTED_VERSION
    deno_min = jsruntime.DenoJsRuntime.MIN_SUPPORTED_VERSION
    node_ok = "v" + _version_text(node_min)
    node_old = "v" + _version_text((max(node_min[0] - 1, 0),) + node_min[1:])
    deno_ok = "deno " + _version_text(deno_min)

    with patch.object(bot.shutil, "which", side_effect=_which_only("node")), \
            patch.object(jsruntime, "_get_exe_version_output", _version_output({"node": node_ok})):
        assert yt_has_runtime() is True
    with patch.object(bot.shutil, "which", side_effect=_which_only("node")), \
            patch.object(jsruntime, "_get_exe_version_output", _version_output({"node": node_old})):
        assert yt_has_runtime() is False  # node found, but below yt-dlp's minimum
    with patch.object(bot.shutil, "which", side_effect=_which_only("deno")), \
            patch.object(jsruntime, "_get_exe_version_output", _version_output({"deno": deno_ok})):
        assert yt_has_runtime() is True
    with patch.object(bot.shutil, "which", return_value=None), \
            patch.object(jsruntime, "_get_exe_version_output", _version_output({})):
        assert yt_has_runtime() is False

    # "Requested format is not available" has three actionable causes and no raw yt-dlp error
    FORMAT = Exception("ERROR: [youtube] abc: Requested format is not available. "
                       "Use --list-formats for a list of available formats")
    with patch.object(bot, "yt_has_runtime", return_value=False):
        assert yt_error(FORMAT) == T['yt_noruntime']
        # the bot-check and stale-page mappings must still win over the requested-format branch
        assert yt_error(Exception("Sign in to confirm you're not a bot. Requested format is not available")) == T['yt_botcheck']
        assert yt_error(Exception("ERROR: The page needs to be reloaded. Requested format is not available")) == T['yt_noruntime']
        # so must DPAPI and challenge-solving failures, runtime or not
        assert yt_error(Exception("Failed to decrypt with DPAPI. Requested format is not available")) == T['yt_dpapi']
        assert yt_error(Exception("challenge solving failed. Requested format is not available")) == T['yt_noejs']
    with patch.object(bot, "yt_has_runtime", return_value=True):
        assert yt_error(Exception("ERROR: The page needs to be reloaded. Requested format is not available")) == T['yt_stale']
        assert yt_error(Exception("Failed to decrypt with DPAPI. Requested format is not available")) == T['yt_dpapi']
        assert yt_error(Exception("challenge solving failed. Requested format is not available")) == T['yt_noejs']
    with patch.object(bot, "yt_has_runtime", return_value=True), patch.object(bot, "yt_has_ejs", return_value=False):
        assert yt_error(FORMAT) == T['yt_noejs']
    with patch.object(bot, "yt_has_runtime", return_value=True), patch.object(bot, "yt_has_ejs", return_value=True):
        assert yt_error(FORMAT) == T['yt_noformats']

    with patch.object(bot, "yt_has_runtime", return_value=True):
        assert yt_error(Exception("ERROR: The page needs to be reloaded")) == T['yt_stale']
    assert yt_error(Exception("ERROR: challenge solving failed")) == T['yt_noejs']
finally:
    os.environ.pop("YT_JS_RUNTIME", None)
    if _saved_runtime is not None:
        os.environ["YT_JS_RUNTIME"] = _saved_runtime

# the choice keyboard has to be inline buttons with callback data: Button.text is a reply-keyboard button
# that takes no data at all, and callback_data is capped at 64 bytes
from telethon import Button
from telethon.tl.types import KeyboardInlineButton
row = [Button.inline(c[0], data=f"yt:{'t' * 12}:{i}") for i, c in enumerate(yt_choices(INFO))]
assert all(isinstance(b, KeyboardInlineButton) for b in row), "choices must be inline buttons"
assert all(b.type.data == f"yt:{'t' * 12}:{i}".encode() for i, b in enumerate(row)), "callback data must round-trip"
assert all(len(b.type.data) <= 64 for b in row), "callback data over Telegram's 64-byte cap"

# Telethon hands callback data over as bytes, not str: matching and parsing both need to cope with that,
# and a str-only filter raises inside Telethon's func check so the handler silently never fires
assert (b"yt:abc:0".startswith(b"yt:")), "callback filter must match bytes"
assert b"yt:abc:0".decode().split(":") == ["yt", "abc", "0"]
assert not (b"other:abc:0".startswith(b"yt:"))
if os.environ.get("IG_TEST"):  # IG_TEST=<shortcode> hits Instagram for real; off by default
    import shutil
    from bot import ig_download
    folder, caption = ig_download(os.environ["IG_TEST"])
    files = os.listdir(folder)
    assert files and all(f.endswith((".jpg", ".mp4")) for f in files), files
    assert isinstance(caption, str) and caption, caption  # every test post above has one
    shutil.rmtree(folder)
print("ok")
