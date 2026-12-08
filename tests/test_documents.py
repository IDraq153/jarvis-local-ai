"""Documentos (Fase 4): lectura, citas y servidor, con embeddings y LLM simulados. Datos inventados."""
import io
import json
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

import numpy as np

from documents import DocumentError, Library, Limits, build_messages, cite, extract
from server.api import make_server
from server.service import ChatService
from server.store import ConversationStore

try:
    import pypdfium2
except ImportError:
    pypdfium2 = None


def make_pdf(pages: list[str]) -> bytes:
    """PDF mínimo válido con una línea de texto por página."""
    n = len(pages)
    objects = ["<</Type/Catalog/Pages 2 0 R>>",
               f"<</Type/Pages/Count {n}/Kids[{' '.join(f'{4 + 2 * i} 0 R' for i in range(n))}]>>",
               "<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>"]
    for i, text in enumerate(pages):
        stream = f"BT /F1 12 Tf 50 700 Td ({text}) Tj ET" if text else ""
        objects.append(f"<</Type/Page/Parent 2 0 R/MediaBox[0 0 612 792]/Resources<</Font<</F1 3 0 R>>>>/Contents {5 + 2 * i} 0 R>>")
        objects.append(f"<</Length {len(stream)}>>stream\n{stream}\nendstream")
    out, offsets = b"%PDF-1.4\n", []
    for i, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += f"{i} 0 obj{body}endobj\n".encode("latin-1")
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    out += "".join(f"{o:010d} 00000 n \n" for o in offsets).encode()
    return out + f"trailer<</Size {len(objects) + 1}/Root 1 0 R>>\nstartxref\n{xref}\n%%EOF".encode()


def make_docx() -> bytes:
    w = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    xml = (f'<w:document xmlns:w="{w}"><w:body>'
           '<w:p><w:pPr><w:pStyle w:val="Ttulo1"/></w:pPr><w:r><w:t>Redes</w:t></w:r></w:p>'
           '<w:p><w:r><w:t>Un switch une equipos.</w:t></w:r></w:p>'
           '<w:tbl><w:tr><w:tc><w:p><w:r><w:t>Capa</w:t></w:r></w:p></w:tc><w:tc><w:p><w:r><w:t>2</w:t></w:r></w:p></w:tc></w:tr></w:tbl>'
           '</w:body></w:document>')
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        z.writestr("word/document.xml", xml)
    return out.getvalue()


class FakeEmbedder:
    """Vector = cuántas veces aparece cada tema."""
    model = "falso-emb"
    TOPICS = ("vlan", "router", "gato")

    def embed(self, texts):
        m = np.array([[t.lower().count(k) + 0.01 for k in self.TOPICS] for t in texts], dtype=np.float32)
        return m / np.linalg.norm(m, axis=1, keepdims=True)


class ExtractTest(unittest.TestCase):
    def test_text_and_markdown(self):
        out = extract("a.md", "# VLAN\nSegmenta la red.\n```\n# no es título\n```\n## Router\nEnruta.".encode())
        self.assertEqual([c.label for c in out.chunks], ["sección «VLAN»", "sección «Router»"])
        out = extract("a.txt", "uno\ndos\ntres".encode("utf-16"))
        self.assertEqual((out.chunks[0].label, out.chunks[0].text), ("líneas 1-3", "uno\ndos\ntres"))

    def test_long_text_is_split_with_overlap(self):
        out = extract("a.txt", "\n".join(f"linea {i} " + "x" * 80 for i in range(40)).encode())
        self.assertGreater(len(out.chunks), 3)
        self.assertTrue(all(len(c.text) <= 1100 for c in out.chunks))
        self.assertIn(out.chunks[0].text.split("\n")[-1], out.chunks[1].text)

    def test_docx(self):
        chunk = extract("a.docx", make_docx()).chunks[0]
        self.assertEqual(chunk.label, "sección «Redes»")
        self.assertIn("Capa | 2", chunk.text)

    def test_rejections(self):
        for name, data, limits in [("a.exe", b"x", None), ("a.docx", b"no zip", None), ("a.txt", b"  \n", None),
                                   ("a.txt", b"x" * 50, Limits(max_chars=10))]:
            with self.assertRaises(DocumentError):
                extract(name, data, limits)

    @unittest.skipUnless(pypdfium2, "sin pypdfium2")
    def test_pdf_pages(self):
        out = extract("a.pdf", make_pdf(["La VLAN nativa no lleva etiqueta", "", "Un router conecta redes distintas"]))
        self.assertEqual([c.label for c in out.chunks], ["p. 1", "p. 3"])
        self.assertEqual((out.pages, out.empty_pages), (3, 1))
        with self.assertRaisesRegex(DocumentError, "escaneado"):
            extract("b.pdf", make_pdf(["", ""]))
        with self.assertRaisesRegex(DocumentError, "páginas"):
            extract("c.pdf", make_pdf(["texto largo suficiente"] * 3), Limits(max_pages=2))
        with self.assertRaises(DocumentError):
            extract("d.pdf", b"basura")


