# Kafe App: Tugas Besar Sistem Basis Data, Kelompok 6

Aplikasi web kafe di atas MySQL 8.4 dengan 1.000.000 transaksi. Pengembangan database `cafe_indexing` dari Group Assignment #1.

## Yang dibutuhkan

- MySQL 8.x (diuji dengan 8.4.3), binary log aktif, `local_infile=ON`
- Python 3.13
- Java 17+ dan Apache JMeter 5.6.3 (hanya untuk uji beban)

## Menjalankan

Semua perintah dijalankan dari folder ini, di PowerShell.

```powershell
py -m venv venv
.\venv\Scripts\python -m pip install -r requirements.txt
Copy-Item .env.example .env
```

Isi `.env`: port dan sandi MySQL, lalu buat kunci enkripsi dengan
`.\venv\Scripts\python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`.

```powershell
cmd /c "mysql -u root -p < database\schema.sql"
.\venv\Scripts\python database\generator\generate_data.py
cmd /c "mysql -u root -p < database\indexes.sql"
cmd /c "mysql -u root -p < database\indeks_perbaikan.sql"
.\venv\Scripts\python database\terapkan_keamanan.py
cd backend
..\venv\Scripts\python -m uvicorn main:app --port 8080
```

Setelah pemasangan pertama, cukup nyalakan MySQL lalu jalankan:

```powershell
powershell -ExecutionPolicy Bypass -File .\jalankan.ps1
```

**Bila akun MySQL `budi`, `sinta`, atau `maya` sudah dipakai proyek lain** (misalnya `klinik_sehat`), isi `AWALAN_AKUN=kafe_` dan `DB_USER=kafe_app_cafe` di `.env` sebelum menjalankan `terapkan_keamanan.py`. Skrip akan berhenti bila akun lama terancam terhapus. `local_infile` di MySQL perlu dinyalakan saat memuat data: `SET GLOBAL local_infile=1`.

Buka http://127.0.0.1:8080. Akun uji: `admin0001`, `manajer0001`, `kasir0001`; sandinya nilai `SANDI_UJI` di `.env`.

`schema.sql` menghapus dan membuat ulang database `cafe_app`.

## Pengujian

| Uji | Perintah |
|---|---|
| Fitur backend | `python backend\uji_api.py` |
| Jumlah baris, baris yatim, ukuran tabel | `mysql -t < database\validasi.sql` |
| Uji beban | `python jmeter\jalankan_uji.py <folder_jmeter> <folder_hasil> stress 140 10 20 30 50 100 200` |
| Backup penuh / binlog | `backup\skrip\backup.ps1 -Mode Full` / `-Mode Binlog` |

Data uji JMeter ada di `jmeter/data`. Berkas `users_*.csv` memuat sandi uji sehingga tidak ada di repositori; buat dengan `python jmeter\siapkan_uji.py .` (skrip ini juga menyusun ulang `rencana.jmx` dan mengisi stok menu uji).

Endpoint `/api/demo/login-rentan` sengaja rentan SQL Injection. Endpoint itu hanya ada bila `DEMO_RENTAN=1`; jangan diaktifkan di luar localhost.

## Isi folder

- `database/`: skema, index, view, trigger, role, validasi, dan generator data
- `backend/`: FastAPI; `frontend/`: HTML, CSS, dan JavaScript
- `jmeter/`: rencana uji `.jmx`, data uji, dan skrip penjalan
- `backup/skrip/`: backup otomatis dengan rotasi
- `bukti/`: keluaran perintah dan tangkapan layar

## Hasil singkat

MySQL dibatasi 1 core dan 128 MB buffer pool, pool backend 5 koneksi. Kriteria lulus: p95 setiap transaksi < 2 detik dan error < 1%.

| | Sebelum perbaikan | Sesudah perbaikan |
|---|---|---|
| Pengguna maksimum yang lulus | 10 | 30 |
| p95 laporan bulanan, 20 pengguna | 2.990 ms | 906 ms |
| Throughput tertinggi | 10,3 transaksi/s | 19,2 transaksi/s |

Recovery setelah `DROP TABLE`: 1 menit 21 detik, semua jumlah baris dan checksum sama. Rincian ada di `laporan/`.
