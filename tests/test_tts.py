import tempfile
import unittest
import wave
from pathlib import Path

import numpy as np

from tts import TTSError, load_backend
from tts.base import Audio, TTSBackend
from tts.playback import save_wav


class FakeBackend(TTSBackend):
    def stream(self, text):
        for _ in text.split("."):
            yield Audio(np.zeros(1000, dtype=np.float32), 22050)


class TTSTests(unittest.TestCase):
    def test_synthesize_concatena_trozos(self):
        a = FakeBackend().synthesize("uno.dos.tres")
        self.assertEqual(len(a.samples), 3000)
        self.assertAlmostEqual(a.seconds, 3000 / 22050)

    def test_save_wav(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "x" / "a.wav"
            save_wav(Audio(np.zeros(500, dtype=np.float32), 16000), p)
            with wave.open(str(p)) as w:
                self.assertEqual((w.getframerate(), w.getnframes(), w.getnchannels()), (16000, 500, 1))

    def test_backend_desconocido(self):
        with self.assertRaises(TTSError):
            load_backend({"backend": "nada"})

    def test_piper_sin_voz(self):
        with self.assertRaises(TTSError):
            load_backend({"backend": "piper"})


if __name__ == "__main__":
    unittest.main()


class Ánimo(unittest.TestCase):
    def test_avivar_frases_alegres_cortas(self):
        from tts.text import brighten, clean_for_speech
        self.assertEqual(brighten("Listo, tarea agregada."), "Listo, tarea agregada!")
        self.assertEqual(brighten("Hola Dario. Listo, hábito marcado."), "Hola Dario! Listo, hábito marcado!")
        self.assertEqual(clean_for_speech("Listo, tarea agregada.", expressive=True), "Listo, tarea agregada!")
        self.assertEqual(clean_for_speech("Listo, tarea agregada."), "Listo, tarea agregada.")      # apagado por defecto

    def test_no_toca_malas_noticias_preguntas_ni_frases_largas(self):
        from tts.text import brighten
        for t in ("No encontré ese curso.", "¿Agrego la tarea?", "Tu promedio bajó un poco.",
                  "Listo, " + "ya terminé de revisar todas tus notas y tareas pendientes de este ciclo completo."):
            self.assertEqual(brighten(t), t)
