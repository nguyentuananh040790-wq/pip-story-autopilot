import base64
import io
import json
import os
import time
import requests
from PIL import Image

STORY_PATH = "build/story.json"
OUT_DIR = "build/images"
STYLE_SUFFIX = (
    "warm cozy children's storybook watercolor illustration, soft pastel gouache, "
    "gentle lighting, dreamy meadow woodland atmosphere, cute friendly animals, "
    "centered composition, no text, no watermark, no letters"
)
CF_MODEL = "@cf/black-forest-labs/flux-1-schnell"


def generate_cf_image(prompt, account_id, api_token, out_path, steps=4, timeout=90):
    url = f"https://api.cloudflare.com/client/v4/accounts/{account_id}/ai/run/{CF_MODEL}"
    headers = {
        "Authorization": f"Bearer {api_token}",
        "Content-Type": "application/json",
    }
    full_prompt = f"{prompt.strip()}, {STYLE_SUFFIX}"[:1900]
    payload = {
        "prompt": full_prompt,
        "steps": steps,
    }
    r = requests.post(url, headers=headers, json=payload, timeout=timeout)
    if r.status_code != 200:
        raise RuntimeError(f"Cloudflare HTTP {r.status_code}: {r.text[:250]}")

    data = r.json()
    b64 = (data.get("result") or {}).get("image")
    if not b64:
        raise RuntimeError(f"No image returned by Cloudflare: {str(data)[:250]}")

    raw = base64.b64decode(b64)
    img = Image.open(io.BytesIO(raw)).convert("RGB")
    # Cắt nhẹ theo tỉ lệ 16:9 chuẩn (1280x720) để không bị méo hình khi render video dài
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
            img_prompt = (
                f"Cute baby red fox Pip wearing round glasses and sky-blue scarf in a magical meadow, "
                f"scene: {s.get('title', '')}. {s.get('voice', '')[:180]}"
            )

        print(f"[{i + 1}/{len(scenes)}] Generating image for {s['id']}...")
        for attempt in range(2):
            try:
                generate_cf_image(img_prompt, account_id, api_token, out_path, steps=4)
                ok_count += 1
                print(f"  -> Saved {out_path}")
                break
            except Exception as exc:
                print(f"  -> Attempt {attempt + 1} failed: {exc}")
                time.sleep(3)

    print(f"Done! Generated {ok_count} custom story images.")


if __name__ == "__main__":
    main()
