# Backup cafe_app ke tiga folder salinan (simulasi aturan 3-2-1), dengan rotasi.
#   .\backup.ps1 -Mode Full    -> mysqldump penuh
#   .\backup.ps1 -Mode Binlog  -> salin binary log (perubahan sejak full backup)
param(
    [ValidateSet('Full', 'Binlog')][string]$Mode = 'Full',
    [string]$Tujuan = "$HOME\tubes-backup",
    [string]$MysqlBin = 'C:\laragon\bin\mysql\mysql-8.4.3-winx64\bin',
    [int]$SimpanHari = 14
)
$ErrorActionPreference = 'Stop'

# Konfigurasi dari .env proyek
$cfg = @{}
Get-Content (Join-Path $PSScriptRoot '..\..\.env') | Where-Object { $_ -match '^\s*[^#].*=' } |
    ForEach-Object { $k, $v = $_ -split '=', 2; $cfg[$k.Trim()] = $v.Trim() }

$utama, $media, $luar, $binlog = 'salinan1_utama', 'salinan2_media_lain', 'salinan3_offsite', 'binlog' |
    ForEach-Object { (New-Item -ItemType Directory -Force (Join-Path $Tujuan $_)).FullName }

# Kata sandi lewat berkas sementara, supaya tidak terlihat di daftar proses
$opsi = [IO.Path]::GetTempFileName()
"[client]`nhost=$($cfg.DB_HOST)`nport=$($cfg.DB_PORT)`nuser=$($cfg.AWALAN_AKUN)backup_cafe`npassword=`"$($cfg.DB_BACKUP_PASSWORD)`"" |
    Set-Content $opsi -Encoding ascii
$jam = [Diagnostics.Stopwatch]::StartNew()
try {
    if ($Mode -eq 'Full') {
        $berkas = Join-Path $utama ("full_{0}.sql" -f (Get-Date -Format 'yyyy-MM-dd_HHmmss'))
        & "$MysqlBin\mysqldump.exe" "--defaults-extra-file=$opsi" --single-transaction --routines --triggers --events `
            --no-tablespaces --source-data=2 "--result-file=$berkas" $cfg.DB_NAME
        $kode = $LASTEXITCODE
        if ($kode -or (Get-Content $berkas -Tail 1) -notmatch 'Dump completed') {
            Remove-Item $berkas -Confirm:$false -ErrorAction SilentlyContinue   # jangan sampai dianggap backup terbaru oleh rotasi
            throw "Dump gagal atau tidak lengkap, kode $kode"
        }
        "Full backup : {0}  {1:N1} MB  {2:N1} detik" -f (Split-Path $berkas -Leaf), ((Get-Item $berkas).Length / 1MB), $jam.Elapsed.TotalSeconds
        Copy-Item $berkas $media; Copy-Item $berkas $luar
        $hash = $utama, $media, $luar | ForEach-Object { (Get-FileHash (Join-Path $_ (Split-Path $berkas -Leaf))).Hash }
        if (($hash | Select-Object -Unique).Count -ne 1) { throw 'Salinan tidak identik' }
        "3 salinan identik, SHA256 $($hash[0].Substring(0, 16))..."
    }
    else {
        & "$MysqlBin\mysql.exe" "--defaults-extra-file=$opsi" -e 'FLUSH BINARY LOGS'
        if ($LASTEXITCODE) { throw "MySQL tidak bisa dihubungi, kode $LASTEXITCODE" }
        $daftar = & "$MysqlBin\mysql.exe" "--defaults-extra-file=$opsi" -N -e 'SHOW BINARY LOGS' | ForEach-Object { ($_ -split "`t")[0] }
        $tutup = $daftar | Select-Object -SkipLast 1          # berkas terakhir masih ditulis server
        foreach ($b in $tutup) {
            if (Test-Path (Join-Path $binlog $b)) { continue }
            & "$MysqlBin\mysqlbinlog.exe" "--defaults-extra-file=$opsi" --read-from-remote-server --raw "--result-file=$binlog\" $b
            if ($LASTEXITCODE) { throw "mysqlbinlog gagal, kode $LASTEXITCODE" }
            Copy-Item (Join-Path $binlog $b) $luar
            "Binlog      : $b  {0:N1} KB" -f ((Get-Item (Join-Path $binlog $b)).Length / 1KB)
        }
        "Selesai {0:N1} detik" -f $jam.Elapsed.TotalSeconds
    }
    # Rotasi: hapus full backup lewat umur, tetapi selalu sisakan yang terbaru
    foreach ($d in $utama, $media, $luar) {
        Get-ChildItem $d -Filter 'full_*.sql' | Sort-Object LastWriteTime -Descending | Select-Object -Skip 1 |
            Where-Object LastWriteTime -lt (Get-Date).AddDays(-$SimpanHari) | Remove-Item -Confirm:$false
    }
}
finally { Remove-Item $opsi -Confirm:$false }
