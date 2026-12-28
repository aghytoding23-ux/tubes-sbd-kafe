"""Backend cafe_app: FastAPI + PyMySQL. Semua data dibaca dan ditulis ke MySQL.

Jalankan dari folder backend: uvicorn main:app --port 8080
"""
import base64
import hashlib
import hmac
import json
import queue
import time
from contextlib import contextmanager
from datetime import date, timedelta
from pathlib import Path
from typing import Literal

import bcrypt
import pymysql
from cryptography.fernet import Fernet
from fastapi import Depends, FastAPI, Header, HTTPException, Query
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from konfigurasi import env

app = FastAPI(title="Kafe App")
fernet = Fernet(env("KUNCI_ENKRIPSI").encode())
KUNCI_TOKEN = env("KUNCI_TOKEN").encode()
UKURAN_POOL = int(env("POOL_SIZE", "5"))
BATAS_TUNGGU_POOL = 30          # detik menunggu koneksi sebelum menjawab 503
PER_HALAMAN = 20


# ---------------------------------------------------------------- koneksi
def _buka():
    return pymysql.connect(host=env("DB_HOST"), port=int(env("DB_PORT")), user=env("DB_USER"),
                           password=env("DB_PASSWORD"), database=env("DB_NAME"), charset="utf8mb4",
                           cursorclass=pymysql.cursors.DictCursor, autocommit=True)


_pool = queue.LifoQueue()
for _ in range(UKURAN_POOL):
    _pool.put(None)             # koneksi dibuka saat pertama kali dipakai


@contextmanager
def db():
    """Pinjam satu koneksi dari pool; koneksi rusak dibuang."""
    try:
        con = _pool.get(timeout=BATAS_TUNGGU_POOL)
    except queue.Empty:
        raise HTTPException(503, "Server sedang penuh, coba lagi")
    try:
        if con is None:
            con = _buka()
        with con.cursor() as cur:
            yield cur
    except (pymysql.err.OperationalError, pymysql.err.InterfaceError):
        if con is not None:
            con.close()
        con = None
        raise
    finally:
        _pool.put(con)


@contextmanager
def transaksi_db(id_pengguna):
    """START TRANSACTION ... COMMIT, atau ROLLBACK bila ada kesalahan apa pun."""
    with db() as cur:
        cur.execute("SET @id_pengguna = %s", (id_pengguna,))   # dibaca trigger audit
        cur.execute("START TRANSACTION")
        try:
            yield cur
            cur.execute("COMMIT")
        except BaseException:
            cur.execute("ROLLBACK")
            raise


def prepared(cur, sql, *param):
    """Prepared statement di sisi server: struktur SQL dikompilasi dulu, nilai menyusul."""
    cur.execute("PREPARE st FROM %s", (sql,))
    try:
        for i, p in enumerate(param):
            cur.execute(f"SET @p{i} = %s", (p,))
        cur.execute("EXECUTE st USING " + ", ".join(f"@p{i}" for i in range(len(param))))
        return cur.fetchall()
    finally:
        cur.execute("DEALLOCATE PREPARE st")


@app.exception_handler(pymysql.err.IntegrityError)
def _integritas(_, e):
    pesan = {1062: "Data sudah ada", 1451: "Data masih dipakai transaksi, tidak bisa dihapus",
             1452: "Data rujukan tidak ditemukan"}.get(e.args[0], "Data melanggar aturan")
    return JSONResponse({"detail": pesan}, 409)


# ---------------------------------------------------------------- token dan role
def _b64(b):
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def buat_token(u):
    isi = _b64(json.dumps({"id": u["id_pengguna"], "role": u["role"], "exp": int(time.time()) + 8 * 3600}).encode())
    return f"{isi}.{_b64(hmac.new(KUNCI_TOKEN, isi.encode(), hashlib.sha256).digest())}"


