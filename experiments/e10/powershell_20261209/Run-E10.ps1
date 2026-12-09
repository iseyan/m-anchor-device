#Requires -Version 5.1
[CmdletBinding()]
param(
    [string]$PythonExe = "",
    [string]$OutputDirectory = "",
    [switch]$VerifyOnly,
    [switch]$SkipInstall
)

Set-StrictMode -Version 2.0
$ErrorActionPreference = "Stop"
$KitRoot = $PSScriptRoot
$ExitStatus = 0
$TranscriptStarted = $false
$SavedPythonUtf8 = $env:PYTHONUTF8
$SavedPythonIoEncoding = $env:PYTHONIOENCODING
$SavedConsoleEncoding = [Console]::OutputEncoding
$SavedOutputEncoding = $OutputEncoding

function Get-E10PythonInfo {
    param([string]$Executable)
    if (-not (Test-Path -LiteralPath $Executable -PathType Leaf)) {
        return $null
    }
    try {
        $Lines = @(& $Executable -B (Join-Path $KitRoot "windows_probe.py") python 2>$null)
        if ($LASTEXITCODE -ne 0) {
            return $null
        }
        $Info = (($Lines -join [Environment]::NewLine) | ConvertFrom-Json)
        if (($Info.major -eq 3) -and ($Info.minor -ge 11) -and ($Info.minor -le 14) -and ($Info.bits -eq 64)) {
            return $Info
        }
    }
    catch {
        return $null
    }
    return $null
}

function Find-E10Python {
    if (-not [string]::IsNullOrWhiteSpace($PythonExe)) {
        $ExplicitPath = $PythonExe
        if (-not (Test-Path -LiteralPath $ExplicitPath -PathType Leaf)) {
            $Command = Get-Command -Name $ExplicitPath -CommandType Application -ErrorAction SilentlyContinue |
                Select-Object -First 1
            if ($null -ne $Command) {
                $ExplicitPath = $Command.Source
            }
        }
        $ExplicitInfo = Get-E10PythonInfo -Executable $ExplicitPath
        if ($null -eq $ExplicitInfo) {
            throw "指定したPythonを使えません。64ビットのPython 3.11〜3.14を指定してください。"
        }
        return $ExplicitInfo
    }

    $CandidatePaths = @()
    $ExistingVenv = Join-Path $KitRoot ".venv_e10\Scripts\python.exe"
    if (Test-Path -LiteralPath $ExistingVenv -PathType Leaf) {
        $CandidatePaths += $ExistingVenv
    }
    $Launcher = Get-Command -Name "py.exe" -CommandType Application -ErrorAction SilentlyContinue |
        Select-Object -First 1
    if ($null -ne $Launcher) {
        try {
            $Installed = @(& $Launcher.Source -0p 2>$null)
            if ($LASTEXITCODE -eq 0) {
                foreach ($Line in $Installed) {
                    if ($Line -match '(?i)([a-z]:\\.*\\python(?:[0-9.]*)?\.exe)\s*$') {
                        $CandidatePaths += $Matches[1]
                    }
                }
            }
        }
        catch {
            # Continue with Python executables already available on PATH.
        }
    }
    foreach ($Name in @("python.exe", "python3.exe")) {
        $Command = Get-Command -Name $Name -CommandType Application -ErrorAction SilentlyContinue |
            Select-Object -First 1
        if (($null -ne $Command) -and ($Command.Source -notmatch '\\Microsoft\\WindowsApps\\python(?:3)?\.exe$')) {
            $CandidatePaths += $Command.Source
        }
    }
    if (-not [string]::IsNullOrWhiteSpace($env:LOCALAPPDATA)) {
        foreach ($Minor in @(12, 13, 14, 11)) {
            $CandidatePaths += (Join-Path $env:LOCALAPPDATA ("Programs\Python\Python3{0}\python.exe" -f $Minor))
        }
    }
    $Usable = @()
    foreach ($Candidate in ($CandidatePaths | Select-Object -Unique)) {
        $Info = Get-E10PythonInfo -Executable $Candidate
        if ($null -ne $Info) {
            $Usable += $Info
        }
    }
    if ($Usable.Count -eq 0) {
        throw "使用できるPythonが見つかりません。64ビットのPython 3.12を用意するか、-PythonExe で既存のpython.exeを指定してください。"
    }
    $Preferred = @($Usable | Where-Object { $_.minor -eq 12 })
    if ($Preferred.Count -gt 0) {
        return $Preferred[0]
    }
    return ($Usable | Sort-Object -Property minor -Descending | Select-Object -First 1)
}

