"""Uji fitur backend dari ujung ke ujung. Jalankan saat server hidup: python uji_api.py [url]"""
import json
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor

import pymysql

from konfigurasi import env

URL = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8080"
gagal = 0


def api(metode, jalur, badan=None, token=None):
    r = urllib.request.Request(URL + "/api" + jalur, method=metode, data=json.dumps(badan).encode() if badan is not None else None,
                               headers={"Content-Type": "application/json", **({"Authorization": "Bearer " + token} if token else {})})
    try:
        with urllib.request.urlopen(r, timeout=60) as h:
            return h.status, json.load(h)
    except urllib.error.HTTPError as e:
        return e.code, json.load(e)


def cek(nama, ok, info=""):
    global gagal
    gagal += not ok
    print(f"[{'LULUS' if ok else 'GAGAL'}] {nama} {info}")


def sql(q, *p):
    con = pymysql.connect(host=env("DB_HOST"), port=int(env("DB_PORT")), user=env("DB_USER"), password=env("DB_PASSWORD"),
                          database=env("DB_NAME"), autocommit=True)
    with con, con.cursor() as c:
        c.execute(q, p)
        return c.fetchall()


sandi = env("SANDI_UJI")
MENU = f"Menu Uji {int(time.time())}"      # nama unik agar uji bisa diulang
tk = {}
for r in ("admin", "kasir", "manajer"):
    s, d = api("POST", "/login", {"username": r + "0001", "sandi": sandi})
    tk[r] = d.get("token")
    cek(f"login {r}", s == 200 and d["role"] == r)
cek("login sandi salah ditolak", api("POST", "/login", {"username": "admin0001", "sandi": "salah"})[0] == 401)
cek("login username tidak ada ditolak", api("POST", "/login", {"username": "tidakada", "sandi": "x"})[0] == 401)
cek("tanpa token ditolak", api("GET", "/transaksi")[0] == 401)
cek("token diubah ditolak", api("GET", "/transaksi", token=tk["kasir"][:-3] + "abc")[0] == 401)

s, d = api("GET", "/transaksi", token=tk["kasir"])
cek("transaksi terbaru, 20 baris per halaman", s == 200 and len(d["data"]) == 20 and d["ada_berikutnya"])
s, d2 = api("GET", "/transaksi?page=2", token=tk["kasir"])
cek("halaman 2 berbeda", not {r["id_transaksi"] for r in d["data"]} & {r["id_transaksi"] for r in d2["data"]})
s, d = api("GET", "/transaksi?q=2026000167&status=Selesai&tipe=Delivery", token=tk["kasir"])
cek("filter gabungan benar", s == 200 and d["data"] and all(r["kode_pelanggan"] == "2026000167" and r["status"] == "Selesai" and r["tipe_order"] == "Delivery" for r in d["data"]))
s, d = api("GET", "/transaksi?q=Sari&dari=2026-01-01&sampai=2026-01-31", token=tk["kasir"])
cek("cari nama + rentang tanggal", s == 200 and d["data"] and all(r["nama"].startswith("Sari") and r["tanggal"].startswith("2026-01") for r in d["data"]))
cek("status tidak dikenal ditolak", api("GET", "/transaksi?status=x", token=tk["kasir"])[0] == 422)

cek("kasir tidak boleh lihat laporan", api("GET", "/laporan/bulanan", token=tk["kasir"])[0] == 403)
s, d = api("GET", "/laporan/bulanan?tahun=2025", token=tk["manajer"])
harap = sql("SELECT COUNT(*), SUM(total_harga) FROM transaksi WHERE status='Selesai' AND YEAR(tanggal)=2025")[0]
cek("laporan bulanan cocok dengan database", s == 200 and len(d["data"]) == 12 and sum(r["jumlah_transaksi"] for r in d["data"]) == harap[0]
    and sum(int(r["omzet"]) for r in d["data"]) == harap[1])
s, d = api("GET", "/laporan/menu-terlaris?dari=2026-12-01&sampai=2026-12-31", token=tk["manajer"])
cek("10 menu terlaris", s == 200 and len(d["data"]) == 10)

