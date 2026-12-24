# Sets Friday up on Windows. Safe to run again: it skips whatever is already done.
param(
    [switch]$StartWithWindows,   # also start Friday when you sign in
    [switch]$SkipOllama          # leave out the language model (used by the automatic tests)
)
$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"
Set-Location $PSScriptRoot

function Step($text) { Write-Host "`n$text" -ForegroundColor Cyan }
function Check($what) { if ($LASTEXITCODE -ne 0) { throw "$what failed. Scroll up for the reason, then run setup again." } }
function Refresh-Path { $env:Path = [Environment]::GetEnvironmentVariable("Path", "Machine") + ";" + [Environment]::GetEnvironmentVariable("Path", "User") }

$free = [math]::Round((Get-Item $PSScriptRoot).PSDrive.Free / 1GB)
if ($free -lt 16 -and -not $SkipOllama) { throw "Only $free GB is free on this drive. Friday needs about 14 GB, so free up some space first." }

Step "1 of 5  Python"
function Find-Python {
    foreach ($v in "3.12", "3.13") {
        try { $p = & py "-$v" -c "import sys; print(sys.executable)" 2>$null; if ($LASTEXITCODE -eq 0 -and $p) { return $p } } catch {}
        $p = "$env:LocalAppData\Programs\Python\Python$($v.Replace('.', ''))\python.exe"
        if (Test-Path $p) { return $p }
    }
}
$python = Find-Python
if (-not $python) {
    winget install --id Python.Python.3.12 --exact --scope user --silent --accept-package-agreements --accept-source-agreements
    Refresh-Path
    $python = Find-Python
    if (-not $python) { throw "Python didn't install. Get Python 3.12 from python.org, then run setup again." }
}
Write-Host "Using $python"

Step "2 of 5  Friday's parts (about 700 MB)"
if (-not (Test-Path ".venv\Scripts\python.exe")) { & $python -m venv .venv; Check "Creating the Python environment" }
& .venv\Scripts\python.exe -m pip install --disable-pip-version-check --no-cache-dir -q -r requirements.txt; Check "Installing the parts"

Step "3 of 5  Friday's voice and ears (about 1 GB to download)"
New-Item -ItemType Directory -Force models | Out-Null
$release = "https://github.com/k2-fsa/sherpa-onnx/releases/download"
$speech = @(
    @{ Name = "kokoro-en-v0_19"; Url = "$release/tts-models/kokoro-en-v0_19.tar.bz2"; Hash = "912804855a04745fa77a30be545b3f9a5d15c4d66db00b88cbcd4921df605ac7"; Skip = "none" },
    @{ Name = "sherpa-onnx-whisper-small.en"; Url = "$release/asr-models/sherpa-onnx-whisper-small.en.tar.bz2"; Hash = "0cdba2b8aaab69e04847f3427cc9709574112e67913a1a84b7fec3a8729faa9a"; Skip = "*small.en-*coder.onnx" }
)
foreach ($m in $speech) {
    if (Test-Path "models\$($m.Name)\ready") { continue }
    $file = "models\$($m.Name).tar.bz2"
    Write-Host "Downloading $($m.Name)"
    & "$env:SystemRoot\System32\curl.exe" -sSL --fail --retry 5 -o $file $m.Url; Check "Downloading $($m.Name)"
    if ((Get-FileHash $file -Algorithm SHA256).Hash -ne $m.Hash) { Remove-Item $file; throw "$($m.Name) didn't download correctly. Run setup again." }
    & "$env:SystemRoot\System32\tar.exe" -xf $file -C models --exclude $m.Skip; Check "Unpacking $($m.Name)"
    Remove-Item $file
    New-Item -ItemType File "models\$($m.Name)\ready" | Out-Null
}

Step "4 of 5  Friday's brain (Ollama and Qwen3 8B, about 5 GB to download)"
if ($SkipOllama) { Write-Host "Skipped" } else {
    $ollama = "$env:LocalAppData\Programs\Ollama\ollama.exe"
    if (-not (Test-Path $ollama)) {
        winget install --id Ollama.Ollama --exact --silent --accept-package-agreements --accept-source-agreements
        if (-not (Test-Path $ollama)) { throw "Ollama didn't install. Get it from ollama.com/download, then run setup again." }
    }
    # Ollama starts itself after installing, so give it 10 seconds before starting it here.
    for ($i = 0; $i -lt 40; $i++) {
        try { Invoke-RestMethod http://127.0.0.1:11434/api/version | Out-Null; break } catch {
            if ($i -eq 10) { Start-Process $ollama serve -WindowStyle Hidden }
            Start-Sleep 1
        }
    }
    & $ollama pull qwen3:8b; Check "Downloading the language model"
}

Step "5 of 5  Shortcuts"
New-Item -ItemType Directory -Force "$env:AppData\Friday\contacts" | Out-Null
$shell = New-Object -ComObject WScript.Shell
$places = @([Environment]::GetFolderPath("Desktop"), [Environment]::GetFolderPath("Programs"))
if ($StartWithWindows) { $places += [Environment]::GetFolderPath("Startup") }
foreach ($place in $places) {
    $link = $shell.CreateShortcut("$place\Friday.lnk")
    $link.TargetPath = "$PSScriptRoot\.venv\Scripts\pythonw.exe"
    $link.Arguments = "-m friday"
    $link.WorkingDirectory = $PSScriptRoot
    $link.IconLocation = "$PSScriptRoot\friday\ui\friday.ico"
    $link.Save()
}
Write-Host "`nDone. Open Friday from your desktop." -ForegroundColor Cyan
