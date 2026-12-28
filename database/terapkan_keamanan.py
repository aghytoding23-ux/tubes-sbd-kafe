"""Menjalankan keamanan.sql sebagai root; ${NAMA} diganti nilai dari .env."""
import re
import sys
from pathlib import Path

import pymysql

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from konfigurasi import env  # noqa: E402

sql = (Path(__file__).parent / "keamanan.sql").read_text(encoding="utf-8")
sql = re.sub(r"--[^\n]*", "", sql)
con = pymysql.connect(host=env("DB_HOST"), port=int(env("DB_PORT")), user="root",
                      password=env("DB_ROOT_PASSWORD"), autocommit=True)
n = 0
with con.cursor() as cur:
    # Akun dengan nama sama milik proyek lain (mis. klinik_sehat) tidak boleh ikut terhapus
    akun = [env("AWALAN_AKUN", "") + a for a in ("budi", "sinta", "maya", "app_cafe", "backup_cafe")]
    cur.execute("""SELECT DISTINCT user FROM (
                       SELECT TO_USER AS user FROM mysql.role_edges WHERE FROM_USER NOT IN ('r_admin', 'r_kasir', 'r_manajer')
                       UNION SELECT User FROM mysql.db WHERE Db <> 'cafe_app'
                       UNION SELECT User FROM mysql.tables_priv WHERE Db <> 'cafe_app') x WHERE user IN %s""", (akun,))
    bentrok = [r[0] for r in cur.fetchall()]
    if bentrok:
        sys.exit(f"Dibatalkan: akun {', '.join(bentrok)} sudah dipakai proyek lain. Isi AWALAN_AKUN=kafe_ dan DB_USER=kafe_app_cafe di .env.")
    for perintah in filter(str.strip, sql.split(";")):
        cur.execute(re.sub(r"\$\{(\w+)\}", lambda m: env(m[1], "" if m[1] == "AWALAN_AKUN" else None).replace("'", "''"), perintah))
        n += 1
print(f"{n} perintah keamanan.sql berhasil dijalankan")
