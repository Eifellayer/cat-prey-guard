"""Bilderkennung: Katze ja/nein und Beute ja/nein.

Version 0.1 nutzt ein CLIP-Modell ohne eigenes Training (Zero-Shot). Das Bild wird mit
Textbeschreibungen verglichen. Das ist für erste Tests und zum Sammeln von Bildern gedacht;
später wird ein eigenes, kleineres Modell mit echten Bildern trainiert.

Leistung: Das Textmodell wird nur einmal beim Start gebraucht und danach freigegeben.
Pro Analyse läuft nur der Bildteil (ViT-B-32, 224x224 Pixel).
"""

import threading
import time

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


class Detector:
    def __init__(self, rechenkerne=1):
        self.rechenkerne = max(1, int(rechenkerne))
        self.bereit = False
        self.fehler = None
        self._lock = threading.Lock()
        self._modell = None
        self._vorverarbeitung = None
        self._textmerkmale = None
        self._namen = list(KLASSEN.keys())

    def laden(self):
        """Lädt das Modell. Beim ersten Start wird es heruntergeladen (ca. 600 MB)."""
        try:
            print("Lade PyTorch …", flush=True)
            import torch
            print(f"PyTorch {torch.__version__} geladen, lade OpenCLIP …", flush=True)
            import open_clip

            print("Lade Modell ViT-B-32 (beim ersten Start Download ca. 600 MB) …", flush=True)
            torch.set_num_threads(self.rechenkerne)
            torch.set_num_interop_threads(1)
            modell, _, vorverarbeitung = open_clip.create_model_and_transforms(
                "ViT-B-32", pretrained="laion2b_s34b_b79k"
            )
            modell.eval()
            tokenizer = open_clip.get_tokenizer("ViT-B-32")
            merkmale = []
            with torch.inference_mode():
                for name in self._namen:
                    t = modell.encode_text(tokenizer(KLASSEN[name]))
                    t = t / t.norm(dim=-1, keepdim=True)
                    m = t.mean(dim=0)
                    merkmale.append(m / m.norm())
            self._textmerkmale = torch.stack(merkmale)
            # Textteil wird nicht mehr gebraucht: Speicher freigeben.
            for attr in ("transformer", "token_embedding", "ln_final"):
                if hasattr(modell, attr):
                    setattr(modell, attr, None)
            self._modell = modell
            self._vorverarbeitung = vorverarbeitung
            self._torch = torch
            self.bereit = True
        except Exception as exc:  # noqa: BLE001
            self.fehler = f"{type(exc).__name__}: {exc}"
            raise

    def analysieren(self, bild):
        """bild: PIL.Image. Gibt Wahrscheinlichkeiten je Klasse und die Rechenzeit zurück."""
        if not self.bereit:
            raise RuntimeError("Modell noch nicht geladen")
        torch = self._torch
        start = time.monotonic()
        with self._lock, torch.inference_mode():
            x = self._vorverarbeitung(bild.convert("RGB")).unsqueeze(0)
            b = self._modell.encode_image(x)
            b = b / b.norm(dim=-1, keepdim=True)
            werte = (100.0 * b @ self._textmerkmale.T).softmax(dim=-1)[0].tolist()
        dauer_ms = int((time.monotonic() - start) * 1000)
        p = dict(zip(self._namen, werte))
        return auswerten(p), dauer_ms


def auswerten(p, katzen_schwelle=None, beute_schwelle=None):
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
