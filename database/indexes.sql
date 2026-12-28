-- Dijalankan setelah data dimuat (lebih cepat daripada mengisi tabel yang sudah ber-index)
USE cafe_app;

-- Dari Group Assignment #1
CREATE INDEX idx_pelanggan_kota_lahir      ON pelanggan (kota, tgl_lahir);
CREATE INDEX idx_menu_kategori_harga       ON menu (kategori, harga);
CREATE INDEX idx_transaksi_status_tipe_tgl ON transaksi (status, tipe_order, tanggal);

-- Tambahan untuk fitur aplikasi
CREATE INDEX idx_transaksi_pelanggan_tgl   ON transaksi (kode_pelanggan, tanggal);  -- riwayat per pelanggan
CREATE INDEX idx_transaksi_tanggal         ON transaksi (tanggal);                  -- transaksi terbaru
CREATE INDEX idx_pelanggan_nama            ON pelanggan (nama);                     -- cari nama pelanggan

ANALYZE TABLE pelanggan, menu, pengguna, transaksi, detail_transaksi;
