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
    for perintah in filter(str.strip, sql.split(";")):
        cur.execute(re.sub(r"\$\{(\w+)\}", lambda m: env(m[1]).replace("'", "''"), perintah))
        n += 1
print(f"{n} perintah keamanan.sql berhasil dijalankan")
