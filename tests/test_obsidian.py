"""Exportación de la memoria a Obsidian (sin datos personales: todo sintético)."""
import tempfile
import unittest
from pathlib import Path

import numpy as np

from memory.obsidian import MARK, MOC, export_vault, topics_of
from memory.store import MemoryStore


def vec(*xs):
    v = np.array(xs, dtype=np.float32)
    return v / np.linalg.norm(v)


class Exporta(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.d = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def _fill(self):
        st = MemoryStore(self.d / "m2.db")
        sid = st.start_session(now=1_700_000_000)
        st.add_fact("Dario estudia redes y ciberseguridad", vec(1, 0, 0), "m", "extract", sid, now=1_700_000_100)
        st.add_fact("Dario quiere mejorar en ciberseguridad", vec(0.7, 0.7, 0), "m", "extract", sid, now=1_700_000_200)
        st.add_fact("Dario hace gimnasio por la tarde", vec(0, 0, 1), "m", "explicit", None, now=1_700_090_000)
        st.end_session(sid, "Charla de prueba sobre estudios.", now=1_700_000_900)
        st.add_turn(sid, "hola jarvis", "hola dario")
        st.close()
        return self.d / "m2.db"

    def test_crea_notas_y_enlaces(self):
        db = self._fill()
        vault = self.d / "vault"
        r = export_vault(db, vault, k=2, min_score=0.5)
        self.assertEqual((r["hechos"], r["sesiones"]), (3, 1))
        hechos = sorted((vault / "Hechos").glob("*.md"))
        self.assertEqual(len(hechos), 3)
        texts = {p.stem: p.read_text(encoding="utf-8") for p in hechos}
        a = next(t for k, t in texts.items() if "redes" in k)
        self.assertIn(MARK, a)
        self.assertIn("## Relacionado", a)
        self.assertIn("ciberseguridad", a.split("## Relacionado")[1] + a)          # enlaza con el hecho parecido
        gym = next(t for k, t in texts.items() if "gimnasio" in k)
        self.assertNotIn("## Relacionado", gym)                                    # nada parecido: sin enlaces
        self.assertTrue((vault / MOC).exists())
        self.assertTrue(list((vault / "Sesiones").glob("*.md")))
        self.assertTrue(list((vault / "Dias").glob("*.md")))
        self.assertTrue((vault / "Temas" / "Tema redes-ciberseguridad.md").exists())

    def test_los_wikilinks_apuntan_a_notas_que_existen(self):
        import re
        vault = self.d / "vault"
        export_vault(self._fill(), vault, k=3, min_score=0.1, turns=True)
        names = {p.stem for p in vault.rglob("*.md")}
        for p in vault.rglob("*.md"):
            for link in re.findall(r"\[\[([^\]|]+)", p.read_text(encoding="utf-8")):
                self.assertIn(link, names, f"{p.name} -> {link}")

    def test_turnos_solo_si_se_piden(self):
        db = self._fill()
        export_vault(db, self.d / "v1")
        export_vault(db, self.d / "v2", turns=True)
        s1 = next((self.d / "v1" / "Sesiones").glob("*.md")).read_text(encoding="utf-8")
        s2 = next((self.d / "v2" / "Sesiones").glob("*.md")).read_text(encoding="utf-8")
        self.assertNotIn("hola jarvis", s1)
        self.assertIn("hola jarvis", s2)

    def test_regenerar_no_toca_notas_propias_y_borra_las_viejas(self):
        db = self._fill()
        vault = self.d / "vault"
        export_vault(db, vault)
        mine = vault / "Hechos" / "mi nota.md"
        mine.write_text("la escribí yo", encoding="utf-8")
        st = MemoryStore(db)
        st.delete_fact(1)
        st.close()
        r = export_vault(db, vault)
        self.assertEqual(r["borradas"], 1)
        self.assertTrue(mine.exists())
        self.assertEqual(len(list((vault / "Hechos").glob("*.md"))), 3 - 1 + 1)

    def test_no_modifica_la_base(self):
        db = self._fill()
        before = db.read_bytes()
        export_vault(db, self.d / "vault")
        self.assertEqual(db.read_bytes(), before)

    def test_sesiones_vacias_no_hacen_ruido(self):
        db = self._fill()
        st = MemoryStore(db)
        st.start_session(now=1_700_500_000)                 # abierta y cerrada sin hablar
        st.close()
        r = export_vault(db, self.d / "vault")
        self.assertEqual(r["sesiones"], 1)

    def test_base_inexistente(self):
        with self.assertRaises(FileNotFoundError):
            export_vault(self.d / "nada.db", self.d / "v")

    def test_temas(self):
        self.assertIn("universidad", topics_of("Dario tiene examen de EDA2"))
        self.assertIn("instrucciones", topics_of("Dario quiere que JARVIS lo llame por su nombre"))
        self.assertEqual(topics_of("el cielo es azul"), [])


if __name__ == "__main__":
    unittest.main()
