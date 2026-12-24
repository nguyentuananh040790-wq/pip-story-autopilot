import json
import os
import subprocess
import textwrap
from PIL import Image, ImageDraw, ImageFont

TIMELINE_PATH = "build/timeline.json"
OUT_VIDEO = "build/episode.mp4"
OUT_THUMB = "build/thumbnail.jpg"
BGM_PATH = "assets/bgm_lullaby.mp3"
FALLBACK_DIR = "assets/fallback_scenes"
WIDTH, HEIGHT, FPS = 1280, 720, 30


def load_font(size, bold=True):
    candidates = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    ]
    for c in candidates:
        if os.path.exists(c):
            return ImageFont.truetype(c, size)
    return ImageFont.load_default()


def pick_bg_image(scene):
    custom = f"build/images/{scene['id']}.jpg"
    if os.path.exists(custom):
        return custom
    key = scene.get("bg_key", "morning")
    candidate = os.path.join(FALLBACK_DIR, f"{key}.jpg")
    if os.path.exists(candidate):
        return candidate
    for name in os.listdir(FALLBACK_DIR):
        if name.lower().endswith((".jpg", ".jpeg", ".png")):
            return os.path.join(FALLBACK_DIR, name)
    raise FileNotFoundError("No background image found in assets/fallback_scenes/")


