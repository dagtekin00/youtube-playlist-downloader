#!/usr/bin/env python3
"""
playlist_downloader_modern.py
- Modern tkinter UI with boxed info panels
- Uses yt-dlp (invoked as python -m yt_dlp for reliability)
- Downloads in bestvideo+bestaudio/best
- Displays total playlist progress (based on total videos + current video percent)
- Shows completed count (downloaded X / total Y)
- Estimates remaining time (ETA) using average per-video time when available, fallback to current-video ETA when possible
- Pause / Resume implemented by terminating current yt-dlp process and restarting from the next video
"""

import tkinter as tk
from tkinter import ttk, messagebox, scrolledtext, filedialog
import threading
import subprocess
import os
import sys
import time
import re

# ========== Globals ==========
process_lock = threading.Lock()
current_process = None
is_paused = False
stop_requested = False
resume_requested = False

# State
total_videos = 0
completed_videos = 0
current_video_percent = 0.0
current_video_start_time = None
per_video_times = []  # list of seconds per completed video
last_started_index = 1  # 1-based playlist index of currently (or next) to download

# Default download directory: user's Downloads
DEFAULT_DOWNLOAD_DIR = os.path.join(os.path.expanduser("~"), "Downloads")

# ========== Utility functions ==========
def run_command_capture(cmd, capture_output=True):
    """Run a command and return CompletedProcess (used for quick info calls)."""
    return subprocess.run(cmd, capture_output=capture_output, text=True, check=True)

def check_yt_dlp():
    """Check if yt-dlp is invokable; try 'python -m yt_dlp' fallback handled at runtime."""
    try:
        # Try module approach to check version
        completed = subprocess.run([sys.executable, "-m", "yt_dlp", "--version"], capture_output=True, text=True, check=True)
        return True
    except Exception:
        return False

def install_yt_dlp():
    try:
        subprocess.check_call([sys.executable, "-m", "pip", "install", "yt-dlp"])
        return True
    except Exception as e:
        print("pip install failed:", e)
        return False

# ========== Downloader thread logic ==========
def analyze_playlist(url):
    """Return list of video ids (flat) and count; raises on failure."""
    try:
        cmd = [sys.executable, "-m", "yt_dlp", "--flat-playlist", "--get-id", url]
        cp = subprocess.run(cmd, capture_output=True, text=True, check=True)
        ids = cp.stdout.strip().splitlines()
        ids = [i for i in ids if i.strip()]
        return ids
    except subprocess.CalledProcessError as e:
        raise RuntimeError(f"yt-dlp hata: {e.stderr or e.stdout or str(e)}")

def build_download_command(url, download_dir, start_index=1):
    return [
        sys.executable, "-m", "yt_dlp",
        "-f", "best",                           # Ses + görüntü tek dosya
        "--merge-output-format", "mp4",
        "--audio-format", "aac",
        "--audio-quality", "0",
        "--concurrent-fragments", "10",
        "--fragment-retries", "10",
        "--retries", "10",
        "--buffer-size", "16M",
        "-o", os.path.join(download_dir, "%(playlist_index)s - %(title)s.%(ext)s"),
        "-c",
        "--newline",
        "--yes-playlist",
        "--playlist-start", str(start_index),
        url
    ]

def safe_kill_process(proc):
    """Terminate the process safely."""
    try:
        if proc and proc.poll() is None:
            proc.terminate()
            # wait briefly, then kill if necessary
            try:
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                proc.kill()
    except Exception:
        pass

# ========== UI update helpers ==========
def append_log(text):
    log_box.insert(tk.END, text)
    log_box.see(tk.END)

def set_progress_ui(percent):
    progress_bar['value'] = percent
    progress_label.config(text=f"{percent:.1f}%")
    window.update_idletasks()

def set_count_ui(done, total):
    count_label.config(text=f"{done} / {total}")

def set_eta_ui(text):
    eta_label.config(text=text)

def set_status_ui(text):
    status_label.config(text=text)

