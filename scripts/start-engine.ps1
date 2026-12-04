# Downloads the pinned CPU runtime and model files on first use.
$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
$runtime = Join-Path $root '.runtime'
$manifest = Get-Content (Join-Path $PSScriptRoot 'runtime.json') -Raw | ConvertFrom-Json
foreach ($asset in $manifest) {
    $directory = Join-Path $runtime $asset.folder
    New-Item -ItemType Directory -Force -Path $directory | Out-Null
    $target = Join-Path $directory $asset.name
    if ((Test-Path -LiteralPath $target) -and (Get-FileHash -LiteralPath $target).Hash -eq $asset.sha256) {
        continue
    }
    Write-Host "Downloading $($asset.name)"
    $part = "$target.part"
    curl.exe --fail --location --retry 3 --continue-at - --output $part $asset.url
    if ($LASTEXITCODE) { throw "Download failed. Rerun this script to resume $($asset.name)." }
    if ((Get-FileHash -LiteralPath $part).Hash -ne $asset.sha256) {
        Remove-Item -LiteralPath $part
        throw "Checksum mismatch for $($asset.name). Check the pinned runtime version."
    }
    Move-Item -LiteralPath $part -Destination $target -Force
}
$writerDir = Join-Path $runtime 'writer'
$writerBin = Join-Path $writerDir 'b12973'
if (!(Get-ChildItem -Path $writerBin -Filter 'llama-server.exe' -Recurse -ErrorAction SilentlyContinue)) {
    Expand-Archive -LiteralPath (Join-Path $writerDir 'llama-b12973-bin-win-cpu-x64.zip') -DestinationPath $writerBin -Force
}
$binary = Get-ChildItem -Path $writerBin -Filter 'llama-server.exe' -Recurse | Select-Object -First 1
$writer = Start-Process -FilePath $binary.FullName -WorkingDirectory $writerDir -WindowStyle Hidden -PassThru -ArgumentList @(
    '-m', 'qwen2.5-1.5b-instruct-q4_k_m.gguf', '--host', '127.0.0.1', '--port', '8086',
    '--ctx-size', '2048', '--parallel', '1', '--threads', '4', '--alias', 'songcraft-lyricist'
) -RedirectStandardError (Join-Path $writerDir 'writer.log')
try {
    & (Join-Path $runtime 'cpu/ace-server.exe') --device CPU --host 127.0.0.1 --port 8085 --models (Join-Path $runtime 'models') --max-seq 4096 --max-batch 1 --vae-chunk 128 --vae-overlap 16
} finally {
    if (!$writer.HasExited) { $writer.Kill() }
}
