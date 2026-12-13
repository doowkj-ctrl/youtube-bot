"""Загрузка видео на YouTube (YouTube Data API v3)."""
import os
import random
import time

from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
from googleapiclient.http import MediaFileUpload


def service():
    creds = Credentials(
        None,
        refresh_token=os.environ["YT_REFRESH_TOKEN"],
        token_uri="https://oauth2.googleapis.com/token",
        client_id=os.environ["YT_CLIENT_ID"],
        client_secret=os.environ["YT_CLIENT_SECRET"],
    )
    return build("youtube", "v3", credentials=creds, cache_discovery=False)


def upload(path, title, description, tags, publish_at=None, privacy="public", category="24", thumbnail=None):
    yt = service()
    status = {"privacyStatus": privacy, "selfDeclaredMadeForKids": False, "embeddable": True}
    if publish_at:  # отложенная публикация: видео станет публичным само
        status["privacyStatus"] = "private"
        status["publishAt"] = publish_at
    body = {
        "snippet": {"title": title[:100], "description": description[:4900], "tags": tags,
                    "categoryId": category, "defaultLanguage": "ru", "defaultAudioLanguage": "ru"},
        "status": status,
    }
    media = MediaFileUpload(path, mimetype="video/mp4", chunksize=8 * 1024 * 1024, resumable=True)
    req = yt.videos().insert(part="snippet,status", body=body, media_body=media)
    resp, retry = None, 0
    while resp is None:
        try:
            st, resp = req.next_chunk()
            if st:
                print(f"  загрузка {int(st.progress() * 100)}%", flush=True)
        except HttpError as e:
            if e.resp.status in (500, 502, 503, 504) and retry < 8:
                retry += 1
                time.sleep(min(60, 2 ** retry + random.random()))
                continue
            raise
        except (ConnectionError, TimeoutError):
            retry += 1
            if retry > 8:
                raise
            time.sleep(5 * retry)
    vid = resp["id"]
    print(f"Загружено: https://youtu.be/{vid}  (статус: {status['privacyStatus']}, publishAt={publish_at})")
    if thumbnail and os.path.exists(thumbnail):
        try:
            yt.thumbnails().set(videoId=vid, media_body=MediaFileUpload(thumbnail, mimetype="image/jpeg")).execute()
        except Exception as e:  # нужен подтверждённый аккаунт — не критично
            print("Обложка не загружена:", e)
    return vid
