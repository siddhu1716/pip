# Build an APK from the native Java app with the JDK and Android SDK.
# Without -KeyStore it uses a local debug key. With -KeyStore it signs with that key, whose
# password must be in PIP_ANDROID_KEY_PASSWORD so it never appears on a command line.
[CmdletBinding()]
param(
    [string]$SdkRoot,
    [string]$JdkRoot,
    [string]$Output = (Join-Path $env:LOCALAPPDATA 'PipAndroid\pip-debug.apk'),
    [string]$KeyStore,
    [string]$KeyAlias = 'pip'
)
$ErrorActionPreference = 'Stop'

function First-Install($Candidates, $RequiredFile) {
    foreach ($candidate in $Candidates) {
        if ($candidate -and (Test-Path -LiteralPath (Join-Path $candidate $RequiredFile) -PathType Leaf)) {
            return (Resolve-Path -LiteralPath $candidate).Path
        }
    }
}

function Run-Tool([string]$Executable, [string[]]$Arguments) {
    & $Executable @Arguments
    if ($LASTEXITCODE -ne 0) { throw "$Executable exited with $LASTEXITCODE." }
}

$targetApi = 36
$buildVersion = '35.0.0'
if (-not $SdkRoot) {
    $SdkRoot = First-Install @($env:ANDROID_HOME, $env:ANDROID_SDK_ROOT,
        "$env:LOCALAPPDATA\Android\Sdk", 'C:\dev\tools\android-sdk') "platforms\android-$targetApi\android.jar"
}
if (-not $JdkRoot) {
    $javac = Get-Command javac.exe -ErrorAction SilentlyContinue | Select-Object -First 1
    $devJdks = Get-ChildItem 'C:\dev\tools\jdk' -Directory -ErrorAction SilentlyContinue |
        Sort-Object LastWriteTime -Descending | ForEach-Object FullName
    $candidates = @($env:JAVA_HOME, "$env:ProgramFiles\Android\Android Studio\jbr")
    if ($javac) { $candidates += (Split-Path (Split-Path $javac.Source)) }
    $JdkRoot = First-Install ($candidates + @($devJdks)) 'bin\javac.exe'
}
if (-not $SdkRoot -or -not $JdkRoot) {
    throw "Set JAVA_HOME to a JDK 17+ and ANDROID_HOME to an Android SDK with platforms;android-$targetApi and build-tools;$buildVersion."
}
$androidJar = Join-Path $SdkRoot "platforms\android-$targetApi\android.jar"
$buildTools = Join-Path $SdkRoot "build-tools\$buildVersion"
foreach ($file in @($androidJar, "$buildTools\aapt2.exe", "$buildTools\d8.bat",
                    "$buildTools\zipalign.exe", "$buildTools\apksigner.bat", "$JdkRoot\bin\javac.exe")) {
    if (-not (Test-Path -LiteralPath $file -PathType Leaf)) { throw "Missing build tool: $file" }
}
$sourceRoot = Join-Path $PSScriptRoot 'app\src\main'
$manifest = Join-Path $sourceRoot 'AndroidManifest.xml'
[xml]$app = Get-Content -LiteralPath $manifest -Raw
$androidNs = 'http://schemas.android.com/apk/res/android'
$minApi = $null
$usesSdk = $app.SelectSingleNode('/manifest/uses-sdk')
if ($usesSdk) { $minApi = $usesSdk.GetAttribute('minSdkVersion', $androidNs) }
if (-not $minApi) { $minApi = '26' }
$targetSdk = if ($usesSdk) { $usesSdk.GetAttribute('targetSdkVersion', $androidNs) }
if (-not $targetSdk) { $targetSdk = "$targetApi" }

