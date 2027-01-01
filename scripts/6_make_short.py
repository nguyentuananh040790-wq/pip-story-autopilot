import asyncio
import base64
import datetime
import io
import json
import os
import random
import re
import subprocess
import textwrap
import time
import edge_tts
import requests
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload
from PIL import Image, ImageDraw, ImageFilter, ImageFont

FALLBACK_DIR = "assets/fallback_scenes"
BGM_PATH = "assets/bgm_lullaby.mp3"
WIDTH, HEIGHT, FPS = 1080, 1920, 30
SUP_W, SUP_H = 2160, 3840  # 2x supersample cho zoompan mượt không giật
MODELS = ["gemini-2.5-flash", "gemini-2.0-flash"]
VOICE = os.environ.get("TTS_VOICE", "en-US-AriaNeural")
RATE = os.environ.get("TTS_RATE", "-10%")
SCENE_KEYS = ["morning", "path", "sunset", "night"]
MOTIONS = ["zoom-in", "pan-right", "zoom-out", "pan-left"]
CF_MODEL = "@cf/black-forest-labs/flux-1-schnell"

# Khóa cứng ngoại hình từng nhân vật (xoá tên riêng để FLUX không vẽ thành người/nai)
CHARACTER_BIBLE = {
    "pip": "a cute small orange-red baby fox kit with fluffy white-tipped tail, wearing round glasses and a sky-blue knitted scarf",
    "bella": "a cute small fluffy white bunny rabbit with long floppy ears and a tiny pink bow",
    "sunny": "a tiny cheerful round bright yellow songbird",
    "oliver": "a gentle small brown owl with big warm eyes",
    "tilly": "a cute little green turtle with a warm brown shell",
}

STYLE_PREFIX = (
    "Children's picture book watercolor illustration, soft pastel gouache, "
    "adorable woodland animal characters only. "
)
STYLE_SUFFIX = (
    ", warm cozy storybook lighting, full body centered with comfortable margins, "
    "strictly no humans, no people, no children, no deer, no text, no watermark, no letters"
)


def enforce_character_bible(raw_prompt):
    p = str(raw_prompt or "").strip()
    matched = False
    for name, desc in CHARACTER_BIBLE.items():
        pattern = re.compile(rf"\b{name}\b", re.IGNORECASE)
        if pattern.search(p):
            matched = True
            p = pattern.sub(desc, p)
    if not matched:
        p = f"{CHARACTER_BIBLE['pip']}, {p}"
    for bad in [r"\blittle boy\b", r"\blittle girl\b", r"\bchildren\b", r"\bchild\b", r"\bhuman\b", r"\bperson\b"]:
        p = re.sub(bad, "little woodland animal", p, flags=re.IGNORECASE)
    return p


def get_api_keys():
    raw = os.environ.get("GEMINI_API_KEYS", "") or os.environ.get("GEMINI_API_KEY", "")
    return [k.strip() for k in raw.replace("\n", ",").split(",") if k.strip()]


def load_font(size, bold=True):
    candidates = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    ]
    for c in candidates:
        if os.path.exists(c):
            return ImageFont.truetype(c, size)
    return ImageFont.load_default()


def generate_short_script(keys):
    themes = [
        "Word of the Day with Pip: gentle kindness words",
        "Mini 40-second bedtime story with Pip and Bella",
        "Funny little woodland secret Sunny shares with Pip",
        "A calm breathing game with Pip before sleep",
        "English vocabulary riddle with Pip the little fox",
    ]
    chosen = random.choice(themes)
    prompt = f"""
Create a heartwarming YouTube Short script (35-50 seconds total when read slowly) for kids ages 3-7 on "Pip's Story Meadow".
Characters: Pip (cute baby red fox with round glasses and sky-blue scarf), Bella (gentle white bunny), Sunny (cheerful yellow bird).
Theme today: {chosen}

Return ONLY valid JSON:
{{
  "title": "Catchy short title under 70 chars #Shorts",
  "description": "1-2 warm sentences for parents and kids, ending with #Shorts #BedtimeStories #KidsEnglish #PipStoryMeadow",
  "tags": ["shorts", "kids english", "bedtime story", "pip story meadow"],
  "word_badge": "WORD: KINDNESS",
  "scenes": [
    {{"title": "Hook", "voice": "Short warm 1-2 sentence hook (18-24 words).", "bg_key": "morning", "image_prompt": "Detailed visual scene in English showing Pip, Bella, or Sunny doing the exact action of this scene."}},
    {{"title": "Middle 1", "voice": "1-2 simple sentences (20-26 words).", "bg_key": "path", "image_prompt": "Detailed visual scene in English matching this narration."}},
    {{"title": "Middle 2", "voice": "1-2 cozy sentences (20-26 words).", "bg_key": "sunset", "image_prompt": "Detailed visual scene in English matching this narration."}},
    {{"title": "Closing", "voice": "Sweet ending + goodnight/see you tomorrow (16-22 words).", "bg_key": "night", "image_prompt": "Detailed cozy bedtime visual scene in English matching this narration."}}
  ]
}}
Rules:
- Exactly 4 scenes, total 80-105 words so duration stays strictly 35-55 seconds (ideal for YouTube Shorts).
- Simple cheerful English, no emojis, no markdown.
"""
    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": 0.9, "responseMimeType": "application/json"},
    }
    last_err = None
    for model in MODELS:
        for key in keys:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={key}"
            try:
                r = requests.post(url, json=payload, timeout=45)
                if r.status_code == 200:
                    return json.loads(r.json()["candidates"][0]["content"]["parts"][0]["text"])
                last_err = f"{model} HTTP {r.status_code}: {r.text[:200]}"
            except Exception as exc:
                last_err = f"{model} err: {exc}"
    raise RuntimeError(f"Gemini Short generation failed: {last_err}")


