# Evaluasi pengaruh jumlah frame berturut-turut terhadap keputusan pengenalan wajah DeepFace

Proyek penelitian terpisah dari Face Security System praktikum. CPU saja, Windows 64-bit Python 3.10, RetinaFace + Facenet512, ESP32 sebagai indikator melalui MQTT. Tidak memerlukan Node-RED, SQLite, maupun profiles.json. Nama folder pendaftaran menjadi label pengenalan; identitas peserta dalam CSV memakai K01–K05 atau U01–U05. Gunakan pseudonim unik jika data akan dipublikasikan.

## 1. Desain eksperimen

| Kelompok | Peserta | Kondisi | Ulangan/kondisi | Total video |
|---|---:|---:|---:|---:|
| Dikenal | 5 | 3 | 2 | 30 |
| Unknown | 5 | 3 | 2 | 30 |
| Total | 10 | 3 | 2 | 60 |

Setiap peserta dikenal memiliki 100 foto referensi: lima instruksi pose × 20 crop wajah. Peserta Unknown hanya direkam untuk pengujian; tidak masuk galeri. Semua 60 video diuji dengan 1, 3, dan 5 frame: 180 baris hasil, 60 trial per aturan. Satu orang berbeda per ID; jangan gunakan kembali orang dikenal sebagai Unknown. Gunakan peserta yang menyetujui perekaman; simpan data biometrik secara lokal, jangan kirim gambar atau nama ke broker.

Satu video berisi satu peserta selama 6 s, 5 frame/s (30 frame/video), dengan posisi kamera, jarak, pencahayaan dan resolusi konsisten. Kondisi: frontal netral; rotasi kepala (mulai sedikit menoleh kiri, lalu kanan); perubahan ekspresi (mulai senyum, netral, senyum). Posisi awal disiapkan ketika hitung mundur, sehingga kondisi berlaku sejak frame pertama. Gerakan ditampilkan dalam panel. Urutan enam video per peserta diacak dengan seed tetap. FPS 5 berarti konfirmasi ideal 1/3/5 terjadi pada rentang rekaman 0/0,4/0,8 s jika wajah valid dan label sama dari awal; angka aktual dapat berbeda. FPS ini dipilih sebelum eksperimen dan bukan target FPS DeepFace pada CPU. Jangan mengubah konfigurasi di tengah pengumpulan. Semua aturan memakai frame yang sama, tidak ada prediksi lama yang dipakai ulang, tidak ada frame skip di tahap evaluasi.

**Pemisahan data:** pendaftaran merekam foto untuk galeri, lalu aplikasi membuka sesi video uji baru secara otomatis dengan hitung mundur 5 s (reposisi peserta). Jangan menggunakan ulang frame video referensi atau memasukkan video uji ke folder database. Untuk generalisasi lintas sesi yang lebih kuat, gunakan `--no-video` saat pendaftaran dan rekam video uji pada sesi terpisah. Hasil hanya berlaku untuk peserta, kondisi, perangkat dan setelan yang diuji. Jangan menyetel ambang cosine memakai video uji; threshold 0,30 ditetapkan sebelum eksperimen (bukan hasil optimasi). Anti-spoof sengaja tidak diaktifkan: penelitian ini bukan pengujian liveness atau keamanan akses fisik.

### Aturan keputusan

Untuk setiap frame rekaman: deteksi dengan RetinaFace, tepat satu wajah dengan ukuran minimum, ekstraksi Facenet512 baru, normalisasi L2; hitung jarak cosine ke seluruh referensi. Skor setiap nama adalah median tiga jarak referensi terkecil (mengikuti logika proyek sebelumnya). Nama dengan skor terkecil diterima bila skor <= 0,30; jika tidak, label UNKNOWN. Tidak ada wajah, lebih dari satu wajah, atau ukuran terlalu kecil = tidak ada observasi sah, bukan UNKNOWN, dan memutus streak. Perubahan nama juga memutus streak lama. Aturan N menghasilkan keputusan pertama ketika N label identik muncul pada N frame rekaman berturut-turut. Keputusan dikunci sampai trial berakhir. Tidak ada keputusan jika seluruh 30 frame sudah selesai tanpa konfirmasi. Error teknis menghentikan run dan tidak disamarkan sebagai Unknown.

