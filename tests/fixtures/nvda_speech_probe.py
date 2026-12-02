"""NVDA scratchpad plugin for Pip's disposable runner, using the silent synthesizer."""
import json
import os
from pathlib import Path

import api
import core
import globalPluginHandler
from speech.extensions import pre_speech

REPORT = Path(os.environ["PIP_READER_EVENTS"])
PID = int(os.environ["PIP_READER_PID"])
LABELS = ("Project name", "Next action", "Save checkpoint", "Quick note", "Search saved items",
          "Selected save details", "Pause / resume capture", "copper bracket")


def record(event, value):
    with REPORT.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps([event, value]) + "\n")


class GlobalPlugin(globalPluginHandler.GlobalPlugin):
    def __init__(self):
        super().__init__()
        pre_speech.register(self.speech)
        core.postNvdaStartup.register(self.ready)

    def ready(self):
        record("ready", True)

    def speech(self, speechSequence=None, **kwargs):
        if getattr(api.getFocusObject(), "processID", None) == PID:
            words = " ".join(s for s in speechSequence or [] if isinstance(s, str))
            for label in LABELS:
                if label.casefold() in words.casefold():
                    record("spoken", label)

    def event_gainFocus(self, obj, nextHandler):
        if obj.processID == PID and obj.name in LABELS:
            record("focus", [obj.name, obj.role.name])
        nextHandler()

    def terminate(self):
        core.postNvdaStartup.unregister(self.ready)
        pre_speech.unregister(self.speech)
        super().terminate()
