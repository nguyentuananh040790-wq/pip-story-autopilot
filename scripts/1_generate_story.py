import json
import os
import sys
import requests

TOPICS_PATH = "data/topics_queue.json"
OUT_PATH = "build/story.json"
MODELS = ["gemini-2.5-flash", "gemini-2.0-flash"]

SCENE_KEYS = ["cover", "morning", "path", "sunset", "night"]
MOTIONS = ["zoom-in", "pan-right", "zoom-out", "pan-left"]


def get_api_keys():
    raw = os.environ.get("GEMINI_API_KEYS", "") or os.environ.get("GEMINI_API_KEY", "")
    keys = [k.strip() for k in raw.replace("\n", ",").split(",") if k.strip()]
    return keys



REFILL_THRESHOLD = 3
REFILL_BATCH_SIZE = 10
SEASONS = [
    ("Autumn Woods", "golden leaves, crisp breeze, cozy acorn huts, Oliver the wise owl"),
    ("Winter Meadow", "soft snowflakes, warm mittens, glowing fireplace, Pip and Bella"),
    ("Summer Creek", "sparkling stream, hopping frogs, paper boats, Tilly the little turtle"),
    ("Spring Garden", "blooming tulips, friendly butterflies, gentle rainbows, Sunny the yellow bird"),
]


