USE cafe_app;
SELECT 'pelanggan' AS tabel, COUNT(*) AS jumlah FROM pelanggan UNION ALL
SELECT 'menu', COUNT(*) FROM menu UNION ALL
SELECT 'pengguna', COUNT(*) FROM pengguna UNION ALL
SELECT 'transaksi', COUNT(*) FROM transaksi UNION ALL
SELECT 'detail_transaksi', COUNT(*) FROM detail_transaksi UNION ALL
SELECT 'audit_log', COUNT(*) FROM audit_log;

-- Baris yatim, semuanya harus 0
SELECT 'transaksi tanpa pelanggan' AS pemeriksaan, COUNT(*) AS baris_yatim FROM transaksi t LEFT JOIN pelanggan p ON p.kode_pelanggan = t.kode_pelanggan WHERE p.kode_pelanggan IS NULL UNION ALL
SELECT 'transaksi tanpa kasir', COUNT(*) FROM transaksi t LEFT JOIN pengguna u ON u.id_pengguna = t.id_pengguna WHERE u.id_pengguna IS NULL UNION ALL
SELECT 'detail tanpa transaksi', COUNT(*) FROM detail_transaksi d LEFT JOIN transaksi t ON t.id_transaksi = d.id_transaksi WHERE t.id_transaksi IS NULL UNION ALL
SELECT 'detail tanpa menu', COUNT(*) FROM detail_transaksi d LEFT JOIN menu m ON m.id_menu = d.id_menu WHERE m.id_menu IS NULL UNION ALL
SELECT 'transaksi tanpa detail', COUNT(*) FROM transaksi t LEFT JOIN detail_transaksi d ON d.id_transaksi = t.id_transaksi WHERE d.id_transaksi IS NULL;

-- total_harga harus sama dengan jumlah detailnya, harus 0
SELECT COUNT(*) AS total_tidak_cocok FROM transaksi t
JOIN (SELECT id_transaksi, SUM(jumlah * harga_satuan) AS s FROM detail_transaksi GROUP BY id_transaksi) d
  ON d.id_transaksi = t.id_transaksi WHERE d.s <> t.total_harga;

SET SESSION information_schema_stats_expiry = 0;   -- baca ukuran terbaru, bukan cache
SELECT TABLE_NAME AS tabel, ROUND(DATA_LENGTH/1024/1024, 2) AS data_mb, ROUND(INDEX_LENGTH/1024/1024, 2) AS index_mb
FROM information_schema.TABLES WHERE TABLE_SCHEMA = 'cafe_app' AND TABLE_TYPE = 'BASE TABLE' ORDER BY DATA_LENGTH DESC;

SELECT status, COUNT(*) AS jumlah, ROUND(COUNT(*) / 10000, 1) AS persen FROM transaksi GROUP BY status ORDER BY jumlah DESC;
SELECT kategori, COUNT(*) AS jumlah_menu, MIN(harga) AS harga_min, MAX(harga) AS harga_maks FROM menu GROUP BY kategori;
SELECT role, COUNT(*) AS jumlah FROM pengguna GROUP BY role;
SELECT kota, COUNT(*) AS jumlah FROM pelanggan GROUP BY kota ORDER BY jumlah DESC;
