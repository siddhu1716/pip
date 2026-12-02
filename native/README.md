# Windows accessibility bridge

Pip passes control names, values and focus state to the bridge on the Tk thread. Windows UI Automation reads those snapshots and queues edits and button invocations. Pip applies queued actions in its desktop event loop. This keeps screen-reader callbacks out of the Python interpreter while Tk dispatches Windows messages.

The desktop loads the DLL matched to its Python architecture. The release includes x64, ARM64 and x86 builds. The automated desktop and NVDA checks run on x64.

To reproduce the binaries on Windows, unpack LLVM-MinGW 20261202 UCRT and run the following command from the repository root. It rebuilds all three DLLs and prints their SHA-256 digests. The compiler is a build-time tool. [LLVM-MinGW release](https://github.com/mstorsjo/llvm-mingw/releases/tag/20261202)

```powershell
.\native\build.ps1 -CompilerDirectory C:\tools\llvm-mingw\bin
```

The compiler distribution’s license is included here. [LLVM license and exceptions](LLVM-LICENSE.txt)