def wajib(*role):
    def periksa(authorization: str = Header("")):
        try:
            isi, ttd = authorization.removeprefix("Bearer ").split(".")
            benar = _b64(hmac.new(KUNCI_TOKEN, isi.encode(), hashlib.sha256).digest())
            if not hmac.compare_digest(ttd, benar):
                raise ValueError
            u = json.loads(base64.urlsafe_b64decode(isi + "=" * (-len(isi) % 4)))
            if u["exp"] < time.time():
                raise ValueError
        except (ValueError, KeyError):
            raise HTTPException(401, "Silakan login lagi")
        if role and u["role"] not in role:
            raise HTTPException(403, f"Role {u['role']} tidak boleh melakukan ini")
        return u
    return periksa


# ---------------------------------------------------------------- login
class Login(BaseModel):
    username: str = Field(min_length=1, max_length=50)
    sandi: str = Field(min_length=1, max_length=72)


HASH_PALSU = bcrypt.hashpw(b"-", bcrypt.gensalt(10))   # waktu respons sama walau username tidak ada


@app.post("/api/login")
def login(d: Login):
    with db() as cur:
        baris = prepared(cur, "SELECT id_pengguna, nama, role, password_hash FROM pengguna WHERE username = ?", d.username)
    u = baris[0] if baris else None
    cocok = bcrypt.checkpw(d.sandi.encode()[:72], u["password_hash"].encode() if u else HASH_PALSU)
    if not (u and cocok):
        raise HTTPException(401, "Username atau sandi salah")
    return {"token": buat_token(u), "nama": u["nama"], "role": u["role"]}


if env("DEMO_RENTAN", "0") == "1":
    @app.post("/api/demo/login-rentan")
    def login_rentan(d: dict):
        """SENGAJA RENTAN, hanya untuk pembuktian SQL Injection di localhost."""
        sql = ("SELECT id_pengguna, username, role FROM pengguna WHERE username = '" + d["username"]
               + "' AND password_hash = '" + d["sandi"] + "'")
        with db() as cur:
            cur.execute(sql)
            u = cur.fetchone()
        if not u:
            raise HTTPException(401, "Username atau sandi salah")
        return {"pesan": "LOGIN BERHASIL", "sebagai": u, "sql_yang_dijalankan": sql}


# ---------------------------------------------------------------- transaksi (tabel besar)
STATUS = Literal["Selesai", "Diproses", "Dibatalkan", "Pending"]
TIPE = Literal["Dine-in", "Takeaway", "Delivery"]
BAYAR = Literal["Tunai", "QRIS", "Kartu Debit", "E-Wallet"]


@app.get("/api/transaksi")
def cari_transaksi(q: str = Query("", max_length=50), status: STATUS | None = None, tipe: TIPE | None = None,
                   dari: date | None = None, sampai: date | None = None, page: int = Query(1, ge=1, le=500),
                   _=Depends(wajib())):
    syarat, p = [], []
    with db() as cur:
        if q.isdigit():
            syarat.append("t.kode_pelanggan LIKE %s"); p.append(q + "%")
        elif q:
            cur.execute("SELECT kode_pelanggan FROM pelanggan WHERE nama LIKE %s LIMIT 200", (q + "%",))
            kode = [r["kode_pelanggan"] for r in cur.fetchall()]
            if not kode:
                return {"data": [], "page": page, "ada_berikutnya": False}
            syarat.append("t.kode_pelanggan IN %s"); p.append(kode)
        if status:
            syarat.append("t.status = %s"); p.append(status)
        if tipe:
            syarat.append("t.tipe_order = %s"); p.append(tipe)
        if dari:
            syarat.append("t.tanggal >= %s"); p.append(dari)
        if sampai:
            syarat.append("t.tanggal < %s"); p.append(sampai + timedelta(days=1))
        where = "WHERE " + " AND ".join(syarat) if syarat else ""
        # Ambil 21 baris: baris ke-21 hanya penanda ada halaman berikutnya
        cur.execute(f"""SELECT x.*, p.nama, p.kota FROM (
                            SELECT t.id_transaksi, t.kode_pelanggan, t.tanggal, t.total_harga, t.status,
                                   t.metode_bayar, t.tipe_order
                            FROM transaksi t {where}
                            ORDER BY t.tanggal DESC LIMIT %s OFFSET %s) x
                        JOIN pelanggan p ON p.kode_pelanggan = x.kode_pelanggan
                        ORDER BY x.tanggal DESC""", (*p, PER_HALAMAN + 1, (page - 1) * PER_HALAMAN))
        data = cur.fetchall()
    return {"data": data[:PER_HALAMAN], "page": page, "ada_berikutnya": len(data) > PER_HALAMAN}


