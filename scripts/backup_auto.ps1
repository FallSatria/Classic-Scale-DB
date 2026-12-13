<#
.SYNOPSIS
    Skrip otomasi Full Backup terjadwal MySQL untuk database classicmodels_sbd dengan rotasi 7 hari.
.DESCRIPTION
    Menjalankan mysqldump konsisten (InnoDB hot backup) ke folder backups/ dengan nama bertanggal,
    lalu menghapus file backup lama yang melebihi batas retensi (default 7 hari).
#>

[CmdletBinding()]
param(
    [string]$DbHost = "127.0.0.1",
    [int]$DbPort = 3306,
    [string]$DbName = "classicmodels_sbd",
    [string]$DbUser = "root",
    [string]$DbPass = "",
    [int]$RetentionDays = 7,
    [string]$BackupDir = ""
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$ProjectRoot = Split-Path -Parent $PSScriptRoot
if ([string]::IsNullOrWhiteSpace($BackupDir)) {
    $BackupDir = Join-Path $ProjectRoot "backups"
}

function Import-DotEnvValue {
    param(
        [string]$EnvFilePath,
        [string[]]$Keys
    )
    if (-not (Test-Path -LiteralPath $EnvFilePath)) {
        return $null
    }
    $lines = Get-Content -LiteralPath $EnvFilePath -Encoding UTF8
    foreach ($key in $Keys) {
        foreach ($line in $lines) {
            $trimmed = $line.Trim()
            if (-not $trimmed -or $trimmed.StartsWith("#")) { continue }
            if ($trimmed -match "^$([regex]::Escape($key))\s*=\s*(.*)$") {
                return $Matches[1].Trim().Trim('"').Trim("'")
            }
        }
    }
    return $null
}

function Find-MySqlDump {
    # 1. Cek dari PATH sistem terlebih dahulu
    $cmd = Get-Command "mysqldump.exe" -ErrorAction SilentlyContinue
    if ($cmd) {
        return $cmd.Source
    }

    # 2. Cari di lokasi instalasi Laragon atau MySQL lokal
    $patterns = @(
        "C:\laragon\bin\mysql\*\bin\mysqldump.exe",
        "D:\laragon\bin\mysql\*\bin\mysqldump.exe",
        "D:\mysql-*\*\bin\mysqldump.exe",
        "D:\mysql-*\bin\mysqldump.exe",
        "C:\Program Files\MySQL\*\bin\mysqldump.exe"
    )
    foreach ($pattern in $patterns) {
        $found = Get-ChildItem -Path $pattern -ErrorAction SilentlyContinue |
            Sort-Object FullName -Descending |
            Select-Object -First 1
        if ($found) {
            return $found.FullName
        }
    }

    throw "mysqldump.exe tidak ditemukan. Tambahkan folder bin MySQL ke PATH atau periksa instalasi Laragon."
}

# Muat password dari parameter, environment, .env, atau default lokal
$envFile = Join-Path $ProjectRoot ".env"
if ([string]::IsNullOrWhiteSpace($DbPass)) {
    if (-not [string]::IsNullOrWhiteSpace($env:DB_ROOT_PASS)) {
        $DbPass = $env:DB_ROOT_PASS
    } elseif (-not [string]::IsNullOrWhiteSpace($env:DB_PASS)) {
        $DbPass = $env:DB_PASS
    } else {
        $fromEnv = Import-DotEnvValue -EnvFilePath $envFile -Keys @("DB_ROOT_PASS", "DB_PASS")
        $DbPass = if ($fromEnv) { $fromEnv } else { "root" }
    }
}

# Pastikan folder backups/ tersedia
if (-not (Test-Path -LiteralPath $BackupDir)) {
    New-Item -ItemType Directory -Path $BackupDir -Force | Out-Null
}

$mysqldumpExe = Find-MySqlDump
$timestamp = Get-Date -Format "yyyyMMdd_HHmmss"
$backupFile = Join-Path $BackupDir ("{0}_full_{1}.sql" -f $DbName, $timestamp)

Write-Host "========================================================================"
Write-Host "[BACKUP AUTO] Mulai Full Backup database '$DbName'"
Write-Host "  Waktu       : $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')"
Write-Host "  mysqldump   : $mysqldumpExe"
Write-Host "  Target file : $backupFile"
Write-Host "========================================================================"

$dumpArgs = @(
    "--host=$DbHost",
    "--port=$DbPort",
    "--user=$DbUser",
    "--single-transaction",
    "--routines",
    "--triggers",
    "--source-data=2",
    "--set-gtid-purged=OFF",
    "--default-character-set=utf8mb4",
    "--result-file=$backupFile",
    $DbName
)

$prevMysqlPwd = $env:MYSQL_PWD
$stopwatch = [System.Diagnostics.Stopwatch]::StartNew()

try {
    $env:MYSQL_PWD = $DbPass
    & $mysqldumpExe @dumpArgs
    $exitCode = $LASTEXITCODE
    $stopwatch.Stop()

    if ($exitCode -ne 0) {
        if (Test-Path -LiteralPath $backupFile) {
            Remove-Item -LiteralPath $backupFile -Force -ErrorAction SilentlyContinue
        }
        throw "mysqldump gagal dengan exit code $exitCode."
    }
}
finally {
    if ($null -eq $prevMysqlPwd) {
        Remove-Item Env:MYSQL_PWD -ErrorAction SilentlyContinue
    } else {
        $env:MYSQL_PWD = $prevMysqlPwd
    }
}

$fileInfo = Get-Item -LiteralPath $backupFile
$sizeMB = [Math]::Round($fileInfo.Length / 1MB, 2)
$elapsedSec = [Math]::Round($stopwatch.Elapsed.TotalSeconds, 2)
Write-Host "[OK] Full backup selesai dalam $elapsedSec detik ($sizeMB MB)."

# Rotasi otomatis: hapus file backup bertanggal yang lebih lama dari $RetentionDays hari
$cutoffDate = (Get-Date).AddDays(-$RetentionDays)
$oldBackups = Get-ChildItem -LiteralPath $BackupDir -Filter ("{0}_full_*.sql" -f $DbName) -File |
    Where-Object { $_.LastWriteTime -lt $cutoffDate }

$deletedCount = 0
foreach ($oldFile in $oldBackups) {
    Remove-Item -LiteralPath $oldFile.FullName -Force
    Write-Host "[ROTASI] Dihapus (> $RetentionDays hari): $($oldFile.Name)"
    $deletedCount++
}

Write-Host "[OK] Rotasi selesai: $deletedCount file lama dihapus (batas retensi $RetentionDays hari)."
