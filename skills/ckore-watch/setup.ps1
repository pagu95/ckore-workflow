# Make the tool environment ckore-watch runs in. Safe to run again: it only adds what is missing.
#   powershell -NoProfile -File setup.ps1           check and install
#   powershell -NoProfile -File setup.ps1 -Update   also upgrade yt-dlp (sites change; old versions stop downloading)
# Prints VIDEO_PY=<python of the venv> on success.
param([switch]$Update)
# No ErrorActionPreference 'Stop': in Windows PowerShell 5.1 it turns the import probes' expected
# stderr into a fatal error. Every step checks $LASTEXITCODE instead.

$videoHome = if ($env:CKORE_VIDEO_HOME) { $env:CKORE_VIDEO_HOME } else { Join-Path $env:USERPROFILE '.claude\video-tools' }
$py = Join-Path $videoHome 'venv\Scripts\python.exe'

if (-not (Get-Command ffmpeg -ErrorAction SilentlyContinue) -or -not (Get-Command ffprobe -ErrorAction SilentlyContinue)) {
    Write-Output 'MISSING ffmpeg. Install it, open a new terminal, then run setup again:'
    Write-Output '  winget install Gyan.FFmpeg.Essentials'
    exit 1
}

if (-not (Test-Path $py)) {
    if (-not (Get-Command python -ErrorAction SilentlyContinue)) { Write-Output 'MISSING python 3.10+ on PATH'; exit 1 }
    New-Item -ItemType Directory -Force $videoHome | Out-Null
    python -m venv (Join-Path $videoHome 'venv')
    if ($LASTEXITCODE -ne 0) { exit 1 }
}

& $py -c "import yt_dlp, faster_whisper" 2>$null
if ($LASTEXITCODE -ne 0) {
    Write-Output 'Installing yt-dlp and faster-whisper (first run: a few minutes)...'
    & $py -m pip install -q --disable-pip-version-check yt-dlp faster-whisper
    if ($LASTEXITCODE -ne 0) { exit 1 }
} elseif ($Update) {
    & $py -m pip install -q --disable-pip-version-check -U yt-dlp
}

# OpenCV's face detector (Haar cascade; 4.x only, 5.0 dropped it) marks frames that are mostly a face (a talking head). Optional: without it watch.py marks none.
& $py -c "import cv2; cv2.CascadeClassifier" 2>$null
if ($LASTEXITCODE -ne 0) {
    Write-Output 'Installing OpenCV (headless) for face marks...'
    & $py -m pip install -q --disable-pip-version-check "opencv-python-headless<5"
    if ($LASTEXITCODE -ne 0) { Write-Output 'OpenCV failed to install; watch.py will run without face marks.' }
}

# An NVIDIA card makes Whisper ~10x faster; it needs the CUDA libraries as pip packages. Without one, watch.py uses the CPU.
if (Get-Command nvidia-smi -ErrorAction SilentlyContinue) {
    & $py -c "import nvidia.cublas, nvidia.cudnn" 2>$null
    if ($LASTEXITCODE -ne 0) {
        Write-Output 'NVIDIA GPU found: installing CUDA libraries for Whisper...'
        & $py -m pip install -q --disable-pip-version-check nvidia-cublas-cu12 "nvidia-cudnn-cu12==9.*"
        if ($LASTEXITCODE -ne 0) { Write-Output 'CUDA libraries failed to install; watch.py will use the CPU (it skips the GPU without them).' }
    }
}

Write-Output "VIDEO_PY=$py"