$oldJavaHome = $env:JAVA_HOME
$env:JAVA_HOME = $JdkRoot
$tmpRoot = [IO.Path]::GetTempPath()
$stage = [IO.Directory]::CreateDirectory((Join-Path $tmpRoot ('pip-apk-' + [guid]::NewGuid()))).FullName
try {
    $generated = [IO.Directory]::CreateDirectory("$stage\generated").FullName
    $classes = [IO.Directory]::CreateDirectory("$stage\classes").FullName
    $dex = [IO.Directory]::CreateDirectory("$stage\dex").FullName
    $aapt = Join-Path $buildTools 'aapt2.exe'
    $resources = Join-Path $sourceRoot 'res'
    $link = @('link', '-o', "$stage\unsigned.apk", '-I', $androidJar, '--manifest', $manifest,
        '--java', $generated, '--min-sdk-version', $minApi, '--target-sdk-version', $targetSdk)
    if (Test-Path -LiteralPath $resources -PathType Container) {
        Run-Tool $aapt @('compile', '--dir', $resources, '-o', "$stage\resources.zip")
        $link += "$stage\resources.zip"
    }
    $assets = Join-Path $sourceRoot 'assets'
    if (Test-Path -LiteralPath $assets -PathType Container) { $link += @('-A', $assets) }
    Run-Tool $aapt $link
    $java = @(Get-ChildItem -LiteralPath (Join-Path $sourceRoot 'java'), $generated -Filter '*.java' -Recurse |
        ForEach-Object FullName)
    Run-Tool "$JdkRoot\bin\javac.exe" (@('-encoding', 'UTF-8', '-source', '8', '-target', '8', '-Xlint:-options',
        '-bootclasspath', "$buildTools\core-lambda-stubs.jar;$androidJar", '-d', $classes) + $java)
    Run-Tool "$JdkRoot\bin\jar.exe" @('cf', "$stage\classes.jar", '-C', $classes, '.')
    Run-Tool "$buildTools\d8.bat" @('--min-api', $minApi, '--lib', $androidJar, '--output', $dex, "$stage\classes.jar")

    Add-Type -AssemblyName System.IO.Compression.FileSystem
    $archive = [IO.Compression.ZipFile]::Open("$stage\unsigned.apk", 'Update')
    try {
        foreach ($item in (Get-ChildItem -LiteralPath $dex -Filter 'classes*.dex')) {
            [IO.Compression.ZipFileExtensions]::CreateEntryFromFile($archive, $item.FullName, $item.Name) | Out-Null
        }
    } finally { $archive.Dispose() }
    Run-Tool "$buildTools\zipalign.exe" @('-p', '-f', '4', "$stage\unsigned.apk", "$stage\aligned.apk")

    if ($KeyStore) {
        if (-not $env:PIP_ANDROID_KEY_PASSWORD) { throw 'Set PIP_ANDROID_KEY_PASSWORD to sign with -KeyStore.' }
        $signing = @('--ks', (Resolve-Path -LiteralPath $KeyStore).Path, '--ks-key-alias', $KeyAlias,
            '--ks-pass', 'env:PIP_ANDROID_KEY_PASSWORD', '--key-pass', 'env:PIP_ANDROID_KEY_PASSWORD')
        $kind = 'release'
    } else {
        $dataDir = [IO.Directory]::CreateDirectory((Join-Path $env:LOCALAPPDATA 'PipAndroid')).FullName
        $key = Join-Path $dataDir 'debug.keystore'
        if (-not (Test-Path -LiteralPath $key)) {
            Run-Tool "$JdkRoot\bin\keytool.exe" @('-genkeypair', '-keystore', $key, '-storepass', 'android',
                '-keypass', 'android', '-alias', 'androiddebugkey', '-keyalg', 'RSA', '-keysize', '2048',
                '-validity', '10000', '-dname', 'CN=Android Debug,O=Pip,C=US')
        }
        $signing = @('--ks', $key, '--ks-key-alias', 'androiddebugkey', '--ks-pass', 'pass:android', '--key-pass', 'pass:android')
        $kind = 'debug'
    }
    Run-Tool "$buildTools\apksigner.bat" (@('sign') + $signing + @('--v4-signing-enabled', 'false',
        '--out', "$stage\signed.apk", "$stage\aligned.apk"))
    Run-Tool "$buildTools\apksigner.bat" @('verify', '--verbose', "$stage\signed.apk")
    $outputFile = [IO.Path]::GetFullPath($Output)
    [IO.Directory]::CreateDirectory([IO.Path]::GetDirectoryName($outputFile)) | Out-Null
    [IO.File]::Copy("$stage\signed.apk", $outputFile, $true)
    Write-Output "Verified $kind APK: $outputFile"
} finally {
    $env:JAVA_HOME = $oldJavaHome
    $verified = (Resolve-Path -LiteralPath $stage).Path
    if ([IO.Path]::GetDirectoryName($verified) -eq $tmpRoot.TrimEnd('\') -and
        [IO.Path]::GetFileName($verified) -match '^pip-apk-[a-f0-9-]{36}$') {
        Remove-Item -LiteralPath $verified -Recurse -Force
    }
}