# ========== ETA calculation ==========
def compute_total_eta_seconds():
    """Return estimated total remaining seconds or None if not computable."""
    # If we have per_video_times (at least 1), use average
    if per_video_times:
        avg = sum(per_video_times) / len(per_video_times)
        # remaining videos (not yet completed): total - completed - fraction of current
        remaining = max(0.0, total_videos - completed_videos - (current_video_percent / 100.0))
        return avg * remaining
    return None

def format_seconds(s):
    if s is None:
        return "—"
    s = int(max(0, round(s)))
    h = s // 3600
    m = (s % 3600) // 60
    sec = s % 60
    if h > 0:
        return f"{h}h {m}m {sec}s"
    if m > 0:
        return f"{m}m {sec}s"
    return f"{sec}s"

# ========== Main download runner ==========
def download_worker(playlist_url, download_dir, start_index=1):
    """Worker running in thread. Controls process and updates UI."""
    global current_process, is_paused, stop_requested, resume_requested
    global total_videos, completed_videos, current_video_percent, current_video_start_time, last_started_index

    # prepare state
    is_paused = False
    stop_requested = False
    resume_requested = False
    current_video_percent = 0.0

    # analyze playlist
    try:
        ids = analyze_playlist(playlist_url)
    except Exception as e:
        append_log(f"❌ Playlist analiz edilemedi: {e}\n")
        set_status_ui("Hata: Playlist okunamadı")
        return

    total_videos = len(ids)
    completed_videos = 0
    last_started_index = start_index

    append_log(f"🎯 Toplam video: {total_videos}\n")
    set_count_ui(completed_videos, total_videos)
    set_status_ui("İndirmeye hazırlanılıyor...")
    set_progress_ui(0.0)
    set_eta_ui("Hesaplanıyor...")

    # We'll repeatedly start yt-dlp from last_started_index until finished or paused.
    while last_started_index <= total_videos and not stop_requested:
        cmd = build_download_command(playlist_url, download_dir, start_index=last_started_index)
        append_log(f"\n▶ Başlatılıyor: video {last_started_index} itibaren. Komut oluşturuldu.\n")
        set_status_ui(f"İndiriliyor (başlangıç: {last_started_index})")
        # run process and parse stdout
        try:
            with process_lock:
                current_process = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1)
            current_video_start_time = time.time()
            # track whether we moved to a new video index by parsing lines
            current_local_video_index = last_started_index  # approximate
            current_video_percent = 0.0
            current_video_eta_text = None

            for raw_line in current_process.stdout:
                line = raw_line.rstrip()
                append_log(line + "\n")

                # detect "Downloading video X of Y" to update current index
                m = re.search(r"Downloading video\s+(\d+)\s+of\s+(\d+)", line)
                if not m:
                    # alternative yt-dlp wording: "[download] Downloading video 3 of 150"
                    m = re.search(r"\[download\].*Downloading video\s+(\d+)\s+of\s+(\d+)", line)
                if m:
                    try:
                        current_local_video_index = int(m.group(1))
                        # if yt-dlp indexes are absolute, keep last_started_index in sync
                        last_started_index = current_local_video_index
                    except Exception:
                        pass

                # parse percent for the current video
                m2 = re.search(r"\[download\]\s+(\d{1,3}\.\d+)%", line)
                if m2:
                    try:
                        pct = float(m2.group(1))
                        current_video_percent = pct
                    except:
                        pass

                # try parse ETA for current video from line: "... ETA 00:01:23"
                m_eta = re.search(r"ETA\s+((\d+:)?\d+:\d+)", line)
                if m_eta:
                    current_video_eta_text = m_eta.group(1)

                # When we see "100%" or "has already been downloaded" treat video as completed
                if re.search(r"\[download\].*100%", line) or re.search(r"has already been downloaded", line):
                    # mark completed for this loop pass later
                    # We'll increment completed_videos when yt-dlp prints next "Destination" of next video or when we detect "Deleting" finalizing.
                    pass

                # Update combined progress UI:
                # overall_percent = ((completed_videos + current_video_percent/100) / total) * 100
                overall_percent = 0.0
                if total_videos > 0:
                    overall_percent = ((completed_videos + current_video_percent/100.0) / total_videos) * 100.0
                set_progress_ui(overall_percent)
                set_count_ui(completed_videos, total_videos)

                # ETA computation: prefer average-based total ETA if available, else show current-video ETA if parsed
                total_eta_seconds = compute_total_eta_seconds()
                if total_eta_seconds is not None:
                    set_eta_ui(f"⏳ Tahmini kalan: {format_seconds(total_eta_seconds)}")
                elif current_video_eta_text:
                    set_eta_ui(f"Şu anki video ETA: {current_video_eta_text}")
                else:
                    set_eta_ui("⏳ Hesaplanıyor...")

                # If stop requested (pause) -> break and kill child
                if is_paused or stop_requested:
                    break

            # wait for process to exit
            with process_lock:
                if current_process:
                    current_process.wait()
            # If paused/stop requested, kill process
            if is_paused or stop_requested:
                with process_lock:
                    safe_kill_process(current_process)
                append_log("⏸️ İndirme durduruldu (pause) veya iptal edildi.\n")
                set_status_ui("Duraklatıldı" if is_paused else "İptal edildi")
                # exit loop if cancelled; if paused we'll later resume (outer logic handles)
                break

            # Process finished normally — need to figure how many videos were completed in this run.
            # Easiest deterministic approach: count files in download directory with playlist index prefix >= last_started_index
            # We'll try to increment completed_videos by scanning filenames until we find a missing index.
            # But safer: use yt-dlp listing: we can check how many ids are now present as files.
            found = 0
            try:
                # Count files matching pattern "N - " where N is numeric between last_started_index and total
                for fname in os.listdir(download_dir):
                    mfn = re.match(r"^(\d+)\s*-\s*", fname)
                    if mfn:
                        idx = int(mfn.group(1))
                        if idx >= last_started_index:
                            found += 1
                # But found may include prior runs; compute new completed count by recomputing completed_videos as count of files with index <= total
                total_found_all = 0
                for fname in os.listdir(download_dir):
                    mfn = re.match(r"^(\d+)\s*-\s*", fname)
                    if mfn:
                        idx = int(mfn.group(1))
                        if 1 <= idx <= total_videos:
                            total_found_all += 1
                # set completed_videos to total_found_all
                completed_videos = total_found_all
            except Exception:
                # fallback: increment by 1
                completed_videos += 1

            # Try to approximate per_video_times: if current_video_start_time set, compute time spent for last video
            if current_video_start_time:
                elapsed = time.time() - current_video_start_time
                # Add elapsed to per_video_times if it seems reasonable
                if elapsed > 0 and elapsed < 60 * 60 * 6:  # ignore absurdly long
                    per_video_times.append(elapsed)

            # move last_started_index to next not-yet-downloaded (1-based)
            last_started_index = completed_videos + 1

            set_count_ui(completed_videos, total_videos)
            if completed_videos >= total_videos:
                set_progress_ui(100.0)
                set_eta_ui("0s")
                set_status_ui("Tamamlandı ✅")
                append_log("\n✅ Tüm videolar başarıyla indirildi!\n")
                break
            else:
                # continue loop to start next batch (which will begin from last_started_index)
                set_status_ui(f"Tamamlanan: {completed_videos} — devam ediliyor...")
                time.sleep(0.5)  # small breath before next start

        except Exception as e:
            append_log(f"\n❌ Hata: {e}\n")
            set_status_ui("Hata oluştu")
            with process_lock:
                safe_kill_process(current_process)
            break

    # cleanup
    with process_lock:
        current_process = None
    # final UI update if not already set
    set_count_ui(completed_videos, total_videos)
    if completed_videos >= total_videos:
        set_status_ui("Tamamlandı ✅")
    elif is_paused:
        set_status_ui("Duraklatıldı")
    else:
        set_status_ui("Bekleniyor")