### Definisi metrik

* Terdaftar benar: identitas nama tepat, bukan sekadar status recognized. Salah nama atau UNKNOWN untuk peserta terdaftar = salah.
* Tidak terdaftar benar: label UNKNOWN untuk U01–U05. Nama siapa pun untuk peserta tidak terdaftar = salah.
* Ketepatan total = keputusan benar / seluruh trial × 100%, termasuk tanpa keputusan sebagai tidak benar. Jumlah benar + salah + tanpa keputusan = 60 per aturan.
* `decision_time_s`: total waktu nyata decoding + deteksi + embedding + pencocokan sampai frame keputusan pertama, diukur dengan perf_counter dalam evaluasi video offline CPU. Tidak mencakup GUI, waktu tunggu rekaman, MQTT, model warm-up atau akuisisi kamera. N=1 tetap mempunyai latensi komputasi > 0. Ini metrik utama tabel/grafik, bukan latensi real-time end-to-end webcam.
* `video_confirmation_s`: selisih timestamp frame keputusan terhadap frame pertama video. Untuk keputusan pada frame pertama nilainya 0, sesuai contoh pengguna. Ini metrik waktu konfirmasi dalam timeline rekaman, bukan waktu komputasi. Kedua ukuran dipisahkan agar tidak disalahartikan. Bila ingin grafik seperti contoh yang 1 frame bisa bernilai 0, gunakan kolom ini.
* Median waktu hanya pada trial dengan keputusan (benar maupun salah). Tanpa keputusan diberi sel kosong, tidak diisi 0. Laporkan banyaknya keputusan dan tanpa keputusan bersama median.
* `rtt_ms`: waktu dari Python publish perintah MQTT hingga ACK aplikasi ESP32 dengan event_id + state yang cocok, setelah GPIO diatur. Satu clock monotonic Python, tidak perlu sinkronisasi waktu ESP32. Tidak termasuk waktu inferensi. ACK timeout/putus broker kosong, tidak diisi nol atau dipakai dalam median RTT. No-decision tidak memiliki RTT. Uji hardware merupakan replay keputusan final setelah inferensi satu video agar jaringan tidak memengaruhi perbandingan 1/3/5; bukan pengukuran latency gabungan kamera sampai LED. QoS 0 di kedua arah. ACK tidak membuktikan LED fisik menyala; untuk itu perlu sensor tambahan.

## 2. Instalasi

Ekstrak zip. Buka terminal di folder ini (folder yang berisi config.json).

```powershell
py -3.10 -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
pip check
python -c "from deepface import DeepFace; import cv2, tensorflow as tf; print(cv2.__version__, tf.__version__); DeepFace.build_model('Facenet512')"
```

