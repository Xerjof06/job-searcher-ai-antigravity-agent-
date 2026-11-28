from pathlib import Path
import numpy as np
from sentence_transformers import SentenceTransformer
from db import get_unembedded_jobs, update_job_embeddings

MODEL_NAME = "all-MiniLM-L6-v2"
PROFILE_PATH = Path(__file__).resolve().parent / "profile.md"


def cosine_similarity(vec_a: np.ndarray, vec_b: np.ndarray) -> float:
    norm_a = np.linalg.norm(vec_a)
    norm_b = np.linalg.norm(vec_b)
    if norm_a == 0 or norm_b == 0:
        return 0.0
    return float(np.dot(vec_a, vec_b) / (norm_a * norm_b))


def run_semantic_matching() -> int:
    """Computes vector embeddings for new jobs and scores them against profile.md."""
    if not PROFILE_PATH.exists():
        raise FileNotFoundError(f"Candidate profile not found at {PROFILE_PATH}")

    unembedded_jobs = get_unembedded_jobs()
    if not unembedded_jobs:
        print("      All jobs already have embeddings computed.")
        return 0

    print(f"      Loading embedding model ({MODEL_NAME})...")
    model = SentenceTransformer(MODEL_NAME)

    profile_text = PROFILE_PATH.read_text(encoding="utf-8")
    profile_vec = model.encode(profile_text, normalize_embeddings=True)

    job_texts = [
        f"Job Title: {job['title']}. Company: {job['company']}. Location: {job['location']}. Details: {job['raw_description']}"
        for job in unembedded_jobs
    ]

    print(f"      Encoding {len(job_texts)} job descriptions...")
    job_vecs = model.encode(job_texts, normalize_embeddings=True)

    updates = []
    for job, j_vec in zip(unembedded_jobs, job_vecs):
        score = round(cosine_similarity(profile_vec, j_vec), 4)
        updates.append((j_vec.tolist(), score, job["id"]))

    update_job_embeddings(updates)
    return len(updates)