def generate_short_scene_image(scene, idx, out_path):
    account_id = os.environ.get("CLOUDFLARE_ACCOUNT_ID", "").strip()
    api_token = os.environ.get("CLOUDFLARE_API_TOKEN", "").strip()
    if not account_id or not api_token:
        return None

    img_prompt = str(scene.get("image_prompt", "")).strip() or f"Pip in a cozy meadow, {scene.get('voice', '')[:160]}"
    locked_prompt = enforce_character_bible(img_prompt)
    full_prompt = f"{STYLE_PREFIX}{locked_prompt}{STYLE_SUFFIX}"[:1900]
    url = f"https://api.cloudflare.com/client/v4/accounts/{account_id}/ai/run/{CF_MODEL}"
    headers = {
        "Authorization": f"Bearer {api_token}",
        "Content-Type": "application/json",
    }
    for attempt in range(2):
        try:
            r = requests.post(url, headers=headers, json={"prompt": full_prompt, "steps": 6}, timeout=90)
            if r.status_code != 200:
                raise RuntimeError(f"HTTP {r.status_code}: {r.text[:200]}")
            b64 = (r.json().get("result") or {}).get("image")
            if not b64:
                raise RuntimeError("Empty image payload")
            img = Image.open(io.BytesIO(base64.b64decode(b64))).convert("RGB")
            img.save(out_path, "JPEG", quality=92)
            print(f"  -> Generated AI image for short scene {idx + 1}: {out_path}")
            return out_path
        except Exception as exc:
            print(f"  -> CF image attempt {attempt + 1} failed for scene {idx + 1}: {exc}")
            time.sleep(2)
    return None


def probe_duration(path):
    out = subprocess.check_output([
        "ffprobe", "-v", "error", "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1", path,
    ], text=True).strip()
    return float(out)


async def synth_all(scenes):
    os.makedirs("build_short/audio", exist_ok=True)
    for i, s in enumerate(scenes):
        ap = f"build_short/audio/s{i + 1:02d}.mp3"
        comm = edge_tts.Communicate(text=s["voice"].strip(), voice=VOICE, rate=RATE)
        await comm.save(ap)
        s["audio_path"] = ap
        s["duration"] = round(probe_duration(ap) + 0.35, 2)
    return scenes


def fit_cover(img, target_w, target_h):
    target_ratio = target_w / target_h
    src_ratio = img.width / img.height
    if src_ratio > target_ratio:
        new_w = int(img.height * target_ratio)
        left = (img.width - new_w) // 2
        cropped = img.crop((left, 0, left + new_w, img.height))
    else:
        new_h = int(img.width / target_ratio)
        top = (img.height - new_h) // 2
        cropped = img.crop((0, top, img.width, top + new_h))
    return cropped.resize((target_w, target_h), Image.LANCZOS)