def load_topics():
    with open(TOPICS_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


def save_topics(topics):
    with open(TOPICS_PATH, "w", encoding="utf-8") as f:
        json.dump(topics, f, indent=2, ensure_ascii=False)


def refill_topics_if_low(keys):
    topics = load_topics()
    pending = [t for t in topics if t.get("status") == "pending"]
    if len(pending) >= REFILL_THRESHOLD:
        return topics

    season_idx = (len(topics) // 10) % len(SEASONS)
    season_name, season_details = SEASONS[season_idx]
    existing_titles = [t.get("title", "") for t in topics]
    next_num = len(topics) + 1

    prompt = f"""
You are the showrunner for "Pip's Story Meadow" (gentle English bedtime stories for kids ages 3-7).
The episode queue is running low ({len(pending)} pending left). Create {REFILL_BATCH_SIZE} brand-new, cozy, non-duplicate episode ideas for the next mini-season:
- Season theme: {season_name} ({season_details})
- Main characters: Pip (curious baby red fox with round glasses and sky-blue scarf), Bella (gentle white bunny), Sunny (cheerful yellow bird), plus occasional friends Oliver the wise owl and Tilly the little turtle.

Avoid repeating any of these existing titles:
{json.dumps(existing_titles[-60:], ensure_ascii=False)}

Return ONLY valid JSON:
{{
  "episodes": [
    {{
      "title": "Short cozy English title",
      "moral": "One short positive lesson",
      "mood": "morning|path|sunset|night",
      "vocab": ["word1", "word2", "word3", "word4", "word5"]
    }}
  ]
}}
"""
    print(f"Pending topics low ({len(pending)} < {REFILL_THRESHOLD}). Auto-generating {REFILL_BATCH_SIZE} new '{season_name}' ideas...")
    raw = call_gemini(prompt, keys)
    new_eps = raw.get("episodes", [])
    existing_lower = {t.lower().strip() for t in existing_titles}
    added = 0
    for ep in new_eps:
        title = str(ep.get("title", "")).strip()
        if not title or title.lower() in existing_lower:
            continue
        mood = ep.get("mood", "morning")
        if mood not in ("morning", "path", "sunset", "night"):
            mood = "morning"
        vocab = [str(w).strip() for w in ep.get("vocab", []) if str(w).strip()][:5]
        topics.append({
            "id": f"ep{next_num + added:02d}",
            "status": "pending",
            "season": season_name,
            "title": title,
            "moral": str(ep.get("moral", "Kindness and curiosity brighten every day")).strip(),
            "mood": mood,
            "vocab": vocab if vocab else ["meadow", "friend", "kind", "smile", "dream"],
        })
        existing_lower.add(title.lower())
        added += 1

    if added:
        save_topics(topics)
        print(f"Auto-refilled {added} new topics into {TOPICS_PATH} (total now {len(topics)}).")
    return topics


def pick_next_topic():
    with open(TOPICS_PATH, "r", encoding="utf-8") as f:
        topics = json.load(f)
    for t in topics:
        if t.get("status") == "pending":
            return t
    return None


def call_gemini(prompt, keys):
    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {
            "temperature": 0.85,
            "responseMimeType": "application/json",
        },
    }
    last_err = None
    for model in MODELS:
        for key in keys:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={key}"
            try:
                r = requests.post(url, json=payload, timeout=45)
                if r.status_code == 200:
                    data = r.json()
                    text = data["candidates"][0]["content"]["parts"][0]["text"]
                    return json.loads(text)
                last_err = f"{model} HTTP {r.status_code}: {r.text[:200]}"
            except Exception as exc:
                last_err = f"{model} err: {exc}"
    raise RuntimeError(f"All Gemini API attempts failed. Last error: {last_err}")


def normalize_story(raw, topic):
    scenes = raw.get("scenes", [])
    if not scenes:
        raise ValueError("Gemini returned empty scenes list.")
    normalized = []
    for i, s in enumerate(scenes):
        bg = s.get("bg_key", "morning")
        if bg not in SCENE_KEYS:
            bg = SCENE_KEYS[(i % (len(SCENE_KEYS) - 1)) + 1]
        normalized.append({
            "id": f"s{i + 1:02d}",
            "type": s.get("type", "story"),
            "title": s.get("title", f"Scene {i + 1}"),
            "voice": str(s.get("voice", "")).strip(),
            "bg_key": bg,
            "image_prompt": str(s.get("image_prompt", "")).strip(),
            "motion": MOTIONS[i % len(MOTIONS)],
        })
    return {
        "topic_id": topic["id"],
        "title": raw.get("youtube_title", f"{topic['title']} | Bedtime English Story for Kids"),
        "short_title": topic["title"],
        "description": raw.get("youtube_description", "").strip(),
        "tags": raw.get("tags", ["bedtime stories for kids", "english story for kids", "pip story meadow"]),
        "thumbnail_text": raw.get("thumbnail_text", topic["title"]),
        "vocab": raw.get("vocab", [{"word": w, "meaning": ""} for w in topic["vocab"]]),
        "scenes": normalized,
    }


def main():
    os.makedirs("build", exist_ok=True)
    keys = get_api_keys()
    if not keys:
        raise RuntimeError("Missing GEMINI_API_KEYS environment variable.")

    try:
        refill_topics_if_low(keys)
    except Exception as exc:
        print(f"Auto-refill warning (continuing with remaining queue): {exc}")

    topic = pick_next_topic()
    if not topic:
        print("No pending topics left in data/topics_queue.json.")
        sys.exit(0)

    prompt = f"""
You are the head writer for "Pip's Story Meadow", a gentle English bedtime storytelling YouTube channel for kids ages 3-7.
Characters:
- Pip: a cute curious baby red fox wearing round glasses and a sky-blue scarf.
- Bella: a gentle little white bunny.
- Sunny: a tiny cheerful yellow bird.

Write a completely ORIGINAL, cozy, soothing bedtime story for:
- Title: {topic['title']}
- Moral: {topic['moral']}
- Target vocabulary words (use naturally): {', '.join(topic['vocab'])}

Return ONLY valid JSON with this exact structure:
{{
  "youtube_title": "{topic['title']} | Bedtime English Story for Kids (Ages 3-7)",
  "youtube_description": "2-3 warm sentences summarizing the story, listing the 5 vocabulary words, and ending with gentle hashtags.",
  "tags": ["bedtime stories for kids", "english stories for kids", "learn english through stories", "moral stories", "pip story meadow"],
  "thumbnail_text": "3-5 short punchy words matching the story",
  "vocab": [
    {{"word": "meadow", "meaning": "A sunny grassy field"}}
  ],
  "scenes": [
    {{"type": "cover", "title": "{topic['title']}", "voice": "Welcome to Pip's Story Meadow...", "bg_key": "cover"}},
    {{"type": "story", "title": "Short scene title", "voice": "2-3 gentle, easy-to-understand sentences (25-45 words). No markdown, no emojis.", "bg_key": "morning|path|sunset|night", "image_prompt": "Detailed visual scene description in English showing Pip (baby red fox with round glasses and sky-blue scarf), Bella (white bunny), or Sunny (yellow bird) doing the exact action of this scene."}},
    {{"type": "vocab", "title": "Words We Learned Today", "voice": "Short warm review of the 5 words and goodnight wish.", "bg_key": "night"}}
  ]
}}

Rules:
- Include exactly 12 scenes total: 1 cover, 10 story scenes with a clear beginning/middle/end arc, and 1 vocab closing scene.
- Total narration around 380-480 words (~3.5-4.5 minutes when read slowly).
- Use warm, simple English. No scary elements, no ellipses spamming, no emojis.
"""

    print(f"Generating story for {topic['id']}: {topic['title']}")
    raw = call_gemini(prompt, keys)
    story = normalize_story(raw, topic)

    with open(OUT_PATH, "w", encoding="utf-8") as f:
        json.dump(story, f, indent=2, ensure_ascii=False)
    print(f"Saved {OUT_PATH} with {len(story['scenes'])} scenes.")


if __name__ == "__main__":
    main()
