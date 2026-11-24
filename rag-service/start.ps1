param([int]$Port=8080,[switch]$SkipBuild)
$ErrorActionPreference='Stop'
Set-Location $PSScriptRoot
$config=Join-Path $PSScriptRoot '.env'
if (!(Test-Path -LiteralPath $config)) {
    $adminBytes=New-Object byte[] 32
    $dbBytes=New-Object byte[] 24
    $random=[System.Security.Cryptography.RandomNumberGenerator]::Create()
    try { $random.GetBytes($adminBytes); $random.GetBytes($dbBytes) } finally { $random.Dispose() }
    $adminKey=([BitConverter]::ToString($adminBytes)).Replace('-','').ToLowerInvariant()
    $dbPassword=([BitConverter]::ToString($dbBytes)).Replace('-','').ToLowerInvariant()
    @("RAG_ADMIN_KEY=$adminKey","POSTGRES_PASSWORD=$dbPassword","RAG_PORT=$Port",'RAG_CORS_ORIGINS=http://localhost:5173','RAG_ALLOW_HTTP_MODELS=false','RAG_CREDENTIAL_SILICONFLOW=') | Set-Content -LiteralPath $config -Encoding ascii
    Write-Host 'Generated local .env with random credentials. Keep it private.'
}
if (!(Select-String -LiteralPath $config -Pattern '^RAG_MODEL_MASTER_KEY=.{32,}' -Quiet)) {
    $bytes=New-Object byte[] 32
    $rng=[System.Security.Cryptography.RandomNumberGenerator]::Create()
    try { $rng.GetBytes($bytes) } finally { $rng.Dispose() }
    Add-Content -LiteralPath $config -Encoding ascii -Value ("RAG_MODEL_MASTER_KEY="+[BitConverter]::ToString($bytes).Replace('-',''))
}
$env:RAG_PORT="$Port"
if ($SkipBuild) { & docker compose up -d --wait } else { & docker compose up -d --build --wait }
if ($LASTEXITCODE -ne 0) { throw 'Docker deployment failed; inspect docker compose logs' }
Write-Host "API documentation: http://localhost:$Port/docs"
