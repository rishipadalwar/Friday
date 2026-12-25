"""Ears and voice. Speech to text (Whisper) and text to speech (Kokoro) both run on the processor,
which leaves the graphics card to the language model."""
import queue
import re
import threading

import numpy as np

from .config import MODELS

RATE = 16000
WHISPER, KOKORO = MODELS / "sherpa-onnx-whisper-small.en", MODELS / "kokoro-en-v0_19"
VOICES = {"bella": 1, "nicole": 2, "sarah": 3, "sky": 4, "emma": 7, "isabella": 8}
SPOKEN = {"VS Code": "V S Code", "WhatsApp": "Whats App", "Gmail": "G mail"}


class Rests:
    """Loads its model when first needed, and lets it go again."""
    _model = None

    def __init__(self):
        self._loading = threading.Lock()
        self.wake()

    def wake(self):
        with self._loading:
            if self._model is None:
                self._model = self._load()
            return self._model

    def rest(self):
        with self._loading:
            self._model = None

    @property
    def model(self):
        return self._model or self.wake()


class Ears(Rests):
    """Records while the key is held, then turns it into text."""

    def __init__(self, on_level):
        self.on_level, self._stream, self._parts = on_level, None, []
        super().__init__()

    def _load(self):
        import sherpa_onnx
        part = lambda name: str(WHISPER / f"small.en-{name}")
        return sherpa_onnx.OfflineRecognizer.from_whisper(
            encoder=part("encoder.int8.onnx"), decoder=part("decoder.int8.onnx"), tokens=part("tokens.txt"), num_threads=6)

    def start(self):
        import sounddevice as sd
        self._parts = []
        self._stream = sd.InputStream(samplerate=RATE, channels=1, dtype="float32", blocksize=800, callback=self._hear)
        self._stream.start()

    def _hear(self, block, *_):
        self._parts.append(block[:, 0].copy())
        self.on_level(loudness(block))

    def stop(self) -> np.ndarray:
        if self._stream:
            self._stream.stop()
            self._stream.close()
            self._stream = None
        return np.concatenate(self._parts) if self._parts else np.zeros(0, np.float32)

    def text(self, sound: np.ndarray, rate: int = RATE) -> str:
        # Whisper invents words for silence, so don't ask it about recordings with no speech in them.
        if len(sound) < rate * .3 or np.sqrt(np.mean(sound ** 2)) < .0015:
            return ""
        stream = self.model.create_stream()
        stream.accept_waveform(rate, np.concatenate([sound[:rate * 28], np.zeros(rate // 2, np.float32)]))
        self.model.decode_stream(stream)
        return re.sub(r"\[[^\]]*\]|\([^)]*\)", "", stream.result.text).strip()


def loudness(block) -> float:
    return min(1.0, float(np.sqrt(np.mean(np.square(block)))) * 9)


def sentences(text: str) -> list[str]:
    text = re.sub(r"https?://\S+|[*_#`]", "", text)
    for written, spoken in SPOKEN.items():
        text = text.replace(written, spoken)
    return [s for s in re.split(r"(?<=[.!?])\s+|\n+", text.strip()) if re.search(r"\w", s)]


class Voice(Rests):
    """Speaks one sentence while preparing the next, so replies start quickly."""

    def __init__(self, voice: str, speed: float, on_level, volume: int = 100):
        self.sid, self.speed, self.on_level = VOICES.get(voice, VOICES["emma"]), speed, on_level
        self.volume = volume
        self._stop = threading.Event()
        super().__init__()

    def _load(self):
        import sherpa_onnx as so
        kokoro = so.OfflineTtsKokoroModelConfig(model=str(KOKORO / "model.onnx"), voices=str(KOKORO / "voices.bin"), tokens=str(KOKORO / "tokens.txt"), data_dir=str(KOKORO / "espeak-ng-data"))
        return so.OfflineTts(so.OfflineTtsConfig(model=so.OfflineTtsModelConfig(kokoro=kokoro, num_threads=6)))

    def tune(self, settings):
        self.sid, self.speed, self.volume = VOICES.get(settings.voice, VOICES["emma"]), settings.voice_speed, settings.volume

    def sound(self, sentence: str) -> np.ndarray:
        return np.array(self.model.generate(sentence, sid=self.sid, speed=self.speed).samples, dtype=np.float32)

    def say(self, text: str, started=lambda: None):
        """Speak and return when finished, or as soon as hush() is called."""
        import sounddevice as sd
        self._stop.clear()
        ready: queue.Queue = queue.Queue()

        def prepare():
            for sentence in sentences(text):
                if self._stop.is_set():
                    break
                ready.put(self.sound(sentence))
            ready.put(None)

        threading.Thread(target=prepare, daemon=True).start()
        with sd.OutputStream(samplerate=self.model.sample_rate, channels=1, dtype="float32") as out:
            first, size = True, self.model.sample_rate // 25
            while (sound := ready.get()) is not None:
                if first:
                    started()
                    first = False
                for i in range(0, len(sound), size):
                    if self._stop.is_set():
                        break
                    self.on_level(loudness(sound[i:i + size]))
                    out.write(sound[i:i + size].reshape(-1, 1) * (self.volume / 100) ** 2)      # squared, so half sounds like half
                if self._stop.is_set():
                    break
            if self._stop.is_set():
                out.abort()
        self.on_level(0)

    def hush(self):
        self._stop.set()
