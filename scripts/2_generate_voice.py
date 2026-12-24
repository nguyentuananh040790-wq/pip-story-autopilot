import asyncio
import json
import os
import subprocess
import edge_tts

STORY_PATH = "build/story.json"
TIMELINE_PATH = "build/timeline.json"
VOICE = os.environ.get("TTS_VOICE", "en-US-AriaNeural")
RATE = os.environ.get("TTS_RATE", "-12%")


def probe_duration(path):
    cmd = [
        "ffprobe", "-v", "error",
        "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1",
        path,
    ]
    out = subprocess.check_output(cmd, text=True).strip()
    return float(out)


async def synth_scene(scene, idx):
    sid = scene["id"]
    audio_path = f"build/audio/{sid}.mp3"
    vtt_path = f"build/subs/{sid}.vtt"
    text = scene["voice"].strip()

    communicate = edge_tts.Communicate(text=text, voice=VOICE, rate=RATE)
    submaker = edge_tts.SubMaker()

    with open(audio_path, "wb") as audio_file:
        async for chunk in communicate.stream():
            if chunk["type"] == "audio":
                audio_file.write(chunk["data"])
            elif chunk["type"] == "WordBoundary":
                submaker.feed(chunk)

    with open(vtt_path, "w", encoding="utf-8") as sub_file:
        sub_file.write(submaker.get_srt())

    dur = probe_duration(audio_path)
    return {
        **scene,
        "audio_path": audio_path,
        "srt_path": vtt_path,
        "duration": round(dur + 0.6, 2),
    }


async def main():
    os.makedirs("build/audio", exist_ok=True)
    os.makedirs("build/subs", exist_ok=True)

    with open(STORY_PATH, "r", encoding="utf-8") as f:
        story = json.load(f)

    items = []
    for idx, scene in enumerate(story["scenes"]):
        print(f"Synthesizing [{idx + 1}/{len(story['scenes'])}] {scene['id']}...")
        items.append(await synth_scene(scene, idx))

    story["scenes"] = items
    story["total_duration"] = round(sum(s["duration"] for s in items), 2)

    with open(TIMELINE_PATH, "w", encoding="utf-8") as f:
        json.dump(story, f, indent=2, ensure_ascii=False)
    print(f"Saved {TIMELINE_PATH} (total {story['total_duration']}s).")


if __name__ == "__main__":
    asyncio.run(main())
