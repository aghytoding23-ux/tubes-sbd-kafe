"""Generator data fiktif cafe_app: tulis CSV lalu LOAD DATA LOCAL INFILE.

Urutan: master (pelanggan, menu, pengguna) -> transaksi -> detail_transaksi,
supaya foreign key selalu valid. Seed tetap (42) sehingga hasil bisa diulang.

Pakai: python generate_data.py [folder_csv]
"""
import itertools
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from pathlib import Path

import bcrypt
import numpy as np
import pymysql
from cryptography.fernet import Fernet
from faker import Faker

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend"))
from konfigurasi import env  # noqa: E402

N_TRANSAKSI = int(os.environ.get("N_TRANSAKSI", 1_000_000))
N_PELANGGAN, N_MENU, N_PENGGUNA = 5_000, 3_200, 3_000
AWAL, AKHIR = date(2025, 1, 1), date(2026, 12, 27)

rng = np.random.default_rng(42)
fake = Faker("id_ID")
Faker.seed(42)

KOTA = {"Surabaya": 30, "Sidoarjo": 14, "Bandung": 12, "Jakarta": 11, "Malang": 10,
        "Gresik": 7, "Yogyakarta": 6, "Semarang": 5, "Mojokerto": 3, "Kediri": 2}
RASA = ["Original", "Vanilla", "Hazelnut", "Karamel", "Gula Aren", "Pandan", "Kelapa",
        "Mint", "Cokelat", "Pisang", "Stroberi", "Kayu Manis"]
MENU = {  # kategori: (nama dasar, varian, penyajian, harga dasar min, maks)
    "Kopi": (["Espresso", "Americano", "Cappuccino", "Latte", "Flat White", "Mocha", "Macchiato",
              "Affogato", "Kopi Tubruk", "Kopi Susu", "Cold Brew", "Long Black", "Piccolo", "Kopi Jahe"],
             RASA, ["Panas Reguler", "Panas Besar", "Dingin Reguler", "Dingin Besar"], 15000, 42000),
    "Non-Kopi": (["Cokelat Susu", "Matcha Latte", "Red Velvet", "Taro Latte", "Susu Segar", "Milkshake",
                  "Smoothie", "Yoghurt"], RASA, ["Panas Reguler", "Dingin Reguler", "Dingin Besar"], 16000, 40000),
    "Teh": (["Teh Hitam", "Teh Hijau", "Earl Grey", "Teh Melati", "Teh Tarik", "Oolong", "Thai Tea",
             "Teh Lemon"], RASA[:9], ["Panas Reguler", "Dingin Reguler", "Dingin Besar"], 10000, 30000),
    "Makanan Berat": (["Nasi Goreng", "Mie Goreng", "Spaghetti", "Rice Bowl", "Burger", "Nasi Ayam",
                       "Kwetiau", "Sandwich", "Fettuccine"],
                      ["Ayam", "Sapi", "Seafood", "Jamur", "Telur", "Kampung", "Sambal Matah",
                       "Lada Hitam", "Keju", "Teriyaki"],
                      ["Reguler", "Besar", "Pedas Reguler", "Pedas Besar"], 24000, 75000),
    "Snack": (["Kentang Goreng", "Pisang Goreng", "Roti Bakar", "Tahu Crispy", "Singkong Goreng", "Croissant",
               "Onion Ring", "Dimsum", "Cireng", "Nachos"],
              ["Original", "Keju", "Pedas", "Balado", "Barbeque", "Cokelat", "Madu", "Rumput Laut"],
              ["Reguler", "Besar", "Porsi Berbagi"], 12000, 48000),
    "Dessert": (["Cheesecake", "Brownies", "Tiramisu", "Panna Cotta", "Es Krim", "Waffle", "Pancake", "Puding",
                 "Donat", "Klepon Cake"], RASA, ["Potong", "Porsi Besar"], 14000, 52000),
}


def tulis(path, baris):
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.writelines(baris)


def zipf(n, s):
    """Bobot Zipf teracak: sedikit item sangat populer, sisanya jarang."""
    w = 1 / np.arange(1, n + 1) ** s
    rng.shuffle(w)
    return w / w.sum()


