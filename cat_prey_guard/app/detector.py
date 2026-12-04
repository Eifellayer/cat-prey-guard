"""Bilderkennung: Katze ja/nein und Beute ja/nein.

Version 0.1 nutzt ein CLIP-Modell ohne eigenes Training (Zero-Shot). Das Bild wird mit
Textbeschreibungen verglichen. Das ist für erste Tests und zum Sammeln von Bildern gedacht;
später wird ein eigenes, kleineres Modell mit echten Bildern trainiert.

Leistung: ONNX Runtime mit 8-Bit-quantisiertem Modell (ca. 90 MB Bildteil) statt PyTorch.
Das Textmodell wird nur gebraucht, wenn sich die Beschreibungen geändert haben. Die daraus
berechneten Textmerkmale werden gespeichert und bei späteren Starts direkt geladen.
"""

import ctypes
import gc
import hashlib
import json
import threading
import time
from pathlib import Path

import numpy as np

MODELLE = Path("/opt/modelle")
# Zwischenspeicher für die Textmerkmale (überlebt Neustarts und Updates der App).
TEXTMERKMALE = Path("/data/textmerkmale.npy")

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
        "a photo of a marten",
    ],
    # Eigene Klasse, weil ein Waschbär die Klappe von außen aufziehen kann und gemeldet werden soll.
    "waschbaer": [
        "a photo of a raccoon",
        "a night vision photo of a raccoon",
        "a photo of a raccoon in front of a cat flap",
        "a photo of a raccoon's face with its black mask",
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
    "waschbaer": "Waschbär",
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
        # Kein eigener Speichervorrat: spart dauerhaft Arbeitsspeicher, kostet kaum Rechenzeit.
        o.enable_cpu_mem_arena = False
        o.enable_mem_pattern = False
        return o

    def _schluessel(self):
        """Kennung aus Beschreibungen und Textmodell; ändert sich eins davon, wird neu berechnet."""
        modell = MODELLE / "text_model_quantized.onnx"
        groesse = modell.stat().st_size if modell.exists() else 0
        roh = json.dumps({"klassen": KLASSEN, "namen": self._namen, "modell": groesse}, sort_keys=True)
        return hashlib.sha256(roh.encode()).hexdigest()[:16]

    def _textmerkmale_laden(self, schluessel):
        try:
            daten = np.load(TEXTMERKMALE, allow_pickle=False)
            kennung = TEXTMERKMALE.with_suffix(".txt").read_text().strip()
        except (OSError, ValueError):
            return None
        if kennung != schluessel or daten.shape[0] != len(self._namen):
            return None
        return daten.astype(np.float32)

    def _textmerkmale_speichern(self, schluessel):
        try:
            np.save(TEXTMERKMALE, self._textmerkmale, allow_pickle=False)
            TEXTMERKMALE.with_suffix(".txt").write_text(schluessel)
        except OSError as exc:
            print(f"Textmerkmale konnten nicht gespeichert werden: {exc}", flush=True)

    def _textmerkmale_berechnen(self, ort):
        from tokenizers import Tokenizer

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
        del text, tok
        return np.stack(merkmale).astype(np.float32)

    def laden(self):
        try:
            import onnxruntime as ort

            schluessel = self._schluessel()
            self._textmerkmale = self._textmerkmale_laden(schluessel)
            if self._textmerkmale is None:
                print(f"ONNX Runtime {ort.__version__}, berechne Textmerkmale (einmalig) …", flush=True)
                self._textmerkmale = self._textmerkmale_berechnen(ort)
                self._textmerkmale_speichern(schluessel)
            else:
                print(f"ONNX Runtime {ort.__version__}, Textmerkmale aus dem Zwischenspeicher", flush=True)
            gc.collect()
            speicher_zurueckgeben()
            print("Lade Bildmodell …", flush=True)
            self._bild = ort.InferenceSession(str(MODELLE / "vision_model_quantized.onnx"), self._optionen(),
                                              providers=["CPUExecutionProvider"])
            speicher_zurueckgeben()
            self.bereit = True
        except Exception as exc:  # noqa: BLE001
            self.fehler = f"{type(exc).__name__}: {exc}"
            raise

    def merkmal(self, bild):
        """Bildmerkmal (normierter Vektor) – auch für den Vergleich mit dem leeren Hintergrund."""
        if not self.bereit:
            raise RuntimeError("Modell noch nicht geladen")
        x = vorverarbeiten(bild)
        with self._lock:
            v = _ausgabe(self._bild, self._bild.run(None, {"pixel_values": x}), "image_embeds")[0]
        return (v / np.linalg.norm(v)).astype(np.float32)

    def analysieren(self, bild, hintergrund=None):
        """bild: PIL.Image. hintergrund: Liste von Merkmalen leerer Bilder (oder None).

        Gibt (Ergebnis, Rechenzeit in ms, Bildmerkmal) zurück.
        """
        start = time.monotonic()
        v = self.merkmal(bild)
        logits = 100.0 * (self._textmerkmale @ v)
        p = dict(zip(self._namen, _softmax(logits).tolist()))
        l = dict(zip(self._namen, logits.tolist()))
        aehnlichkeit = None
        if hintergrund is not None and len(hintergrund):
            aehnlichkeit = float(np.max(np.stack(hintergrund) @ v))
        ergebnis = auswerten(p, l, aehnlichkeit)
        return ergebnis, int((time.monotonic() - start) * 1000), v


def speicher_zurueckgeben():
    """Gibt freigewordenen Speicher an das System zurück (glibc behält ihn sonst für sich)."""
    try:
        ctypes.CDLL("libc.so.6").malloc_trim(0)
    except (OSError, AttributeError):
        pass


def _softmax(x):
    e = np.exp(np.asarray(x, dtype=np.float64) - np.max(x))
    return e / e.sum()


def auswerten(p, logits=None, aehnlichkeit=None):
    """Zwei getrennte Ja/Nein-Fragen statt einer Abstimmung über alle Klassen.

    Früher wurden die drei Katzenklassen addiert. Bei leeren Bildern verteilt sich die
    Wahrscheinlichkeit aber gleichmäßig, und drei von sechs Klassen sind „Katze“ –
    so entstand ohne Katze schnell „Katze mit Beute“.
    1. Katze? bestes Katzen-Merkmal gegen bestes Nicht-Katzen-Merkmal.
    2. Beute? nur wenn Katze: „Katze“ gegen „Katze mit Maus/Vogel“.
    3. Waschbär? bestes Waschbär-Merkmal gegen das beste aller anderen Klassen.
    """
    if logits is None:  # Abwärtskompatibel (Tests): aus Wahrscheinlichkeiten ableiten
        logits = {k: float(np.log(max(v, 1e-9))) for k, v in p.items()}
    katze_l = max(logits["katze"], logits["katze_maus"], logits["katze_vogel"])
    waschbaer_l = logits.get("waschbaer", -1e9)
    nicht_l = max(logits["leer"], logits["anderes_tier"], logits["mensch"], waschbaer_l)
    katze = float(_softmax([katze_l, nicht_l])[0])
    beute = float(_softmax([logits["katze"], max(logits["katze_maus"], logits["katze_vogel"])])[1])
    rest_l = max(katze_l, logits["leer"], logits["anderes_tier"], logits["mensch"])
    waschbaer = float(_softmax([waschbaer_l, rest_l])[0])
    return {
        "klassen": {k: round(v, 4) for k, v in p.items()},
        "katze": round(katze, 4),
        "beute": round(beute, 4),
        "waschbaer": round(waschbaer, 4),
        "top": max(p, key=p.get),
        "hintergrund_aehnlichkeit": round(aehnlichkeit, 4) if aehnlichkeit is not None else None,
    }
