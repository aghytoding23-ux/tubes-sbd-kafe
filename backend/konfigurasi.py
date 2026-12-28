"""Membaca konfigurasi dari environment variable, lalu dari file .env (tidak di-commit)."""
import os
from pathlib import Path

_BERKAS = Path(__file__).resolve().parents[1] / ".env"
_ISI = {}
if _BERKAS.exists():
    for baris in _BERKAS.read_text(encoding="utf-8").splitlines():
        if "=" in baris and not baris.lstrip().startswith("#"):
            k, v = baris.split("=", 1)
            _ISI[k.strip()] = v.strip()


def env(nama, bawaan=None):
    nilai = os.environ.get(nama, _ISI.get(nama, bawaan))
    if nilai is None:
        raise RuntimeError(f"Variabel {nama} belum diisi. Salin .env.example menjadi .env lalu lengkapi.")
    return nilai
