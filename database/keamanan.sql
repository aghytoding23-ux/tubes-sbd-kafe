-- View, trigger audit, role, dan akun. ${...} diisi dari .env oleh terapkan_keamanan.py
USE cafe_app;

-- ---------- VIEW ----------
CREATE OR REPLACE VIEW v_pelanggan_publik AS
    SELECT kode_pelanggan, nama, kota FROM pelanggan;            -- tanpa email, tgl_lahir, no_hp_enc

CREATE OR REPLACE VIEW v_laporan_bulanan AS
    SELECT DATE_FORMAT(tanggal, '%Y-%m') AS bulan, COUNT(*) AS jumlah_transaksi, SUM(total_harga) AS omzet
    FROM transaksi WHERE status = 'Selesai' GROUP BY DATE_FORMAT(tanggal, '%Y-%m');

-- ---------- TRIGGER AUDIT ----------
-- @id_pengguna diisi backend di awal setiap perubahan; USER() mencatat akun database yang dipakai.
DROP TRIGGER IF EXISTS trg_menu_insert;
DROP TRIGGER IF EXISTS trg_menu_update;
DROP TRIGGER IF EXISTS trg_menu_delete;
DROP TRIGGER IF EXISTS trg_pelanggan_update;
DROP TRIGGER IF EXISTS trg_pelanggan_delete;
DROP TRIGGER IF EXISTS trg_transaksi_update;

CREATE TRIGGER trg_menu_insert AFTER INSERT ON menu FOR EACH ROW
    INSERT INTO audit_log (id_pengguna, akun_db, aksi, nama_tabel, id_baris, detail)
    VALUES (@id_pengguna, USER(), 'INSERT', 'menu', NEW.id_menu, CONCAT(NEW.nama_menu, ', harga ', NEW.harga, ', stok ', NEW.stok));

CREATE TRIGGER trg_menu_update AFTER UPDATE ON menu FOR EACH ROW
    INSERT INTO audit_log (id_pengguna, akun_db, aksi, nama_tabel, id_baris, detail)
    VALUES (@id_pengguna, USER(), 'UPDATE', 'menu', NEW.id_menu,
            CONCAT('harga ', OLD.harga, ' -> ', NEW.harga, ', stok ', OLD.stok, ' -> ', NEW.stok));

CREATE TRIGGER trg_menu_delete AFTER DELETE ON menu FOR EACH ROW
    INSERT INTO audit_log (id_pengguna, akun_db, aksi, nama_tabel, id_baris, detail)
    VALUES (@id_pengguna, USER(), 'DELETE', 'menu', OLD.id_menu, OLD.nama_menu);

CREATE TRIGGER trg_pelanggan_update AFTER UPDATE ON pelanggan FOR EACH ROW
    INSERT INTO audit_log (id_pengguna, akun_db, aksi, nama_tabel, id_baris, detail)
    VALUES (@id_pengguna, USER(), 'UPDATE', 'pelanggan', NEW.kode_pelanggan,
            CONCAT('kota ', OLD.kota, ' -> ', NEW.kota, IF(OLD.no_hp_enc <> NEW.no_hp_enc, ', no HP diganti', '')));

CREATE TRIGGER trg_pelanggan_delete AFTER DELETE ON pelanggan FOR EACH ROW
    INSERT INTO audit_log (id_pengguna, akun_db, aksi, nama_tabel, id_baris, detail)
    VALUES (@id_pengguna, USER(), 'DELETE', 'pelanggan', OLD.kode_pelanggan, OLD.nama);

CREATE TRIGGER trg_transaksi_update AFTER UPDATE ON transaksi FOR EACH ROW
    INSERT INTO audit_log (id_pengguna, akun_db, aksi, nama_tabel, id_baris, detail)
    VALUES (@id_pengguna, USER(), 'UPDATE', 'transaksi', NEW.id_transaksi,
            CONCAT('status ', OLD.status, ' -> ', NEW.status, ', total ', OLD.total_harga, ' -> ', NEW.total_harga));

-- ---------- ROLE (RBAC) ----------
DROP ROLE IF EXISTS r_admin, r_kasir, r_manajer;
CREATE ROLE r_admin, r_kasir, r_manajer;