# ========== Controller functions for buttons ==========
def start_download():
    global is_paused, stop_requested, resume_requested, current_process, completed_videos, total_videos, per_video_times, last_started_index
    url = url_entry.get().strip()
    if not url:
        messagebox.showwarning("Uyarı", "Lütfen bir playlist URL'si girin!")
        return

    # Download dir
    download_dir = download_dir_var.get().strip()
    if not download_dir:
        download_dir = DEFAULT_DOWNLOAD_DIR
        download_dir_var.set(download_dir)
    os.makedirs(download_dir, exist_ok=True)

    # Check/install yt-dlp
    if not check_yt_dlp():
        ok = messagebox.askyesno("Kurulum", "yt-dlp sisteminizde bulunamadı. Pip ile kurulsun mu?")
        if ok:
            installed = install_yt_dlp()
            if not installed:
                messagebox.showerror("Hata", "yt-dlp kurulamadı. Manuel olarak yükleyin ve tekrar deneyin.")
                return
        else:
            return

    # Reset state
    is_paused = False
    stop_requested = False
    resume_requested = False
    per_video_times = []
    completed_videos = 0
    current_video_percent = 0.0

    # start analysis and downloader thread
    set_status_ui("Playlist analiz ediliyor...")
    threading.Thread(target=download_worker, args=(url, download_dir, 1), daemon=True).start()

    # UI adjustments
    pause_btn.config(state="normal", text="Duraklat")
    start_btn.config(state="disabled")
    stop_btn.config(state="normal")