@app.get("/api/transaksi/{id_transaksi}")
def rincian(id_transaksi: int, _=Depends(wajib())):
    with db() as cur:
        cur.execute("""SELECT d.id_menu, m.nama_menu, d.jumlah, d.harga_satuan, d.jumlah * d.harga_satuan AS subtotal
                       FROM detail_transaksi d JOIN menu m ON m.id_menu = d.id_menu WHERE d.id_transaksi = %s""",
                    (id_transaksi,))
        data = cur.fetchall()
    if not data:
        raise HTTPException(404, "Transaksi tidak ditemukan")
    return {"data": data}


class UbahStatus(BaseModel):
    status: STATUS


@app.patch("/api/transaksi/{id_transaksi}/status")
def ubah_status(id_transaksi: int, d: UbahStatus, u=Depends(wajib("admin", "kasir"))):
    with transaksi_db(u["id"]) as cur:
        cur.execute("UPDATE transaksi SET status = %s WHERE id_transaksi = %s", (d.status, id_transaksi))
        if not cur.rowcount:
            raise HTTPException(404, "Transaksi tidak ditemukan atau status sama")
    return {"pesan": "Status diperbarui"}


class Item(BaseModel):
    id_menu: int = Field(gt=0)
    jumlah: int = Field(gt=0, le=100)


class Checkout(BaseModel):
    kode_pelanggan: str = Field(pattern=r"^\d{10}$")
    metode_bayar: BAYAR
    tipe_order: TIPE
    item: list[Item] = Field(min_length=1, max_length=20)


@app.post("/api/checkout", status_code=201)
def checkout(d: Checkout, u=Depends(wajib("admin", "kasir"))):
    """Mengubah 3 tabel: transaksi, detail_transaksi, menu.stok (+ audit_log lewat trigger)."""
    pesanan = {}
    for i in d.item:
        pesanan[i.id_menu] = pesanan.get(i.id_menu, 0) + i.jumlah
    with transaksi_db(u["id"]) as cur:
        # Kunci baris menu berurutan id supaya dua checkout tidak saling menunggu (deadlock)
        cur.execute("SELECT id_menu, nama_menu, harga, stok FROM menu WHERE id_menu IN %s ORDER BY id_menu FOR UPDATE",
                    (sorted(pesanan),))
        menu = {m["id_menu"]: m for m in cur.fetchall()}
        for id_menu, n in pesanan.items():
            if id_menu not in menu:
                raise HTTPException(404, f"Menu {id_menu} tidak ditemukan")
            if menu[id_menu]["stok"] < n:
                raise HTTPException(409, f"Stok {menu[id_menu]['nama_menu']} tinggal {menu[id_menu]['stok']}")
        total = sum(menu[i]["harga"] * n for i, n in pesanan.items())
        cur.execute("""INSERT INTO transaksi (kode_pelanggan, id_pengguna, tanggal, total_harga, status, metode_bayar, tipe_order)
                       VALUES (%s, %s, NOW(), %s, 'Diproses', %s, %s)""",
                    (d.kode_pelanggan, u["id"], total, d.metode_bayar, d.tipe_order))
        id_transaksi = cur.lastrowid
        cur.executemany("INSERT INTO detail_transaksi (id_transaksi, id_menu, jumlah, harga_satuan) VALUES (%s, %s, %s, %s)",
                        [(id_transaksi, i, n, menu[i]["harga"]) for i, n in pesanan.items()])
        for id_menu in sorted(pesanan):
            cur.execute("UPDATE menu SET stok = stok - %s WHERE id_menu = %s", (pesanan[id_menu], id_menu))
    return {"id_transaksi": id_transaksi, "total_harga": total}


