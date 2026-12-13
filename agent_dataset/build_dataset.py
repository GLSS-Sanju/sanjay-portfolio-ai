"""Auto-build & compress unified AI agent dataset from live portfolio sources.

Whenever any source JSON/TXT file changes, running build_dataset() (or letting
app.py invoke ensure_fresh_dataset()) regenerates:
  - agent_dataset/sanjay_dataset.json.gz   (gzip-compressed unified knowledge)
  - agent_dataset/dataset_manifest.json    (hashes, counts, compression stats)
"""
from __future__ import annotations

import gzip
import hashlib
import json
import os
from datetime import datetime, timezone
from typing import Dict, Any, Tuple

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATASET_DIR = os.path.join(BASE_DIR, "agent_dataset")
COMPRESSED_PATH = os.path.join(DATASET_DIR, "sanjay_dataset.json.gz")
WEIGHTS_PATH = os.path.join(DATASET_DIR, "neural_weights.json.gz")
MANIFEST_PATH = os.path.join(DATASET_DIR, "dataset_manifest.json")

SOURCE_FILES = {
    "identity": os.path.join(BASE_DIR, "data", "identity.json"),
    "projects": os.path.join(BASE_DIR, "data", "projects.json"),
    "knowledge": os.path.join(BASE_DIR, "data", "knowledge.json"),
    "personal_profile": os.path.join(BASE_DIR, "sanjay-ai-agent", "personal_profile.json"),
    "skills": os.path.join(BASE_DIR, "sanjay-ai-agent", "skills.json"),
    "education": os.path.join(BASE_DIR, "sanjay-ai-agent", "education.json"),
    "system_prompt": os.path.join(BASE_DIR, "sanjay-ai-agent", "system_prompt.txt"),
}


def _sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _load_json(path: str, default: Any = None) -> Any:
    if not os.path.exists(path):
        return default
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def _load_text(path: str, default: str = "") -> str:
    if not os.path.exists(path):
        return default
    with open(path, "r", encoding="utf-8") as f:
        return f.read().strip()


def _current_source_hashes() -> Dict[str, str]:
    hashes = {}
    for key, path in SOURCE_FILES.items():
        if os.path.exists(path):
            hashes[key] = _sha256_file(path)
    return hashes


def is_dataset_fresh() -> bool:
    if not (os.path.exists(COMPRESSED_PATH) and os.path.exists(MANIFEST_PATH) and os.path.exists(WEIGHTS_PATH)):
        return False
    try:
        manifest = _load_json(MANIFEST_PATH, {})
        return manifest.get("source_hashes") == _current_source_hashes()
    except Exception:
        return False


