$ErrorActionPreference = "Stop"

$pgBin = @(
    "C:\Program Files\PostgreSQL\19\bin",
    "C:\Program Files\PostgreSQL\17\bin",
    "C:\Program Files\PostgreSQL\16\bin"
) | Where-Object { Test-Path $_ } | Select-Object -First 1

if (-not $pgBin) {
    throw "PostgreSQL bin directory not found. Install PostgreSQL 16+ and rerun this script."
}

$env:Path = "$pgBin;$env:Path"
$postgresPassword = Read-Host "Enter the postgres superuser password" -AsSecureString
$postgresPlain = [Runtime.InteropServices.Marshal]::PtrToStringBSTR(
    [Runtime.InteropServices.Marshal]::SecureStringToBSTR($postgresPassword)
)
$env:PGPASSWORD = $postgresPlain

$ieltsPassword = Read-Host "Enter a password for the bot's ielts PostgreSQL role" -AsSecureString
$ieltsPlain = [Runtime.InteropServices.Marshal]::PtrToStringBSTR(
    [Runtime.InteropServices.Marshal]::SecureStringToBSTR($ieltsPassword)
)
$sqlPassword = $ieltsPlain.Replace("'", "''")

psql -h localhost -p 5432 -U postgres -d postgres -v ON_ERROR_STOP=1 -c `
    "DO `$`$ BEGIN IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'ielts') THEN CREATE ROLE ielts LOGIN PASSWORD '$sqlPassword'; ELSE ALTER ROLE ielts WITH LOGIN PASSWORD '$sqlPassword'; END IF; END `$`$;"

$databaseExists = psql -h localhost -p 5432 -U postgres -d postgres -tAc "SELECT 1 FROM pg_database WHERE datname='ielts'"
if ($databaseExists -ne "1") {
    createdb -h localhost -p 5432 -U postgres -O ielts ielts
}

$encodedPassword = [Uri]::EscapeDataString($ieltsPlain)
$databaseUrl = "postgresql+asyncpg://ielts:$encodedPassword@localhost:5432/ielts"
$envPath = ".env"
$lines = Get-Content $envPath
$lines = $lines | ForEach-Object {
    if ($_ -match "^DATABASE_URL=") { "DATABASE_URL=$databaseUrl" } else { $_ }
}
Set-Content -Path $envPath -Value $lines -Encoding UTF8

Remove-Item Env:PGPASSWORD -ErrorAction SilentlyContinue
Write-Host "Native PostgreSQL role/database setup complete and .env updated."
