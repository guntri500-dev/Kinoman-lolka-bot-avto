import os
import json
import subprocess
import requests
import yt_dlp
from deep_translator import GoogleTranslator, MyMemoryTranslator

CHANNEL_URL = "https://youtube.com/@OfficialWarhammer40000/videos"
POSTED_FILE = "posted_ids.json"
COOKIES_FILE = "cookies.txt"
WEBHOOK_URL = os.environ.get("LOLKA_WEBHOOK_URL")
MAX_DURATION = 300
TARGET_SIZE_MB = 20  # Безопасный запас под лимит 25 МБ


def load_posted_ids():
    if not os.path.exists(POSTED_FILE):
        return []
    with open(POSTED_FILE, "r", encoding="utf-8") as f:
        try:
            return json.load(f)
        except json.JSONDecodeError:
            return []


def save_posted_ids(ids):
    with open(POSTED_FILE, "w", encoding="utf-8") as f:
        json.dump(ids, f, ensure_ascii=False, indent=2)


def find_new_video(posted_ids):
    ydl_opts = {
        "extract_flat": True,
        "playlistend": 10,
        "quiet": True,
    }
    if os.path.exists(COOKIES_FILE):
        ydl_opts["cookiefile"] = COOKIES_FILE

    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        info = ydl.extract_info(CHANNEL_URL, download=False)
        entries = info.get("entries", [])

    for entry in entries:
        vid_id = entry.get("id")
        duration = entry.get("duration") or 0
        title = entry.get("title", "Warhammer 40,000 Video")

        if not vid_id or vid_id in posted_ids:
            continue
        if 0 < duration <= MAX_DURATION:
            return vid_id, title, duration
    return None, None, None


def download_video(video_id, output_path="raw_video.mp4"):
    if os.path.exists(output_path):
        os.remove(output_path)

    query = f"ytsearch1:{video_id}"
    ydl_opts = {
        "format": "bestvideo[ext=mp4]+bestaudio[ext=m4a]/best[ext=mp4]/best",
        "outtmpl": output_path,
        "merge_output_format": "mp4",
        "remote_components": ["ejs:github"],
        "quiet": False,
    }
    if os.path.exists(COOKIES_FILE):
        ydl_opts["cookiefile"] = COOKIES_FILE

    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        ydl.download([query])


def compress_video(input_path="raw_video.mp4", output_path="final_video.mp4"):
    if os.path.exists(output_path):
        os.remove(output_path)

    size_mb = os.path.getsize(input_path) / (1024 * 1024)
    if size_mb <= TARGET_SIZE_MB:
        os.rename(input_path, output_path)
        return

    probe_cmd = [
        "ffprobe", "-v", "error", "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1", input_path
    ]
    duration = float(subprocess.check_output(probe_cmd).decode().strip())

    target_total_kbps = int((TARGET_SIZE_MB * 8192) / duration * 0.9)
    audio_kbps = 96
    video_kbps = max(target_total_kbps - audio_kbps, 250)

    cmd = [
        "ffmpeg", "-y", "-i", input_path,
        "-c:v", "libx264", "-b:v", f"{video_kbps}k",
        "-maxrate", f"{video_kbps}k", "-bufsize", f"{video_kbps * 2}k",
        "-vf", "scale='min(1280,iw)':-2",
        "-c:a", "aac", "-b:a", f"{audio_kbps}k",
        output_path
    ]
    subprocess.run(cmd, check=True)


def translate_title(title):
    try:
        return GoogleTranslator(source="auto", target="ru").translate(title)
    except Exception:
        try:
            return MyMemoryTranslator(source="en-GB", target="ru-RU").translate(title)
        except Exception as e:
            print(f"Ошибка перевода: {e}")
            return title


def send_to_lolka(video_path, caption):
    if not WEBHOOK_URL:
        raise ValueError("Не задан секрет LOLKA_WEBHOOK_URL")

    filename = "warhammer_video.mp4"
    payload = {
        "content": caption,
        "attachments": [
            {
                "id": 0,
                "filename": filename
            }
        ]
    }
    with open(video_path, "rb") as f:
        files = {
            "files[0]": (filename, f, "video/mp4")
        }
        response = requests.post(
            WEBHOOK_URL,
            data={"payload_json": json.dumps(payload, ensure_ascii=False)},
            files=files,
            timeout=120
        )

    print(f"Статус ответа Лолки: {response.status_code}")
    print(f"Тело ответа: {response.text}")
    response.raise_for_status()


def main():
    posted_ids = load_posted_ids()
    vid_id, title, duration = find_new_video(posted_ids)

    if not vid_id:
        print("Новых подходящих видео не найдено.")
        return

    print(f"Найдено видео: {title} (ID: {vid_id}, длительность: {duration} сек.)")
    download_video(vid_id)
    compress_video()

    ru_title = translate_title(title)
    caption = f"🎬 **{ru_title}**\n_{title}_"

    send_to_lolka("final_video.mp4", caption)

    posted_ids.append(vid_id)
    save_posted_ids(posted_ids)
    print("Готово! ID видео сохранён.")


if __name__ == "__main__":
    main()
