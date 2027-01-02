<#
.SYNOPSIS
Configure password-free loopback PostgreSQL environment variables for MechDex.
.DESCRIPTION
Dot-source after provisioning an isolated PostgreSQL 16 role, database, and
private libpq PGPASSFILE outside the repository. Never commit credentials.
#>
param(
    [switch]$Demo,
    [int]$Port = 5432,
    [string]$DbName = '',
    [string]$User = ''
)

if (!$env:PGPASSFILE -or !(Test-Path -LiteralPath $env:PGPASSFILE -PathType Leaf)) {
    throw 'Set $env:PGPASSFILE to an existing private libpq passfile outside the repository first.'
}
if ($Port -lt 1024 -or $Port -gt 65535) {
    throw "Invalid PostgreSQL port: $Port"
}

$env:MECHDEX_TEST_URL = $null
$env:MECHDEX_UPGRADE_URL = $null

if ($Demo) {
    $resolvedDb = if ($DbName) { $DbName } else { 'mechdex_demo' }
    $resolvedUser = if ($User) { $User } else { 'mechdex_demo' }
    if (!$resolvedDb.EndsWith('_demo')) {
        throw "Demo database name '$resolvedDb' must end with _demo."
    }
    $env:MECHDEX_MODE = 'demo'
    $env:DATABASE_URL = $null
    $env:MECHDEX_DEMO_URL = "host=127.0.0.1 port=$Port dbname=$resolvedDb user=$resolvedUser"
} else {
    $resolvedDb = if ($DbName) { $DbName } else { 'mechdex_dev' }
    $resolvedUser = if ($User) { $User } else { 'mechdex_dev' }
    $env:MECHDEX_MODE = 'protected'
    $env:MECHDEX_DEMO_URL = $null
    $env:DATABASE_URL = "host=127.0.0.1 port=$Port dbname=$resolvedDb user=$resolvedUser"
}
