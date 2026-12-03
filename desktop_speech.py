"""Voice choices for the desktop. Phone and wearable replies keep their own transport."""
import http.client
import io
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import wave


CLOUD = {"Marin": "cloud:marin", "Cedar": "cloud:cedar", "Coral": "cloud:coral"}
DEFAULT = {"Sprout (offline)": "default"}


def local_choices():
    from voice import powershell
    if sys.platform == "darwin":
        raw = subprocess.check_output(["/usr/bin/say", "-v", "?"], text=True, timeout=12)
        names = [m[1].strip() for line in raw.splitlines()
                 if (m := re.match(r"^(.+?)\s+[a-z]{2,3}[_-][A-Za-z_]+\s+#", line))]
    else:
        raw = powershell("Add-Type -AssemblyName System.Speech; $s=[System.Speech.Synthesis.SpeechSynthesizer]::new(); "
                         "try {$s.GetInstalledVoices() | Where-Object Enabled | ForEach-Object {$_.VoiceInfo.Name}} "
                         "finally {$s.Dispose()}", timeout=12)
        names = raw.splitlines()
    return {**DEFAULT, **{name: "system:" + name for name in names if name}}


def cloud_key(home):
    from phone_inbox import protect
    path = home / "speech.credential"
    if path.exists():
        return protect(path.read_text(encoding="ascii"), True)
    return os.environ.get("OPENAI_API_KEY", "").strip()


def save_key(home, key):
    from phone_inbox import protect
    blob = protect(key.strip())
    temp = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="ascii", dir=home, delete=False) as f:
            temp = Path(f.name)
            f.write(blob)
        os.replace(temp, home / "speech.credential")
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)


def cloud_audio(text, profile, key):
    if profile not in CLOUD.values() or not key:
        raise ValueError("Connect your OpenAI API key in Set up Pip to use this voice.")
    if len(text) > 4096:
        raise ValueError("This reply is too long for the cloud voice. Choose an on-device voice to hear it.")
    body = json.dumps(dict(model="gpt-4o-mini-tts", voice=profile.split(":")[1], input=text, response_format="pcm"))
    conn = http.client.HTTPSConnection("api.openai.com", timeout=35)
    try:
        conn.request("POST", "/v1/audio/speech", body, {"Authorization": "Bearer " + key,
                     "Content-Type": "application/json"})
        response = conn.getresponse()
        if response.status != 200:
            if response.status in (401, 403):
                raise ValueError("OpenAI declined this key. Check it and try again.")
            raise ValueError(f"OpenAI could not read this reply (HTTP {response.status}).")
        limit = 32 * 1024 * 1024
        pcm = response.read(limit + 1)
        if not pcm or len(pcm) > limit or len(pcm) % 2:
            raise ValueError("Pip received incomplete audio. Try the preview again.")
    finally:
        conn.close()
    audio = io.BytesIO()
    with wave.open(audio, "wb") as wav:
        wav.setparams((1, 2, 24000, 0, "NONE", "not compressed"))
        wav.writeframes(pcm)
    return audio.getvalue()


def selected_wave(text, directory, profile, key):
    if profile.startswith("cloud:"):
        return cloud_audio(text, profile, key)
    kind, _, name = profile.partition(":")
    if kind != "system" or not name:
        raise ValueError("Choose an available voice in Set up Pip.")
    path = Path(directory) / "reply.wav"
    if sys.platform == "darwin":
        subprocess.run(["/usr/bin/say", "-v", name, "--file-format=WAVE", "--data-format=LEI16@22050",
                        "-o", str(path), "-f", "-"], input=text.encode(), check=True, timeout=150)
    else:
        from voice import powershell
        powershell("Add-Type -AssemblyName System.Speech; $s=[System.Speech.Synthesis.SpeechSynthesizer]::new(); "
                   "try {$s.SelectVoice($env:PIP_SYSTEM_VOICE); $s.SetOutputToWaveFile($env:PIP_REPLY_WAV); "
                   "$s.Speak([Console]::In.ReadToEnd())} finally {$s.Dispose()}", text,
                   {"PIP_REPLY_WAV": str(path), "PIP_SYSTEM_VOICE": name})
    return path.read_bytes()