def pause_resume_toggle():
    global is_paused, stop_requested, current_process
    if not is_paused:
        # Request pause: mark flag and kill process
        is_paused = True
        set_status_ui("Duraklatılıyor...")
        # kill current process
        with process_lock:
            if current_process:
                safe_kill_process(current_process)
        pause_btn.config(text="Devam Ettir")
        start_btn.config(state="normal")
        stop_btn.config(state="normal")
    else:
        # Resume
        is_paused = False
        set_status_ui("Devam ediliyor...")
        pause_btn.config(text="Duraklat")
        start_btn.config(state="disabled")
        stop_btn.config(state="normal")
        # Start worker again from last_started_index
        # last_started_index computed in worker; if 0 fallback to completed+1
        next_index = completed_videos + 1
        threading.Thread(target=download_worker, args=(url_entry.get().strip(), download_dir_var.get().strip() or DEFAULT_DOWNLOAD_DIR, next_index), daemon=True).start()

def stop_download():
    global stop_requested, is_paused, current_process
    confirm = messagebox.askyesno("İptal", "İndirmeyi tamamen iptal etmek istiyor musun?")
    if not confirm:
        return
    stop_requested = True
    is_paused = False
    with process_lock:
        if current_process:
            safe_kill_process(current_process)
    start_btn.config(state="normal")
    pause_btn.config(state="disabled", text="Duraklat")
    stop_btn.config(state="disabled")
    set_status_ui("İptal edildi")
    append_log("\n🛑 İndirme kullanıcı tarafından iptal edildi.\n")

def choose_download_dir():
    d = filedialog.askdirectory(initialdir=DEFAULT_DOWNLOAD_DIR, title="İndirilenler klasörü seç")
    if d:
        download_dir_var.set(d)

# ========== Build UI ==========
window = tk.Tk()
window.title("🎬 Playlist Downloader — Modern")
window.geometry("760x560")
window.configure(bg="white")

# Title
title_frame = tk.Frame(window, bg="white")
title_frame.pack(fill="x", padx=16, pady=(12,6))
title_lbl = tk.Label(title_frame, text="YouTube Playlist Downloader", font=("Inter", 18, "bold"), bg="white", fg="#0b63d6")
title_lbl.pack(side="left")

# URL entry
url_frame = tk.Frame(window, bg="white")
url_frame.pack(fill="x", padx=16, pady=6)
url_label = tk.Label(url_frame, text="Playlist URL:", bg="white", font=("Arial", 10))
url_label.pack(anchor="w")
url_entry = tk.Entry(url_frame, font=("Arial", 11), width=80, relief="solid", bd=1)
url_entry.pack(fill="x", pady=6)

