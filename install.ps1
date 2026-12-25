<#
Installs RT for the current user, or removes it. It changes nothing for other users of this PC.

    install.cmd               installs RT, or updates an installed copy
    install.cmd -Uninstall    removes it. Windows' list of installed apps does the same
    -Quiet                    asks nothing: takes no extra programs, and keeps settings when removing
    -Name "RT test"           uses another name, to try this file beside a real copy of RT

What it creates: the program in %LOCALAPPDATA%\Programs, a shortcut in the Start menu, and an entry in
the list of installed apps. RT itself keeps its settings and notes in %APPDATA%\RT and its speech models in
%LOCALAPPDATA%\RT. If the user lets RT open with Windows, RT makes one more shortcut, in the Startup
folder. Updating keeps it, and removing RT deletes it.

This file uses only plain English letters, because Windows PowerShell 5 misreads others.
#>
param([switch]$Uninstall, [switch]$Quiet, [ValidatePattern('^[A-Za-z0-9 ]+$')][string]$Name = 'RT assistant')

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
# With an empty value, the paths below would point to the top of the drive.
if (-not $env:LOCALAPPDATA -or -not $env:APPDATA) { throw 'Windows does not say where your programs belong.' }

$folder = "$env:LOCALAPPDATA\Programs\$Name"
$python = "$folder\Scripts\python.exe"
$shortcut = "$([Environment]::GetFolderPath('Programs'))\$Name.lnk"
$entry = "HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\$Name"

# ---------- Helpers ----------

# Runs another program and stops here if it fails. PowerShell alone would carry on.
function Invoke-Step([string]$About, [scriptblock]$Command) {
    Write-Host "`n$About..." -ForegroundColor Cyan
    & $Command
    if ($LASTEXITCODE -ne 0) { throw "This step failed: $About. The lines above say why." }
}

# Asks a question. With -Quiet, the answer is always no.
function Confirm-Choice([string]$Question) {
    return (-not $Quiet) -and ((Read-Host "`n$Question (y/n)") -eq 'y')
}

# Offers a program that RT needs. winget comes with Windows and checks what it downloads.
function Install-Needed([string]$About, [string]$Id, [string]$Page, [string[]]$More = @()) {
    if ((Get-Command winget.exe -ErrorAction Ignore) -and (Confirm-Choice "RT needs $About. Install it now?")) {
        Invoke-Step "Installing $About" { winget.exe install --exact --id $Id --source winget @More }
    } else {
        throw "RT needs $About. Install it from $Page and then start this again."
    }
}

# Says whether RT is running. Its files cannot be replaced or deleted then.
function Test-Running {
    $lock = $null
    try {
        # RT holds this name while it runs. It is LOCK in rt/__main__.py.
        return [Threading.Mutex]::TryOpenExisting('Local\RT voice assistant', [ref]$lock)
    } catch [UnauthorizedAccessException] {
        return $true  # RT runs as administrator.
    } finally {
        if ($lock) { $lock.Dispose() }
    }
}

# Every deletion of the program folder comes here first, so another program can never be deleted.
function Assert-OurFolder {
    if (-not (Test-Path -LiteralPath "$folder\pyvenv.cfg")) {
        throw "$folder was not made by this installer, so it was left alone."
    }
}

# ---------- Installing ----------

# Finds Python in the list that its installers keep in the registry. Python from the Microsoft Store is
# not in it, and must not be: Windows secretly moves the files it writes, so the shortcut would not work.
function Find-Python {
    foreach ($version in '3.13', '3.14', '3.12') {  # RT is developed with 3.13.
        foreach ($root in 'HKCU:', 'HKLM:') {
            $key = "$root\Software\Python\PythonCore\$version\InstallPath"
            $found = Get-ItemProperty -LiteralPath $key -Name ExecutablePath -ErrorAction Ignore
            if ($found -and (Test-Path -LiteralPath $found.ExecutablePath)) { return $found.ExecutablePath }
        }
    }
}

