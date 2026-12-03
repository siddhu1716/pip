param([Parameter(Mandatory)] [string] $Bundle)
$ErrorActionPreference = 'Stop'
$env:PYTHONIOENCODING = 'utf-8'
if ($env:GITHUB_ACTIONS -ne 'true' -or $env:RUNNER_ENVIRONMENT -ne 'github-hosted') {
    throw 'Run installer acceptance in a disposable GitHub-hosted Windows runner.'
}
$architecture = [Runtime.InteropServices.RuntimeInformation]::OSArchitecture.ToString().ToLowerInvariant()
if ($architecture -ne $env:PIP_DESK_EXPECTED_ARCH) {
    throw "Expected a native $env:PIP_DESK_EXPECTED_ARCH runner, found $architecture."
}
python -B "$PSScriptRoot/windows_limits_test.py"
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
$format = $env:PIP_DESK_INSTALLER
if ($format -notin 'nsis','msi') { throw "Unsupported installer format: $format" }
$suffix = if ($format -eq 'nsis') { '*.exe' } else { '*.msi' }
$packages = @(Get-ChildItem -LiteralPath (Join-Path $Bundle $format) -Filter $suffix -File)
if ($packages.Count -ne 1) { throw "Expected exactly one $format installer." }
$package = $packages[0].FullName
$install = Join-Path $env:RUNNER_TEMP 'pip-desk-install'
$evidence = Join-Path $env:RUNNER_TEMP 'desk-evidence'
if (Test-Path -LiteralPath $install) { throw "Test installation folder already exists: $install" }
New-Item -Type Directory -Path $evidence -Force | Out-Null
if ($format -eq 'nsis') {
    $setup = Start-Process -FilePath $package -ArgumentList @('/S', "/D=$install") -WindowStyle Hidden -Wait -PassThru
} else {
    $msiLog = Join-Path $evidence 'msi-install.log'
    $arguments = @('/i', ('"{0}"' -f $package), '/qn', '/norestart', ('INSTALLDIR="{0}"' -f $install), '/L*v', ('"{0}"' -f $msiLog))
    $setup = Start-Process -FilePath msiexec.exe -ArgumentList $arguments -WindowStyle Hidden -Wait -PassThru
}
if ($setup.ExitCode -notin 0,3010) { throw "$format installer exited with $($setup.ExitCode)" }
$app = Get-Item -LiteralPath (Join-Path $install 'pip-desktop.exe')
Write-Output "Installed $format on native $architecture at $($app.FullName)"
$platform = & "$install/providers/python.exe" -I -c 'import sysconfig; import sherpa_onnx; print(sysconfig.get_platform())'
$expectedPython = if ($architecture -eq 'arm64') { 'win-arm64' } else { 'win-amd64' }
if ($LASTEXITCODE -ne 0 -or $platform -ne $expectedPython) { throw "Speech runtime architecture $platform, expected $expectedPython." }
python -m pip install 'Pillow>=11.2.1,<14' pywinauto==0.6.9
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
if ($format -eq 'msi') {
    # Stage the optional speech pack before the acceptance driver's offline boundary.
    $helpers = Join-Path $install 'providers'
    & "$helpers/python.exe" -I "$helpers/command_stt.py" --install
    if ($LASTEXITCODE) {exit $LASTEXITCODE}
    $env:PIP_QA_SPEECH_SAMPLE = '1'
}
if ($architecture -eq 'x64' -and $format -eq 'msi') {
    $codeDir = Join-Path $env:LOCALAPPDATA 'Programs/Microsoft VS Code'
    $editor = @("$codeDir/Code.exe", "$env:ProgramFiles/Microsoft VS Code/Code.exe") |
        Where-Object { Test-Path -LiteralPath $_ -PathType Leaf } | Select-Object -First 1
    if (!$editor) {
        if (Test-Path -LiteralPath $codeDir) { throw 'The disposable editor destination is already occupied.' }
        $zip = Join-Path $env:RUNNER_TEMP 'pip-qa-vscode.zip'
        curl.exe -fsSL --retry 3 -o $zip https://update.code.visualstudio.com/latest/win32-x64-archive/stable
        if ($LASTEXITCODE) {exit $LASTEXITCODE}
        Expand-Archive -LiteralPath $zip -DestinationPath $codeDir
        $editor = Join-Path $codeDir 'Code.exe'
    }
    $signature = Get-AuthenticodeSignature -LiteralPath $editor
    if ($signature.Status -ne 'Valid' -or $signature.SignerCertificate.Subject -notmatch 'O=Microsoft Corporation') {
        throw 'Expected a signed Microsoft VS Code executable.'
    }
    $env:PIP_QA_EDITOR = (Resolve-Path -LiteralPath $editor).Path
}
python -B "$PSScriptRoot/windows_frames_test.py"
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
python -B "$PSScriptRoot/windows_viewer_test.py"
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
if ($architecture -eq 'arm64') {
    # The hosted Windows 11 image can show first-logon windows over the test.
    python "$PSScriptRoot/windows_desktop.py" "$PSScriptRoot/windows.py" $app.FullName $evidence
} else {
    python "$PSScriptRoot/windows.py" $app.FullName $evidence
}
exit $LASTEXITCODE
