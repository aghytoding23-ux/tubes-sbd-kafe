## Backup dan Recovery

Target: **RPO 1 jam** (data yang boleh hilang) dan **RTO 30 menit** (lama pemulihan).

### Jadwal backup

| Waktu | Jenis | Disimpan di |
|---|---|---|
| Minggu 01.00 | Full (`mysqldump`) | `salinan1_utama`, `salinan2_media_lain`, `salinan3_offsite` |
| Senin–Sabtu 01.00 | Binary log | `binlog`, `salinan3_offsite` |
| Tiap jam, 07.00–22.00 | Binary log | `binlog`, `salinan3_offsite` |

Ketiga folder salinan berada di satu SSD, jadi aturan 3-2-1 di sini hanya **simulasi**. Full backup berumur lebih dari 14 hari dihapus, tetapi yang terbaru selalu disisakan.

```powershell
powershell -ExecutionPolicy Bypass -File backup\skrip\backup.ps1 -Mode Full
powershell -ExecutionPolicy Bypass -File backup\skrip\backup.ps1 -Mode Binlog
```

Secara bawaan hasilnya masuk ke `$HOME\tubes-backup`. Lokasi MySQL mengikuti Laragon; ubah dengan parameter `-MysqlBin` bila berbeda. Untuk penjadwalan lewat Task Scheduler, ganti `C:\tubes-sbd` dengan lokasi proyek:

```bat
schtasks /Create /TN "Kafe Full Backup" /SC WEEKLY /D SUN /ST 01:00 /TR "wscript.exe //B C:\tubes-sbd\backup\skrip\backup_terjadwal.vbs Full"
schtasks /Create /TN "Kafe Binlog Malam" /SC WEEKLY /D MON,TUE,WED,THU,FRI,SAT /ST 01:00 /TR "wscript.exe //B C:\tubes-sbd\backup\skrip\backup_terjadwal.vbs Binlog"
schtasks /Create /TN "Kafe Binlog Per Jam" /SC DAILY /ST 07:00 /RI 60 /DU 15:01 /TR "wscript.exe //B C:\tubes-sbd\backup\skrip\backup_terjadwal.vbs Binlog"
```

### Cara memulihkan tabel yang terhapus (PITR)

1. Salin binary log terbaru: jalankan `backup.ps1 -Mode Binlog`.
2. Cari posisi kejadian. Catat posisi awal transaksi yang berisi `DROP TABLE`, yaitu baris `Anonymous_Gtid` tepat di atasnya.

   ```sql
   SHOW BINLOG EVENTS IN '<binlog_berisi_drop>';
   ```

3. Lihat posisi awal PITR di baris `SOURCE_LOG_FILE` / `SOURCE_LOG_POS` pada berkas full backup.
4. Pulihkan full backup, lalu putar ulang binary log sampai sebelum kejadian. Jalankan dari folder `tubes-backup`:

   ```powershell
   cmd /c "mysql -u root -p --init-command=""SET sql_log_bin=0"" cafe_app < salinan1_utama\full_<waktu>.sql"
   cd binlog
   cmd /c "mysqlbinlog --disable-log-bin --start-position=<posisi_awal> --stop-position=<posisi_drop> <binlog_awal> ... <binlog_berisi_drop> | mysql -u root -p"
   ```

   Bila kedua sandi diminta bersamaan di perintah terakhir, pakai `--defaults-extra-file` berisi kredensial sebagai pengganti `-u root -p`.

5. Bandingkan `COUNT(*)` dan `CHECKSUM TABLE` dengan catatan sebelum kejadian.

### Hasil simulasi

Skenario: full backup, tambah 500 pesanan, lalu `DROP TABLE detail_transaksi`.

| | 28 Desember 2026 | 30 Desember 2026 |
|---|---|---|
| Restore full backup | 69,2 detik | 102,7 detik |
| Putar ulang binlog | 10,6 detik | 7,1 detik |
| **RTO total** | **1 menit 21 detik** | **1 menit 52 detik** |
| Jumlah baris dan checksum 6 tabel | Sama | Sama |

Tidak ada transaksi yang hilang (RPO 0) karena binary log masih utuh. Jika server ikut rusak, data yang hilang bisa sampai 1 jam. Keluaran lengkap: [`bukti/16_bencana_recovery.txt`](bukti/16_bencana_recovery.txt) dan [`bukti/17_uji_ulang.txt`](bukti/17_uji_ulang.txt).

## Keamanan

### Role dan hak akses

| Role / akun | Contoh pengguna | Hak |
|---|---|---|
| `r_admin` | budi | Semua hak di `cafe_app` |
| `r_kasir` | sinta | Baca menu; tambah dan baca transaksi; ubah hanya `stok` dan `status`; baca pelanggan lewat view |
| `r_manajer` | maya | Baca menu, detail transaksi, laporan bulanan, dan kolom tertentu di `transaksi` |
| `app_cafe` | backend | Hak minimum untuk fitur aplikasi; tanpa `DROP` |
| `backup_cafe` | skrip backup | Akun terpisah untuk `mysqldump` dan binary log |

Pasang dengan `python database\terapkan_keamanan.py`. Definisinya ada di [`database/keamanan.sql`](database/keamanan.sql).

### Perlindungan data

- **Nomor HP** dienkripsi di backend dengan Fernet sebelum disimpan. Selain admin hanya melihat nomor yang disamarkan.
- **Kata sandi** disimpan sebagai hash bcrypt (cost 10).
- **View** `v_pelanggan_publik` hanya menampilkan kode, nama, dan kota.
- **Audit log** diisi oleh 6 trigger. Akun aplikasi hanya bisa membacanya.
- **Kunci dan sandi** disimpan di `.env`, yang tidak ikut di-commit.

### SQL Injection

Input uji: `' OR '1'='1' -- `

| Endpoint | Cara query | Hasil |
|---|---|---|
| `/api/demo/login-rentan` | Input digabung ke teks SQL | Masuk sebagai admin (HTTP 200) |
| `/api/login` | Prepared statement | Ditolak (HTTP 401) |

Endpoint rentan hanya aktif bila `DEMO_RENTAN=1`. **Gunakan di localhost saja.** Query lain memakai parameter `%s` PyMySQL, dan input divalidasi dengan Pydantic.

### Catatan tentang REVOKE

Pada pengujian kami di MySQL 8.4.3, hak tingkat kolom yang dicabut untuk kedua kalinya masih bisa dipakai walaupun `REVOKE` menjawab `Query OK`. Jalankan `FLUSH PRIVILEGES` setelah mencabut hak, lalu uji dengan login pengguna tersebut:

```sql
REVOKE UPDATE (stok) ON cafe_app.menu FROM r_kasir;
FLUSH PRIVILEGES;
```

Bukti uji hak akses: [`bukti/07_uji_akses.txt`](bukti/07_uji_akses.txt), [`bukti/08_revoke.txt`](bukti/08_revoke.txt), [`bukti/09_enkripsi_audit.txt`](bukti/09_enkripsi_audit.txt), dan [`bukti/10_sql_injection.txt`](bukti/10_sql_injection.txt).
