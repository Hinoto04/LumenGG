# 연출 편집기(Fx Studio)를 연다. 설명: docs/PLAY_FX_STUDIO.md
#
# 대전 클라이언트(play/)의 Vite 개발 서버를 띄우고 픽스처 대전 판 위의 편집기를 브라우저로 연다.
# 우리 서버나 DB에는 접속하지 않는다. 대전 판은 play/fixtures/(픽스처)를 쓴다.
# 픽스처가 없으면 scripts/export-play-fixtures.ps1로 먼저 만든다(DB를 읽기만 한다).
param(
    [int]$Port = 5178,
    [int]$Step = 20,
    [switch]$NoBrowser
)

$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
$play = Join-Path $root 'play'

if (-not (Get-ChildItem -Path (Join-Path $play 'fixtures') -Filter 'step-*.json' -ErrorAction SilentlyContinue)) {
    Write-Warning 'play/fixtures/에 픽스처가 없습니다. 먼저 .\scripts\export-play-fixtures.ps1 을 실행하세요.'
    exit 1
}
if (-not (Test-Path -LiteralPath (Join-Path $play 'node_modules'))) {
    Push-Location $play
    try { npm install } finally { Pop-Location }
}

$url = "http://localhost:$Port/?fixtures&studio#step=$Step&role=p1"
Write-Host "연출 편집기: $url  (끝내려면 Ctrl+C)"
if (-not $NoBrowser) {
    # 서버가 뜰 시간을 조금 두고 연다
    Start-Job -ScriptBlock { param($u) Start-Sleep -Seconds 3; Start-Process $u } -ArgumentList $url | Out-Null
}
Push-Location $play
try {
    & node node_modules/vite/bin/vite.js --port $Port --strictPort
} finally {
    Pop-Location
}