def build_dataset() -> Tuple[Dict[str, Any], Dict[str, Any]]:
    os.makedirs(DATASET_DIR, exist_ok=True)

    identity = _load_json(SOURCE_FILES["identity"], {})
    projects = _load_json(SOURCE_FILES["projects"], [])
    knowledge = _load_json(SOURCE_FILES["knowledge"], {})
    personal_profile = _load_json(SOURCE_FILES["personal_profile"], {})
    skills = _load_json(SOURCE_FILES["skills"], {})
    education = _load_json(SOURCE_FILES["education"], {})
    system_prompt = _load_text(SOURCE_FILES["system_prompt"], "")

    qna = []
    for pair in (knowledge.get("interview_qna", []) + knowledge.get("extended_qna", [])):
        q = str(pair.get("question", "")).strip()
        a = str(pair.get("answer", "")).strip()
        if q and a:
            qna.append({"question": q, "answer": a, "category": pair.get("category", "General")})

    # Add fresh, structured Q&A entries directly from canonical identity & projects
    certs = identity.get("topCertificates", [])
    internships = identity.get("internships", [])
    hobbies = knowledge.get("personal", {}).get("personal_life", {}).get("hobbies", [])

    if internships:
        summary = "; ".join(
            f"{i.get('role')} at {i.get('company')} ({i.get('period')})"
            for i in internships
        )
        qna.append({
            "question": "What are Sanjay's internships and work experience?",
            "answer": f"Sanjay has completed {len(internships)} internships/traineeships: {summary}.",
            "category": "experience",
        })

    if certs:
        cert_total = identity.get("certifications", {}).get("total", len(certs))
        qna.append({
            "question": "How many certifications does Sanjay have?",
            "answer": f"Sanjay holds {cert_total} certifications in total, including OpenAI Academy Apply AI at Work Pathway, Microsoft Azure Fundamentals (AZ-900), IBM SkillsBuild Cybersecurity, HackerRank, Cursa, Great Learning, and Cisco Networking Academy credentials.",
            "category": "certificates",
        })

    if hobbies:
        qna.append({
            "question": "What are Sanjay's hobbies?",
            "answer": "Sanjay's hobbies include: " + ", ".join(hobbies) + ".",
            "category": "hobbies",
        })

    if projects:
        featured = [p.get("title", "") for p in projects if p.get("featured")][:8]
        qna.append({
            "question": "How many projects has Sanjay built and what are his featured projects?",
            "answer": f"Sanjay has built {len(projects)} projects. Featured projects include: " + ", ".join(featured) + ". Explore the live hub at https://sanjay-project-hub.vercel.app/.",
            "category": "projects",
        })

    # Common hiring-manager / interviewer Q&A (grounded strictly in verified portfolio facts)
    recruiter_qna = [
        {
            "question": "What programming languages has Sanjay learned?",
            "answer": "Sanjay works with Python, JavaScript (ES6+), Java, C, C++, PHP, SQL, HTML5, and CSS3. His strongest daily stack is Python (Flask, FastAPI), JavaScript/React, and SQL (MySQL, SQLite, PostgreSQL basics).",
            "category": "recruiter",
        },
        {
            "question": "What spoken languages does Sanjay know?",
            "answer": "Sanjay speaks Kannada (Native), Tamil (Native), and English (Professional).",
            "category": "recruiter",
        },
        {
            "question": "What are Sanjay's top technical skills for a software or AI role?",
            "answer": "Languages: Python, Java, JavaScript (ES6+), C/C++, PHP, SQL, HTML5, CSS3. Frameworks: FastAPI, Flask, React, Node.js, Electron.js, Socket.IO. AI/ML: Scikit-learn, TensorFlow/Keras, OpenCV, YOLOv8, CNNs, Gemini API, Prompt Engineering, Agentic AI workflows. Databases: MySQL, SQLite, PostgreSQL (basics). Tools/Cloud: Git, GitHub, Docker, Kubernetes, Vercel, Google Cloud Run, Azure Fundamentals, Kali Linux.",
            "category": "recruiter",
        },
        {
            "question": "Is Sanjay available for internships, full-time, or freelance work?",
            "answer": "Yes. Sanjay is open to software development, full-stack, Python, and AI/ML internships, freelance projects, and collaborations. You can reach him at sanjaygl2006@gmail.com or +91 81239 81877.",
            "category": "recruiter",
        },
        {
            "question": "Where can I download Sanjay's resume or check his profiles?",
            "answer": "You can download Sanjay's resume (PDF or DOCX) from the Resume section on this portfolio. LinkedIn: https://www.linkedin.com/in/sanjaygl3006 | GitHub: https://github.com/SanjayGL-8123 | Project Hub: https://sanjay-project-hub.vercel.app/.",
            "category": "recruiter",
        },
        {
            "question": "What makes Sanjay stand out to a hiring manager or team lead?",
            "answer": f"Sanjay combines practical shipping discipline ({len(projects)} projects across web, AI/ML, and security) with 3 internships/traineeships (Milano Infotech, Abeyaantrix Engineering Solutions, and Oasis Infobyte Star Performer), {identity.get('certifications', {}).get('total', 86)} certifications, and hackathon recognition including Certificate of Excellence at REVA University Hackathon 3.0.",
            "category": "recruiter",
        },
    ]
    qna.extend(recruiter_qna)

    dataset = {
        "schema_version": "1.0",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "identity": identity,
        "personal_profile": personal_profile,
        "education": education,
        "skills": skills,
        "hobbies": hobbies,
        "internships": internships,
        "certifications_total": identity.get("certifications", {}).get("total", 86),
        "certifications": certs,
        "projects_total": len(projects),
        "projects": [
            {
                "id": p.get("id"),
                "repoName": p.get("repoName"),
                "title": p.get("title"),
                "category": p.get("category"),
                "description": p.get("description"),
                "tech": p.get("tech", []),
                "live": p.get("live"),
                "featured": p.get("featured", False),
            }
            for p in projects
        ],
        "qna": qna,
        "system_prompt": system_prompt,
    }

    raw_bytes = json.dumps(dataset, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    with gzip.open(COMPRESSED_PATH, "wb", compresslevel=9) as gz:
        gz.write(raw_bytes)

    compressed_size = os.path.getsize(COMPRESSED_PATH)
    raw_size = len(raw_bytes)
    ratio = round((1 - compressed_size / raw_size) * 100, 1) if raw_size else 0.0

    # Pre-train the lightweight neural network and store compressed weights
    nn_stats = {"trained": False}
    try:
        import sys
        backend_dir = os.path.join(BASE_DIR, "backend")
        if backend_dir not in sys.path:
            sys.path.insert(0, backend_dir)
        from neural_agent import NeuralAgentClassifier
        nn = NeuralAgentClassifier()
        nn_stats = nn.train(qna)
        nn.save_weights(WEIGHTS_PATH)
        nn_stats["weights_bytes"] = os.path.getsize(WEIGHTS_PATH)
    except Exception as e:
        nn_stats = {"trained": False, "error": str(e)}

    manifest = {
        "schema_version": "1.0",
        "updated_at": dataset["generated_at"],
        "compressed_file": "agent_dataset/sanjay_dataset.json.gz",
        "raw_bytes": raw_size,
        "compressed_bytes": compressed_size,
        "compression_saved_percent": ratio,
        "counts": {
            "projects": len(projects),
            "certifications_total": dataset["certifications_total"],
            "certifications_listed": len(certs),
            "internships": len(internships),
            "hobbies": len(hobbies),
            "qna_pairs": len(qna),
        },
        "neural_network": nn_stats,
        "source_hashes": _current_source_hashes(),
    }

    with open(MANIFEST_PATH, "w", encoding="utf-8") as mf:
        json.dump(manifest, mf, indent=2)
        mf.write("\n")

    return dataset, manifest


def load_compressed_dataset(auto_update: bool = True) -> Dict[str, Any]:
    """Load the compressed dataset, automatically rebuilding if sources changed (non-Vercel/writable FS)."""
    if auto_update and not os.environ.get("VERCEL") and not is_dataset_fresh():
        dataset, _ = build_dataset()
        return dataset
    with gzip.open(COMPRESSED_PATH, "rb") as gz:
        return json.loads(gz.read().decode("utf-8"))


if __name__ == "__main__":
    _, info = build_dataset()
    print(json.dumps(info, indent=2))
