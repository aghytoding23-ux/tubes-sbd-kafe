"""Menjalankan JMeter non-GUI per tahap sambil memantau MySQL dan server (Windows).

python jalankan_uji.py <folder_jmeter> <folder_hasil> <nama> <durasi> <pengguna> [<pengguna> ...]
Contoh: python jalankan_uji.py C:/apache-jmeter-5.6.3 hasil stress 140 10 20 30 50

Core CPU dipisah agar JMeter tidak berebut dengan server:
  MySQL = 1 core fisik (CPU logis 2-3), backend = 2 core fisik (4-7), JMeter = 8 ke atas.
MySQL dan backend diberi prioritas tinggi dan dibebaskan dari mode hemat daya Windows. Pemakaian core MySQL
oleh program lain serta kecepatan CPU dicatat, supaya tahap yang terganggu bisa dikenali.
"""
import csv
import ctypes
import json
import subprocess
import sys
import threading
import time
from ctypes import wintypes
from pathlib import Path

import pymysql

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from konfigurasi import env  # noqa: E402

DI_SINI = Path(__file__).resolve().parent
CPU_MYSQL, CPU_BACKEND, CPU_JMETER = 0b1100, 0b11110000, 0xFFF00
k32 = ctypes.WinDLL("kernel32", use_last_error=True)
k32.OpenProcess.restype = wintypes.HANDLE
k32.SetProcessAffinityMask.argtypes = [wintypes.HANDLE, ctypes.c_size_t]
k32.SetPriorityClass.argtypes = [wintypes.HANDLE, wintypes.DWORD]
k32.SetProcessInformation.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
k32.GetProcessTimes.argtypes = [wintypes.HANDLE] + [ctypes.POINTER(ctypes.c_uint64)] * 4


class MEM(ctypes.Structure):
    _fields_ = [("cb", wintypes.DWORD), ("pf", wintypes.DWORD)] + [(n, ctypes.c_size_t) for n in
                ("peak", "ws", "a", "b", "c", "d", "pagefile", "e")]


k32.K32GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(MEM), wintypes.DWORD]


def pid_port(port):
    for b in subprocess.run(["netstat", "-ano", "-p", "TCP"], capture_output=True, text=True).stdout.splitlines():
        p = b.split()
        if len(p) == 5 and p[1].endswith(f":{port}") and p[2].endswith(":0"):
            return int(p[4])
    raise SystemExit(f"Tidak ada server di port {port}")


class Proses:
    def __init__(self, pid):
        self.h = k32.OpenProcess(0x1F0FFF, False, pid)

    def batasi(self, mask):
        if not k32.SetProcessAffinityMask(self.h, mask):
            raise ctypes.WinError(ctypes.get_last_error())

    def utamakan(self):
        k32.SetPriorityClass(self.h, 0x80)                       # HIGH_PRIORITY_CLASS
        hemat = (wintypes.DWORD * 3)(1, 1, 0)                    # EXECUTION_SPEED dimatikan
        k32.SetProcessInformation(self.h, 4, hemat, ctypes.sizeof(hemat))

    def cpu(self):
        t = [ctypes.c_uint64() for _ in range(4)]
        k32.GetProcessTimes(self.h, *map(ctypes.byref, t))
        return (t[2].value + t[3].value) / 1e7

    def ram(self):
        m = MEM()
        m.cb = ctypes.sizeof(m)
        k32.K32GetProcessMemoryInfo(self.h, ctypes.byref(m), m.cb)
        return m.ws / 1048576


con = pymysql.connect(host=env("DB_HOST"), port=int(env("DB_PORT")), user="root", password=env("DB_ROOT_PASSWORD"),
                      database="cafe_app", autocommit=True)


def q(s):
    with con.cursor() as c:
        c.execute(s)
        return c.fetchall()


def status():
    return {k: int(v) for k, v in q("""SHOW GLOBAL STATUS WHERE Variable_name IN ('Threads_connected','Threads_running',
        'Max_used_connections','Innodb_row_lock_waits','Slow_queries','Innodb_buffer_pool_reads')""")}


