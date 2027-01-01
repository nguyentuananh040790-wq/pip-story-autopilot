import base64
import io
import json
import os
import re
import time
import requests
from PIL import Image

STORY_PATH = "build/story.json"
OUT_DIR = "build/images"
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
    # Thay các từ dễ khiến FLUX vẽ ra người
    for bad in [r"\blittle boy\b", r"\blittle girl\b", r"\bchildren\b", r"\bchild\b", r"\bhuman\b", r"\bperson\b"]:
        p = re.sub(bad, "little woodland animal", p, flags=re.IGNORECASE)
    return p


def generate_cf_image(prompt, account_id, api_token, out_path, steps=6, timeout=90):
    url = f"https://api.cloudflare.com/client/v4/accounts/{account_id}/ai/run/{CF_MODEL}"
    headers = {
        "Authorization": f"Bearer {api_token}",
        "Content-Type": "application/json",
    }
    locked_prompt = enforce_character_bible(prompt)
    full_prompt = f"{STYLE_PREFIX}{locked_prompt}{STYLE_SUFFIX}"[:1900]
    r = requests.post(url, headers=headers, json={"prompt": full_prompt, "steps": steps}, timeout=timeout)
    if r.status_code != 200:
        raise RuntimeError(f"Cloudflare HTTP {r.status_code}: {r.text[:250]}")

    data = r.json()
    b64 = (data.get("result") or {}).get("image")
    if not b64:
        raise RuntimeError(f"No image returned by Cloudflare: {str(data)[:250]}")

    raw = base64.b64decode(b64)
    img = Image.open(io.BytesIO(raw)).convert("RGB")
    target_w, target_h = 1280, 720
    target_ratio = target_w / target_h
    src_ratio = img.width / img.height
    if src_ratio > target_ratio:
        new_w = int(img.height * target_ratio)
        left = (img.width - new_w) // 2
        img = img.crop((left, 0, left + new_w, img.height))
    else:
        new_h = int(img.width / target_ratio)
        top = (img.height - new_h) // 2
        img = img.crop((0, top, img.width, top + new_h))
    img.resize((target_w, target_h), Image.LANCZOS).save(out_path, "JPEG", quality=92)


def main():
    account_id = os.environ.get("CLOUDFLARE_ACCOUNT_ID", "").strip()
    api_token = os.environ.get("CLOUDFLARE_API_TOKEN", "").strip()
    if not account_id or not api_token:
        print("Cloudflare credentials missing — skipping AI image generation (using fallback_scenes).")
        return

    if not os.path.exists(STORY_PATH):
        raise FileNotFoundError(f"Missing {STORY_PATH}")

    with open(STORY_PATH, "r", encoding="utf-8") as f:
        story = json.load(f)

    os.makedirs(OUT_DIR, exist_ok=True)
    scenes = story.get("scenes", [])
    ok_count = 0

    for i, s in enumerate(scenes):
        if s.get("type") == "vocab":
            continue

        out_path = os.path.join(OUT_DIR, f"{s['id']}.jpg")
        img_prompt = str(s.get("image_prompt", "")).strip()
        if not img_prompt:
            img_prompt = f"Pip in a sunny meadow, {s.get('title', '')}. {s.get('voice', '')[:160]}"

        print(f"[{i + 1}/{len(scenes)}] Generating image for {s['id']}...")
        for attempt in range(2):
            try:
                generate_cf_image(img_prompt, account_id, api_token, out_path, steps=6)
                ok_count += 1
                print(f"  -> Saved {out_path}")
                break
            except Exception as exc:
                print(f"  -> Attempt {attempt + 1} failed: {exc}")
                time.sleep(3)

    print(f"Done! Generated {ok_count} custom story images.")


if __name__ == "__main__":
    main()
