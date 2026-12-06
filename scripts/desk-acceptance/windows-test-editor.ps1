$ErrorActionPreference = 'Stop'
$codeDir = Join-Path $env:LOCALAPPDATA 'Programs/Microsoft VS Code'
$editor = @("$codeDir/Code.exe", "$env:ProgramFiles/Microsoft VS Code/Code.exe") |
    Where-Object { Test-Path -LiteralPath $_ -PathType Leaf } | Select-Object -First 1
if (!$editor) {
    if (Test-Path -LiteralPath $codeDir) { throw 'The disposable editor destination is already occupied.' }
    $zip = Join-Path $env:RUNNER_TEMP 'pip-qa-vscode.zip'
    curl.exe -fsSL --retry 3 -o $zip https://update.code.visualstudio.com/latest/win32-x64-archive/stable
    if ($LASTEXITCODE) { throw 'The test editor download failed.' }
    Expand-Archive -LiteralPath $zip -DestinationPath $codeDir
    $editor = Join-Path $codeDir 'Code.exe'
}
$signature = Get-AuthenticodeSignature -LiteralPath $editor
if ($signature.Status -ne 'Valid' -or $signature.SignerCertificate.Subject -notmatch 'O=Microsoft Corporation') {
    throw 'Expected a signed Microsoft VS Code executable.'
}
(Resolve-Path -LiteralPath $editor).Path