# RT's window is a web page, shown by a part of Microsoft Edge. Some Windows 10 PCs do not have it. Its
# version is kept in one of these two places: for all users, or for this one.
function Test-WebView {
    $id = '{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}'
    foreach ($place in 'HKLM:\SOFTWARE\WOW6432Node', 'HKCU:\SOFTWARE') {
        $key = "$place\Microsoft\EdgeUpdate\Clients\$id"
        $found = Get-ItemProperty -LiteralPath $key -Name pv -ErrorAction Ignore
        if ($found -and $found.pv -notin '', '0.0.0.0') { return $true }  # Zeros mean: removed.
    }
    return $false
}

# A downloaded release already contains the window. A copy from Git has to build it, and does so again
# after its files changed.
function Build-Window([string]$Source) {
    $page = "$Source\rt\page\index.html"
    $npm = Get-Command npm.cmd -ErrorAction Ignore
    if (Test-Path -LiteralPath $page) {
        # Without Node.js this is a release. Unpacking can give its files new dates, so they mean nothing.
        if (-not $npm) { return }
        $built = (Get-Item -LiteralPath $page).LastWriteTime
        $parts = "$Source\ui\src", "$Source\ui\public", "$Source\ui\index.html", "$Source\ui\package-lock.json"
        $changed = Get-ChildItem -LiteralPath $parts -Recurse -File -ErrorAction Ignore |
            Where-Object LastWriteTime -gt $built
        if (-not $changed) { return }
    }
    if (-not $npm) {
        throw 'This copy of RT has no finished window. Install Node.js 22 or newer from https://nodejs.org ' +
            'to build it, or download a release of RT, which contains it.'
    }
    Push-Location -LiteralPath "$Source\ui"
    try {
        Invoke-Step 'Getting the parts of the window' { npm.cmd ci --no-audit --no-fund }
        Invoke-Step 'Building the window' { npm.cmd run build }
    } finally {
        Pop-Location
    }
}

# Installs RT, or updates it. Each step can be repeated, so it can be started again after a problem.
function Install-RT {
    $source = $PSScriptRoot
    if ($source -eq $folder) { throw 'Start install.cmd from the downloaded folder of RT to update it.' }
    if (Test-Path -LiteralPath $folder) { Assert-OurFolder }

    $base = Find-Python
    if (-not $base) {
        Install-Needed 'Python 3.13' 'Python.Python.3.13' 'https://www.python.org/downloads/' '--scope', 'user'
        $base = Find-Python
        if (-not $base) { throw 'Python was installed but cannot be found. Restart Windows and try again.' }
    }
    # The speech recognition needs these files from Microsoft. A new PC may not have them.
    $files = 'msvcp140.dll', 'msvcp140_1.dll', 'vcruntime140_1.dll'
    if ($files | Where-Object { -not (Test-Path "$env:SystemRoot\System32\$_") }) {
        Install-Needed 'the Microsoft Visual C++ files (Windows will ask for permission)' `
            'Microsoft.VCRedist.2015+.x64' 'https://aka.ms/vc14/vc_redist.x64.exe'
    }
    if (-not (Test-WebView)) {
        Install-Needed 'Microsoft Edge WebView2, which shows its window' 'Microsoft.EdgeWebView2Runtime' `
            'https://developer.microsoft.com/microsoft-edge/webview2/'
    }
    Build-Window $source

    # RT gets its own Python environment, so it cannot disturb other programs. An existing one is kept,
    # because then RT still works if the update fails. It is made again if its Python was removed.
    $works = $false
    if (Test-Path -LiteralPath $python) {
        & $python -I -c 'pass'
        $works = $LASTEXITCODE -eq 0
    }
    if (-not $works) { Invoke-Step 'Making a place for RT' { & $base -I -m venv --clear $folder } }
    Invoke-Step 'Installing RT and its libraries' {
        # utf8, or pip cannot print the name of a folder in Hindi or Gujarati.
        & $python -I -X utf8 -m pip install --disable-pip-version-check --constraint "$source\constraints.txt" $source
    }
    Invoke-Step 'Checking that everything loads' {
        & $python -I -c 'import rt.__main__, rt.voice.listener, rt.voice.speaker, faster_whisper, vosk'
    }

    Invoke-Step 'Adding RT to the Start menu' { & $python -I -m rt.setup shortcut $shortcut }
    Copy-Item -LiteralPath $PSCommandPath -Destination "$folder\install.ps1"
    $remove = "$env:SystemRoot\System32\WindowsPowerShell\v1.0\powershell.exe -NoProfile -ExecutionPolicy Bypass " +
        "-File `"$folder\install.ps1`" -Uninstall -Name `"$Name`""
    New-Item -Path $entry -Force | Out-Null
    $values = @{
        DisplayName          = $Name
        DisplayVersion       = & $python -I -c "from importlib.metadata import version; print(version('rt-assistant'))"
        DisplayIcon          = "$folder\Lib\site-packages\rt\icon.ico"
        Publisher            = 'The RT contributors'
        InstallLocation      = $folder
        UninstallString      = $remove
        QuietUninstallString = "$remove -Quiet"
        NoModify             = 1
        NoRepair             = 1
    }
    foreach ($key in $values.Keys) { Set-ItemProperty -LiteralPath $entry -Name $key -Value $values[$key] }
    Write-Host "`nDone. Open the Start menu and type: $Name" -ForegroundColor Green
}

