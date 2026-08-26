"""End-to-end check of the cloud/remote Whisper backend against a real HTTP server.

Unlike test_stt.py's mocked urlopen tests, this spins up a genuine
http.server and parses the request with the stdlib email module (independent
of our own multipart-encoding code), so it catches wire-format bugs that a
mocked test cannot: malformed multipart, wrong content-type, wrong field
names, or a WAV file the server can't actually decode. No network access is
used — everything runs on 127.0.0.1.
"""

import email
import io
import json
import struct
import threading
import wave
from http.server import BaseHTTPRequestHandler, HTTPServer
from unittest import mock

import numpy as np
import pytest

from dictawave.config import Config
from dictawave.daemon import Daemon
from dictawave.stt import CloudWhisperEngine, STTError
from dictawave.types import AudioChunk, DaemonState, DictationSession
from dictawave.vad import FRAME_BYTES


class _Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        body = self.rfile.read(int(self.headers["Content-Length"]))
        msg = email.message_from_bytes(
            f"Content-Type: {self.headers['Content-Type']}\r\n\r\n".encode() + body
        )
        fields = {
            part.get_param("name", header="content-disposition"): part.get_payload(
                decode=True
            )
            for part in msg.get_payload()
        }
        self.server.received = {
            "model": fields.get("model", b"").decode(),
            "language": fields.get("language", b"").decode(),
            "auth": self.headers.get("Authorization"),
            "wav": fields["file"],
        }
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(json.dumps({"text": "testing comma it works"}).encode())


@pytest.fixture
def live_server():
    server = HTTPServer(("127.0.0.1", 0), _Handler)
    server.received = {}
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server, f"http://127.0.0.1:{server.server_port}/v1/audio/transcriptions"
    server.shutdown()


def test_cloud_engine_round_trips_through_a_real_server(live_server):
    server, endpoint = live_server
    engine = CloudWhisperEngine(endpoint, "whisper-1", "en", api_key="sk-test")
    audio = np.sin(2 * np.pi * 440 * np.linspace(0, 1, 16000, dtype=np.float32)).astype(
        np.float32
    )

    text = engine.transcribe(audio)

    assert text == "testing, it works"
    assert server.received["model"] == "whisper-1"
    assert server.received["language"] == "en"
    assert server.received["auth"] == "Bearer sk-test"
    with wave.open(io.BytesIO(server.received["wav"]), "rb") as wf:
        assert (
            wf.getnchannels(),
            wf.getframerate(),
            wf.getsampwidth(),
            wf.getnframes(),
        ) == (
            1,
            16000,
            2,
            16000,
        )


def test_cloud_engine_raises_stterror_when_unreachable():
    engine = CloudWhisperEngine("http://127.0.0.1:1/nope", "whisper-1", "en")
    with pytest.raises(STTError):
        engine.transcribe(np.zeros(1600, dtype=np.float32))


def test_daemon_falls_back_to_a_real_cloud_server(live_server):
    """Local STT raises -> daemon retries on the real HTTP server -> text is injected."""
    _, endpoint = live_server

    def loud_chunk() -> bytes:
        samples = FRAME_BYTES // 2 * 4
        return struct.pack(f"<{samples}h", *([14000, -14000] * (samples // 2)))

    config = Config(key="KEY_RIGHTCTRL", cloud_enabled=True, cloud_endpoint=endpoint)
    daemon = Daemon(config)
    daemon.stt = mock.Mock()
    daemon.stt.transcribe.side_effect = STTError(
        "simulated: no local whisper installed"
    )
    daemon.stt.is_ready.return_value = True
    daemon.injector = mock.Mock()
    daemon.injector.password_field_focused.return_value = False
    daemon.injector.inject.return_value = True
    daemon.hud = mock.Mock()
    daemon.state = DaemonState.DICTATING
    daemon._session = DictationSession()
    daemon._session.end_reason = "manual"
    daemon._audio_queue.put(AudioChunk(data=loud_chunk()))
    daemon._audio_queue.put(AudioChunk(data=b"", is_final=True))

    with (
        mock.patch("dictawave.daemon.play_start"),
        mock.patch("dictawave.daemon.play_stop"),
    ):
        daemon._session_worker()

    daemon.injector.inject.assert_called_with("testing, it works ")