# ---------------------------------------------------------------- laporan
@app.get("/api/laporan/bulanan")
def laporan_bulanan(tahun: int = Query(2026, ge=2020, le=2100), _=Depends(wajib("admin", "manajer"))):
    with db() as cur:
        # FORCE INDEX: optimizer salah menaksir biaya dan memilih idx_transaksi_status_tipe_tgl,
        # padahal indeks ini memuat semua kolom sehingga tabel tidak perlu dibaca (lihat laporan 5.8)
        cur.execute("""SELECT DATE_FORMAT(tanggal, '%%Y-%%m') AS bulan, COUNT(*) AS jumlah_transaksi,
                              SUM(total_harga) AS omzet
                       FROM transaksi FORCE INDEX (idx_transaksi_status_tgl_total) WHERE status = 'Selesai' AND tanggal >= %s AND tanggal < %s
                       GROUP BY bulan ORDER BY bulan""", (f"{tahun}-01-01", f"{tahun + 1}-01-01"))
        return {"tahun": tahun, "data": cur.fetchall()}


@app.get("/api/laporan/menu-terlaris")
def menu_terlaris(dari: date, sampai: date, _=Depends(wajib("admin", "manajer"))):
    if not 0 <= (sampai - dari).days <= 31:
        raise HTTPException(422, "Rentang maksimal 31 hari")
    with db() as cur:
        cur.execute("""SELECT m.nama_menu, m.kategori, SUM(d.jumlah) AS terjual, SUM(d.jumlah * d.harga_satuan) AS omzet
                       FROM transaksi t JOIN detail_transaksi d ON d.id_transaksi = t.id_transaksi
                       JOIN menu m ON m.id_menu = d.id_menu
                       WHERE t.status = 'Selesai' AND t.tanggal >= %s AND t.tanggal < %s
                       GROUP BY m.id_menu ORDER BY terjual DESC LIMIT 10""", (dari, sampai + timedelta(days=1)))
        return {"data": cur.fetchall()}


# ---------------------------------------------------------------- CRUD menu
class Menu(BaseModel):
    nama_menu: str = Field(min_length=2, max_length=100)
    kategori: Literal["Kopi", "Non-Kopi", "Teh", "Makanan Berat", "Snack", "Dessert"]
    harga: int = Field(gt=0, le=10_000_000)
    stok: int = Field(ge=0, le=1_000_000)


@app.get("/api/menu")
def daftar_menu(q: str = Query("", max_length=50), kategori: str = "", page: int = Query(1, ge=1, le=500), _=Depends(wajib())):
    with db() as cur:
        cur.execute("""SELECT * FROM menu WHERE nama_menu LIKE %s AND (%s = '' OR kategori = %s)
                       ORDER BY nama_menu LIMIT %s OFFSET %s""",
                    (q + "%", kategori, kategori, PER_HALAMAN + 1, (page - 1) * PER_HALAMAN))
        data = cur.fetchall()
    return {"data": data[:PER_HALAMAN], "page": page, "ada_berikutnya": len(data) > PER_HALAMAN}


@app.post("/api/menu", status_code=201)
def tambah_menu(d: Menu, u=Depends(wajib("admin"))):
    with transaksi_db(u["id"]) as cur:
        cur.execute("INSERT INTO menu (nama_menu, kategori, harga, stok) VALUES (%s, %s, %s, %s)",
                    (d.nama_menu, d.kategori, d.harga, d.stok))
        return {"id_menu": cur.lastrowid}


@app.put("/api/menu/{id_menu}")
def ubah_menu(id_menu: int, d: Menu, u=Depends(wajib("admin"))):
    with transaksi_db(u["id"]) as cur:
        cur.execute("UPDATE menu SET nama_menu = %s, kategori = %s, harga = %s, stok = %s WHERE id_menu = %s",
                    (d.nama_menu, d.kategori, d.harga, d.stok, id_menu))
    return {"pesan": "Menu diperbarui"}


@app.delete("/api/menu/{id_menu}")
def hapus_menu(id_menu: int, u=Depends(wajib("admin"))):
    with transaksi_db(u["id"]) as cur:
        cur.execute("DELETE FROM menu WHERE id_menu = %s", (id_menu,))
        if not cur.rowcount:
            raise HTTPException(404, "Menu tidak ditemukan")
    return {"pesan": "Menu dihapus"}


