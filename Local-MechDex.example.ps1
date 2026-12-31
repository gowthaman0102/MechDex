# Dot-source after provisioning the isolated role, database and private passfile.
if (!$env:PGPASSFILE -or !(Test-Path -LiteralPath $env:PGPASSFILE)) { throw 'Choose your private libpq file first' }
$env:MECHDEX_MODE='protected'
$env:DATABASE_URL='host=127.0.0.1 port=5432 dbname=mechdex_dev user=mechdex_dev'
$env:MECHDEX_DEMO_URL=$null
$env:MECHDEX_UPGRADE_URL=$null
$env:MECHDEX_TEST_URL=$null
