import datetime
import json
import os
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

TIMELINE_PATH = "build/timeline.json"
VIDEO_PATH = "build/episode.mp4"
THUMB_PATH = "build/thumbnail.jpg"
TOPICS_PATH = "data/topics_queue.json"
STATE_PATH = "data/state.json"


def build_youtube_client():
    creds = Credentials(
        token=None,
        refresh_token=os.environ["YT_REFRESH_TOKEN"],
        token_uri="https://oauth2.googleapis.com/token",
        client_id=os.environ["YT_CLIENT_ID"],
        client_secret=os.environ["YT_CLIENT_SECRET"],
        scopes=[
            "https://www.googleapis.com/auth/youtube.upload",
            "https://www.googleapis.com/auth/youtube",
        ],
    )
    return build("youtube", "v3", credentials=creds)


def main():
    with open(TIMELINE_PATH, "r", encoding="utf-8") as f:
        story = json.load(f)

    youtube = build_youtube_client()
    privacy = os.environ.get("YT_PRIVACY", "public")
    publish_offset_hours = int(os.environ.get("YT_PUBLISH_OFFSET_HOURS", "0"))

    status_body = {
        "selfDeclaredMadeForKids": True,
    }
    if publish_offset_hours > 0:
        publish_dt = datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(hours=publish_offset_hours)
        status_body["privacyStatus"] = "private"
        status_body["publishAt"] = publish_dt.strftime("%Y-%m-%dT%H:%M:%SZ")
    else:
        status_body["privacyStatus"] = privacy

    body = {
        "snippet": {
            "title": story["title"][:100],
            "description": story["description"][:4900],
            "tags": story.get("tags", []),
            "categoryId": "27",  # Education
            "defaultLanguage": "en",
            "defaultAudioLanguage": "en",
        },
        "status": status_body,
    }

    media = MediaFileUpload(VIDEO_PATH, mimetype="video/mp4", resumable=True, chunksize=4 * 1024 * 1024)
    print(f"Uploading {VIDEO_PATH} to YouTube...")
    req = youtube.videos().insert(part="snippet,status", body=body, media_body=media)
    response = None
    while response is None:
        status, response = req.next_chunk()
        if status:
            print(f"Upload progress: {int(status.progress() * 100)}%")

    video_id = response["id"]
    print(f"Uploaded video ID: {video_id}")

    # Custom thumbnail
    if os.path.exists(THUMB_PATH):
        try:
            youtube.thumbnails().set(
                videoId=video_id,
                media_body=MediaFileUpload(THUMB_PATH, mimetype="image/jpeg"),
            ).execute()
            print("Custom thumbnail attached.")
        except Exception as exc:
            print(f"Thumbnail upload skipped: {exc}")

    # Add to playlist if configured
    playlist_id = os.environ.get("YT_PLAYLIST_ID", "").strip()
    if playlist_id:
        try:
            youtube.playlistItems().insert(
                part="snippet",
                body={
                    "snippet": {
                        "playlistId": playlist_id,
                        "resourceId": {"kind": "youtube#video", "videoId": video_id},
                    }
                },
            ).execute()
            print(f"Added to playlist {playlist_id}.")
        except Exception as exc:
            print(f"Playlist insert skipped: {exc}")

    # Mark topic done & save state
    with open(TOPICS_PATH, "r", encoding="utf-8") as f:
        topics = json.load(f)
    for t in topics:
        if t["id"] == story["topic_id"]:
            t["status"] = "done"
            t["video_id"] = video_id
            break
    with open(TOPICS_PATH, "w", encoding="utf-8") as f:
        json.dump(topics, f, indent=2, ensure_ascii=False)

    with open(STATE_PATH, "r", encoding="utf-8") as f:
        state = json.load(f)
    state.setdefault("episodes", []).append({
        "topic_id": story["topic_id"],
        "short_title": story["short_title"],
        "video_id": video_id,
        "duration": story["total_duration"],
        "uploaded_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
    })
    with open(STATE_PATH, "w", encoding="utf-8") as f:
        json.dump(state, f, indent=2, ensure_ascii=False)
    print("State updated cleanly.")


if __name__ == "__main__":
    main()
