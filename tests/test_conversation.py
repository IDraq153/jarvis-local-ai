"""Pruebas de un turno de conversación por texto, sin modelos.
Ejecutar: python -m unittest discover -s tests -v
"""
import unittest

from core.conversation import Conversation, parse_command, trim_history
from llm import LLMError

SYS = {"role": "system", "content": "s"}


class FakeLLM:
    def __init__(self, chunks=("Hola, ", "Dario."), fail=False):
        self.chunks, self.fail, self.seen = chunks, fail, []

    def stream(self, messages, **kw):
        self.seen.append(list(messages))
        if self.fail:
            raise LLMError("servidor caído")
        yield from self.chunks


def make(llm=None, history=None, **kw):
    return Conversation(llm=llm or FakeLLM(), history=history if history is not None else [dict(SYS)], **kw)


class TestHelpers(unittest.TestCase):
    def test_comandos(self):
        self.assertEqual(parse_command("¡Salir!"), "exit")
        self.assertEqual(parse_command("Adiós"), "exit")
        self.assertEqual(parse_command("olvida todo"), "reset")
        self.assertIsNone(parse_command("quiero salir a correr"))

    def test_trim_history(self):
        h = [dict(SYS)]
        for i in range(10):
            h += [{"role": "user", "content": f"u{i}"}, {"role": "assistant", "content": f"a{i}"}]
        t = trim_history(h, 3)
        self.assertEqual(len(t), 7)
        self.assertEqual(t[0], SYS)
        self.assertEqual(t[1]["content"], "u7")
        self.assertEqual(trim_history(h[:5], 3), h[:5])
        self.assertEqual(len(h), 21)                   # no modifica el original


class TestConversation(unittest.TestCase):
    def test_turno_normal(self):
        said = []
        conv = make(on_text=said.append)
        t = conv.send("¿qué hora es?")
        self.assertEqual((t.kind, t.reply), ("reply", "Hola, Dario."))
        self.assertEqual("".join(said), t.reply)
        self.assertEqual([h["role"] for h in conv.history], ["system", "user", "assistant"])

    def test_vacio_salir_y_reset(self):
        self.assertEqual(make().send("   ").kind, "silence")
        self.assertEqual(make().send("salir").kind, "exit")
        conv = make(history=[dict(SYS), {"role": "user", "content": "a"}, {"role": "assistant", "content": "b"}])
        self.assertEqual(conv.send("reinicia").kind, "reset")
        self.assertEqual(conv.history, [SYS])

    def test_error_del_llm_deja_el_historial_limpio(self):
        conv = make(llm=FakeLLM(fail=True))
        t = conv.send("hola jarvis")
        self.assertEqual(t.kind, "error")
        self.assertIn("caído", t.error)
        self.assertEqual(conv.history, [SYS])

    def test_el_llm_solo_ve_los_ultimos_turnos(self):
        h = [dict(SYS)]
        for i in range(10):
            h += [{"role": "user", "content": f"u{i}"}, {"role": "assistant", "content": f"a{i}"}]
        llm = FakeLLM()
        conv = make(llm=llm, history=h, max_turns=2)
        conv.send("pregunta nueva sobre redes")
        self.assertEqual(len(llm.seen[0]), 1 + 4 + 1)  # sistema + 2 intercambios previos + pregunta nueva
        self.assertEqual(llm.seen[0][-1]["content"], "pregunta nueva sobre redes")
        self.assertEqual(len(conv.history), 23)           # el historial completo se conserva


if __name__ == "__main__":
    unittest.main()
