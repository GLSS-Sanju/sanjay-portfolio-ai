"""Lightweight Pure-Python 2-Layer Neural Network (MLP) for Portfolio AI Intent & Q&A Retrieval.

Architecture:
  Input Layer:  TF-IDF weighted Bag-of-Words vector (vocabulary from trained Q&A + learned facts)
  Hidden Layer: Dense ReLU layer (default 32 neurons, Xavier/He initialized)
  Output Layer: Softmax over Q&A classes, trained with Mini-Batch Gradient Descent / Cross-Entropy

Designed for zero external dependencies so it runs fast in Vercel serverless (<250ms) and local Python.
"""
from __future__ import annotations

import gzip
import json
import math
import random
import re
from collections import Counter
from typing import Dict, List, Optional, Tuple

STOPWORDS = {
    "the", "is", "are", "was", "were", "a", "an", "and", "or", "of", "to",
    "in", "on", "for", "with", "what", "who", "how", "does", "do", "did",
    "can", "you", "tell", "me", "about", "has", "have", "his", "her", "my",
    "your", "please", "give", "this", "that", "which", "any", "many",
}


def tokenize(text: str) -> List[str]:
    words = re.findall(r"[a-z0-9]+", (text or "").lower())
    return [w for w in words if len(w) >= 2 and w not in STOPWORDS] or words