def make_vertical_frame(scene, idx, story, out_png):
    os.makedirs("build_short/images", exist_ok=True)
    ai_path = generate_short_scene_image(scene, idx, f"build_short/images/s{idx + 1:02d}.jpg")

    bg_key = scene.get("bg_key", SCENE_KEYS[idx % len(SCENE_KEYS)])
    vertical_path = os.path.join(FALLBACK_DIR, "vertical", f"{bg_key}.jpg")
    landscape_path = os.path.join(FALLBACK_DIR, f"{bg_key}.jpg")
    if not os.path.exists(landscape_path):
        landscape_path = os.path.join(FALLBACK_DIR, "morning.jpg")

    if ai_path and os.path.exists(ai_path):
        img_path = ai_path
        use_native_vertical = False
    elif os.path.exists(vertical_path):
        img_path = vertical_path
        use_native_vertical = True
    else:
        img_path = landscape_path
        use_native_vertical = False

    src = Image.open(img_path).convert("RGB")

    if use_native_vertical or (src.width / src.height) <= 0.85:
        im = fit_cover(src, WIDTH, HEIGHT).convert("RGBA")
        ov = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
        d = ImageDraw.Draw(ov)
        d.rectangle([0, 0, WIDTH, 340], fill=(28, 20, 14, 110))
        d.rectangle([0, 1260, WIDTH, HEIGHT], fill=(24, 18, 12, 160))
    else:
        # Không cắt nhân vật — nền mờ 9:16 + khung tranh bo tròn trọn vẹn (tối ưu cả 1:1 FLUX lẫn 16:9)
        bg = fit_cover(src, WIDTH, HEIGHT).filter(ImageFilter.GaussianBlur(radius=38)).convert("RGBA")
        tint = Image.new("RGBA", (WIDTH, HEIGHT), (24, 18, 12, 125))
        im = Image.alpha_composite(bg, tint)

        max_w = WIDTH - 64   # 1016px
        max_h = 720          # vừa khít khoảng y=385..1105, không đụng badge hay phụ đề
        scale = min(max_w / src.width, max_h / src.height)
        card_w = int(src.width * scale)
        card_h = int(src.height * scale)
        card_x = (WIDTH - card_w) // 2
        card_y = 385 + (max_h - card_h) // 2

        ov = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
        d = ImageDraw.Draw(ov)
        d.rounded_rectangle(
            [card_x - 6, card_y + 12, card_x + card_w + 6, card_y + card_h + 24],
            radius=38, fill=(0, 0, 0, 115),
        )
        d.rounded_rectangle(
            [card_x - 8, card_y - 8, card_x + card_w + 8, card_y + card_h + 8],
            radius=36, fill=(255, 244, 214, 245), outline=(224, 122, 63, 255), width=5,
        )
        im = Image.alpha_composite(im, ov)

        card_img = src.resize((card_w, card_h), Image.LANCZOS).convert("RGBA")
        mask = Image.new("L", (card_w, card_h), 0)
        ImageDraw.Draw(mask).rounded_rectangle([0, 0, card_w, card_h], radius=30, fill=255)
        im.paste(card_img, (card_x, card_y), mask)

        ov = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
        d = ImageDraw.Draw(ov)

    badge = str(story.get("word_badge") or "PIP'S STORY MEADOW").upper()[:28]
    d.rounded_rectangle([90, 165, WIDTH - 90, 255], radius=45, fill=(255, 244, 214, 240), outline=(224, 122, 63, 255), width=6)
    d.text((WIDTH // 2, 210), badge, font=load_font(40, bold=True), fill=(176, 72, 24, 255), anchor="mm")

    if not (use_native_vertical or (src.width / src.height) <= 0.85):
        d.text((WIDTH // 2, 325), "Pip's Story Meadow", font=load_font(34, bold=True), fill=(255, 244, 214, 235), anchor="mm")

    lines = textwrap.wrap(scene["voice"].strip(), width=28)[:5]
    if lines:
        f_sub = load_font(44, bold=True)
        line_h = 60
        box_h = len(lines) * line_h + 52
        box_y = 1495 - box_h
        d.rounded_rectangle([64, box_y, WIDTH - 104, box_y + box_h], radius=30, fill=(24, 18, 14, 210))
        for li, ln in enumerate(lines):
            d.text((WIDTH // 2 - 20, box_y + 26 + li * line_h + 24), ln, font=f_sub, fill=(255, 255, 255, 255), anchor="mm")

    Image.alpha_composite(im, ov).convert("RGB").save(out_png, "PNG")


def render_clip_smooth(scene, idx, png_path, out_mp4):
    dur = float(scene["duration"])
    frames = max(int(dur * FPS), FPS)
    motion = MOTIONS[idx % len(MOTIONS)]
    p = f"(on/{frames})"

    if motion == "zoom-in":
        zp = f"zoompan=z='1.0+0.04*{p}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s={WIDTH}x{HEIGHT}:fps={FPS}"
    elif motion == "zoom-out":
        zp = f"zoompan=z='1.04-0.04*{p}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s={WIDTH}x{HEIGHT}:fps={FPS}"
    elif motion == "pan-left":
        zp = f"zoompan=z=1.04:x='(iw-iw/zoom)*(1-{p})':y='ih/2-(ih/zoom/2)':d={frames}:s={WIDTH}x{HEIGHT}:fps={FPS}"
    else:
        zp = f"zoompan=z=1.04:x='(iw-iw/zoom)*{p}':y='ih/2-(ih/zoom/2)':d={frames}:s={WIDTH}x{HEIGHT}:fps={FPS}"

    fade_out_st = max(0.2, dur - 0.35)
    vf = f"scale={SUP_W}:{SUP_H}:flags=lanczos,{zp},fade=t=in:st=0:d=0.3,fade=t=out:st={fade_out_st:.2f}:d=0.35,format=yuv420p"

    subprocess.check_call([
        "ffmpeg", "-y",
        "-i", png_path,
        "-i", scene["audio_path"],
        "-vf", vf,
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "22",
        "-c:a", "aac", "-b:a", "128k", "-ar", "44100", "-ac", "2",
        "-t", f"{dur:.2f}",
        out_mp4,
    ])


def upload_short(story, video_path):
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
    offset_hours = int(os.environ.get("YT_PUBLISH_OFFSET_HOURS", "1"))
    status_body = {"selfDeclaredMadeForKids": True}
    if offset_hours > 0:
        dt = datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(hours=offset_hours)
        status_body["privacyStatus"] = "private"
        status_body["publishAt"] = dt.strftime("%Y-%m-%dT%H:%M:%SZ")
    else:
        status_body["privacyStatus"] = "public"

    title = str(story.get("title", "Pip's Mini Story #Shorts"))
    if "#shorts" not in title.lower():
        title = f"{title[:88]} #Shorts"

    body = {
        "snippet": {
            "title": title[:100],
            "description": str(story.get("description", "Gentle English story for kids! #Shorts"))[:4900],
            "tags": story.get("tags", ["shorts", "kids english", "pip story meadow"]),
            "categoryId": "27",
            "defaultLanguage": "en",
            "defaultAudioLanguage": "en",
        },
        "status": status_body,
    }
    media = MediaFileUpload(video_path, mimetype="video/mp4", resumable=True, chunksize=4 * 1024 * 1024)
    req = youtube.videos().insert(part="snippet,status", body=body, media_body=media)
    resp = None
    while resp is None:
        _, resp = req.next_chunk()
    print(f"Short uploaded! Video ID: {resp['id']}")


def main():
    keys = get_api_keys()
    if not keys:
        raise RuntimeError("Missing GEMINI_API_KEYS environment variable.")
    os.makedirs("build_short/frames", exist_ok=True)
    os.makedirs("build_short/clips", exist_ok=True)

    story = generate_short_script(keys)
    scenes = asyncio.run(synth_all(story["scenes"][:4]))

    clip_paths = []
    for i, s in enumerate(scenes):
        png = f"build_short/frames/s{i + 1:02d}.png"
        mp4 = f"build_short/clips/s{i + 1:02d}.mp4"
        make_vertical_frame(s, i, story, png)
        render_clip_smooth(s, i, png, mp4)
        clip_paths.append(os.path.abspath(mp4))

    concat_txt = "build_short/concat.txt"
    with open(concat_txt, "w", encoding="utf-8") as f:
        for p in clip_paths:
            f.write(f"file '{p}'\n")

    raw_mp4 = "build_short/short_raw.mp4"
    final_mp4 = "build_short/short_final.mp4"
    subprocess.check_call([
        "ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", concat_txt, "-c", "copy", raw_mp4,
    ])

    if os.path.exists(BGM_PATH):
        subprocess.check_call([
            "ffmpeg", "-y", "-i", raw_mp4, "-stream_loop", "-1", "-i", BGM_PATH,
            "-filter_complex", "[1:a]volume=0.10[bgm];[0:a][bgm]amix=inputs=2:duration=first:dropout_transition=2[aout]",
            "-map", "0:v", "-map", "[aout]", "-c:v", "copy", "-c:a", "aac", "-b:a", "128k", final_mp4,
        ])
    else:
        os.replace(raw_mp4, final_mp4)

    total = round(sum(s["duration"] for s in scenes), 1)
    print(f"Short ready ({total}s): {final_mp4}")
    upload_short(story, final_mp4)


if __name__ == "__main__":
    main()
