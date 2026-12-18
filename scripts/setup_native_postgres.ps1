$ErrorActionPreference = "Stop"

$pgBin = @(
    "C:\Program Files\PostgreSQL\16\bin",
    "C:\Program Files\PostgreSQL\17\bin",
    "C:\Program Files\PostgreSQL\18\bin"
) | Where-Object { Test-Path $_ } | Select-Object -First 1

if (-not $pgBin) {
    throw "PostgreSQL bin directory not found. Install PostgreSQL 16+ and rerun this script."
}

$env:Path = "$pgBin;$env:Path"
$password = Read-Host -Prompt "Enter password for the local PostgreSQL ielts role" -AsSecureString
$plainPassword = [Runtime.InteropServices.Marshal]::PtrToStringBSTR(
    [Runtime.InteropServices.Marshal]::SecureStringToBSTR($password)
)
$sqlPassword = $plainPassword.Replace("'", "''")

psql -U postgres -h localhost -d postgres -v ON_ERROR_STOP=1 `
    -c "DO `$`$ BEGIN IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'ielts') THEN CREATE ROLE ielts LOGIN PASSWORD '$sqlPassword'; ELSE ALTER ROLE ielts WITH LOGIN PASSWORD '$sqlPassword'; END IF; END `$`$;"

psql -U postgres -h localhost -d postgres -v ON_ERROR_STOP=1 `
    -c "SELECT 'CREATE DATABASE ielts OWNER ielts' WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = 'ielts')\gexec"

Write-Host "Native PostgreSQL ielts database/role setup complete."
Write-Host "Set DATABASE_URL=postgresql+asyncpg://ielts:<password>@localhost:5432/ielts in .env."