def persentil(a, p):
    a = sorted(a)
    return a[min(len(a) - 1, max(0, int(-(-len(a) * p // 100)) - 1))] if a else None


def ringkas(baris):
    ms = [int(r["elapsed"]) for r in baris]
    lama = (max(int(r["timeStamp"]) + int(r["elapsed"]) for r in baris) - min(int(r["timeStamp"]) for r in baris)) / 1000
    return {"sampel": len(ms), "rata": round(sum(ms) / len(ms), 1), "median": persentil(ms, 50), "p95": persentil(ms, 95),
            "p99": persentil(ms, 99), "maks": max(ms), "throughput": round(len(ms) / lama, 2),
            "error": round(100 * sum(r["success"] != "true" for r in baris) / len(ms), 3)}


def tahap(jm, hasil, nama, n, durasi, mysql, backend):
    laporan, tulis = max(1, round(n * .2)), max(1, round(n * .1))
    baca = n - laporan - tulis
    jtl, html = hasil / f"{nama}_{n}.jtl", hasil / f"{nama}_{n}_html"
    uji = ",".join(b.strip() for b in open(DI_SINI / "data/menu_uji.csv"))
    q("FLUSH STATUS")                                   # Max_used_connections dihitung ulang per tahap
    s0, id0 = status(), q("SELECT MAX(id_transaksi) FROM transaksi")[0][0]
    stok0 = q(f"SELECT SUM(stok) FROM menu WHERE id_menu IN ({uji})")[0][0]
    perintah = ["java", "-Xms256m", "-Xmx640m", "-jar", str(jm / "bin/ApacheJMeter.jar"), "-n", "-t", str(DI_SINI / "rencana.jmx"),
                f"-Jbaca={baca}", f"-Jlaporan={laporan}", f"-Jtulis={tulis}", f"-Jdurasi={durasi}",
                "-Jjmeter.reportgenerator.overall_granularity=5000", "-Jsummariser.ignore_transaction_controller_sample_result=false",
                "-j", str(hasil / "jmeter.log"), "-l", str(jtl), "-e", "-o", str(html), "-f"]
    cuplik, berhenti = [], threading.Event()

    def pantau():
        t0, c0, b0 = time.perf_counter(), mysql.cpu(), backend.cpu()
        awal = t0
        while not berhenti.wait(2):
            t, c, b, s = time.perf_counter(), mysql.cpu(), backend.cpu(), status()
            cuplik.append({"detik": round(t - awal, 1), "cpu_mysql": round(100 * (c - c0) / (t - t0), 1),
                           "cpu_backend": round(100 * (b - b0) / (t - t0), 1), "ram_mysql": round(mysql.ram()), "ram_backend": round(backend.ram()),
                           "terhubung": s["Threads_connected"], "berjalan": s["Threads_running"]})
            t0, c0, b0 = t, c, b

    print(f"\n### {nama} {n} pengguna: baca {baca}, laporan {laporan}, tulis {tulis}, {durasi} detik  [{time.strftime('%H:%M:%S')}]", flush=True)
    inti = [f"\\Processor Information(0,{i})\\% Processor {k}" for i in (2, 3) for k in ("Time", "Performance")]
    csv_inti = hasil / f"{nama}_{n}_inti.csv"
    csv_inti.unlink(missing_ok=True)
    tp = subprocess.Popen(["typeperf", *inti, "-si", "5", "-f", "CSV", "-o", str(csv_inti), "-y"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    th = threading.Thread(target=pantau)
    th.start()
    p = subprocess.Popen(perintah, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    Proses(p.pid).batasi(CPU_JMETER)
    for b in p.stdout:
        if b.startswith("summary =") or "rror" in b[:12]:
            print(b.rstrip(), flush=True)
    kode = p.wait()
    berhenti.set()
    tp.terminate()
    th.join()
    if kode:
        raise SystemExit(f"JMeter gagal, kode {kode}")

    s1 = status()
    with open(jtl, encoding="utf-8") as f:
        # Transaksi yang baru dibuka saat waktu uji habis tidak berisi request (kode kosong): bukan sampel
        semua = [r for r in csv.DictReader(f) if r["responseCode"]]
    per = {}
    for r in semua:
        per.setdefault(r["label"], []).append(r)
    utama = [r for r in semua if not r["label"].startswith(("GET ", "POST "))]   # satu baris per transaksi
    ok = len([r for r in per["POST /api/checkout"] if r["success"] == "true"])
    baru = q(f"SELECT COUNT(*), COALESCE(SUM(total_harga),0) FROM transaksi WHERE id_transaksi > {id0}")[0]
    det = q(f"SELECT COALESCE(SUM(jumlah),0), COALESCE(SUM(jumlah*harga_satuan),0) FROM detail_transaksi WHERE id_transaksi > {id0}")[0]
    turun = stok0 - q(f"SELECT SUM(stok) FROM menu WHERE id_menu IN ({uji})")[0][0]
    puncak = lambda k: max(c[k] for c in cuplik)
    ukur = []
    for b in list(csv.reader(open(csv_inti)))[2:]:
        try:
            ukur.append([float(x) for x in b[1:5]])
        except ValueError:
            pass
    ukur = ukur[4:max(5, durasi // 5)]
    tengah = [c for c in cuplik if 25 <= c["detik"] <= durasi]
    h = {"pengguna": n, "baca": baca, "laporan": laporan, "tulis": tulis, "durasi": durasi, "TOTAL": ringkas(utama),
         "transaksi": {k: ringkas(v) for k, v in per.items()},
         "mysql": {"terhubung_awal": s0["Threads_connected"], "terhubung_puncak": puncak("terhubung"), "berjalan_puncak": puncak("berjalan"),
                   "max_used": s1["Max_used_connections"], "lock_waits": s1["Innodb_row_lock_waits"] - s0["Innodb_row_lock_waits"],
                   "slow": s1["Slow_queries"] - s0["Slow_queries"], "cpu_rata": round(sum(c["cpu_mysql"] for c in tengah) / max(1, len(tengah)), 1),
                   "cpu_puncak": puncak("cpu_mysql"), "ram_puncak": puncak("ram_mysql"),
                   "cpu_backend_rata": round(sum(c["cpu_backend"] for c in tengah) / max(1, len(tengah)), 1), "ram_backend": puncak("ram_backend")},
         "konsistensi": {"checkout_sukses": ok, "transaksi_baru": baru[0], "total_transaksi": int(baru[1]), "total_detail": int(det[1]),
                         "item_terjual": int(det[0]), "stok_berkurang": int(turun), "stok_negatif": q("SELECT COUNT(*) FROM menu WHERE stok < 0")[0][0]},
         "cuplikan": cuplik}
    pakai = sum(u[0] + u[2] for u in ukur) / len(ukur)
    h["gangguan"] = {"core_mysql_terpakai": round(pakai, 1), "oleh_program_lain": round(pakai - h["mysql"]["cpu_rata"], 1),
                     "kecepatan_cpu_rata": round(sum(u[1] + u[3] for u in ukur) / 2 / len(ukur)), "kecepatan_cpu_min": round(min(min(u[1], u[3]) for u in ukur))}
    (hasil / f"{nama}_{n}.json").write_text(json.dumps(h, indent=1), encoding="utf-8")
    for k, v in [("TOTAL", h["TOTAL"]), *sorted(h["transaksi"].items())]:
        print(f"  {k:<18} n={v['sampel']:<6} median={v['median']:<6} p95={v['p95']:<6} p99={v['p99']:<6} tps={v['throughput']:<7} error={v['error']}%")
    print("  mysql", h["mysql"])
    print("  gangguan", h["gangguan"])
    print("  konsistensi", h["konsistensi"], flush=True)


if __name__ == "__main__":
    jm, hasil, nama, durasi = Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve(), sys.argv[3], int(sys.argv[4])
    hasil.mkdir(parents=True, exist_ok=True)
    mysql, backend = Proses(pid_port(env("DB_PORT"))), Proses(pid_port(8080))
    mysql.batasi(CPU_MYSQL)
    backend.batasi(CPU_BACKEND)
    mysql.utamakan()
    backend.utamakan()
    for i, n in enumerate(map(int, sys.argv[5:])):
        if i:
            time.sleep(15)
        tahap(jm, hasil, nama, n, durasi, mysql, backend)