def buat_pelanggan(folder, kode):
    f = Fernet(env("KUNCI_ENKRIPSI").encode())
    kota = rng.choice(list(KOTA), N_PELANGGAN, p=np.array(list(KOTA.values())) / 100)
    umur = np.clip(rng.normal(27, 8, N_PELANGGAN), 15, 70)
    baris = []
    for i in range(N_PELANGGAN):
        nama = f"{fake.first_name()} {fake.last_name()}"
        lahir = date(2026, 12, 1) - timedelta(days=int(umur[i] * 365.25))
        email = f"{nama.lower().replace(' ', '.')}{i + 1}@contoh.test"
        hp = f.encrypt(f"0800{rng.integers(0, 10**8):08d}".encode()).decode()   # awalan 0800: nomor fiktif
        baris.append(f"{kode[i]}\t{nama}\t{kota[i]}\t{lahir}\t{email}\t{hp}\n")
    tulis(folder / "pelanggan.csv", baris)


def buat_menu(folder):
    kombinasi = []
    for kat, (dasar, varian, saji, lo, hi) in MENU.items():
        for d, (nama, v, s) in enumerate(itertools.product(dasar, varian, saji)):
            harga = lo + (hi - lo) * (0.65 * (hash_stabil(nama) % 100) / 100 + 0.1 * ("Besar" in s or "Berbagi" in s))
            harga += rng.integers(0, 9) * 1000
            kombinasi.append((f"{nama} {v} {s}", kat, int(min(harga, hi) // 500 * 500)))
    # Kombinasi unik kurang dari target dilengkapi edisi musiman
    k = 0
    dasar_awal = list(kombinasi)
    while len(kombinasi) < N_MENU:
        nama, kat, harga = dasar_awal[k]
        kombinasi.append((f"{nama} Edisi Musiman", kat, harga + 3000))
        k += 1
    pilih = rng.permutation(len(kombinasi))[:N_MENU]
    harga = np.zeros(N_MENU + 1, dtype=np.int64)
    baris = []
    for i, p in enumerate(pilih, 1):
        nama, kat, h = kombinasi[p]
        harga[i] = h
        baris.append(f"{i}\t{nama}\t{kat}\t{h}\t{rng.integers(20, 500)}\n")
    tulis(folder / "menu.csv", baris)
    return harga


def hash_stabil(s):
    return sum((i + 1) * ord(c) for i, c in enumerate(s)) * 37


def buat_pengguna(folder):
    sandi = env("SANDI_UJI").encode()
    peran = ["admin"] * 10 + ["manajer"] * 90 + ["kasir"] * (N_PENGGUNA - 100)
    with ThreadPoolExecutor(8) as ex:   # bcrypt melepas GIL; tiap akun punya salt sendiri
        hashes = list(ex.map(lambda _: bcrypt.hashpw(sandi, bcrypt.gensalt(10)).decode(), peran))
    no = {"admin": 0, "manajer": 0, "kasir": 0}
    baris = []
    for i, (r, h) in enumerate(zip(peran, hashes), 1):
        no[r] += 1
        baris.append(f"{i}\t{r}{no[r]:04d}\t{fake.first_name()} {fake.last_name()}\t{h}\t{r}\n")
    tulis(folder / "pengguna.csv", baris)


def buat_transaksi(folder, kode, harga):
    n = N_TRANSAKSI
    hari = np.array([AWAL + timedelta(days=i) for i in range((AKHIR - AWAL).days + 1)])
    w = np.linspace(1.0, 1.7, len(hari))                                    # penjualan tumbuh
    w *= np.array([1.45 if h.weekday() >= 5 else 1.0 for h in hari])        # akhir pekan ramai
    w *= np.array([1.25 if h.month == 12 else 1.0 for h in hari])           # Desember ramai
    idx_hari = np.sort(rng.choice(len(hari), n, p=w / w.sum()))
    wj = np.array([2, 5, 6, 5, 8, 10, 7, 5, 6, 9, 11, 10, 8, 5, 3], float)  # jam buka 07-21
    detik = rng.choice(np.arange(7, 22), n, p=wj / wj.sum()) * 3600 + rng.integers(0, 3600, n)
    stempel = np.sort(np.datetime64(AWAL, "s") + idx_hari * np.timedelta64(86400, "s") + detik.astype("timedelta64[s]"))
    waktu = np.char.replace(np.datetime_as_string(stempel), "T", " ")

    n_item = rng.choice([1, 2, 3, 4], n, p=[.55, .28, .12, .05])
    id_t = np.repeat(np.arange(1, n + 1), n_item)
    id_m = rng.choice(np.arange(1, N_MENU + 1), len(id_t), p=zipf(N_MENU, 0.8))
    pasangan = np.unique(id_t * 10_000 + id_m)                              # satu menu sekali per transaksi
    id_t, id_m = pasangan // 10_000, pasangan % 10_000
    jumlah = rng.choice([1, 2, 3, 4, 5], len(id_t), p=[.62, .24, .08, .04, .02])
    satuan = harga[id_m]
    total = np.bincount(id_t, weights=jumlah * satuan, minlength=n + 1)[1:].astype(np.int64)

    pel = np.array(kode)[rng.choice(N_PELANGGAN, n, p=zipf(N_PELANGGAN, 0.7))]
    kasir = rng.integers(101, N_PENGGUNA + 1, n)
    status = rng.choice(["Selesai", "Dibatalkan", "Diproses", "Pending"], n, p=[.85, .07, .05, .03])
    bayar = rng.choice(["QRIS", "Tunai", "E-Wallet", "Kartu Debit"], n, p=[.46, .24, .19, .11])
    tipe = rng.choice(["Dine-in", "Takeaway", "Delivery"], n, p=[.52, .30, .18])
    tulis(folder / "transaksi.csv",
          (f"{i}\t{a}\t{b}\t{c}\t{d}\t{e}\t{g}\t{h}\n" for i, a, b, c, d, e, g, h in
           zip(range(1, n + 1), pel.tolist(), kasir.tolist(), waktu.tolist(), total.tolist(),
               status.tolist(), bayar.tolist(), tipe.tolist())))
    tulis(folder / "detail_transaksi.csv",
          (f"{a}\t{b}\t{c}\t{d}\n" for a, b, c, d in
           zip(id_t.tolist(), id_m.tolist(), jumlah.tolist(), satuan.tolist())))


def main():
    folder = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).parent / "csv").resolve()
    folder.mkdir(parents=True, exist_ok=True)
    t0 = time.perf_counter()
    kode = [f"2026{i:06d}" for i in range(1, N_PELANGGAN + 1)]
    buat_pelanggan(folder, kode)
    harga = buat_menu(folder)
    buat_pengguna(folder)
    t1 = time.perf_counter()
    print(f"CSV master selesai            : {t1 - t0:6.1f} detik")
    buat_transaksi(folder, kode, harga)
    t2 = time.perf_counter()
    print(f"CSV transaksi + detail selesai: {t2 - t1:6.1f} detik")

    con = pymysql.connect(host=env("DB_HOST"), port=int(env("DB_PORT")), user="root",
                          password=env("DB_ROOT_PASSWORD"), database="cafe_app",
                          local_infile=True, autocommit=True)
    cur = con.cursor()
    cur.execute("SET SESSION sql_log_bin = 0")   # data awal bisa dibuat ulang, tidak perlu masuk binlog
    kolom = {
        "pelanggan": "kode_pelanggan,nama,kota,tgl_lahir,email,no_hp_enc",
        "menu": "id_menu,nama_menu,kategori,harga,stok",
        "pengguna": "id_pengguna,username,nama,password_hash,role",
        "transaksi": "id_transaksi,kode_pelanggan,id_pengguna,tanggal,total_harga,status,metode_bayar,tipe_order",
        "detail_transaksi": "id_transaksi,id_menu,jumlah,harga_satuan",
    }
    for tabel, k in kolom.items():
        t = time.perf_counter()
        cur.execute(f"LOAD DATA LOCAL INFILE %s INTO TABLE {tabel} CHARACTER SET utf8mb4 "
                    f"FIELDS TERMINATED BY '\\t' LINES TERMINATED BY '\\n' ({k})",
                    ((folder / f"{tabel}.csv").as_posix(),))
        n = cur.rowcount
        cur.execute("SHOW WARNINGS")
        peringatan = len(cur.fetchall())
        print(f"LOAD DATA {tabel:<17}: {n:>9,} baris, {time.perf_counter() - t:6.1f} detik, peringatan {peringatan}")
    print(f"Total                         : {time.perf_counter() - t0:6.1f} detik")
    print("Selesai", datetime.now().strftime("%Y-%m-%d %H:%M:%S"))


if __name__ == "__main__":
    main()
