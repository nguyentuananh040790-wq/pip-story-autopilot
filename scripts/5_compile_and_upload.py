import datetime
import glob
import json
import os
import subprocess
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

INPUT_DIR = "compile_inputs"
OUT_VIDEO = "build/compilation.mp4"
STATE_PATH = "data/state.json"


def probe_duration(path):
    out = subprocess.check_output([
        "ffprobe", "-v", "error", "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1", path,
    ], text=True).strip()
    return float(out)


def fmt_ts(sec):
    s = int(sec)
    return f"{s // 60:02d}:{s % 60:02d}"


def main():
    os.makedirs("build", exist_ok=True)
    mp4s = sorted(glob.glob(os.path.join(INPUT_DIR, "**/*.mp4"), recursive=True))
    if len(mp4s) < 2:
        print(f"Need at least 2 MP4 files in {INPUT_DIR}/ to compile. Found {len(mp4s)}.")
        return

    mp4s = mp4s[-5:]
    concat_txt = "build/compile_concat.txt"
    chapters = []
    cursor = 0.0
    with open(concat_txt, "w", encoding="utf-8") as f:
        for i, path in enumerate(mp4s):
            name = os.path.splitext(os.path.basename(path))[0].replace("-", " ").title()
            chapters.append(f"{fmt_ts(cursor)} Story {i + 1}: {name}")
            cursor += probe_duration(path)
            f.write(f"file '{os.path.abspath(path)}'\n")

    subprocess.check_call([
        "ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", concat_txt,
        "-c", "copy", OUT_VIDEO,
    ])

    date_tag = datetime.datetime.now().strftime("%B %d, %Y")
    title = f"Bedtime English Stories Compilation for Kids ({fmt_ts(cursor)}) | Pip's Story Meadow"
    desc = (
        f"Cozy bedtime English story collection ({date_tag}) from Pip's Story Meadow!\n\n"
        "Chapters:\n" + "\n".join(chapters) +
        "\n\n#BedtimeStories #KidsEnglish #PipStoryMeadow"
    )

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
    youtube = build("youtube", "v3", credentials=creds)
    body = {
        "snippet": {
            "title": title[:100],
            "description": desc,
            "tags": ["bedtime stories compilation", "kids english stories", "sleep stories for kids"],
            "categoryId": "27",
            "defaultLanguage": "en",
            "defaultAudioLanguage": "en",
        },
        "status": {
            "privacyStatus": os.environ.get("YT_PRIVACY", "public"),
            "selfDeclaredMadeForKids": True,
        },
    }
    media = MediaFileUpload(OUT_VIDEO, mimetype="video/mp4", resumable=True, chunksize=4 * 1024 * 1024)
    req = youtube.videos().insert(part="snippet,status", body=body, media_body=media)
    resp = None
    while resp is None:
        _, resp = req.next_chunk()

    with open(STATE_PATH, "r", encoding="utf-8") as f:
        state = json.load(f)
    state.setdefault("compilations", []).append({
        "video_id": resp["id"],
        "episodes_count": len(mp4s),
        "duration": round(cursor, 2),
        "uploaded_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
    })
    with open(STATE_PATH, "w", encoding="utf-8") as f:
        json.dump(state, f, indent=2, ensure_ascii=False)
    print(f"Compilation uploaded: {resp['id']}")


if __name__ == "__main__":
    main()
