param([string]$Python = 'python')
$ErrorActionPreference='Stop'
$dist=Join-Path $PSScriptRoot '../src-tauri/generated/pip-session-reader'
& $Python (Join-Path $PSScriptRoot 'bundle.py') $dist
if ($LASTEXITCODE) {exit $LASTEXITCODE}
$compiler = Join-Path $env:WINDIR 'Microsoft.NET/Framework64/v4.0.30319/csc.exe'
$speech = Get-ChildItem "$env:WINDIR/Microsoft.NET/assembly/GAC_MSIL/System.Speech/*/System.Speech.dll" | Select-Object -First 1
if (!$speech) { throw 'The Windows desktop speech assembly is missing.' }
& $compiler /nologo /optimize+ /platform:anycpu "/reference:$($speech.FullName)" "/out:$dist/PipSpeech.exe" (Join-Path $PSScriptRoot 'SpeechWorker.cs')
if ($LASTEXITCODE) {exit $LASTEXITCODE}
& "$dist/python.exe" -I -c 'from claude_agent_sdk import list_sessions; import yaml, sqlite3, sherpa_onnx, cryptography.x509'
if ($LASTEXITCODE) {exit $LASTEXITCODE}
& $compiler /nologo /optimize+ /platform:anycpu /reference:System.Web.Extensions.dll "/out:$dist/PipApps.exe" (Join-Path $PSScriptRoot 'AppCatalog.cs')
exit $LASTEXITCODE