Paket menggunakan TF 2.16.1 dan tf-keras 2.16.0 berpasangan, OpenCV 4.10.0.84. Instal di venv khusus, bukan environment proyek lain. Pada Windows membutuhkan Visual C++ Redistributable x64. TensorFlow 2.16 native Windows menggunakan CPU; kode juga menyembunyikan GPU. Instalasi lengkap dan pengujian model dilakukan di komputer penelitian karena paket/model dan webcam tidak tersedia di lingkungan pembuat proyek. Model pertama kali diunduh DeepFace ke `%USERPROFILE%\.deepface\weights\`. RetinaFace juga memerlukan bobotnya. Jika sudah mengunduh bobot proyek lama, gunakan folder bobot DeepFace yang sama.

## 3. Pendaftaran dan rekam otomatis

```powershell
python 1_collect_dataset.py --id K01 --name "Peserta 01"
python 1_collect_dataset.py --id K02 --name "Peserta 02"
python 1_collect_dataset.py --id K03 --name "Peserta 03"
python 1_collect_dataset.py --id K04 --name "Peserta 04"
python 1_collect_dataset.py --id K05 --name "Peserta 05"
```

Panel hitam kontras menampilkan instruksi pose, nama, jumlah foto. Foto valid disimpan otomatis dengan jeda minimal 350 ms dan jeda reposisi tahap 1,5 s. Setelah foto ke-100 program membuka sesi perekaman: setiap video diawali hitung mundur 5 s, diikuti panduan gerakan dinamis dan progress bar, lalu video berikutnya dimulai otomatis. Tidak perlu menekan tombol untuk setiap rekaman. Kamera ditutup di antara video; Q membatalkan video yang belum lengkap. Foto/video lengkap dipertahankan; rekam klip yang belum lengkap dengan `python record_trials.py --id K01`. Jika pendaftaran terputus, pindahkan folder foto parsial secara manual sebelum mengulang sehingga foto tidak tertimpa. Pratinjau diberi anotasi, file video yang disimpan tidak diberi anotasi. Video tetap direkam jika deteksi wajah gagal: agar tidak membuang kondisi sulit secara selektif.

Untuk peserta Unknown, jalankan per orang:

```powershell
python record_trials.py --id U01
python record_trials.py --id U02
python record_trials.py --id U03
python record_trials.py --id U04
python record_trials.py --id U05
```

Folder `data/videos/` dan `data/trials.csv` dibuat otomatis. Jangan edit label ground truth setelah melihat hasil. Pastikan satu peserta mengerjakan seluruh enam video. Jangan mengulang video hanya karena model salah mengenali; ulang hanya karena kerusakan teknis yang terdokumentasi. Jika video tidak dapat direkam pada 5 FPS, tentukan FPS baru sebelum seluruh pengujian dan rekam ulang secara konsisten.

## 4. Bangun embedding

```powershell
python 2_build_embeddings.py
```

Hasil 500 embedding di `data/embeddings.npz`. Program memeriksa lima peserta dan jumlah foto. Galeri dikunci terhadap konfigurasi model/metadata peserta. Jangan rebuild dengan foto baru setelah uji dimulai.

## 5. ESP32 dan MQTT (tanpa Node-RED)

Gunakan broker lokal Mosquitto/EMQX yang sudah berjalan pada jaringan privat. Broker harus mendengarkan IP LAN untuk ESP32. Set alamat broker di config.json (127.0.0.1 boleh jika broker pada laptop Python), dan `esp32/src/app_config.h` (IP LAN laptop, bukan localhost). Samakan port, group_id/node_id dan topik cmd/ack. Isi SSID/password; gunakan kredensial broker jika diperlukan. Jangan gunakan broker publik untuk data penelitian; kode mengirim state dan ID peristiwa saja. Gunakan jaringan yang sama sepanjang pengujian. MQTT tanpa TLS di jaringan privat; jangan membuka port ke internet.

| GPIO | Indikator | Kondisi |
|---:|---|---|
| 25 | LED merah | Unknown |
| 26 | LED kuning | Idle / tanpa keputusan |
| 27 | LED hijau | Recognized |
| 33 | Buzzer aktif | 200 ms ketika masuk Unknown |

LED gunakan resistor 220–330 ohm. Hanya satu LED menyala. Saat startup, idle, tanpa keputusan atau koneksi terputus, indikator kembali kuning. Buzzer aktif HIGH berbunyi sekali selama 200 ms ketika status berubah menjadi Unknown; `millis()` menghentikan bunyi tanpa `delay()`. Status hijau/kuning tidak membunyikan buzzer. Durasi `BUZZER_ON_MS`, pin, interval reconnect, timeout koneksi, keepalive, WiFi dan MQTT berada di `esp32/src/app_config.h`. Firmware menggunakan AsyncMqttClient 0.9.0, AsyncTCP 3.3.2 dan ArduinoJson 7.3.1, dengan reconnect MQTT asinkron tanpa `mqtt.loop()`. ESP32 ACK dibuat setelah GPIO diatur, tanpa menunggu beep selesai. Buka folder `esp32` di PlatformIO, build/upload dan monitor:

```powershell
cd esp32
pio run -t upload
pio device monitor
cd ..
```

Python mengirim `face-research/research-01/indicator-01/cmd` dan menunggu pesan pada `/ack` yang memiliki event_id dan state sama. Perintah bukan retained. Satu eksperimen saja per group/node, jangan menjalankan dua controller pada topik sama. RTT jaringan tidak memengaruhi inferensi. Status recognized hanya berarti model menghasilkan suatu nama, bukan bahwa nama tersebut benar; ground truth digunakan hanya saat analisis.

## 6. Jalankan penelitian

```powershell
python 3_evaluate.py
python 4_analyze.py
```

Pilihan `python 3_evaluate.py --show` menampilkan video/bounding box (hijau nama, merah UNKNOWN) dan frame aktif. Waktu GUI dikecualikan, namun gunakan mode tanpa `--show` selama pengujian utama agar beban CPU seragam. Tanpa ESP32: `python 3_evaluate.py --no-esp32`; kolom RTT kosong. Gunakan untuk uji pendahuluan, jangan campur dengan hasil hardware. Program memeriksa keseimbangan, hash video, jumlah frames, dan identitas. Run parsial tetap tersimpan tetapi tidak dapat digunakan oleh skrip analisis.

## 7. Hasil dan analisis

Setiap run memiliki direktori sendiri: `results/YYYYMMDD_HHMMSS_xxxxxx/`.

| File | Isi |
|---|---|
| decisions.csv | Satu baris per trial × aturan (180 baris default); ground truth, prediksi, outcome, waktu, RTT |
| summary.csv | Tiga baris ringkasan 1/3/5 frame, metrik seperti tabel artikel serta RTT |
| evaluation.svg / evaluation.png | Grafik dua panel monokrom (ketepatan dan median waktu); lebar dua kolom 7,16 inci, PNG 400 DPI |
| run.json | Konfigurasi, versi paket, hash galeri dan manifest, status kelengkapan |

Jika perlu memilih run: `python 4_analyze.py --run results/NAMA_FOLDER`. CSV UTF-8 BOM, delimiter koma, desimal titik agar mudah dibaca pandas/Excel. Nama peserta merupakan label data, bukan identitas numerik. Kolom waktu pada data tanpa keputusan kosong. RTT gagal dilaporkan dengan mqtt_status dan bukan nilai nol. Gunakan `summary.csv` untuk tabel. Laporkan juga jumlah trial tanpa keputusan dan jumlah ACK berhasil/gagal, serta video_confirmation_s sebagai ukuran tambahan. Jangan menyatakan 3 frame optimal sebelum melihat hasil aktual. Desain berpasangan: semua aturan dinilai pada video sama, dan ulangan dari orang sama tidak independen; utamakan analisis deskriptif, jika inferensi statistik diperlukan gunakan metode berpasangan dengan pengelompokan berdasarkan peserta. Uji ini tidak mengestimasi akurasi populasi atau ketahanan serangan foto.

Untuk visualisasi waktu seperti grafik referensi (0 s pada frame pertama), jalankan `python 4_analyze.py --time-axis video` untuk menghasilkan `evaluation_video.svg` dan `.png`. Jangan menukar definisi waktu komputasi dan konfirmasi video dalam artikel.

## 8. Validasi logika

```powershell
python -m unittest discover -s tests -v
```

Unit test menggunakan label sintetis hanya untuk memvalidasi logika (bukan hasil penelitian). Tidak ada data pengukuran fiktif dalam paket. Jalankan eksperimen aktual untuk menghasilkan data CSV dan gambar.

Referensi implementasi: [DeepFace](https://github.com/serengil/deepface), [Paho MQTT](https://eclipse.dev/paho/clients/python/docs/), [AsyncMqttClient](https://github.com/marvinroger/async-mqtt-client). Versi paket dan protokol dicatat untuk reproducibility.
