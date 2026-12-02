param([string]$WakeWave, [string]$QuestionWave, [int]$OwnerId, [switch]$WakeOnly, [switch]$QuestionOnSignal)

$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
function Send-Event([string]$Kind, [string]$Words = '') {
    [Console]::WriteLine((@{event = $Kind; text = $Words} | ConvertTo-Json -Compress))
    [Console]::Out.Flush()
}
$engine = $null
try {
    Add-Type -AssemblyName System.Speech
    $candidates = [System.Speech.Recognition.SpeechRecognitionEngine]::InstalledRecognizers() |
        Where-Object { $_.Culture.TwoLetterISOLanguageName -eq 'en' } |
        Sort-Object { if ($_.Culture.Name -eq [Globalization.CultureInfo]::CurrentCulture.Name) { 0 } elseif ($_.Culture.Name -eq 'en-US') { 1 } else { 2 } }
    foreach ($candidate in $candidates) {
        try {
            $engine = [System.Speech.Recognition.SpeechRecognitionEngine]::new($candidate)
            break
        } catch { continue }
    }
    if (!$engine) { throw 'Install a working English speech language in Windows Settings to use voice questions.' }
    $engine.EndSilenceTimeout = [TimeSpan]::FromMilliseconds(450)
    if ($OwnerId) { $owner = [System.Diagnostics.Process]::GetProcessById($OwnerId) }
    if ($QuestionOnSignal) {
        $engine.LoadGrammar([System.Speech.Recognition.DictationGrammar]::new())
        Send-Event prepared
        if ([Console]::ReadLine() -ne 'wake' -or ($owner -and $owner.HasExited)) { return }
        if ($QuestionWave) { $engine.SetInputToWaveFile($QuestionWave) }
        else { $engine.SetInputToDefaultAudioDevice() }
    } else {
        $phrases = [System.Speech.Recognition.Choices]::new([string[]]@('hey pip', 'hello pip'))
        $builder = [System.Speech.Recognition.GrammarBuilder]::new()
        $builder.Culture = $engine.RecognizerInfo.Culture
        $builder.Append($phrases)
        $wake = [System.Speech.Recognition.Grammar]::new($builder)
        $wake.Name = 'Pip wake phrase'
        $engine.LoadGrammar($wake)
        $engine.LoadGrammar([System.Speech.Recognition.DictationGrammar]::new())
        if ($WakeWave) {
            $waveStream = [IO.File]::OpenRead($WakeWave)
            $engine.SetInputToWaveStream($waveStream)
        }
        else { $engine.SetInputToDefaultAudioDevice() }
        if ($WakeOnly -and !$WakeWave) {
            $category = New-Object -ComObject SAPI.SpObjectTokenCategory
            $category.SetId('HKEY_LOCAL_MACHINE\SOFTWARE\Microsoft\Speech\AudioInput',$false)
            $token = New-Object -ComObject SAPI.SpObjectToken
            $token.SetId($category.Default,'',$false)
            Send-Event ready $token.Id
        } else { Send-Event ready }
        while ($true) {
            if ($owner -and $owner.HasExited) { return }
            if ($WakeWave) {
                try { $result = $engine.Recognize() }
                catch {
                    if ($_.Exception.GetBaseException() -is [InvalidOperationException] -and
                        $engine.AudioState -eq 'Stopped' -and $waveStream.Position -ge $waveStream.Length) { $result = $null }
                    else { throw }
                }
            } else { $result = $engine.Recognize([TimeSpan]::FromSeconds(3)) }
            if ($null -ne $result -and $result.Grammar.Name -eq $wake.Name -and $result.Confidence -ge 0.68) { break }
            if ($WakeWave -and !$result -and $waveStream.Position -ge $waveStream.Length) {
                if ($WakeOnly) { Send-Event missed }
                return
            }
        }
        if ($WakeOnly) { Send-Event wake; return }
        $engine.UnloadGrammar($wake)
        if ($QuestionWave) { $engine.SetInputToWaveFile($QuestionWave) }
    }
    Send-Event wake
    $result = $engine.Recognize([TimeSpan]::FromSeconds(7))
    if ($null -eq $result -or -not $result.Text) { Send-Event timeout }
    else { Send-Event question $result.Text }
} catch {
    Send-Event error ($_.Exception.GetBaseException().Message)
} finally {
    if ($engine) { $engine.Dispose() }
    if ($waveStream) { $waveStream.Dispose() }
    if ($owner) { $owner.Dispose() }
}
