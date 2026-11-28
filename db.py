from pathlib import Path
import hashlib
import os
import psycopg
from psycopg.rows import dict_row
from pgvector.psycopg import register_vector
from dotenv import load_dotenv

env_path = Path(__file__).resolve().parent / ".env"
load_dotenv(dotenv_path=env_path)

DATABASE_URL = os.getenv("DATABASE_URL")
if not DATABASE_URL:
    raise ValueError(f"Missing DATABASE_URL! Please check your environment file: {env_path}")


def get_connection():
    conn = psycopg.connect(DATABASE_URL, row_factory=dict_row)
    register_vector(conn)
    return conn


def compute_job_hash(title: str, company: str, url: str) -> str:
    raw = f"{title.strip().lower()}|{company.strip().lower()}|{url.strip()}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def insert_jobs(jobs: list[dict]) -> int:
    """Inserts new jobs into PostgreSQL and returns the exact count of newly added records."""
    if not jobs:
        return 0

    query = """
        INSERT INTO jobs (external_hash, title, company, location, url, source, raw_description)
        VALUES (%s, %s, %s, %s, %s, %s, %s)
        ON CONFLICT (external_hash) DO NOTHING;
    """
    inserted_count = 0

    with get_connection() as conn:
        with conn.cursor() as cur:
            for job in jobs:
                job_hash = compute_job_hash(job["title"], job["company"], job["url"])
                cur.execute(
                    query,
                    (
                        job_hash,
                        job["title"],
                        job["company"],
                        job.get("location", "Remote / Unspecified"),
                        job["url"],
                        job["source"],
                        job["raw_description"],
                    ),
                )
                inserted_count += cur.rowcount
        conn.commit()

    return inserted_count


def get_unembedded_jobs() -> list[dict]:
    """Fetches all jobs that do not have a vector embedding yet."""
    query = """
        SELECT id, title, company, location, raw_description
        FROM jobs
        WHERE embedding IS NULL;
    """
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(query)
            return cur.fetchall()


def update_job_embeddings(updates: list[tuple]) -> None:
    """Batch updates embeddings and cosine similarity scores for jobs."""
    if not updates:
        return

    query = """
        UPDATE jobs
        SET embedding = %s,
            similarity_score = %s,
            is_relevant = (%s >= 0.35)
        WHERE id = %s;
    """

    with get_connection() as conn:
        with conn.cursor() as cur:
            for emb_list, score, job_id in updates:
                cur.execute(query, (emb_list, score, score, job_id))
        conn.commit()

def get_top_unreported_jobs(limit: int = 15, min_score: float = 0.35) -> list[dict]:
    """Fetch the highest-scoring relevant jobs that have not been reported."""
    query = """
        SELECT id, title, company, location, url, source, similarity_score
        FROM jobs
        WHERE is_relevant = TRUE
          AND similarity_score >= %s
          AND reported = FALSE
        ORDER BY similarity_score DESC
        LIMIT %s;
    """
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(query, (min_score, limit))
            return cur.fetchall()


def mark_jobs_reported(job_ids: list[int]) -> int:
    """Marks a list of job IDs as reported so they are not repeated in future digests."""
    if not job_ids:
        return 0

    query = """
        UPDATE jobs
        SET reported = TRUE
        WHERE id = ANY(%s);
    """
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(query, (job_ids,))
            updated = cur.rowcount
        conn.commit()
    return updated