function Invoke-E10Python {
    param(
        [string]$Executable,
        [string[]]$Arguments
    )
    & $Executable @Arguments
    if ($LASTEXITCODE -ne 0) {
        throw ("Pythonの処理が終了コード {0} で停止しました。" -f $LASTEXITCODE)
    }
}

try {
    $env:PYTHONUTF8 = "1"
    $env:PYTHONIOENCODING = "utf-8"
    $Utf8 = New-Object -TypeName System.Text.UTF8Encoding -ArgumentList $false
    [Console]::OutputEncoding = $Utf8
    $OutputEncoding = $Utf8

    $Stamp = Get-Date -Format "yyyyMMdd_HHmmss_fff"
    $LogRoot = Join-Path $KitRoot "logs"
    New-Item -ItemType Directory -Path $LogRoot -Force | Out-Null
    $LogPath = Join-Path $LogRoot ("Run-E10_{0}.log" -f $Stamp)
    Start-Transcript -Path $LogPath | Out-Null
    $TranscriptStarted = $true

    Write-Host "[1/5] Pythonを確認します。"
    $Python = Find-E10Python
    Write-Host ("Python {0}: {1}" -f $Python.version, $Python.executable)

    Write-Host "[2/5] キットのファイルを照合します。"
    Invoke-E10Python -Executable $Python.executable -Arguments @("-B", (Join-Path $KitRoot "verify_artifacts.py"))

    if ($VerifyOnly) {
        Write-Host "ファイル照合が完了しました。"
    }
    else {
        $VenvRoot = Join-Path $KitRoot ".venv_e10"
        $VenvPython = Join-Path $VenvRoot "Scripts\python.exe"
        Write-Host "[3/5] このキット専用のPython環境を準備します。"
        if (-not (Test-Path -LiteralPath $VenvPython -PathType Leaf)) {
            Invoke-E10Python -Executable $Python.executable -Arguments @("-m", "venv", $VenvRoot)
        }
        $VenvInfo = Get-E10PythonInfo -Executable $VenvPython
        if ($null -eq $VenvInfo) {
            throw "専用Python環境を起動できませんでした。新しく展開したフォルダーで再実行してください。"
        }
        Write-Host ("専用環境: Python {0}" -f $VenvInfo.version)
        if (-not $SkipInstall) {
            Invoke-E10Python -Executable $VenvPython -Arguments @(
                "-m", "pip", "install", "--disable-pip-version-check", "--only-binary=:all:",
                "--requirement", (Join-Path $KitRoot "independent_runner\requirements.txt")
            )
        }
        Invoke-E10Python -Executable $VenvPython -Arguments @(
            "-B", (Join-Path $KitRoot "windows_probe.py"), "dependencies"
        )

        if ([string]::IsNullOrWhiteSpace($OutputDirectory)) {
            $OutputDirectory = Join-Path $KitRoot ("runs\run_{0}" -f $Stamp)
        }
        elseif (-not [System.IO.Path]::IsPathRooted($OutputDirectory)) {
            $OutputDirectory = Join-Path $KitRoot $OutputDirectory
        }
        $OutputDirectory = [System.IO.Path]::GetFullPath($OutputDirectory)
        if (Test-Path -LiteralPath $OutputDirectory) {
            throw ("結果の保存先は既に存在します。別の保存先を指定してください: {0}" -f $OutputDirectory)
        }

        Write-Host "[4/5] 元E10・3分布の独立実行・表の監査を順に実行します。"
        Invoke-E10Python -Executable $VenvPython -Arguments @(
            "-B", "-u", (Join-Path $KitRoot "rerun_all.py"), "--out", $OutputDirectory
        )
        Write-Host "[5/5] 完了しました。"
        Write-Host ("結果: {0}" -f $OutputDirectory)
        Write-Host ("実行記録: {0}" -f (Join-Path $OutputDirectory "rerun_receipt.json"))
        Set-Content -LiteralPath (Join-Path $KitRoot "LATEST_RESULT.txt") -Value $OutputDirectory -Encoding UTF8
    }
    Write-Host ("ログ: {0}" -f $LogPath)
}
catch {
    $ExitStatus = 1
    Write-Host ("停止しました: {0}" -f $_.Exception.Message) -ForegroundColor Red
    if ($TranscriptStarted) {
        Write-Host ("ログ: {0}" -f $LogPath)
    }
}
finally {
    if ($TranscriptStarted) {
        Stop-Transcript | Out-Null
    }
    $env:PYTHONUTF8 = $SavedPythonUtf8
    $env:PYTHONIOENCODING = $SavedPythonIoEncoding
    [Console]::OutputEncoding = $SavedConsoleEncoding
    $OutputEncoding = $SavedOutputEncoding
}

exit $ExitStatus
