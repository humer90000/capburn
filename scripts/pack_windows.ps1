# One installer: portable Python, the worker, ffmpeg, and the page.
# Run from anywhere. Needs cargo, npm, and a network.

$ErrorActionPreference = "Stop"
$proj = Split-Path $PSScriptRoot -Parent
$res = Join-Path $proj "src-tauri\resources"
$cache = Join-Path $proj "build\pack-cache"
New-Item -ItemType Directory -Force -Path $cache, $res | Out-Null

function Get-Json($url) {
    return Invoke-RestMethod -Uri $url -Headers @{ "User-Agent" = "capburn-pack" }
}

if (-not (Test-Path (Join-Path $res "python\python.exe"))) {
    $rel = Get-Json "https://api.github.com/repos/astral-sh/python-build-standalone/releases/latest"
    $asset = $rel.assets | Where-Object { $_.name -like "cpython-3.12*x86_64-pc-windows-msvc-install_only.tar.gz" } | Select-Object -First 1
    if (-not $asset) { throw "no windows python build in the latest release" }
    $tar = Join-Path $cache $asset.name
    if (-not (Test-Path $tar)) {
        Invoke-WebRequest -Uri $asset.browser_download_url -OutFile $tar
    }
    $unpack = Join-Path $cache "python-unpack"
    if (Test-Path $unpack) { Remove-Item $unpack -Recurse -Force }
    New-Item -ItemType Directory -Force -Path $unpack | Out-Null
    tar -xzf $tar -C $unpack
    $py = Get-ChildItem -Path $unpack -Filter python.exe -Recurse | Select-Object -First 1
    if (-not $py) { throw "python.exe was not in the archive" }
    $dest = Join-Path $res "python"
    if (Test-Path $dest) { Remove-Item $dest -Recurse -Force }
    # the archive root is python\
    Copy-Item $py.Directory.FullName $dest -Recurse
    & (Join-Path $dest "python.exe") -m pip install --upgrade pip
    & (Join-Path $dest "python.exe") -m pip install -r (Join-Path $proj "requirements.txt")
}

$ff = Join-Path $res "ffmpeg\ffmpeg.exe"
if (-not (Test-Path $ff)) {
    $zip = Join-Path $cache "ffmpeg-essentials.zip"
    if (-not (Test-Path $zip)) {
        Invoke-WebRequest -Uri "https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip" -OutFile $zip
    }
    $unpack = Join-Path $cache "ffmpeg-unpack"
    if (Test-Path $unpack) { Remove-Item $unpack -Recurse -Force }
    Expand-Archive $zip $unpack
    $exe = Get-ChildItem -Path $unpack -Filter ffmpeg.exe -Recurse | Select-Object -First 1
    $probe = Get-ChildItem -Path $unpack -Filter ffprobe.exe -Recurse | Select-Object -First 1
    $bin = Join-Path $res "ffmpeg"
    New-Item -ItemType Directory -Force -Path $bin | Out-Null
    Copy-Item $exe.FullName (Join-Path $bin "ffmpeg.exe")
    Copy-Item $probe.FullName (Join-Path $bin "ffprobe.exe")
}

$backend = Join-Path $res "backend"
if (Test-Path $backend) { Remove-Item $backend -Recurse -Force }
Copy-Item (Join-Path $proj "backend") $backend -Recurse
Get-ChildItem $backend -Recurse -Directory -Filter "__pycache__" | Remove-Item -Recurse -Force

Push-Location (Join-Path $proj "frontend")
npm run build
Pop-Location
$page = Join-Path $res "page"
if (Test-Path $page) { Remove-Item $page -Recurse -Force }
Copy-Item (Join-Path $proj "frontend\dist") $page -Recurse

$overlay = Join-Path $proj "src-tauri\tauri.windows.conf.json"
$json = @"
{
  "bundle": {
    "resources": {
      "resources/backend/": "backend/",
      "resources/python/": "python/",
      "resources/ffmpeg/": "ffmpeg/",
      "resources/page/": "page/"
    }
  }
}
"@
[System.IO.File]::WriteAllText($overlay, $json)

Push-Location (Join-Path $proj "src-tauri")
npx --yes "@tauri-apps/cli@2" build --bundles nsis
Pop-Location

Write-Output "installer is under src-tauri\target\release\bundle\nsis"
