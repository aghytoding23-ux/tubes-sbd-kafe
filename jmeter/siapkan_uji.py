"""Menyusun jmeter/rencana.jmx dan data uji CSV dari database."""
import csv, random, sys
from pathlib import Path
from xml.sax.saxutils import escape
import pymysql
proyek = Path(sys.argv[1]); sys.path.insert(0, str(proyek / "backend"))
from konfigurasi import env

S = lambda n, v: f'<stringProp name="{n}">{escape(str(v))}</stringProp>'
B = lambda n, v: f'<boolProp name="{n}">{str(v).lower()}</boolProp>'
def el(tag, gui, nama, isi="", anak=""):
    return f'<{tag} guiclass="{gui}" testclass="{tag}" testname="{escape(nama)}" enabled="true">{isi}</{tag}>\n<hashTree>{anak}</hashTree>\n'
def header(nama, pasangan):
    return el("HeaderManager", "HeaderPanel", nama, '<collectionProp name="HeaderManager.headers">' + "".join(
        f'<elementProp name="" elementType="Header">{S("Header.name", a)}{S("Header.value", b)}</elementProp>' for a, b in pasangan) + "</collectionProp>")
def data_csv(nama, berkas, var):
    return el("CSVDataSet", "TestBeanGUI", nama, S("filename", berkas) + S("fileEncoding", "UTF-8") + S("variableNames", var) + S("delimiter", ",")
              + B("ignoreFirstLine", False) + B("quotedData", False) + B("recycle", True) + B("stopThread", False) + S("shareMode", "shareMode.all"))
def kode(k):
    return el("ResponseAssertion", "AssertionGui", f"Kode respons {k}", f'<collectionProp name="Asserion.test_strings">{S("1", k)}</collectionProp>'
              + S("Assertion.custom_message", "") + S("Assertion.test_field", "Assertion.response_code") + B("Assertion.assume_success", False) + '<intProp name="Assertion.test_type">8</intProp>')
def ada(p):
    return el("JSONPathAssertion", "JSONPathAssertionGui", f"JSON memuat {p}", S("JSON_PATH", p) + S("EXPECTED_VALUE", "") + B("JSONVALIDATION", False) + B("EXPECT_NULL", False) + B("INVERT", False) + B("ISREGEX", False))
def http(nama, metode, jalur, param=(), badan=None, anak=""):
    if badan is not None:
        arg = f'<elementProp name="" elementType="HTTPArgument">{B("HTTPArgument.always_encode", False)}{S("Argument.value", badan)}{S("Argument.metadata", "=")}</elementProp>'
    else:
        arg = "".join(f'<elementProp name="{a}" elementType="HTTPArgument">{B("HTTPArgument.always_encode", True)}{S("Argument.name", a)}{S("Argument.value", v)}{S("Argument.metadata", "=")}{B("HTTPArgument.use_equals", True)}</elementProp>' for a, v in param)
    isi = (B("HTTPSampler.postBodyRaw", badan is not None) + f'<elementProp name="HTTPsampler.Arguments" elementType="Arguments"><collectionProp name="Arguments.arguments">{arg}</collectionProp></elementProp>'
           + S("HTTPSampler.path", jalur) + S("HTTPSampler.method", metode) + B("HTTPSampler.follow_redirects", True) + B("HTTPSampler.use_keepalive", True))
    return el("HTTPSamplerProxy", "HttpTestSampleGui", nama, isi, anak)
def tc(nama, anak):
    return el("TransactionController", "TransactionControllerGui", nama, B("TransactionController.includeTimers", False) + B("TransactionController.parent", True), anak)
def grup(nama, prop, bawaan, users, anak):
    isi = (S("ThreadGroup.num_threads", f"${{__P({prop},{bawaan})}}") + S("ThreadGroup.ramp_time", "${__P(rampup,20)}") + B("ThreadGroup.scheduler", True)
           + S("ThreadGroup.duration", "${__P(durasi,140)}") + S("ThreadGroup.delay", "0") + B("ThreadGroup.same_user_on_next_iteration", True) + S("ThreadGroup.on_sample_error", "continue")
           + f'<elementProp name="ThreadGroup.main_controller" elementType="LoopController" guiclass="LoopControlPanel" testclass="LoopController" testname="Loop Controller">{B("LoopController.continue_forever", False)}<intProp name="LoopController.loops">-1</intProp></elementProp>')
    login = http("POST /api/login", "POST", "/api/login", badan='{"username":"${username}","sandi":"${sandi}"}', anak=kode(200) + ada("$.token")
                 + el("JSONPostProcessor", "JSONPostProcessorGui", "Ambil token", S("JSONPostProcessor.referenceNames", "token") + S("JSONPostProcessor.jsonPathExprs", "$.token") + S("JSONPostProcessor.match_numbers", "1") + S("JSONPostProcessor.defaultValues", "TOKEN_GAGAL")))
    timer = el("UniformRandomTimer", "UniformRandomTimerGui", "Think time 1-3 detik", S("ConstantTimer.delay", "1000") + S("RandomTimer.range", "2000"))
    return el("ThreadGroup", "ThreadGroupGui", nama, isi, data_csv("Akun uji", users, "username,sandi")
              + el("OnceOnlyController", "OnceOnlyControllerGui", "Login sekali per pengguna", "", tc("Login", login))
              + header("Token login", [("Authorization", "Bearer ${token}")]) + timer + anak)