# Download dir selector
dir_frame = tk.Frame(window, bg="white")
dir_frame.pack(fill="x", padx=16, pady=4)
download_dir_var = tk.StringVar(value=DEFAULT_DOWNLOAD_DIR)
dir_label = tk.Label(dir_frame, text="Kayıt klasörü:", bg="white", font=("Arial", 10))
dir_label.pack(anchor="w")
dir_row = tk.Frame(dir_frame, bg="white")
dir_row.pack(fill="x", pady=4)
dir_entry = tk.Entry(dir_row, textvariable=download_dir_var, font=("Arial", 10), width=70, relief="solid", bd=1)
dir_entry.pack(side="left", padx=(0,8))
dir_btn = tk.Button(dir_row, text="Değiştir...", command=choose_download_dir, bg="#f0f0f0")
dir_btn.pack(side="left")

# Buttons
btn_frame = tk.Frame(window, bg="white")
btn_frame.pack(fill="x", padx=16, pady=(6,12))
start_btn = tk.Button(btn_frame, text="İndir", command=start_download, bg="#0b63d6", fg="white", font=("Arial", 11, "bold"), padx=14, pady=6)
start_btn.pack(side="left")
pause_btn = tk.Button(btn_frame, text="Duraklat", command=pause_resume_toggle, state="disabled", bg="#ffb300", fg="black", padx=12)
pause_btn.pack(side="left", padx=8)
stop_btn = tk.Button(btn_frame, text="İptal", command=stop_download, state="disabled", bg="#e04b4b", fg="white", padx=12)
stop_btn.pack(side="left")

# Info panels (boxed)
info_frame = tk.Frame(window, bg="white")
info_frame.pack(fill="x", padx=16, pady=6)

# Panel style helper
def make_info_card(parent, title_text):
    card = tk.Frame(parent, bg="#fbfdff", bd=1, relief="solid", padx=12, pady=10)
    title = tk.Label(card, text=title_text, font=("Arial", 9, "bold"), bg="#fbfdff", anchor="w")
    title.pack(anchor="w")
    val = tk.Label(card, text="—", font=("Arial", 12), bg="#fbfdff", anchor="w")
    val.pack(anchor="w", pady=(6,0))
    return card, val

card1, progress_label = make_info_card(info_frame, "Genel İlerleme")
card2, count_label = make_info_card(info_frame, "İndirilen / Toplam")
card3, eta_label = make_info_card(info_frame, "Tahmini Kalan Süre")
card4, status_label = make_info_card(info_frame, "Durum")

card1.pack(side="left", expand=True, fill="both", padx=(0,8))
card2.pack(side="left", expand=True, fill="both", padx=(0,8))
card3.pack(side="left", expand=True, fill="both", padx=(0,8))
card4.pack(side="left", expand=True, fill="both")

# Progress bar area (below info cards)
pb_frame = tk.Frame(window, bg="white")
pb_frame.pack(fill="x", padx=16, pady=8)
progress_bar = ttk.Progressbar(pb_frame, orient="horizontal", length=680, mode="determinate")
progress_bar.pack(fill="x", padx=6)
# Make progress_label inside card1 show percent (we also show bold percent above)
progress_label.config(text="0%")

# Log box
log_lbl = tk.Label(window, text="Log", bg="white", anchor="w")
log_lbl.pack(fill="x", padx=16)
log_box = scrolledtext.ScrolledText(window, width=100, height=16, wrap=tk.WORD, font=("Consolas", 10))
log_box.pack(fill="both", padx=16, pady=(4,12), expand=True)

# Footer
footer = tk.Label(window, text="© 2025 Playlist Downloader — Tacettin", bg="white", fg="gray", font=("Arial", 8))
footer.pack(side="bottom", pady=6)

# Initialize UI state
set_progress_ui(0.0)
set_count_ui(0, 0)
set_eta_ui("—")
set_status_ui("Hazır")

# Run app
window.mainloop()
