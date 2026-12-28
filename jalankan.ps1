# Menjalankan Kafe App. Nyalakan MySQL di Laragon dulu (tombol Start All).
$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
if (-not (Test-Path .env)) { throw 'Berkas .env belum ada. Salin .env.example menjadi .env lalu isi.' }

$py = '.\venv\Scripts\python.exe'
if (-not (Test-Path $py)) {
    $dasar = @('C:\laragon\bin\python\python-3.13\python.exe') + @((Get-Command py, python -ErrorAction SilentlyContinue).Source) |
        Where-Object { $_ -and (Test-Path $_) } | Select-Object -First 1
    if (-not $dasar) { throw 'Python 3.13 tidak ditemukan.' }
    Write-Host 'Menyiapkan Python untuk pertama kali...'
    & $dasar -m venv venv
    & $py -m pip install -q --disable-pip-version-check -r requirements.txt
    if ($LASTEXITCODE) { throw 'Pemasangan paket gagal.' }
}

$port = ((Get-Content .env) -match '^DB_PORT=') -replace '^DB_PORT=', ''
$tcp = New-Object Net.Sockets.TcpClient
try { $tcp.Connect('127.0.0.1', [int]"$port") } catch { throw "MySQL di port $port belum menyala. Buka Laragon lalu klik Start All." } finally { $tcp.Close() }

Write-Host 'Buka http://127.0.0.1:8080   (Ctrl+C untuk berhenti)'
Set-Location backend
& ..\venv\Scripts\python.exe -m uvicorn main:app --host 127.0.0.1 --port 8080 --no-access-log
