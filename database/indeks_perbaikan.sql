-- Hasil analisis stress test: laporan bulanan dijawab dari indeks saja (covering index)
USE cafe_app;
CREATE INDEX idx_transaksi_status_tgl_total ON transaksi (status, tanggal, total_harga);
ANALYZE TABLE transaksi;
