"""Friday's voice, heard back by Friday's own ears. Needs the speech models from setup."""
import re
import time

import pytest

from friday import voice

pytestmark = pytest.mark.skipif(not (voice.WHISPER.exists() and voice.KOKORO.exists()), reason="run setup first")


@pytest.fixture(scope="module")
def pair():
    levels = lambda v: None
    return voice.Voice("emma", 1.05, levels), voice.Ears(levels)


@pytest.mark.parametrize("sentence, needed", [
    ("Tell Rahul that I'll be ten minutes late.", ["tell rahul", "minutes late"]),
    ("Schedule a dentist appointment next Tuesday at five thirty.", ["dentist appointment next tuesday", "5 30|five thirty"]),
    ("Open YouTube.", ["open you ?tube"]),
    ("Send it.", ["send it"]),
])
def test_round_trip(pair, sentence, needed):
    speaker, ears = pair
    start = time.perf_counter()
    sound = speaker.sound(sentence)
    middle = time.perf_counter()
    text = ears.text(sound, speaker.model.sample_rate)
    print(f"{text!r}: spoke {len(sound) / speaker.model.sample_rate:.1f}s of sound in {middle - start:.1f}s, heard it in {time.perf_counter() - middle:.1f}s")
    heard = " ".join(re.sub(r"[^\w\s']", " ", text.lower()).split())
    assert all(re.search(n, heard) for n in needed), text


def test_silence_is_nothing(pair):
    import numpy as np
    assert pair[1].text(np.zeros(32000, np.float32)) == ""


def test_sentences():
    assert voice.sentences("Hi. See https://x.y/z **now**! 5.30 is fine") == ["Hi.", "See  now!", "5.30 is fine"]