# CRUD menu
s, d = api("POST", "/menu", {"nama_menu": MENU, "kategori": "Kopi", "harga": 20000, "stok": 10}, tk["admin"])
m = d.get("id_menu")
cek("tambah menu", s == 201)
cek("nama menu kembar ditolak", api("POST", "/menu", {"nama_menu": MENU, "kategori": "Kopi", "harga": 1, "stok": 1}, tk["admin"])[0] == 409)
cek("harga negatif ditolak", api("POST", "/menu", {"nama_menu": "X uji", "kategori": "Kopi", "harga": -1, "stok": 1}, tk["admin"])[0] == 422)
cek("kasir tidak boleh tambah menu", api("POST", "/menu", {"nama_menu": "Y uji", "kategori": "Kopi", "harga": 1, "stok": 1}, tk["kasir"])[0] == 403)
cek("ubah menu", api("PUT", f"/menu/{m}", {"nama_menu": MENU, "kategori": "Kopi", "harga": 21000, "stok": 10}, tk["admin"])[0] == 200)

# Checkout: 30 permintaan serentak untuk stok 10, tepat 10 yang boleh berhasil
pesan = {"kode_pelanggan": "2026000001", "metode_bayar": "QRIS", "tipe_order": "Dine-in", "item": [{"id_menu": m, "jumlah": 1}]}
with ThreadPoolExecutor(30) as ex:
    kode = [r[0] for r in ex.map(lambda _: api("POST", "/checkout", pesan, tk["kasir"]), range(30))]
cek("30 checkout serentak, stok 10", kode.count(201) == 10 and kode.count(409) == 20, f"berhasil {kode.count(201)}, ditolak {kode.count(409)}")
cek("stok akhir 0, tidak negatif", sql("SELECT stok FROM menu WHERE id_menu=%s", m)[0][0] == 0)
n0 = sql("SELECT COUNT(*) FROM transaksi")[0][0]
s, d = api("POST", "/checkout", {**pesan, "item": [{"id_menu": 1, "jumlah": 1}, {"id_menu": m, "jumlah": 1}]}, tk["kasir"])
cek("satu item habis: seluruh pesanan ROLLBACK", s == 409 and sql("SELECT COUNT(*) FROM transaksi")[0][0] == n0)
cek("pelanggan tidak ada ditolak", api("POST", "/checkout", {**pesan, "kode_pelanggan": "9999999999", "item": [{"id_menu": 1, "jumlah": 1}]}, tk["kasir"])[0] == 409)
cek("menu terpakai tidak bisa dihapus", api("DELETE", f"/menu/{m}", token=tk["admin"])[0] == 409)
s, d = api("POST", "/menu", {"nama_menu": MENU + " Hapus", "kategori": "Teh", "harga": 9000, "stok": 1}, tk["admin"])
cek("hapus menu", api("DELETE", f"/menu/{d['id_menu']}", token=tk["admin"])[0] == 200)

# CRUD pelanggan
p = {"nama": "Uji Coba", "kota": "Surabaya", "tgl_lahir": "2000-01-02", "email": "uji.api@contoh.test", "no_hp": "080012345678"}
s, d = api("POST", "/pelanggan", p, tk["kasir"])
k = d.get("kode_pelanggan")
cek("tambah pelanggan", s == 201)
mentah = sql("SELECT no_hp_enc FROM pelanggan WHERE kode_pelanggan=%s", k)[0][0]
cek("no HP tersimpan terenkripsi", b"080012345678" not in mentah, mentah[:24].decode() + "...")
cek("admin melihat no HP asli", api("GET", f"/pelanggan?q={k}", token=tk["admin"])[1]["data"][0]["no_hp"] == "080012345678")
cek("kasir melihat no HP tersamar", api("GET", f"/pelanggan?q={k}", token=tk["kasir"])[1]["data"][0]["no_hp"] == "*********678")
cek("ubah pelanggan", api("PUT", f"/pelanggan/{k}", {**p, "kota": "Malang"}, tk["admin"])[0] == 200)
cek("hapus pelanggan", api("DELETE", f"/pelanggan/{k}", token=tk["admin"])[0] == 200)

s, d = api("GET", "/audit", token=tk["admin"])
cek("audit mencatat pengguna dan akun DB", s == 200 and d["data"][0]["username"] == "admin0001" and d["data"][0]["akun_db"].startswith("app_cafe@"))
print(f"\n{'SEMUA LULUS' if not gagal else str(gagal) + ' GAGAL'}")
sys.exit(bool(gagal))