# ---------- Removing ----------

# Deletes the shortcut that opens RT with Windows, but only if it starts the RT that is being removed.
# Every copy of RT uses the same name for it: see start_with_windows in rt/setup.py.
function Remove-FromStartup([string]$File) {
    if (-not (Test-Path -LiteralPath $File)) { return }
    # A damaged shortcut has no target, so it is left alone. It must not stop the removal of RT halfway.
    # Not WScript.Shell, because it misreads folder names in Hindi or Gujarati.
    $place = (New-Object -ComObject Shell.Application).NameSpace((Split-Path $File))
    try { $target = $place.ParseName((Split-Path $File -Leaf)).GetLink.Path } catch { return }
    if ($target -eq "$folder\Scripts\pythonw.exe") { Remove-Item -LiteralPath $File }
}

# Removes RT, and its data if the user wants that.
function Uninstall-RT {
    Assert-OurFolder
    $data = "$env:APPDATA\RT", "$env:LOCALAPPDATA\RT"
    $question = "Also delete your settings, notes, reminders, wake words, API keys and speech models?`n" +
        "This deletes the folders $($data -join ' and ') and RT's keys in Credential Manager."
    # A test copy under another name shares this data with the real RT, so it must not delete it.
    if ($Name -eq 'RT assistant' -and (Confirm-Choice $question)) {
        & $python -I -m rt.setup forget-keys
        if ($LASTEXITCODE -ne 0) {
            Write-Warning 'The API keys could not be deleted. Open Credential Manager and remove "RT assistant".'
        }
        foreach ($path in $data) {
            if (Test-Path -LiteralPath $path) { Remove-Item -LiteralPath $path -Recurse -Force }
        }
    }
    # The list of installed apps comes last, so RT can be removed again if something here fails.
    if (Test-Path -LiteralPath $shortcut) { Remove-Item -LiteralPath $shortcut }
    Remove-FromStartup "$([Environment]::GetFolderPath('Startup'))\RT assistant.lnk"
    Set-Location -LiteralPath $env:SystemRoot  # Windows cannot delete the folder one is working in.
    Remove-Item -LiteralPath $folder -Recurse -Force
    if (Test-Path -LiteralPath $entry) { Remove-Item -LiteralPath $entry -Recurse }
    Write-Host "`n$Name was removed." -ForegroundColor Green
}

# ---------- Start ----------

$failed = 0
try {
    if (Test-Running) { throw 'RT is running. Close its window first, and then start this again.' }
    if ($Uninstall) { Uninstall-RT } else { Install-RT }
} catch {
    Write-Host "`n$_" -ForegroundColor Red
    $failed = 1
}
# Without this, the text would disappear together with the window.
if (-not $Quiet) { Read-Host "`nPress Enter to close" | Out-Null }
exit $failed
