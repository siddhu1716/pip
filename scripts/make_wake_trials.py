"""Create labelled synthetic stimuli without using the microphone or playing audio."""
import argparse
import csv
import hashlib
import json
import os
from pathlib import Path
import random
import subprocess
import tempfile
import wave

import numpy as np


RATE = 16000
SEED = 1716
WAKE = ("hey Pip", "hello Pip")
NEAR = ("hey Pete", "hello Pete", "hey Phil", "hello Phillip", "hey pick",
        "hello tip", "a pip", "hey ship", "hello chip", "paper clip")
OTHER = ("Please save the project", "Good morning", "Open the notes",
         "What time is it", "Put it on the desk", "Take a picture",
         "The train is late", "Read the next page", "Tell me about it", "Turn off the light")

SYNTHESIZE = r"""
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Speech
$s = [System.Speech.Synthesis.SpeechSynthesizer]::new()
try {
    $voices = @($s.GetInstalledVoices() | Where-Object {
        $_.Enabled -and $_.VoiceInfo.Culture.TwoLetterISOLanguageName -eq 'en'
    } | ForEach-Object { $_.VoiceInfo.Name } | Sort-Object)
    if (!$voices.Count) { throw 'Install an English Windows speech voice.' }
    $format = [System.Speech.AudioFormat.SpeechAudioFormatInfo]::new(16000,
        [System.Speech.AudioFormat.AudioBitsPerSample]::Sixteen,
        [System.Speech.AudioFormat.AudioChannel]::Mono)
    $items = Get-Content -LiteralPath $env:PIP_STIMULI_SPEC -Raw -Encoding UTF8 | ConvertFrom-Json
    foreach ($item in $items) {
        $voice = $voices[$item.voice_slot % $voices.Count]
        $s.SelectVoice($voice)
        $s.Rate = $item.rate
        $s.SetOutputToWaveFile($item.file,$format)
        $s.Speak($item.text)
        $s.SetOutputToNull()
    }
    [Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
    ConvertTo-Json -InputObject $voices -Compress
} finally { $s.Dispose() }
"""


def trial_specs():
    specs = []
    for group, count, phrases in (("wake",200,WAKE), ("near miss",150,NEAR),
                                  ("other speech",150,OTHER), ("noise",100,())):
        for i in range(count):
            phrase = phrases[i % len(phrases)] if phrases else ""
            cycle = i // max(1,len(phrases))
            specs.append((group, phrase, cycle % 2, (-2,-1,0,1,2)[(cycle // 2) % 5]))
    random.Random(SEED).shuffle(specs)
    return specs


def synthesize(inputs, scratch):
    jobs = [dict(text=text, voice_slot=slot, rate=rate, file=str(scratch / f"{i}.wav"))
            for i,(text,slot,rate) in enumerate(inputs)]
    spec = scratch / "voices.json"
    spec.write_text(json.dumps(jobs),encoding="utf-8")
    run = subprocess.run(["powershell.exe","-NoProfile","-NonInteractive","-Command",SYNTHESIZE],
                         env={**os.environ,"PIP_STIMULI_SPEC":str(spec)},capture_output=True,
                         encoding="utf-8",check=True,creationflags=subprocess.CREATE_NO_WINDOW)
    voices = json.loads(run.stdout)
    sounds = {}
    for key, job in zip(inputs,jobs):
        with wave.open(job["file"],"rb") as src:
            pcm = np.frombuffer(src.readframes(src.getnframes()),dtype="<i2").astype(float)
        audible = np.flatnonzero(np.abs(pcm) >= max(32, .008*np.abs(pcm).max()))
        if not len(audible):
            raise ValueError("The speech synthesizer produced a silent utterance.")
        sounds[key] = pcm[audible[0]:audible[-1]+1]
    return voices, sounds


def write_stimuli(folder):
    folder.mkdir(parents=True,exist_ok=True)
    if any(folder.iterdir()):
        raise ValueError("Choose an empty output directory for the generated corpus.")
    specs = trial_specs()
    rng = np.random.default_rng(SEED)
    keys = sorted({(text,slot,rate) for _,text,slot,rate in specs if text})
    with tempfile.TemporaryDirectory() as temp:
        voices,sounds = synthesize(keys,Path(temp))
    fields = ("id","file","expected","wake_start_ms","wake_end_ms","category","text","voice","rate","sha256")
    with (folder/"manifest.csv").open("x",encoding="utf-8",newline="") as manifest:
        rows = csv.DictWriter(manifest,fieldnames=fields)
        rows.writeheader()
        for index,(group,text,slot,rate) in enumerate(specs):
            ident = f"pip-{index+1:03}"
            head = int(rng.uniform(.18,.85)*RATE)
            sample = sounds[(text,slot,rate)] if text else np.zeros(RATE)
            n = head+len(sample)+int(rng.uniform(.65,1.15)*RATE)
            noise = rng.normal(0,1,n)
            if index%3 == 1:
                noise = np.convolve(noise,np.ones(9)/3,mode="same")
            elif index%3 == 2:
                noise += np.sin(np.arange(n)*2*np.pi*rng.choice((50,60,100,120))/RATE)
            audio = noise*rng.uniform(5,160 if text else 520)
            audio[head:head+len(sample)] += sample*rng.uniform(.35,1.05)
            filename = folder / (ident+".wav")
            with wave.open(str(filename),"wb") as wav:
                wav.setparams((1,2,RATE,0,"NONE","not compressed"))
                wav.writeframes(np.clip(audio,-32768,32767).astype("<i2").tobytes())
            rows.writerow(dict(id=ident,file=filename.name,expected="wake" if group=="wake" else "noise",
                wake_start_ms=round(1000*head/RATE,2) if group=="wake" else "",
                wake_end_ms=round(1000*(head+len(sample))/RATE,2) if group=="wake" else "",
                category=group,text=text,voice=voices[slot%len(voices)] if text else "",rate=rate if text else "",
                sha256=hashlib.sha256(filename.read_bytes()).hexdigest()))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder",type=Path)
    write_stimuli(parser.parse_args().folder)
