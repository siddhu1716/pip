"""Local Windows audio input/output and ChatGPT-authenticated Codex replies."""
import sys
import ctypes
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import threading
import wave
from contextlib import contextmanager
from datetime import datetime
from io import BytesIO


class SpeechCancellation:
    """Release an in-flight local speech process when its question is cancelled."""
    def __init__(self):
        self.lock = threading.Lock()
        self.cancelled = False
        self.process = None

    @contextmanager
    def track(self, process):
        with self.lock:
            self.process = process
            if self.cancelled:
                process.kill()
        try:
            yield
        finally:
            with self.lock:
                self.process = None

    def cancel(self):
        with self.lock:
            self.cancelled = True
            if self.process is not None:
                self.process.kill()


def powershell(script, text="", extra_env=None, timeout=180, cancellation=None):
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    prefix = "[Console]::InputEncoding=[Text.UTF8Encoding]::new($false); [Console]::OutputEncoding=[Text.UTF8Encoding]::new($false); $ErrorActionPreference='Stop'; "
    cancellation = cancellation or SpeechCancellation()
    if cancellation.cancelled:
        return ""
    command = ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", prefix+script]
    with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          env={**os.environ, **(extra_env or {})}, creationflags=flags) as proc:
        with cancellation.track(proc):
            try:
                output, _ = proc.communicate(text if isinstance(text, bytes) else text.encode("utf-8"), timeout)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.communicate()
                raise
    if cancellation.cancelled:
        return ""
    if proc.returncode:
        raise RuntimeError("Windows speech failed. Check the installed speech language and default audio device.")
    return output.decode("utf-8", errors="replace").strip()


def speak(text, profile="default", key=""):
    with tempfile.TemporaryDirectory() as directory:
        if profile == "default":
            audio = spoken_wave(text[:6000], directory)
        else:
            from desktop_speech import selected_wave
            audio = selected_wave(text[:6000], directory, profile, key)
        if sys.platform == "darwin":
            from macos.audio import play
            return play(audio)
        import winsound
        winsound.PlaySound(audio, winsound.SND_MEMORY | winsound.SND_NODEFAULT)


def spoken_wave(text, directory):
    from pip_speech import render
    path=Path(directory)/"reply.wav"
    if not render(text,path):
        if sys.platform == "darwin":
            subprocess.run(["/usr/bin/say", "--file-format=WAVE", "--data-format=LEI16@22050", "-o", str(path),
                            "-f", "-"], input=text.encode("utf-8"), check=True)
        else:
            powershell("Add-Type -AssemblyName System.Speech; $s=[System.Speech.Synthesis.SpeechSynthesizer]::new();"
                       "try {$s.SelectVoiceByHints([System.Speech.Synthesis.VoiceGender]::Female); $s.Rate=-1;"
                       "$s.SetOutputToWaveFile($env:PIP_REPLY_WAV);$s.Speak([Console]::In.ReadToEnd())} finally {$s.Dispose()}",
                       text, {"PIP_REPLY_WAV":str(path)}, timeout=180)
    audio = path.read_bytes()
    with wave.open(BytesIO(audio), "rb") as reply:
        if reply.getnframes() == 0:
            raise ValueError("The reply contains no speakable text.")
    return audio


def transcribe(source, cancellation=None, *, engine="windows"):
    cancellation = cancellation or SpeechCancellation()
    if cancellation.cancelled:
        return ""
    if sys.platform == "darwin" and engine == "apple":
        from macos.audio import apple_speech
        return apple_speech(source, cancellation)
    if engine == "whisper":
        import local_dictation
        if local_dictation.installed():
            pcm = local_dictation.short_pcm(source)
            if pcm is not None:
                try:
                    result = local_dictation.recognize(pcm, cancellation)
                except (OSError, RuntimeError, subprocess.TimeoutExpired):
                    pass  # The existing Windows recognizer can still use the original WAV.
                else:
                    if cancellation.cancelled:
                        return ""
                    if not result:
                        raise ValueError("Pip found no speech. Try again or type your words.")
                    return result
    if cancellation.cancelled:
        return ""
    if sys.platform == "darwin":
        from macos.audio import transcribe as mac_transcribe
        return mac_transcribe(source, cancellation)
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
      if ($env:BUDDY_WAVE) {
        $inputWave=[IO.File]::OpenRead($env:BUDDY_WAVE)
      } else {
        $inputWave=[IO.MemoryStream]::new()
        [Console]::OpenStandardInput().CopyTo($inputWave)
        $inputWave.Position=0
      }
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
    """, text=source if isinstance(source, bytes) else "",
         extra_env={"BUDDY_WAVE": "" if isinstance(source, bytes) else str(source)}, timeout=1800,
         cancellation=cancellation)
    if cancellation is not None and cancellation.cancelled:
        return ""
    if not result:
        raise ValueError("Windows found no speech. Try again or type your words.")
    return result


class Recorder:
    def __init__(self):
        self.path = None
        self.alias = "deskbuddymeeting"
        self.question = None

    @property
    def active(self):
        return self.question is not None or self.path is not None

    def command(self, text):
        win = ctypes.windll.winmm
        code = win.mciSendStringW(text, None, 0, None)
        if code:
            error = ctypes.create_unicode_buffer(260)
            win.mciGetErrorStringW(code, error, 260)
            raise RuntimeError(error.value or f"Windows audio error {code}")

    def start(self, folder):
        if self.active:
            raise ValueError("A recording is already open.")
        if folder is None:
            from question_audio import launch
            self.question = launch()
            return
        if sys.platform == "darwin":
            from macos.audio import Meeting
            self.meeting = Meeting(folder)
            self.path = self.meeting.path
            return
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
        if self.question is not None:
            process = self.question
            try:
                data, _ = process.communicate(b"stop\n", timeout=8)
                if process.returncode or not data.startswith(b"RIFF"):
                    raise RuntimeError("The microphone disconnected before Pip received the question.")
                return data
            finally:
                if process.poll() is None:
                    process.kill()
                    process.communicate()
                self.question = None
        path = self.path
        if not path:
            return None
        if sys.platform == "darwin":
            self.meeting.close()
            self.path = None
            return path
        self.command("stop " + self.alias)
        self.command(f'save {self.alias} "{path}"')
        self.command("close " + self.alias)
        self.path = None
        return path

    def cancel(self):
        if self.question is not None:
            self.question.kill()
            self.question.communicate()
            self.question = None
        if self.path and sys.platform == "darwin":
            self.meeting.close(discard=True)
            self.path = None
        if self.path:
            self.command("close " + self.alias)
            self.path = None


def ask_codex(prompt):
    exe = shutil.which("codex" if sys.platform == "darwin" else "codex.exe")
    if not exe and sys.platform == "darwin":
        candidate = Path("/Applications/ChatGPT.app/Contents/Resources/codex-cli/CodexCLI.app/Contents/MacOS/codex")
        if candidate.is_file():
            exe = str(candidate)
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
                                errors="replace", creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), timeout=180)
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