# ---------------------------------------------------------------- CRUD pelanggan
class Pelanggan(BaseModel):
    nama: str = Field(min_length=2, max_length=100)
    kota: str = Field(min_length=2, max_length=50)
    tgl_lahir: date
    email: str = Field(max_length=120, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    no_hp: str = Field(pattern=r"^\d{9,15}$")


@app.get("/api/pelanggan")
def daftar_pelanggan(q: str = Query("", max_length=50), page: int = Query(1, ge=1, le=500), u=Depends(wajib())):
    kolom = "kode_pelanggan" if q.isdigit() else "nama"
    with db() as cur:
        cur.execute(f"SELECT * FROM pelanggan WHERE {kolom} LIKE %s ORDER BY {kolom} LIMIT %s OFFSET %s",
                    (q + "%", PER_HALAMAN + 1, (page - 1) * PER_HALAMAN))
        data = cur.fetchall()
    for r in data:
        hp = fernet.decrypt(r.pop("no_hp_enc")).decode()
        if u["role"] == "admin":
            r["no_hp"] = hp
        else:                                   # selain admin hanya melihat data yang disamarkan
            r["no_hp"] = "*" * (len(hp) - 3) + hp[-3:]
            r["email"] = r["tgl_lahir"] = None
    return {"data": data[:PER_HALAMAN], "page": page, "ada_berikutnya": len(data) > PER_HALAMAN}


@app.post("/api/pelanggan", status_code=201)
def tambah_pelanggan(d: Pelanggan, u=Depends(wajib("admin", "kasir"))):
    with transaksi_db(u["id"]) as cur:
        cur.execute("SELECT MAX(kode_pelanggan) + 1 AS k FROM pelanggan FOR UPDATE")
        kode = str(int(cur.fetchone()["k"]))
        cur.execute("INSERT INTO pelanggan (kode_pelanggan, nama, kota, tgl_lahir, email, no_hp_enc) VALUES (%s,%s,%s,%s,%s,%s)",
                    (kode, d.nama, d.kota, d.tgl_lahir, d.email, fernet.encrypt(d.no_hp.encode())))
    return {"kode_pelanggan": kode}


@app.put("/api/pelanggan/{kode}")
def ubah_pelanggan(kode: str, d: Pelanggan, u=Depends(wajib("admin"))):
    with transaksi_db(u["id"]) as cur:
        cur.execute("UPDATE pelanggan SET nama=%s, kota=%s, tgl_lahir=%s, email=%s, no_hp_enc=%s WHERE kode_pelanggan=%s",
                    (d.nama, d.kota, d.tgl_lahir, d.email, fernet.encrypt(d.no_hp.encode()), kode))
        if not cur.rowcount:
            raise HTTPException(404, "Pelanggan tidak ditemukan")
    return {"pesan": "Pelanggan diperbarui"}


@app.delete("/api/pelanggan/{kode}")
def hapus_pelanggan(kode: str, u=Depends(wajib("admin"))):
    with transaksi_db(u["id"]) as cur:
        cur.execute("DELETE FROM pelanggan WHERE kode_pelanggan = %s", (kode,))
        if not cur.rowcount:
            raise HTTPException(404, "Pelanggan tidak ditemukan")
    return {"pesan": "Pelanggan dihapus"}


# ---------------------------------------------------------------- audit
@app.get("/api/audit")
def audit(page: int = Query(1, ge=1, le=500), _=Depends(wajib("admin"))):
    with db() as cur:
        cur.execute("""SELECT a.*, p.username FROM audit_log a LEFT JOIN pengguna p ON p.id_pengguna = a.id_pengguna
                       ORDER BY a.id_log DESC LIMIT %s OFFSET %s""", (PER_HALAMAN + 1, (page - 1) * PER_HALAMAN))
        data = cur.fetchall()
    return {"data": data[:PER_HALAMAN], "page": page, "ada_berikutnya": len(data) > PER_HALAMAN}


app.mount("/", StaticFiles(directory=Path(__file__).resolve().parents[1] / "frontend", html=True))
