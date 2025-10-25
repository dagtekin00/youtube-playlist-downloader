# youtube-playlist-downloader
A modern Python-based GUI tool built with Tkinter that downloads entire YouTube playlists using yt-dlp. It features real-time progress tracking, estimated time remaining (ETA), pause/resume support, and a clean, user-friendly interface.
🎬 YouTube Playlist Downloader — Modern (Tkinter UI)

Python tabanlı modern bir masaüstü uygulama.
YouTube playlist’lerini tek tıkla, sesli ve yüksek kalitede (mp4) olarak indirir.

Destekler:

🎨 Modern kutulu arayüz (beyaz tema)

📊 Genel ilerleme yüzdesi

⏱️ Tahmini kalan toplam süre

✅ İndirilen video sayacı

⏸️ Duraklat / devam ettir

🧠 Otomatik kaldığı yerden devam

⚡ Hızlı indirme (paralel parça desteğiyle)

🧩 FFmpeg entegrasyonu (video+ses birleştirme)

🚀 Kurulum
1️⃣ Python Gereksinimi

Python 3.9 veya üzeri sürüm gereklidir.

Kurulu olup olmadığını kontrol et:

python --version

2️⃣ Gerekli Kütüphaneleri Yükle

Terminal (cmd veya PowerShell) üzerinden proje klasöründe:

pip install -r requirements.txt


Eğer requirements.txt oluşturmadıysan, içeriği şu şekilde olmalı 👇

yt-dlp>=2025.10.14
ffmpeg-python


⚠️ ffmpeg-python opsiyoneldir, ama sistemde ffmpeg.exe bulunmalıdır.

3️⃣ FFmpeg Kurulumu

FFmpeg, videoları ve sesleri birleştirmek için gereklidir.

https://www.gyan.dev/ffmpeg/builds/
 adresinden Essentials build sürümünü indir.

Arşivi aç → ffmpeg/bin klasörünü kopyala.

Bu dizini sistem PATH’ine ekle:

Windows için:

Başlat menüsünde “Çevre Değişkenleri” yaz.

“Path” kısmına C:\Users\<KullanıcıAdın>\Desktop\ffmpeg\bin ekle.

Kaydet, terminali yeniden başlat.

Doğru kurulum kontrolü:

ffmpeg -version


Bir versiyon çıktısı alıyorsan, işlem tamam ✅

4️⃣ Programı Başlat
python playlist_downloader_modern.py