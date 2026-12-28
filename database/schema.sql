-- =====================================================================
-- cafe_app: pengembangan database cafe_indexing (Group Assignment #1)
-- MySQL 8.4, InnoDB
--   pelanggan (1)--<(N) transaksi (1)--<(N) detail_transaksi (N)>--(1) menu
--   pengguna  (1)--<(N) transaksi        pengguna (1)--<(N) audit_log
-- =====================================================================
DROP DATABASE IF EXISTS cafe_app;
CREATE DATABASE cafe_app CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci;
USE cafe_app;

-- ---------- MASTER ----------
CREATE TABLE pelanggan (
    kode_pelanggan CHAR(10)       NOT NULL,
    nama           VARCHAR(100)   NOT NULL,
    kota           VARCHAR(50)    NOT NULL,
    tgl_lahir      DATE           NOT NULL,
    email          VARCHAR(120)   NOT NULL,
    no_hp_enc      VARBINARY(255) NOT NULL COMMENT 'terenkripsi di backend, kunci di .env',
    dibuat_pada    TIMESTAMP      NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (kode_pelanggan),
    UNIQUE KEY uk_pelanggan_email (email)
) ENGINE=InnoDB;

CREATE TABLE menu (
    id_menu   INT          NOT NULL AUTO_INCREMENT,
    nama_menu VARCHAR(100) NOT NULL,
    kategori  VARCHAR(50)  NOT NULL,
    harga     INT          NOT NULL,
    stok      INT          NOT NULL,
    PRIMARY KEY (id_menu),
    UNIQUE KEY uk_menu_nama (nama_menu),
    CONSTRAINT ck_menu_harga CHECK (harga > 0),
    CONSTRAINT ck_menu_stok  CHECK (stok >= 0),
    CONSTRAINT ck_menu_kategori CHECK (kategori IN
        ('Kopi','Non-Kopi','Teh','Makanan Berat','Snack','Dessert'))
) ENGINE=InnoDB;

CREATE TABLE pengguna (
    id_pengguna   INT          NOT NULL AUTO_INCREMENT,
    username      VARCHAR(50)  NOT NULL,
    nama          VARCHAR(100) NOT NULL,
    password_hash VARCHAR(255) NOT NULL COMMENT 'bcrypt',
    role          ENUM('admin','kasir','manajer') NOT NULL,
    dibuat_pada   TIMESTAMP    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (id_pengguna),
    UNIQUE KEY uk_pengguna_username (username)
) ENGINE=InnoDB;

-- ---------- TRANSAKSI ----------
CREATE TABLE transaksi (                       -- tabel besar: 1.000.000 baris
    id_transaksi   BIGINT      NOT NULL AUTO_INCREMENT,
    kode_pelanggan CHAR(10)    NOT NULL,
    id_pengguna    INT         NOT NULL COMMENT 'kasir yang melayani',
    tanggal        DATETIME    NOT NULL,
    total_harga    BIGINT      NOT NULL,
    status         VARCHAR(20) NOT NULL,
    metode_bayar   VARCHAR(20) NOT NULL,
    tipe_order     VARCHAR(20) NOT NULL,
    PRIMARY KEY (id_transaksi),
    CONSTRAINT fk_transaksi_pelanggan FOREIGN KEY (kode_pelanggan) REFERENCES pelanggan (kode_pelanggan),
    CONSTRAINT fk_transaksi_pengguna  FOREIGN KEY (id_pengguna)    REFERENCES pengguna (id_pengguna),
    CONSTRAINT ck_transaksi_total  CHECK (total_harga >= 0),
    CONSTRAINT ck_transaksi_status CHECK (status IN ('Selesai','Diproses','Dibatalkan','Pending')),
    CONSTRAINT ck_transaksi_bayar  CHECK (metode_bayar IN ('Tunai','QRIS','Kartu Debit','E-Wallet')),
    CONSTRAINT ck_transaksi_tipe   CHECK (tipe_order IN ('Dine-in','Takeaway','Delivery'))
) ENGINE=InnoDB;

CREATE TABLE detail_transaksi (
    id_transaksi BIGINT NOT NULL,
    id_menu      INT    NOT NULL,
    jumlah       INT    NOT NULL,
    harga_satuan INT    NOT NULL COMMENT 'harga saat transaksi terjadi',
    PRIMARY KEY (id_transaksi, id_menu),
    CONSTRAINT fk_detail_transaksi FOREIGN KEY (id_transaksi) REFERENCES transaksi (id_transaksi),
    CONSTRAINT fk_detail_menu      FOREIGN KEY (id_menu)      REFERENCES menu (id_menu),
    CONSTRAINT ck_detail_jumlah CHECK (jumlah > 0),
    CONSTRAINT ck_detail_harga  CHECK (harga_satuan > 0)
) ENGINE=InnoDB;

-- ---------- LOG ----------
CREATE TABLE audit_log (
    id_log      BIGINT       NOT NULL AUTO_INCREMENT,
    id_pengguna INT          NULL COMMENT 'pengguna aplikasi, NULL bila lewat akun database langsung',
    akun_db     VARCHAR(100) NOT NULL,
    aksi        VARCHAR(20)  NOT NULL,
    nama_tabel  VARCHAR(50)  NOT NULL,
    id_baris    VARCHAR(50)  NOT NULL,
    detail      VARCHAR(500) NULL,
    waktu       TIMESTAMP    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (id_log),
    KEY idx_audit_waktu (waktu),
    CONSTRAINT fk_audit_pengguna FOREIGN KEY (id_pengguna) REFERENCES pengguna (id_pengguna)
) ENGINE=InnoDB;
