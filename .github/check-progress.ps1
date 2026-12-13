param([Parameter(Mandatory)][string]$Executable)
$ErrorActionPreference = 'Stop'
$env:WIFI_TEST_CLIENT = (Resolve-Path -LiteralPath $Executable).Path
$api = Join-Path $env:RUNNER_TEMP 'progress-api'
$revision = '30cbb88c3bec3c5be6ed2ab42c1e08cf503f3904'
git init --quiet $api
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
git -C $api fetch --quiet --depth=1 https://github.com/securecodelabs/wifi-recovery-api-public.git $revision
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
git -C $api checkout --quiet --detach $revision
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
cargo +1.93.0 test --locked --manifest-path "$api/Cargo.toml" --lib app::client_progress::client_reads_stored_progress -- --ignored --exact
exit $LASTEXITCODE