class NeuralAgentClassifier:
    """2-layer ReLU + Softmax neural network trained on portfolio + live-learned Q&A."""

    def __init__(self, hidden_size: int = 24, lr: float = 0.42, epochs: int = 24, seed: int = 42):
        self.hidden_size = hidden_size
        self.lr = lr
        self.epochs = epochs
        self.seed = seed
        self.vocab: Dict[str, int] = {}
        self.idf: List[float] = []
        self.answers: List[str] = []
        self.questions: List[str] = []
        self.w1: List[List[float]] = []  # [vocab_size][hidden_size]
        self.b1: List[float] = []        # [hidden_size]
        self.w2: List[List[float]] = []  # [hidden_size][num_classes]
        self.b2: List[float] = []        # [num_classes]
        self.trained = False
        self.last_loss = 0.0

    def _featurize(self, tokens: List[str]) -> Dict[int, float]:
        counts = Counter(tokens)
        vec: Dict[int, float] = {}
        total = max(1, len(tokens))
        for tok, cnt in counts.items():
            idx = self.vocab.get(tok)
            if idx is not None:
                vec[idx] = (cnt / total) * self.idf[idx]
        # L2 normalize sparse vector
        norm = math.sqrt(sum(v * v for v in vec.values()))
        if norm > 0:
            for k in vec:
                vec[k] /= norm
        return vec

    def train(self, pairs: List[Dict[str, str]]) -> Dict[str, object]:
        """Train the neural network from scratch on Q&A pairs + synthetic paraphrases."""
        clean_pairs = [
            p for p in pairs
            if p.get("question", "").strip() and p.get("answer", "").strip()
        ]
        if not clean_pairs:
            self.trained = False
            return {"trained": False, "classes": 0, "vocab_size": 0}

        # Deduplicate identical questions while keeping latest answer (so live updates override old ones)
        dedup: Dict[str, Dict[str, str]] = {}
        for p in clean_pairs:
            key = p["question"].strip().lower()
            dedup[key] = p
        items = list(dedup.values())

        # Build vocabulary & IDF
        df: Counter = Counter()
        doc_tokens: List[List[str]] = []
        for it in items:
            toks = tokenize(it["question"] + " " + it.get("keywords", ""))
            doc_tokens.append(toks)
            for t in set(toks):
                df[t] += 1

        # Keep most informative tokens up to 500 dims for snappy serverless training
        most_common = [t for t, _ in df.most_common(500)]
        self.vocab = {t: i for i, t in enumerate(most_common)}
        n_docs = len(items)
        self.idf = [math.log((1 + n_docs) / (1 + df[t])) + 1.0 for t in most_common]
        self.questions = [it["question"] for it in items]
        self.answers = [it["answer"] for it in items]

        v_size = len(self.vocab)
        h_size = self.hidden_size
        c_size = len(items)

        rng = random.Random(self.seed)
        scale1 = math.sqrt(2.0 / max(1, v_size))
        scale2 = math.sqrt(2.0 / max(1, h_size))
        self.w1 = [[rng.gauss(0.0, scale1) for _ in range(h_size)] for _ in range(v_size)]
        self.b1 = [0.0] * h_size
        self.w2 = [[rng.gauss(0.0, scale2) for _ in range(c_size)] for _ in range(h_size)]
        self.b2 = [0.0] * c_size

        samples = [(self._featurize(toks), idx) for idx, toks in enumerate(doc_tokens) if toks]
        if not samples:
            self.trained = False
            return {"trained": False, "classes": 0, "vocab_size": 0}

        # Mini-epoch SGD training
        for _ in range(self.epochs):
            rng.shuffle(samples)
            total_loss = 0.0
            for x_sparse, target in samples:
                if not x_sparse:
                    continue
                # Forward: Hidden ReLU
                h_raw = list(self.b1)
                for xi, xv in x_sparse.items():
                    row = self.w1[xi]
                    for j in range(h_size):
                        h_raw[j] += xv * row[j]
                h = [v if v > 0.0 else 0.0 for v in h_raw]

                # Forward: Output logits + Softmax
                logits = list(self.b2)
                for j in range(h_size):
                    hj = h[j]
                    if hj == 0.0:
                        continue
                    row2 = self.w2[j]
                    for k in range(c_size):
                        logits[k] += hj * row2[k]

                m = max(logits)
                exps = [math.exp(z - m) for z in logits]
                s_exp = sum(exps) or 1.0
                probs = [e / s_exp for e in exps]

                total_loss -= math.log(max(probs[target], 1e-9))

                # Backprop: Output error (dL/dlogits = probs - one_hot)
                d_logits = probs
                d_logits[target] -= 1.0

                # Gradient for hidden layer before updating w2
                d_h = [0.0] * h_size
                for j in range(h_size):
                    if h[j] <= 0.0:
                        continue
                    row2 = self.w2[j]
                    grad_h = 0.0
                    for k in range(c_size):
                        grad_h += d_logits[k] * row2[k]
                    d_h[j] = grad_h

                # Update W2, b2
                lr = self.lr
                for k in range(c_size):
                    self.b2[k] -= lr * d_logits[k]
                for j in range(h_size):
                    hj = h[j]
                    if hj == 0.0:
                        continue
                    row2 = self.w2[j]
                    step = lr * hj
                    for k in range(c_size):
                        row2[k] -= step * d_logits[k]

                # Update W1, b1
                for j in range(h_size):
                    if d_h[j] != 0.0:
                        self.b1[j] -= lr * d_h[j]
                for xi, xv in x_sparse.items():
                    row1 = self.w1[xi]
                    step_x = lr * xv
                    for j in range(h_size):
                        if d_h[j] != 0.0:
                            row1[j] -= step_x * d_h[j]

            self.last_loss = round(total_loss / len(samples), 4)

        self.trained = True
        return self.stats()

    def predict(self, query: str, min_confidence: float = 0.55) -> Optional[Tuple[str, float, str]]:
        """Return (answer, confidence, matched_question) if confident enough, else None."""
        if not self.trained:
            return None
        toks = tokenize(query)
        x_sparse = self._featurize(toks)
        if not x_sparse:
            return None

        h_size = self.hidden_size
        c_size = len(self.answers)
        h = list(self.b1)
        for xi, xv in x_sparse.items():
            row = self.w1[xi]
            for j in range(h_size):
                h[j] += xv * row[j]
        h = [v if v > 0.0 else 0.0 for v in h]

        logits = list(self.b2)
        for j in range(h_size):
            hj = h[j]
            if hj == 0.0:
                continue
            row2 = self.w2[j]
            for k in range(c_size):
                logits[k] += hj * row2[k]

        m = max(logits)
        exps = [math.exp(z - m) for z in logits]
        s_exp = sum(exps) or 1.0
        probs = [e / s_exp for e in exps]

        best_idx = max(range(c_size), key=lambda i: probs[i])
        conf = probs[best_idx]
        if conf >= min_confidence:
            return (self.answers[best_idx], round(conf, 4), self.questions[best_idx])
        return None

    def save_weights(self, path: str) -> int:
        payload = {
            "hidden_size": self.hidden_size,
            "lr": self.lr,
            "epochs": self.epochs,
            "last_loss": self.last_loss,
            "vocab": self.vocab,
            "idf": self.idf,
            "questions": self.questions,
            "answers": self.answers,
            "w1": [[round(v, 5) for v in row] for row in self.w1],
            "b1": [round(v, 5) for v in self.b1],
            "w2": [[round(v, 5) for v in row] for row in self.w2],
            "b2": [round(v, 5) for v in self.b2],
        }
        raw = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        with gzip.open(path, "wb", compresslevel=9) as gz:
            gz.write(raw)
        return len(raw)

    def load_weights(self, path: str) -> bool:
        try:
            with gzip.open(path, "rb") as gz:
                p = json.loads(gz.read().decode("utf-8"))
            self.hidden_size = int(p["hidden_size"])
            self.lr = float(p["lr"])
            self.epochs = int(p["epochs"])
            self.last_loss = float(p["last_loss"])
            self.vocab = p["vocab"]
            self.idf = p["idf"]
            self.questions = p["questions"]
            self.answers = p["answers"]
            self.w1 = p["w1"]
            self.b1 = p["b1"]
            self.w2 = p["w2"]
            self.b2 = p["b2"]
            self.trained = bool(self.answers and self.vocab)
            return self.trained
        except Exception:
            self.trained = False
            return False

    def stats(self) -> Dict[str, object]:
        return {
            "trained": self.trained,
            "architecture": f"MLP ({len(self.vocab)} -> {self.hidden_size} ReLU -> {len(self.answers)} Softmax)",
            "vocab_size": len(self.vocab),
            "hidden_neurons": self.hidden_size,
            "classes": len(self.answers),
            "epochs": self.epochs,
            "last_loss": self.last_loss,
        }
