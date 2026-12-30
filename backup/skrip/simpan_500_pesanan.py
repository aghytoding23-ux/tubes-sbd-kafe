"""Dijalankan dari folder proyek: python backup/skrip/simpan_500_pesanan.py

Menyimpan 500 pesanan lewat API aplikasi (bukan langsung ke MySQL)."""
import csv, json, sys, urllib.request
from concurrent.futures import ThreadPoolExecutor
sys.path.insert(0, "backend")
from konfigurasi import env
def api(j, b, t=""):
    r = urllib.request.Request("http://127.0.0.1:8080/api" + j, json.dumps(b).encode(), {"Content-Type": "application/json", "Authorization": "Bearer " + t})
    with urllib.request.urlopen(r, timeout=60) as h: return h.status, json.load(h)
t = api("/login", {"username": "kasir0007", "sandi": env("SANDI_UJI")})[1]["token"]
b = list(csv.reader(open("jmeter/data/beli.csv")))[:500]
f = lambda r: api("/checkout", {"kode_pelanggan": r[0], "metode_bayar": "Tunai", "tipe_order": r[1], "item": [{"id_menu": int(r[2]), "jumlah": 1}, {"id_menu": int(r[3]), "jumlah": 1}]}, t)[0]
with ThreadPoolExecutor(8) as e: h = list(e.map(f, b))
print("pesanan tersimpan lewat aplikasi:", h.count(201))
