param([ValidateSet('OCR','Clipboard','Serve')][string]$Mode, [string]$File)
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
if ($Mode -eq 'Clipboard') {
    Add-Type -AssemblyName System.Windows.Forms
    $picture = [Windows.Forms.Clipboard]::GetImage()
    if (!$picture) { throw 'Copy a screenshot or a web link first.' }
    try { $picture.Save($File,[Drawing.Imaging.ImageFormat]::Png) } finally { $picture.Dispose() }
    return
}
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null = [Windows.Storage.StorageFile,Windows.Storage,ContentType=WindowsRuntime]
$null = [Windows.Storage.Streams.IRandomAccessStreamWithContentType,Windows.Storage.Streams,ContentType=WindowsRuntime]
$null = [Windows.Graphics.Imaging.BitmapDecoder,Windows.Graphics.Imaging,ContentType=WindowsRuntime]
$null = [Windows.Graphics.Imaging.SoftwareBitmap,Windows.Graphics.Imaging,ContentType=WindowsRuntime]
$null = [Windows.Media.Ocr.OcrEngine,Windows.Foundation,ContentType=WindowsRuntime]
$null = [Windows.Media.Ocr.OcrResult,Windows.Foundation,ContentType=WindowsRuntime]
$convert = [System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and
    $_.IsGenericMethod -and $_.GetGenericArguments().Count -eq 1 -and
    $_.GetParameters()[0].ParameterType.Name -like 'IAsyncOperation?1'
} | Select-Object -First 1
function Receive-Result($operation, $type) {
    $task = $convert.MakeGenericMethod($type).Invoke($null,@($operation))
    $task.Wait()
    $task.Result
}
$engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages()
function Read-Text($path) {
    if (!$engine) { throw 'Install a Windows OCR language to read screenshot text.' }
    $item = Receive-Result ([Windows.Storage.StorageFile]::GetFileFromPathAsync($path)) ([Windows.Storage.StorageFile])
    $stream = Receive-Result ($item.OpenReadAsync()) ([Windows.Storage.Streams.IRandomAccessStreamWithContentType])
    try {
        $decoder = Receive-Result ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
        $bitmap = Receive-Result ($decoder.GetSoftwareBitmapAsync([Windows.Graphics.Imaging.BitmapPixelFormat]::Bgra8,[Windows.Graphics.Imaging.BitmapAlphaMode]::Premultiplied)) ([Windows.Graphics.Imaging.SoftwareBitmap])
        try {
            (Receive-Result ($engine.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult])).Text
        } finally { $bitmap.Dispose() }
    } finally { $stream.Dispose() }
}
if ($Mode -eq 'OCR') {
    [Console]::Write((Read-Text $File))
    return
}
# Serve keeps the engine loaded. Each input line is a JSON-quoted image path and each reply is one JSON line.
while ($null -ne ($request = [Console]::In.ReadLine())) {
    try { $reply = @{ text = [string](Read-Text (ConvertFrom-Json $request)) } }
    catch { $reply = @{ error = $_.Exception.GetBaseException().Message } }
    [Console]::Out.WriteLine((ConvertTo-Json -Compress $reply))
    [Console]::Out.Flush()
}
