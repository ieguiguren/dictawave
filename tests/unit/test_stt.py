"""Unit tests for spoken punctuation keyword resolution (T013, SC-005)."""

import pytest

from dictawave.stt import WhisperEngine, _is_hallucination, resolve_punctuation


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
            {"text": " Gracias.", "no_speech_prob": 0.9, "avg_logprob": -0.3},  # silence
            {"text": " quiero probar como va", "no_speech_prob": 0.1, "avg_logprob": -0.4},
            {"text": " Gracias. Gracias.", "no_speech_prob": 0.1, "avg_logprob": -0.4},  # repeat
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
