"""Read short texts with the optional open model on this computer: a text goes in, 384 numbers come out.

Off until the owner installs the model (local_models.py). Nothing here downloads, sends, stores or logs a text."""

from __future__ import annotations

import importlib.util
import os
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import local_models

PACKAGES = ("onnxruntime", "tokenizers")
TOKENS = 256  # a longer text is cut here
BEFORE = "query: "  # this family of models expects the word before every text
_LOCK = threading.Lock()
_LOADED: dict = {}


def packages_missing() -> list[str]:
    return [p for p in PACKAGES if importlib.util.find_spec(p) is None]


def name() -> str | None:
    """The installed model, or None: not installed, switched off, or its two packages are missing."""
    found = local_models.installed("notices")
    return found if found and not packages_missing() else None


def get():
    """The model, loaded once for all scans, or None. Its files are compared with their checksums before they are used."""
    found = name()
    if not found:
        return None
    at = local_models.place(found)
    with _LOCK:
        if at not in _LOADED:
            _LOADED[at] = None if local_models.problem(found, thorough=True) else Reader(at)
        return _LOADED[at]


def trial(model: str) -> tuple[bool, str]:
    """Let an installed model read one made-up word: (does it work, what to tell the owner)."""
    if os.environ.get("DPDP_MODELS_OFF") == "1":
        return True, "It is switched off: DPDP_MODELS_OFF=1 is set."
    if name() != model:
        return True, ""  # its packages are missing, or no scan uses it
    try:
        get().vectors(["test"])  # type: ignore[union-attr]
        return True, "It works."
    except Exception as e:  # no text of a scan is in this message
        tip = "On Windows install Microsoft's free Visual C++ Redistributable and try again."
        why = f"It does not start on this computer ({type(e).__name__}: {e})."
        return False, f"{why} {tip}" if isinstance(e, ImportError) else why


class Reader:
    """One text at a time, several side by side: the numbers of a text never depend on the texts beside it."""

    def __init__(self, at: Path):
        import onnxruntime
        from tokenizers import Tokenizer

        onnxruntime.disable_telemetry_events()  # the Windows package can report its use to its maker: never here
        options = onnxruntime.SessionOptions()
        options.intra_op_num_threads = options.inter_op_num_threads = 1
        options.log_severity_level = 4  # its messages could quote what it reads
        self.session = onnxruntime.InferenceSession(
            str(next(at.glob("*.onnx"))), options, providers=["CPUExecutionProvider"]
        )
        self.tokens = Tokenizer.from_file(str(at / "tokenizer.json"))
        self.tokens.no_padding()
        self.tokens.enable_truncation(TOKENS)
        self.wants = {x.name for x in self.session.get_inputs()}
        self.threads = max(1, min(4, os.cpu_count() or 1))

    def _one(self, text: str):
        import numpy as np

        ids = np.array([self.tokens.encode(BEFORE + text).ids], dtype=np.int64)
        feed = {"input_ids": ids, "attention_mask": np.ones_like(ids), "token_type_ids": np.zeros_like(ids)}
        out = self.session.run(None, {k: v for k, v in feed.items() if k in self.wants})[0][0].mean(0)
        return out / (np.linalg.norm(out) + 1e-9)

    def vectors(self, texts: list[str]):
        """One row of numbers for each text, each of length 1."""
        import numpy as np

        with ThreadPoolExecutor(self.threads) as pool:
            return np.array(list(pool.map(self._one, texts)), dtype=np.float32)
