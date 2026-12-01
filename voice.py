"""Local Windows audio input/output and ChatGPT-authenticated Codex replies."""
import ctypes
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
from datetime import datetime


def powershell(script, text="", extra_env=None, timeout=180):
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    prefix = "[Console]::InputEncoding=[Text.UTF8Encoding]::new($false); [Console]::OutputEncoding=[Text.UTF8Encoding]::new($false); $ErrorActionPreference='Stop'; "
    proc = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", prefix+script],
                          input=text, capture_output=True, encoding="utf-8", errors="replace",
                          env={**os.environ, **(extra_env or {})}, creationflags=flags, timeout=timeout)
    if proc.returncode:
        raise RuntimeError("Windows speech failed. Check the installed speech language and default audio device.")
    return proc.stdout.strip()


def speak(text):
    import winsound
    with tempfile.TemporaryDirectory() as directory:
        audio=spoken_wave(text[:6000], directory)
        winsound.PlaySound(audio, winsound.SND_MEMORY | winsound.SND_NODEFAULT)


def spoken_wave(text, directory):
    from pip_speech import render
    path=Path(directory)/"reply.wav"
    if not render(text,path):
        powershell("Add-Type -AssemblyName System.Speech; $s=[System.Speech.Synthesis.SpeechSynthesizer]::new();"
                   "try {$s.SelectVoiceByHints([System.Speech.Synthesis.VoiceGender]::Female); $s.Rate=-1;"
                   "$s.SetOutputToWaveFile($env:PIP_REPLY_WAV);$s.Speak([Console]::In.ReadToEnd())} finally {$s.Dispose()}",
                   text, {"PIP_REPLY_WAV":str(path)}, timeout=180)
    return path.read_bytes()


def transcribe(path):
    result = powershell("""
    Add-Type -AssemblyName System.Speech
    $r=$null
    $engines=[System.Speech.Recognition.SpeechRecognitionEngine]::InstalledRecognizers() |
      Sort-Object { if ($_.Culture.Name -eq [Globalization.CultureInfo]::CurrentCulture.Name) { 0 } else { 1 } }
    foreach ($engine in $engines) {
      try { $r=[System.Speech.Recognition.SpeechRecognitionEngine]::new($engine); break } catch { continue }
    }
    if ($null -eq $r) { throw 'Speech language unavailable' }
    $inputWave=$null
    try {
      $r.LoadGrammar([System.Speech.Recognition.DictationGrammar]::new())
      $inputWave=[IO.File]::OpenRead($env:BUDDY_WAVE)
      $r.SetInputToWaveStream($inputWave)
      while ($true) {
        try { $phrase=$r.Recognize() }
        catch {
          # SAPI can signal end of a finite WAV by detaching its input after the last phrase.
          if ($_.Exception.GetBaseException() -is [InvalidOperationException] -and
              $r.AudioState -eq 'Stopped' -and $inputWave.Position -ge $inputWave.Length) { break }
          throw
        }
        if ($null -eq $phrase) { break }
        [Console]::WriteLine($phrase.Text)
      }
    } finally { $r.Dispose(); if ($inputWave) { $inputWave.Dispose() } }
    """, extra_env={"BUDDY_WAVE": str(path)}, timeout=1800)
    if not result:
        raise ValueError("Windows found no speech. Your WAV is saved. You can also paste a meeting transcript.")
    return result


class Recorder:
    def __init__(self):
        self.path = None
        self.alias = "deskbuddymeeting"

    def command(self, text):
        win = ctypes.windll.winmm
        code = win.mciSendStringW(text, None, 0, None)
        if code:
            error = ctypes.create_unicode_buffer(260)
            win.mciGetErrorStringW(code, error, 260)
            raise RuntimeError(error.value or f"Windows audio error {code}")

    def start(self, folder):
        if self.path:
            raise ValueError("A recording is already open.")
        folder.mkdir(exist_ok=True)
        self.command("open new type waveaudio alias " + self.alias)
        try:
            self.command("set " + self.alias + " time format milliseconds bitspersample 16 channels 1 samplespersec 16000 bytespersec 32000 alignment 2 format tag pcm")
            self.command("record " + self.alias)
        except Exception:
            self.command("close " + self.alias)
            raise
        self.path = folder / datetime.now().strftime("meeting-%Y%m%d-%H%M%S-%f.wav")

    def stop(self):
        path = self.path
        if not path:
            return None
        self.command("stop " + self.alias)
        self.command(f'save {self.alias} "{path}"')
        self.command("close " + self.alias)
        self.path = None
        return path

    def cancel(self):
        if self.path:
            self.command("close " + self.alias)
            self.path = None


def ask_codex(prompt):
    exe = shutil.which("codex.exe")
    if not exe:
        # Windows Store desktop apps can register an app alias instead of adding Resources to PATH.
        import glob
        packs = glob.glob(r"C:\Program Files\WindowsApps\OpenAI.Codex_*\app\resources\codex.exe")
        exe = next((p for p in reversed(sorted(packs)) if os.path.isfile(p)), None)
    if not exe:
        raise ValueError("Install the Codex CLI and sign in with ChatGPT, or use Ask my dot.")
    with tempfile.TemporaryDirectory(prefix="deskbuddy-chat-") as work:
        dest = Path(work) / "answer.txt"
        args = [exe, "exec", "--ignore-user-config", "--skip-git-repo-check", "--ephemeral",
                "--sandbox", "read-only", "-C", work, "-o", str(dest), "-"]
        result = subprocess.run(args, input=prompt, capture_output=True, encoding="utf-8",
                                errors="replace", creationflags=subprocess.CREATE_NO_WINDOW, timeout=180)
        if result.returncode or not dest.is_file():
            # Surface actionable errors without displaying prompt, environment or full logs.
            info = result.stderr.lower()
            if any(word in info for word in ("401", "login", "unauthorized", "authentication")):
                raise ValueError("Sign in with 'codex login' and try again, or use Ask my dot.")
            if "quota" in info or "usage limit" in info:
                raise ValueError("The signed-in account reached its usage limit.")
            raise ValueError("Codex could not finish this request. Check the CLI, account access and network, or use Ask my dot.")
        answer = dest.read_text(encoding="utf-8").strip()
        if not answer:
            raise ValueError("Codex returned an empty reply.")
        return answer
