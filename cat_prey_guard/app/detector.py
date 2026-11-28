"""Bilderkennung: Katze ja/nein und Beute ja/nein.

Version 0.1 nutzt ein CLIP-Modell ohne eigenes Training (Zero-Shot). Das Bild wird mit
Textbeschreibungen verglichen. Das ist für erste Tests und zum Sammeln von Bildern gedacht;
später wird ein eigenes, kleineres Modell mit echten Bildern trainiert.

Leistung: ONNX Runtime mit 8-Bit-quantisiertem Modell (ca. 90 MB Bildteil) statt PyTorch.
Das Textmodell wird nur beim Start gebraucht und danach wieder freigegeben.
"""

import gc
import threading
import time
from pathlib import Path

import numpy as np

MODELLE = Path("/opt/modelle")

# Klassen mit mehreren Beschreibungen; die Merkmale werden je Klasse gemittelt.
KLASSEN = {
    "leer": [
        "a photo of an empty cat flap",
        "a photo of a door with nobody in front of it",
        "a photo of an empty garden path",
        "a photo of a floor and a wall",
    ],
    "katze": [
        "a photo of a cat",
        "a photo of a cat walking towards a cat flap",
        "a close-up photo of a cat's face",
        "a night vision photo of a cat",
    ],
    "katze_maus": [
        "a photo of a cat with a mouse in its mouth",
        "a photo of a cat carrying a dead mouse",
        "a night vision photo of a cat holding a mouse in its mouth",
    ],
    "katze_vogel": [
        "a photo of a cat with a bird in its mouth",
        "a photo of a cat carrying a dead bird",
        "a photo of a cat with feathers in its mouth",
    ],
    "anderes_tier": [
        "a photo of a dog",
        "a photo of a hedgehog",
        "a photo of a fox",
        "a photo of a raccoon",
        "a photo of a marten",
    ],
    "mensch": [
        "a photo of a person",
        "a photo of a person's legs",
    ],
}

ANZEIGE = {
    "leer": "leer",
    "katze": "Katze",
    "katze_maus": "Katze mit Maus",
    "katze_vogel": "Katze mit Vogel",
    "anderes_tier": "anderes Tier",
    "mensch": "Mensch",
}

MITTEL = np.array([0.48145466, 0.4578275, 0.40821073], dtype=np.float32)
STREUUNG = np.array([0.26862954, 0.26130258, 0.27577711], dtype=np.float32)


def _ausgabe(sitzung, ergebnisse, schluessel):
    namen = [o.name for o in sitzung.get_outputs()]
    for i, n in enumerate(namen):
        if schluessel in n:
            return ergebnisse[i]
    return ergebnisse[0]


def vorverarbeiten(bild):
    """Wie CLIP: kürzere Seite auf 224, mittig zuschneiden, normalisieren."""
    from PIL import Image

    bild = bild.convert("RGB")
    b, h = bild.size
    faktor = 224 / min(b, h)
    bild = bild.resize((max(224, round(b * faktor)), max(224, round(h * faktor))), Image.BICUBIC)
    b, h = bild.size
    links, oben = (b - 224) // 2, (h - 224) // 2
    bild = bild.crop((links, oben, links + 224, oben + 224))
    x = (np.asarray(bild, dtype=np.float32) / 255.0 - MITTEL) / STREUUNG
    return x.transpose(2, 0, 1)[None].astype(np.float32)


class Detector:
    def __init__(self, rechenkerne=1):
        self.rechenkerne = max(1, int(rechenkerne))
        self.bereit = False
        self.fehler = None
        self._lock = threading.Lock()
        self._bild = None
        self._textmerkmale = None
        self._namen = list(KLASSEN.keys())

    def _optionen(self):
        import onnxruntime as ort

        o = ort.SessionOptions()
        o.intra_op_num_threads = self.rechenkerne
        o.inter_op_num_threads = 1
        o.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
        return o

    def laden(self):
        try:
            import onnxruntime as ort
            from tokenizers import Tokenizer

            print(f"ONNX Runtime {ort.__version__}, berechne Textmerkmale …", flush=True)
            tok = Tokenizer.from_file(str(MODELLE / "tokenizer.json"))
            text = ort.InferenceSession(str(MODELLE / "text_model_quantized.onnx"), self._optionen(),
                                        providers=["CPUExecutionProvider"])
            eingaben = [i.name for i in text.get_inputs()]
            merkmale = []
            for name in self._namen:
                vektoren = []
                for satz in KLASSEN[name]:
                    ids = np.array([tok.encode(satz).ids], dtype=np.int64)
                    feed = {"input_ids": ids}
                    if "attention_mask" in eingaben:
                        feed["attention_mask"] = np.ones_like(ids)
                    v = _ausgabe(text, text.run(None, feed), "text_embeds")[0]
                    vektoren.append(v / np.linalg.norm(v))
                m = np.mean(vektoren, axis=0)
                merkmale.append(m / np.linalg.norm(m))
            self._textmerkmale = np.stack(merkmale).astype(np.float32)
            del text, tok
            gc.collect()
            print("Lade Bildmodell …", flush=True)
            self._bild = ort.InferenceSession(str(MODELLE / "vision_model_quantized.onnx"), self._optionen(),
                                              providers=["CPUExecutionProvider"])
            self.bereit = True
        except Exception as exc:  # noqa: BLE001
            self.fehler = f"{type(exc).__name__}: {exc}"
            raise

    def analysieren(self, bild):
        """bild: PIL.Image. Gibt Wahrscheinlichkeiten je Klasse und die Rechenzeit zurück."""
        if not self.bereit:
            raise RuntimeError("Modell noch nicht geladen")
        start = time.monotonic()
        x = vorverarbeiten(bild)
        with self._lock:
            v = _ausgabe(self._bild, self._bild.run(None, {"pixel_values": x}), "image_embeds")[0]
        v = v / np.linalg.norm(v)
        logits = 100.0 * (self._textmerkmale @ v)
        e = np.exp(logits - logits.max())
        werte = (e / e.sum()).tolist()
        dauer_ms = int((time.monotonic() - start) * 1000)
        return auswerten(dict(zip(self._namen, werte))), dauer_ms


def auswerten(p):
    """Fasst die Klassen zusammen. Schwellen werden in main.py angewendet."""
    katze = p["katze"] + p["katze_maus"] + p["katze_vogel"]
    beute = p["katze_maus"] + p["katze_vogel"]
    return {
        "klassen": {k: round(v, 4) for k, v in p.items()},
        "katze": round(katze, 4),
        # Beute relativ zur Katze: wie sicher ist Beute, wenn eine Katze da ist?
        "beute": round(beute / katze, 4) if katze > 0 else 0.0,
        "top": max(p, key=p.get),
    }
