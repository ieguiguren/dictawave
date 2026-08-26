"""Unit tests for spoken punctuation keyword resolution (T013, SC-005)."""

import json
import wave
from io import BytesIO
from unittest import mock

import numpy as np
import pytest

from dictawave.stt import (
    CloudWhisperEngine,
    STTError,
    WhisperEngine,
    _encode_wav_pcm16,
    _is_hallucination,
    resolve_punctuation,
)


def test_hallucination_known_phrases():
    assert _is_hallucination("Gracias.")
    assert _is_hallucination("gracias")
    assert _is_hallucination("Thank you.")
    assert _is_hallucination("¡Gracias por ver el video!")


def test_hallucination_repeated_word():
    assert _is_hallucination("Gracias. Gracias. Gracias.")
    assert _is_hallucination("you you you you")


def test_real_text_not_flagged():
    assert not _is_hallucination("quiero probar como va")
    assert not _is_hallucination("hola qué tal")


def test_filter_segments_drops_silence_and_repeats():
    result = {
        "text": "ignored aggregate",
        "segments": [
            {
                "text": " Gracias.",
                "no_speech_prob": 0.9,
                "avg_logprob": -0.3,
            },  # silence
            {
                "text": " quiero probar como va",
                "no_speech_prob": 0.1,
                "avg_logprob": -0.4,
            },
            {
                "text": " Gracias. Gracias.",
                "no_speech_prob": 0.1,
                "avg_logprob": -0.4,
            },  # repeat
        ],
    }
    assert WhisperEngine._filter_segments(result) == "quiero probar como va"


@pytest.mark.parametrize(
    "spoken,expected",
    [
        ("hello comma this is a test period", "hello, this is a test."),
        ("are you sure question mark", "are you sure?"),
        ("wow exclamation mark", "wow!"),
        ("first line new line second line", "first line\nsecond line"),
        ("the list colon eggs comma milk", "the list: eggs, milk"),
        ("wait semicolon then go", "wait; then go"),
        ("no punctuation here", "no punctuation here"),
    ],
)
def test_resolve_punctuation(spoken, expected):
    assert resolve_punctuation(spoken) == expected


def test_case_insensitive():
    assert resolve_punctuation("hello COMMA world PERIOD") == "hello, world."


def test_multiword_keyword_precedence():
    # "question mark" must win over a bare "mark" (no bare mark keyword exists)
    assert resolve_punctuation("really question mark") == "really?"


def test_empty_string():
    assert resolve_punctuation("") == ""


@pytest.mark.parametrize(
    "spoken,expected",
    [
        ("hola coma qué tal punto", "hola, qué tal."),
        ("estás seguro signo de interrogación", "estás seguro?"),
        ("primera línea nueva línea segunda línea", "primera línea\nsegunda línea"),
        ("la lista dos puntos huevos coma leche", "la lista: huevos, leche"),
        ("espera punto y coma luego sigue", "espera; luego sigue"),
        ("sin puntuación aquí", "sin puntuación aquí"),
    ],
)
def test_resolve_punctuation_spanish(spoken, expected):
    assert resolve_punctuation(spoken, language="es") == expected


def test_spanish_punto_y_coma_precedence():
    # "punto y coma" must win over bare "punto"/"coma"
    assert resolve_punctuation("uno punto y coma dos", language="es") == "uno; dos"


def test_encode_wav_pcm16_roundtrip():
    audio = np.array([0.0, 0.5, -0.5, 1.0, -1.0], dtype=np.float32)
    wav_bytes = _encode_wav_pcm16(audio, sample_rate=16000)
    with wave.open(BytesIO(wav_bytes), "rb") as wf:
        assert wf.getnchannels() == 1
        assert wf.getsampwidth() == 2
        assert wf.getframerate() == 16000
        assert wf.getnframes() == len(audio)


def _fake_urlopen_response(payload: dict):
    body = json.dumps(payload).encode("utf-8")
    cm = mock.MagicMock()
    cm.__enter__.return_value.read.return_value = body
    return cm


def test_cloud_engine_transcribe_success():
    engine = CloudWhisperEngine(
        "https://example.com/v1/audio/transcriptions", "whisper-1", "en"
    )
    with mock.patch("dictawave.stt.urllib.request.urlopen") as urlopen:
        urlopen.return_value = _fake_urlopen_response(
            {"text": "hello comma world period"}
        )
        text = engine.transcribe(np.zeros(1600, dtype=np.float32))
    assert text == "hello, world."
    request = urlopen.call_args[0][0]
    assert request.full_url == "https://example.com/v1/audio/transcriptions"
    assert b'name="model"' in request.data
    assert b'name="file"; filename="audio.wav"' in request.data


def test_cloud_engine_sends_bearer_token_when_api_key_set():
    engine = CloudWhisperEngine(
        "https://example.com/v1/audio/transcriptions",
        "whisper-1",
        "en",
        api_key="secret",
    )
    with mock.patch("dictawave.stt.urllib.request.urlopen") as urlopen:
        urlopen.return_value = _fake_urlopen_response({"text": "ok"})
        engine.transcribe(np.zeros(1600, dtype=np.float32))
    request = urlopen.call_args[0][0]
    assert request.get_header("Authorization") == "Bearer secret"


def test_cloud_engine_wraps_network_errors_as_stterror():
    engine = CloudWhisperEngine(
        "https://example.com/v1/audio/transcriptions", "whisper-1", "en"
    )
    with mock.patch(
        "dictawave.stt.urllib.request.urlopen", side_effect=OSError("boom")
    ):
        with pytest.raises(STTError):
            engine.transcribe(np.zeros(1600, dtype=np.float32))
