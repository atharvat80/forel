#!/usr/bin/env python3
"""Stand-in for Codex's voice helper. Opens no device and refuses any request
that the real one would refuse: out of order, or before the last reply."""

import array
import fcntl
import json
import os
import struct
import sys
import termios
import time

COMMIT = "0123456789abcdef0123456789abcdef01234567"
if sys.argv[1:] == ["--build-commit"]:
    print(COMMIT)
    sys.exit(0)
assert os.environ["GST_REGISTRY"] == "/dev/null" and os.environ["GST_PLUGIN_PATH"] == ""
assert os.path.isfile("codex-resources/voice/bin/codex-voice-host"), os.getcwd()
LOG = os.environ["VOICE_LOG"]


def note(text):
    with open(LOG, "a") as f:
        f.write(text + "\n")


def read(n):
    data = b""
    while len(data) < n:
        part = os.read(0, n - len(data))
        if not part:
            note("eof")
            sys.exit(0)
        data += part
    return data


def setting(name):
    try:
        with open(f"{LOG}.{name}") as f:
            return f.read().strip()
    except FileNotFoundError:
        return ""


with open(f"{LOG}.pid", "w") as f:
    f.write(str(os.getpid()))
done = set()
while True:
    (size,) = struct.unpack(">I", read(4))
    assert 0 < size <= 131072
    message = json.loads(read(size))
    kind = message.pop("type")
    if kind != "inspectAudio":
        note(json.dumps([kind, message], ensure_ascii=False))
    # A slow helper. It has the request and answers once the test says so.
    if setting("hold") == kind:
        note("held")
        while setting("hold") == kind:
            time.sleep(0.005)
    if setting("fail") == kind:
        os.remove(f"{LOG}.fail")
        sys.exit(9)
    # Bytes that already wait here were sent before this reply.
    time.sleep(0.005)
    more = array.array("i", [0])
    fcntl.ioctl(0, termios.FIONREAD, more)
    if more[0]:
        note("overlap")
    if kind == "hello":
        assert not done and message == {"protocol": 1, "buildCommit": COMMIT}
        reply = {"type": "ready"}
    elif kind == "initializeRuntime":
        assert done == {"hello"}
        reply = {"type": "runtimeReady"}
    elif kind == "claimVoice":
        assert bytes(message["lockPath"]["Unix"]).endswith(b"/com.openai.codex/voice.lock")
        if setting("claim") == "taken":
            time.sleep(60)
        reply = {"type": "voiceClaimed"}
    elif kind == "startTransport":
        assert "claimVoice" in done
        reply = {"type": "offer", "sdp": "offer-sdp\r\n"}
    elif kind == "applyAnswer":
        assert "startTransport" in done and message == {"sdp": "answer-sdp\r\n"}
        reply = {"type": "transportReady"}
    elif kind == "openDevices":
        assert "applyAnswer" in done and set(message["selection"]) == {"microphone", "speaker", "channel"}
        reply = {"type": "devicesOpened"}
    elif kind == "setAudioControls":
        assert "openDevices" in done and set(message["controls"]) == {"microphoneMuted", "speakerSuppressed"}
        reply = {"type": "audioControlsApplied"}
    elif kind == "inspectAudio":
        assert "setAudioControls" in done and not message
        mic, speaker = (setting("peaks") or "300 0").split()
        reply = {"type": "audioState", "state": {"microphonePeak": int(mic), "speakerPeak": int(speaker)}}
    elif kind == "listDevices":
        names = ["Desk Mic", "AirPods"] if message == {"kind": "input"} else ["Speakers"]
        reply = {
            "type": "deviceList",
            "devices": [dict(name=n, channels=1, isDefault=i == 0) for i, n in enumerate(names)],
        }
    elif kind == "close":
        reply = {"type": "closed"}
    else:
        raise AssertionError(kind)
    done.add(kind)
    raw = json.dumps(reply).encode()
    raw = struct.pack(">I", len(raw)) + raw
    # A reply can arrive in pieces.
    os.write(1, raw[:3])
    os.write(1, raw[3:])
    if kind == "close":
        sys.exit(0)
