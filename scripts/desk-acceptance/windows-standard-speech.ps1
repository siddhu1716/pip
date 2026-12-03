param([Parameter(Mandatory)][string]$Desk, [Parameter(Mandatory)][string]$Evidence)
$ErrorActionPreference = 'Stop'
if ($env:GITHUB_ACTIONS -ne 'true' -or $env:RUNNER_ENVIRONMENT -ne 'github-hosted') {
    throw 'The disposable standard-user account is only for GitHub-hosted Windows.'
}
$account = 'PipQA' + [guid]::NewGuid().ToString('N').Substring(0,10)
$task = "$account-voice"
$work = Join-Path ([Environment]::GetFolderPath('CommonDocuments')) $account
$null = New-Item -ItemType Directory -Path $work
$accountCreated = $false
$taskCreated = $false
try {
    $password = ConvertTo-SecureString (([guid]::NewGuid().ToString('N')) + '!a1A') -AsPlainText -Force
    $user = New-LocalUser -Name $account -Password $password -AccountExpires (Get-Date).AddHours(2) -Description 'Temporary standard user for the installed Pip voice test'
    $accountCreated = $true
    $users = Get-LocalGroup -SID 'S-1-5-32-545'
    if (!(Get-LocalGroupMember $users | Where-Object SID -eq $user.SID)) {
        Add-LocalGroupMember -Group $users -Member $user
    }
    $local = Join-Path $work 'profile/AppData/Local'
    $modelDir = Join-Path $local 'PipInference'
    $programs = Join-Path $local 'Programs'
    $driver = Join-Path $work 'driver'
    $null = New-Item -ItemType Directory -Path $modelDir,$programs,$driver -Force
    Copy-Item -LiteralPath (Join-Path $env:LOCALAPPDATA 'PipInference/whisper-tiny-en-d026532') -Destination $modelDir -Recurse
    $editorDir = Join-Path $programs 'Microsoft VS Code'
    Copy-Item -LiteralPath (Split-Path -Parent $env:PIP_QA_EDITOR) -Destination $editorDir -Recurse
    $portable = Join-Path $editorDir 'data/user-data/User'
    $null = New-Item -ItemType Directory -Path $portable -Force
    '{"update.mode":"none","telemetry.telemetryLevel":"off","extensions.autoUpdate":false,"extensions.autoCheckUpdates":false,"workbench.startupEditor":"none"}' | Set-Content -LiteralPath (Join-Path $portable 'settings.json')
    foreach ($file in @('windows_voice_profile.py','windows_voice_prepare.mjs','windows_spoken_launch.mjs','windows_webview.mjs','windows_commands.py')) {
        Copy-Item -LiteralPath (Join-Path $PSScriptRoot $file) -Destination $driver
    }
    Copy-Item -LiteralPath (Join-Path $PSScriptRoot '../../apps/desktop/provider/benchmark_speech.py') -Destination $driver
    $python = (Get-Command python.exe -ErrorAction Stop).Source
    @{desk=$Desk;node=(Get-Command node.exe -ErrorAction Stop).Source;trials=[int]$env:PIP_QA_VOICE_TRIALS} | ConvertTo-Json | Set-Content -LiteralPath (Join-Path $work 'spec.json') -Encoding utf8
    # Only the temporary test user needs to write its synthetic profile.
    & icacls.exe $work /grant ("*{0}:(OI)(CI)M" -f $user.SID.Value) | Out-Null
    if ($LASTEXITCODE) {throw 'Could not give the test user its fixture folder'}
    & icacls.exe (Split-Path -Parent $Desk) /grant ("*{0}:(OI)(CI)RX" -f $user.SID.Value) | Out-Null
    if ($LASTEXITCODE) {throw 'The installed program is unavailable to the test user'}
    $action = New-ScheduledTaskAction -Execute $python -Argument ('-B "{0}" "{1}"' -f (Join-Path $driver 'windows_voice_profile.py'),$work) -WorkingDirectory $work
    $principal = New-ScheduledTaskPrincipal -UserId "$env:COMPUTERNAME\$account" -LogonType S4U -RunLevel Limited
    $null = Register-ScheduledTask -TaskName $task -Action $action -Principal $principal
    $taskCreated = $true
    Start-ScheduledTask -TaskName $task
    $deadline = (Get-Date).AddMinutes(22)
    do {
        Start-Sleep -Seconds 3
        $info = Get-ScheduledTaskInfo -TaskName $task
        $state = (Get-ScheduledTask -TaskName $task).State
        if ($info.LastRunTime.Year -gt 2000 -and $state -ne 'Running' -and $state -ne 'Queued') {break}
    } while ((Get-Date) -lt $deadline)
    if (!(Test-Path -LiteralPath (Join-Path $work 'succeeded'))) {throw "Standard-user voice test did not complete. Task result $($info.LastTaskResult)"}
} finally {
    if ($taskCreated) {
        if ((Get-ScheduledTask -TaskName $task).State -eq 'Running') { Stop-ScheduledTask -TaskName $task }
        Unregister-ScheduledTask -TaskName $task -Confirm:$false
    }
    if ($accountCreated) {Remove-LocalUser -Name $account}
    foreach ($item in @('voice-console.log','windows-spoken-launch.json','windows-spoken-trials.json')) {
        $p = Join-Path $work $item
        if (Test-Path -LiteralPath $p) {Copy-Item -LiteralPath $p -Destination $Evidence}
    }
    $log = Join-Path $work 'voice-console.log'
    if (Test-Path -LiteralPath $log) {Get-Content -LiteralPath $log -Encoding utf8}
}