class CiteTest(unittest.TestCase):
    FRAGMENTS = [{"document": "a.pdf", "label": f"p. {i}", "text": f"t{i}"} for i in (1, 2, 3)]

    def test_renumbers_and_drops_invalid(self):
        text, sources, status = cite("Uno [3]. Dos [1, 3] y [9]. `v[2]` y arr[0]", self.FRAGMENTS)
        self.assertEqual(text, "Uno [1]. Dos [2][1] y . `v[2]` y arr[0]")
        self.assertEqual([(s["n"], s["label"]) for s in sources], [(1, "p. 3"), (2, "p. 1")])
        self.assertEqual(status, "cited")

    def test_status(self):
        self.assertEqual(cite("No está en los documentos de este chat.", self.FRAGMENTS)[2], "not_found")
        self.assertEqual(cite("Seguro que sí.", self.FRAGMENTS)[2], "unverified")
        self.assertEqual(cite("**Sugerencias (opinión mía):** acorta el perfil.", self.FRAGMENTS)[2], "advice")

    def test_old_marks_do_not_reach_prompt(self):
        history = [{"role": "user", "content": "q"}, {"role": "assistant", "content": "dato [2]."},
                   {"role": "tool", "content": "z"}]
        messages = build_messages("¿y?", self.FRAGMENTS, history)
        self.assertEqual(messages[2]["content"], "dato.")
        self.assertIn("[1] (a.pdf, p. 1)", messages[-1]["content"])


class FakeLLM:
    model = "falso"

    def __init__(self):
        self.seen, self.reply = [], "La nativa va sin etiqueta [1]."

    def stream(self, messages, **kw):
        self.seen.append((messages, kw))
        yield self.reply


class DocumentServerTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = ConversationStore(Path(self.tmp.name) / "c.db")
        self.library = Library(self.store, FakeEmbedder(), Limits(max_mb=0.01, max_docs=2), top_k=2)
        self.llm = FakeLLM()
        self.service = ChatService(self.llm, self.store, documents=self.library)
        self.srv = make_server(self.service, port=0)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.base = f"http://127.0.0.1:{self.srv.server_address[1]}"

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()
        self.store.close()
        self.tmp.cleanup()

    def call(self, path, data=None, headers=None, method=None):
        req = urllib.request.Request(self.base + path, data=data, method=method, headers={"X-IA": "1", **(headers or {})})
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                return r.status, r.read().decode()
        except urllib.error.HTTPError as e:
            with e:
                return e.code, e.read().decode()

    def upload(self, name, data, cid=None):
        path = "/api/documents" + (f"?conversation_id={cid}" if cid else "")
        return self.call(path, data, {"X-Filename": name})

    @staticmethod
    def event(text, name):
        for block in text.split("\n\n"):
            if block.startswith(f"event: {name}\n"):
                return json.loads(block.split("data: ", 1)[1])

    def test_upload_ask_cite_and_delete(self):
        code, text = self.upload("..%2Fapuntes%20VLAN.txt", b"La VLAN nativa no lleva etiqueta.")
        done = self.event(text, "done")
        self.assertEqual((code, done["document"]["name"]), (200, "apuntes VLAN.txt"))
        cid = done["conversation_id"]
        self.assertEqual(self.store.get(cid)["title"], "apuntes VLAN.txt")

        _, text = self.call("/api/chat", json.dumps({"message": "¿qué es la VLAN nativa?", "conversation_id": cid}).encode())
        result = self.event(text, "done")
        self.assertEqual(result["doc_status"], "cited")
        self.assertEqual(result["sources"][0]["document"], "apuntes VLAN.txt")
        self.assertEqual(self.llm.seen[-1][1], {"temperature": 0.2})
        conv = json.loads(self.call(f"/api/conversations/{cid}")[1])
        self.assertEqual(conv["messages"][-1]["sources"][0]["label"], "línea 1")
        self.assertEqual(len(conv["documents"]), 1)
        self.assertNotIn("FRAGMENTOS", json.dumps(self.store.llm_history(cid)))

        other = self.store.create()
        self.assertEqual(self.library.list(other), [])          # cada chat, sus documentos
        self.assertEqual(self.call(f"/api/conversations/{cid}", method="DELETE")[0], 200)
        self.assertEqual(self.store.db.execute("SELECT COUNT(*) FROM chunks").fetchone()[0], 0)

    def test_rejected_upload_leaves_no_chat(self):
        self.assertEqual(self.upload("a.exe", b"x")[0], 400)
        self.assertEqual(self.upload("a.txt", b"x" * 20_000)[0], 400)
        _, text = self.upload("a.docx", b"roto")
        self.assertIn("docx", self.event(text, "error")["error"])
        self.assertEqual(self.store.recent(), [])
        self.assertEqual(self.call("/api/documents", b"hola", {"X-Filename": "a.txt", "X-IA": "0"})[0], 403)

    def test_duplicates_limit_and_remove(self):
        cid = self.event(self.upload("a.txt", b"uno")[1], "done")["conversation_id"]
        self.assertEqual(self.upload("a.txt", b"uno", cid)[0], 400)
        self.upload("b.txt", b"dos", cid)
        self.assertEqual(self.upload("c.txt", b"tres", cid)[0], 400)
        did = self.library.list(cid)[0]["id"]
        self.assertEqual(self.call(f"/api/conversations/{cid}/documents/{did}", method="DELETE")[0], 200)
        self.assertEqual([d["name"] for d in self.library.list(cid)], ["b.txt"])

    def test_shutdown_needs_confirmation(self):
        self.assertEqual(self.call("/api/shutdown", b'{"confirm": false}')[0], 404)
        self.assertEqual(self.call("/api/shutdown", b'{"confirm": true}', {"X-IA": "0"})[0], 403)
        self.assertEqual(self.call("/api/shutdown", b'{"confirm": true}')[0], 200)

    def test_search_picks_relevant_and_asked_page(self):
        cid = self.store.create()
        for name, topic in [("v.txt", "vlan "), ("r.txt", "router ")]:
            self.library.add(cid, name, (topic * (1500 // len(topic))).encode())
        found = self.library.search(cid, "háblame del router", full_chars=100)
        self.assertEqual({f["document"] for f in found}, {"r.txt"})
        found = self.library.search(cid, "¿y para qué sirve?", previous="qué es una vlan", full_chars=100)
        self.assertEqual({f["document"] for f in found}, {"v.txt"})


if __name__ == "__main__":
    unittest.main()