cari = "kode,status,tipe,dari,sampai"
jmx = ('<?xml version="1.0" encoding="UTF-8"?>\n<jmeterTestPlan version="1.2" properties="5.0" jmeter="5.6.3">\n<hashTree>\n'
  + el("TestPlan", "TestPlanGui", "Rencana Uji Kafe App", B("TestPlan.functional_mode", False) + B("TestPlan.serialize_threadgroups", False)
       + '<elementProp name="TestPlan.user_defined_variables" elementType="Arguments" guiclass="ArgumentsPanel" testclass="Arguments" testname="User Defined Variables"><collectionProp name="Arguments.arguments"/></elementProp>',
    el("ConfigTestElement", "HttpDefaultsGui", "HTTP Request Defaults", '<elementProp name="HTTPsampler.Arguments" elementType="Arguments" guiclass="HTTPArgumentsPanel" testclass="Arguments"><collectionProp name="Arguments.arguments"/></elementProp>'
       + S("HTTPSampler.domain", "${__P(host,127.0.0.1)}") + S("HTTPSampler.port", "${__P(port,8080)}") + S("HTTPSampler.protocol", "http") + S("HTTPSampler.connect_timeout", "10000") + S("HTTPSampler.response_timeout", "60000"))
    + header("Header JSON", [("Content-Type", "application/json")])
    + grup("Baca", "baca", 7, "data/users_kasir.csv", data_csv("Kata kunci pencarian", "data/cari.csv", cari)
        + tc("Cari per Pelanggan", http("GET /api/transaksi?q", "GET", "/api/transaksi", [("q", "${kode}"), ("page", "${__Random(1,3)}")], anak=kode(200) + ada("$.data")))
        + tc("Filter Transaksi", http("GET /api/transaksi?filter", "GET", "/api/transaksi", [("status", "${status}"), ("tipe", "${tipe}"), ("dari", "${dari}"), ("sampai", "${sampai}"), ("page", "${__Random(1,20)}")], anak=kode(200) + ada("$.data"))))
    + grup("Laporan", "laporan", 2, "data/users_manajer.csv",
        tc("Laporan Bulanan", http("GET /api/laporan/bulanan", "GET", "/api/laporan/bulanan", [("tahun", "${__Random(2025,2026)}")], anak=kode(200) + ada("$.data[0].omzet"))))
    + grup("Tulis", "tulis", 1, "data/users_kasir.csv", data_csv("Isi pesanan", "data/beli.csv", "kode,tipe,menu1,menu2")
        + tc("Checkout", http("POST /api/checkout", "POST", "/api/checkout", badan='{"kode_pelanggan":"${kode}","metode_bayar":"QRIS","tipe_order":"${tipe}","item":[{"id_menu":${menu1},"jumlah":1},{"id_menu":${menu2},"jumlah":2}]}', anak=kode(201) + ada("$.id_transaksi")))))
  + "</hashTree>\n</jmeterTestPlan>\n")
(proyek / "jmeter/rencana.jmx").write_text(jmx, encoding="utf-8")

con = pymysql.connect(host=env("DB_HOST"), port=int(env("DB_PORT")), user="root", password=env("DB_ROOT_PASSWORD"), database="cafe_app", autocommit=True)
cur = con.cursor(); random.seed(7); D = proyek / "jmeter/data"
def simpan(n, baris):
    with open(D / n, "w", newline="") as f: csv.writer(f, lineterminator="\n").writerows(baris)
def q(s, *p): cur.execute(s, p); return cur.fetchall()
for r in ("kasir", "manajer"):
    simpan(f"users_{r}.csv", [(u[0], env("SANDI_UJI")) for u in q("SELECT username FROM pengguna WHERE role=%s ORDER BY RAND(7)", r)])
ids = random.sample(range(1, 1_000_001), 5000)
baris = q("SELECT kode_pelanggan, status, tipe_order, DATE(tanggal), LEAST(DATE(tanggal)+INTERVAL 30 DAY,'2026-12-27') FROM transaksi WHERE id_transaksi IN %s", ids)
simpan("cari.csv", random.sample(baris, len(baris)))
uji = [r[0] for r in q("SELECT id_menu FROM menu ORDER BY RAND(7) LIMIT 200")]
q("UPDATE menu SET stok = 100000 WHERE id_menu IN %s", uji)
kodes = [r[0] for r in baris]
simpan("beli.csv", [(random.choice(kodes), random.choice(["Dine-in", "Takeaway", "Delivery"]), *random.sample(uji, 2)) for _ in range(5000)])
simpan("menu_uji.csv", [(i,) for i in uji])
print("jmx dan data uji siap:", {p.name: sum(1 for _ in open(p)) for p in D.glob("*.csv")})
