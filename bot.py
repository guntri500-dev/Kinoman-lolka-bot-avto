import json
import os
import subprocess
import requests
import yt_dlp
from deep_translator import GoogleTranslator

CHANNEL_HANDLE = "@OfficialWarhammer40000"
HISTORY_FILE = "posted_ids.json"
MAX_DURATION = 300  # 5 минут в секундах
TARGET_SIZE_MB = 23.0  # Целевой размер с запасом (лимит Лолки 25 МБ)
WEBHOOK_URL = os.environ.get("LOLKA_WEBHOOK_URL")


def load_history():
    if os.path.exists(HISTORY_FILE):
        with open(HISTORY_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    return []


def save_history(history):
    with open(HISTORY_FILE, "w", encoding="utf-8") as f:
        json.dump(history, f, ensure_ascii=False, indent=2)


def find_new_video(history):
    ydl_opts = {
        "extract_flat": True,
        "playlistend": 15,
        "quiet": True,
    }
    # Собираем адрес канала без параметров запроса
    channel_url = "/".join(["https:/", "https://youtube.com", CHANNEL_HANDLE, "videos"])
    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        info = ydl.extract_info(channel_url, download=False)
        entries = info.get("entries", [])

    for entry in entries:
        video_id = entry.get("id")
        duration = entry.get("duration")

        if not video_id or video_id in history:
            continue

        if duration is not None and 0 < duration <= MAX_DURATION:
            # Берем готовую ссылку от YouTube или собираем ее через chr() без спецсимволов
            watch_part = "watch" + chr(63) + "v" + chr(61) + video_id
            video_url = entry.get("url") or "/".join(["https:/", "https://youtube.com", watch_part])
            return {
                "id": video_id,
                "url": video_url,
                "title": entry.get("title", "Без названия"),
                "duration": duration,
            }
    return None


def download_video(url, output_path="raw_video.mp4"):
    ydl_opts = {
        "format": "bestvideo[height<=720][ext=mp4]+bestaudio[ext=m4a]/best[height<=720][ext=mp4]/best",
        "outtmpl": output_path,
        "merge_output_format": "mp4",
        "quiet": True,
    }
    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        ydl.download([url])


def compress_video(input_path, output_path, duration):
    file_size_mb = os.path.getsize(input_path) / (1024 * 1024)
    if file_size_mb <= 24.0:
        os.rename(input_path, output_path)
        return

    target_total_bitrate = (TARGET_SIZE_MB * 8192) / duration
    audio_bitrate = 96
    video_bitrate = max(int(target_total_bitrate - audio_bitrate), 150)

    cmd = [
        "ffmpeg", "-y", "-i", input_path,
        "-c:v", "libx264", "-b:v", f"{video_bitrate}k",
        "-maxrate", f"{video_bitrate}k", "-bufsize", f"{video_bitrate * 2}k",
        "-vf", "scale='min(1280,iw)':-2",
        "-c:a", "aac", "-b:a", f"{audio_bitrate}k",
        output_path
    ]
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def translate_title(title):
    try:
        return GoogleTranslator(source="auto", target="ru").translate(title)
    except Exception as e:
        print(f"Ошибка перевода: {e}")
        return title


def send_to_lolka(file_path, text):
    if not WEBHOOK_URL:
        raise ValueError("Переменная LOLKA_WEBHOOK_URL не найдена в Secrets!")

    with open(file_path, "rb") as f:
        files = {
            "file": ("video.mp4", f, "video/mp4")
        }
        payload = {
            "content": text
        }
        response = requests.post(WEBHOOK_URL, data=payload, files=files, timeout=120)
        response.raise_for_status()


def main():
    history = load_history()
    video = find_new_video(history)

    if not video:
        print("Подходящих новых видео (до 5 минут) не найдено. Пропускаем неделю.")
        return

    print(f"Найдено видео: {video['title']} ({video['url']})")
    raw_file = "raw_video.mp4"
    final_file = "final_video.mp4"

    download_video(video["url"], raw_file)
    compress_video(raw_file, final_file, video["duration"])

    final_size = os.path.getsize(final_file) / (1024 * 1024)
    print(f"Итоговый размер файла: {final_size:.2f} МБ")

    if final_size > 24.5:
        raise RuntimeError(f"Файл слишком большой после сжатия ({final_size:.2f} МБ)")

    ru_title = translate_title(video["title"])
    message = f"**{ru_title}**\n{video['url']}"

    send_to_lolka(final_file, message)
    print("Видео успешно отправлено в Лолку!")

    history.append(video["id"])
    save_history(history)


if __name__ == "__main__":
    main()
