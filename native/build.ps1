param([Parameter(Mandatory)][string]$CompilerDirectory)
$ErrorActionPreference = "Stop"
$targets = [ordered]@{"win-amd64" = "x86_64"; "win-arm64" = "aarch64"; "win32" = "i686"}
foreach ($platform in $targets.Keys) {
    $compiler = Join-Path $CompilerDirectory ($targets[$platform] + "-w64-mingw32-clang++.exe")
    $directory = Join-Path $PSScriptRoot $platform
    New-Item -ItemType Directory -Path $directory -Force | Out-Null
    $output = Join-Path $directory "pip_accessibility.dll"
    & $compiler -std=c++17 -O2 -Wall -Wextra -Werror -fno-rtti -fno-exceptions -ffunction-sections -fdata-sections -shared -static -s '-Wl,--gc-sections,--no-insert-timestamp' (Join-Path $PSScriptRoot 'accessibility.cpp') -o $output -luiautomationcore -loleaut32 -lcomctl32 -luser32
    if ($LASTEXITCODE -ne 0) { throw "Compilation failed for $platform." }
    Get-FileHash -LiteralPath $output -Algorithm SHA256 | Select-Object Hash, Path
}
