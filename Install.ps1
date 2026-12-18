param([switch]$ShortcutOnly)

$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
if (-not $ShortcutOnly) {
    $env:UV_PYTHON_INSTALL_DIR = Join-Path $PWD '.tools\python'
    $uv = '.\.tools\bin\uv.exe'
    if (!(Test-Path -LiteralPath $uv)) {
        python -m pip install --disable-pip-version-check --target .tools uv==0.14.0
        if ($LASTEXITCODE) {throw 'Python with pip required.'}
    }
    if (!(Test-Path -LiteralPath '.venv\Scripts\python.exe')) {
        & $uv venv --python 3.12 .venv
        if ($LASTEXITCODE) {throw 'Python 3.12 installation failed.'}
    }
    & $uv pip install --python .venv\Scripts\python.exe -r requirements.txt
    if ($LASTEXITCODE) {throw 'Package installation failed.'}
    New-Item -ItemType Directory -Force -Path 'models\turbo' | Out-Null
    $base = 'https://huggingface.co/dropbox-dash/faster-whisper-large-v3-turbo/resolve/0a363e9161cbc7ed1431c9597a8ceaf0c4f78fcf'
    $files = @{
        'model.bin'='E76620F83D5F5B69EFD3D87E3DC180C1BD21DF9FBEBACFD4335E5E1EFCC018DA'
        'config.json'='B0253EA6C0D3BEA6B1E19E91A02ACFD3B53F4467362EFCB5A3E6B16C9B3A9B7E'
        'preprocessor_config.json'='7CCC62C6F2765AF1F3B46C00C9B5894426835A05021C8B9C01EECB6DFB542711'
        'tokenizer.json'='297B13372AC43916285644FB9687ADD3CC62EE2A1ADB60DA3DC25CC94C1871FD'
        'vocabulary.json'='C69260F2AB26D659B7C398F9A2B2B48ED0DF16C3B47D7326782FD9CBA71690C1'
    }
    foreach ($name in $files.Keys) {
        $target = Join-Path 'models\turbo' $name
        if ((Test-Path -LiteralPath $target) -and ((Get-FileHash -LiteralPath $target).Hash -eq $files[$name])) {continue}
        curl.exe -fL --retry 3 "$base/$name" -o "$target.part"
        if ($LASTEXITCODE -or ((Get-FileHash -LiteralPath "$target.part").Hash -ne $files[$name])) {
            throw "Model verification failed: $name"
        }
        Move-Item -LiteralPath "$target.part" -Destination $target -Force
    }
}

$desktop = [Environment]::GetFolderPath('Desktop')
$link = Join-Path $desktop 'LectureScribe.lnk'
$hostShell = New-Object -ComObject WScript.Shell
$pythonw = Join-Path $PSScriptRoot '.venv\Scripts\pythonw.exe'
$entry = Join-Path $PSScriptRoot 'lecturescribe.py'
$icon = Join-Path $PSScriptRoot 'assets\lecturescribe.ico'
foreach ($file in @($pythonw, $entry, $icon)) {
    if (-not (Test-Path -LiteralPath $file -PathType Leaf)) {throw "Missing file: $file"}
}
$shortcut = $hostShell.CreateShortcut($link)
$arguments = '"' + $entry + '"'
if ((Test-Path -LiteralPath $link) -and
    (($shortcut.TargetPath -ne $pythonw) -or ($shortcut.Arguments -ne $arguments))) {
    Write-Output 'Desktop shortcut already exists. Double-click LectureScribe.cmd to start this installation.'
    return
}
$shortcut.TargetPath = $pythonw
$shortcut.Arguments = $arguments
$shortcut.WorkingDirectory = $PSScriptRoot
$shortcut.IconLocation = $icon + ',0'
$shortcut.Save()

# Retire only the old shortcut belonging to this exact installation.
$oldLink = Join-Path $desktop 'Studia.lnk'
if (Test-Path -LiteralPath $oldLink -PathType Leaf) {
    $old = $hostShell.CreateShortcut($oldLink)
    if (($old.TargetPath -eq $pythonw) -and
        ($old.Arguments -eq ('"' + (Join-Path $PSScriptRoot 'studia.py') + '"')) -and
        (Test-Path -LiteralPath $link -PathType Leaf)) {
        Remove-Item -LiteralPath $oldLink
    }
}
Write-Output 'LectureScribe is ready. Double-click the desktop shortcut to start.'