GRANT ALL PRIVILEGES ON cafe_app.* TO r_admin WITH GRANT OPTION;                              -- 1

GRANT SELECT               ON cafe_app.menu               TO r_kasir;                         -- 2
GRANT UPDATE (stok)        ON cafe_app.menu               TO r_kasir;                         -- 3  tingkat kolom
GRANT SELECT, INSERT       ON cafe_app.transaksi          TO r_kasir;                         -- 4
GRANT UPDATE (status)      ON cafe_app.transaksi          TO r_kasir;                         -- 5  tingkat kolom
GRANT SELECT, INSERT       ON cafe_app.detail_transaksi   TO r_kasir;                         -- 6
GRANT SELECT               ON cafe_app.v_pelanggan_publik TO r_kasir;                         -- 7

GRANT SELECT               ON cafe_app.v_laporan_bulanan  TO r_manajer WITH GRANT OPTION;     -- 8
GRANT SELECT               ON cafe_app.menu               TO r_manajer;                       -- 9
GRANT SELECT               ON cafe_app.detail_transaksi   TO r_manajer;                       -- 10
GRANT SELECT (id_transaksi, tanggal, total_harga, status, tipe_order)
                           ON cafe_app.transaksi          TO r_manajer;                       -- 11 tingkat kolom

-- ---------- USER ----------
DROP USER IF EXISTS ${AWALAN_AKUN}budi@localhost, ${AWALAN_AKUN}sinta@localhost, ${AWALAN_AKUN}maya@localhost, ${AWALAN_AKUN}app_cafe@localhost, ${AWALAN_AKUN}backup_cafe@localhost;
CREATE USER ${AWALAN_AKUN}budi@localhost  IDENTIFIED BY '${SANDI_BUDI}';
CREATE USER ${AWALAN_AKUN}sinta@localhost IDENTIFIED BY '${SANDI_SINTA}';
CREATE USER ${AWALAN_AKUN}maya@localhost  IDENTIFIED BY '${SANDI_MAYA}';
GRANT r_admin   TO ${AWALAN_AKUN}budi@localhost;
GRANT r_kasir   TO ${AWALAN_AKUN}sinta@localhost;
GRANT r_manajer TO ${AWALAN_AKUN}maya@localhost;
SET DEFAULT ROLE ALL TO ${AWALAN_AKUN}budi@localhost, ${AWALAN_AKUN}sinta@localhost, ${AWALAN_AKUN}maya@localhost;

-- ---------- AKUN APLIKASI (least privilege, bukan root) ----------
CREATE USER ${AWALAN_AKUN}app_cafe@localhost IDENTIFIED BY '${DB_PASSWORD}';
GRANT SELECT, INSERT, UPDATE, DELETE ON cafe_app.menu             TO ${AWALAN_AKUN}app_cafe@localhost;
GRANT SELECT, INSERT, UPDATE, DELETE ON cafe_app.pelanggan        TO ${AWALAN_AKUN}app_cafe@localhost;
GRANT SELECT, INSERT                 ON cafe_app.transaksi        TO ${AWALAN_AKUN}app_cafe@localhost;
GRANT UPDATE (status)                ON cafe_app.transaksi        TO ${AWALAN_AKUN}app_cafe@localhost;
GRANT SELECT, INSERT                 ON cafe_app.detail_transaksi TO ${AWALAN_AKUN}app_cafe@localhost;
GRANT SELECT                         ON cafe_app.pengguna         TO ${AWALAN_AKUN}app_cafe@localhost;
GRANT SELECT                         ON cafe_app.audit_log        TO ${AWALAN_AKUN}app_cafe@localhost;   -- hanya baca, ditulis trigger

-- ---------- AKUN BACKUP ----------
CREATE USER ${AWALAN_AKUN}backup_cafe@localhost IDENTIFIED BY '${DB_BACKUP_PASSWORD}';
GRANT SELECT, SHOW VIEW, TRIGGER, LOCK TABLES, EVENT ON cafe_app.* TO ${AWALAN_AKUN}backup_cafe@localhost;
GRANT RELOAD, PROCESS, REPLICATION CLIENT, REPLICATION SLAVE, SHOW_ROUTINE ON *.* TO ${AWALAN_AKUN}backup_cafe@localhost;
