param([string]$WakeWave, [string]$QuestionWave, [int]$OwnerId)

$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
function Send-Event([string]$Kind, [string]$Words = '') {
    [Console]::WriteLine((@{event = $Kind; text = $Words} | ConvertTo-Json -Compress))
    [Console]::Out.Flush()
}
$engine = $null
try {
    Add-Type -AssemblyName System.Speech
    $info = [System.Speech.Recognition.SpeechRecognitionEngine]::InstalledRecognizers() |
        Where-Object { $_.Culture.TwoLetterISOLanguageName -eq 'en' } |
        Sort-Object { if ($_.Culture.Name -eq [Globalization.CultureInfo]::CurrentCulture.Name) { 0 } else { 1 } } |
        Select-Object -First 1
    if (-not $info) { throw 'Install an English speech language in Windows Settings to enable Hey Pip.' }
    $engine = [System.Speech.Recognition.SpeechRecognitionEngine]::new($info)
    $phrases = [System.Speech.Recognition.Choices]::new([string[]]@('hey pip', 'hello pip'))
    $builder = [System.Speech.Recognition.GrammarBuilder]::new()
    $builder.Culture = $info.Culture
    $builder.Append($phrases)
    $wake = [System.Speech.Recognition.Grammar]::new($builder)
    $wake.Name = 'Pip wake phrase'
    $engine.LoadGrammar($wake)
    # Background speech can match dictation and be discarded without waking Pip.
    $dictation = [System.Speech.Recognition.DictationGrammar]::new()
    $engine.LoadGrammar($dictation)
    if ($WakeWave) { $engine.SetInputToWaveFile($WakeWave) }
    else { $engine.SetInputToDefaultAudioDevice() }
    $engine.EndSilenceTimeout = [TimeSpan]::FromMilliseconds(450)
    Send-Event ready
    if ($OwnerId) { $owner = [System.Diagnostics.Process]::GetProcessById($OwnerId) }
    while ($true) {
        if ($owner -and $owner.HasExited) { return }
        $result = $engine.Recognize([TimeSpan]::FromSeconds(3))
        if ($null -ne $result -and $result.Grammar.Name -eq $wake.Name -and $result.Confidence -ge 0.68) {
            break
        }
        if ($WakeWave) { return }
    }
    $engine.UnloadGrammar($wake)
    if ($QuestionWave) { $engine.SetInputToWaveFile($QuestionWave) }
    Send-Event wake
    $result = $engine.Recognize([TimeSpan]::FromSeconds(7))
    if ($null -eq $result -or -not $result.Text) { Send-Event timeout }
    else { Send-Event question $result.Text }
} catch {
    Send-Event error ($_.Exception.GetBaseException().Message)
} finally {
    if ($engine) { $engine.Dispose() }
    if ($owner) { $owner.Dispose() }
}