def make_scene_card(scene, story, out_png):
    bg_path = pick_bg_image(scene)
    im = Image.open(bg_path).convert("RGBA").resize((WIDTH, HEIGHT), Image.LANCZOS)
    overlay = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)

    if scene["type"] == "cover":
        box = [140, 515, 1140, 675]
        draw.rounded_rectangle(box, radius=26, fill=(38, 28, 20, 198), outline=(255, 224, 155, 190), width=4)
        f_sub = load_font(22, bold=True)
        f_title = load_font(40, bold=True)
        draw.text((WIDTH // 2, 550), "PIP'S STORY MEADOW  •  BEDTIME ENGLISH STORY", font=f_sub, fill=(255, 223, 142, 255), anchor="mm")
        title_line = textwrap.shorten(story["short_title"], width=42, placeholder="...")
        draw.text((WIDTH // 2, 616), title_line, font=f_title, fill=(255, 255, 255, 255), anchor="mm")
    elif scene["type"] == "vocab":
        draw.rectangle([0, 0, WIDTH, HEIGHT], fill=(24, 22, 42, 152))
        f_h = load_font(44, bold=True)
        f_w = load_font(29, bold=True)
        f_m = load_font(19, bold=False)
        draw.text((WIDTH // 2, 96), "Words We Learned Today", font=f_h, fill=(255, 223, 142, 255), anchor="mm")
        vocab = story.get("vocab", [])[:5]
        card_w, card_h, gap = 345, 145, 26
        positions = []
        r1 = vocab[:3]
        r2 = vocab[3:5]
        start1 = (WIDTH - (len(r1) * card_w + max(0, len(r1) - 1) * gap)) // 2
        for i, v in enumerate(r1):
            positions.append((start1 + i * (card_w + gap), 175, v))
        start2 = (WIDTH - (len(r2) * card_w + max(0, len(r2) - 1) * gap)) // 2
        for i, v in enumerate(r2):
            positions.append((start2 + i * (card_w + gap), 355, v))
        for x, y, v in positions:
            draw.rounded_rectangle([x, y, x + card_w, y + card_h], radius=22, fill=(255, 250, 240, 242), outline=(240, 190, 103, 255), width=4)
            draw.text((x + card_w // 2, y + 52), str(v.get("word", "")).title(), font=f_w, fill=(196, 97, 40, 255), anchor="mm")
            wrapped = textwrap.wrap(str(v.get("meaning", "")), width=28)[:2]
            for li, ln in enumerate(wrapped):
                draw.text((x + card_w // 2, y + 96 + li * 26), ln, font=f_m, fill=(60, 50, 40, 255), anchor="mm")
        draw.text((WIDTH // 2, 590), "Sweet dreams, little dreamer!", font=load_font(26, bold=True), fill=(255, 244, 214, 255), anchor="mm")
    else:
        # Story scene: gentle readable subtitle pill
        draw.rounded_rectangle([26, 24, 305, 66], radius=22, fill=(38, 28, 20, 150))
        draw.text((46, 45), "Pip's Story Meadow", font=load_font(19, bold=True), fill=(255, 229, 161, 255), anchor="lm")

        text = scene["voice"].strip()
        lines = textwrap.wrap(text, width=62)[:3]
        if lines:
            f_sub = load_font(28, bold=True)
            line_h = 38
            box_h = len(lines) * line_h + 34
            box_y = HEIGHT - box_h - 30
            draw.rounded_rectangle([76, box_y, WIDTH - 76, box_y + box_h], radius=20, fill=(24, 20, 16, 192))
            for li, ln in enumerate(lines):
                draw.text((WIDTH // 2, box_y + 20 + li * line_h + 16), ln, font=f_sub, fill=(255, 255, 255, 255), anchor="mm")

    Image.alpha_composite(im, overlay).convert("RGB").save(out_png, "PNG")


def make_thumbnail(story):
    bg_path = os.path.join(FALLBACK_DIR, "morning.jpg")
    if not os.path.exists(bg_path):
        bg_path = pick_bg_image(story["scenes"][0])
    im = Image.open(bg_path).convert("RGBA").resize((1280, 720), Image.LANCZOS)
    ov = Image.new("RGBA", (1280, 720), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    d.rounded_rectangle([40, 40, 1240, 210], radius=28, fill=(255, 246, 226, 232), outline=(224, 122, 63, 255), width=8)
    label = str(story.get("thumbnail_text") or story["short_title"]).upper()
    label = textwrap.shorten(label, width=32, placeholder="...")
    d.text((640, 125), label, font=load_font(62, bold=True), fill=(180, 72, 24, 255), anchor="mm")
    Image.alpha_composite(im, ov).convert("RGB").save(OUT_THUMB, "JPEG", quality=92)


def render_scene_clip(scene, png_path, out_mp4):
    dur = float(scene["duration"])
    frames = max(int(dur * FPS), FPS)
    motion = scene.get("motion", "zoom-in")
    p = f"(on/{frames})"

    if motion == "zoom-in":
        zp = f"zoompan=z='1.0+0.07*{p}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s={WIDTH}x{HEIGHT}:fps={FPS}"
    elif motion == "zoom-out":
        zp = f"zoompan=z='1.07-0.07*{p}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s={WIDTH}x{HEIGHT}:fps={FPS}"
    elif motion == "pan-left":
        zp = f"zoompan=z=1.08:x='(iw-iw/zoom)*(1-{p})':y='ih/2-(ih/zoom/2)':d={frames}:s={WIDTH}x{HEIGHT}:fps={FPS}"
    else:
        zp = f"zoompan=z=1.08:x='(iw-iw/zoom)*{p}':y='ih/2-(ih/zoom/2)':d={frames}:s={WIDTH}x{HEIGHT}:fps={FPS}"

    fade_out_st = max(0.2, dur - 0.5)
    # Supersample 3x trước zoompan để khử hoàn toàn hiện tượng giật pixel
    vf = f"scale=3840:2160:flags=lanczos,{zp},fade=t=in:st=0:d=0.4,fade=t=out:st={fade_out_st:.2f}:d=0.45,format=yuv420p"

    cmd = [
        "ffmpeg", "-y",
        "-i", png_path,
        "-i", scene["audio_path"],
        "-vf", vf,
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "22",
        "-c:a", "aac", "-b:a", "128k", "-ar", "44100", "-ac", "2",
        "-t", f"{dur:.2f}",
        out_mp4,
    ]
    subprocess.check_call(cmd)


def main():
    os.makedirs("build/frames", exist_ok=True)
    os.makedirs("build/clips", exist_ok=True)

    with open(TIMELINE_PATH, "r", encoding="utf-8") as f:
        story = json.load(f)

    clip_list = []
    for scene in story["scenes"]:
        png = f"build/frames/{scene['id']}.png"
        mp4 = f"build/clips/{scene['id']}.mp4"
        print(f"Rendering {scene['id']} ({scene['duration']}s)...")
        make_scene_card(scene, story, png)
        render_scene_clip(scene, png, mp4)
        clip_list.append(os.path.abspath(mp4))

    concat_txt = "build/concat.txt"
    with open(concat_txt, "w", encoding="utf-8") as f:
        for p in clip_list:
            f.write(f"file '{p}'\n")

    raw_video = "build/episode_raw.mp4"
    subprocess.check_call([
        "ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", concat_txt,
        "-c", "copy", raw_video,
    ])

    if os.path.exists(BGM_PATH):
        print("Mixing gentle background lullaby music...")
        subprocess.check_call([
            "ffmpeg", "-y",
            "-i", raw_video,
            "-stream_loop", "-1", "-i", BGM_PATH,
            "-filter_complex", "[1:a]volume=0.10[bgm];[0:a][bgm]amix=inputs=2:duration=first:dropout_transition=2[aout]",
            "-map", "0:v", "-map", "[aout]",
            "-c:v", "copy", "-c:a", "aac", "-b:a", "128k",
            OUT_VIDEO,
        ])
    else:
        os.replace(raw_video, OUT_VIDEO)

    make_thumbnail(story)
    print(f"Done! Video: {OUT_VIDEO} | Thumbnail: {OUT_THUMB}")


if __name__ == "__main__":
    main()
