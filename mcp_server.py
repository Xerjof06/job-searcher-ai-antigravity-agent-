from fastmcp import FastMCP
from run_pipeline import run_pipeline
from db import get_top_unreported_jobs, mark_jobs_reported

mcp = FastMCP("JobSearcherAI")


@mcp.tool()
def scan_and_rank_new_jobs(limit: int = 15, min_score: float = 0.35) -> dict:
    """
    Runs the full scraping + pgvector semantic matching pipeline and returns
    the top unreported entry-level/intern tech jobs matching the candidate profile.
    """
    stats = run_pipeline()
    top_jobs = get_top_unreported_jobs(limit=limit, min_score=min_score)

    for job in top_jobs:
        if job.get("created_at"):
            job["created_at"] = job["created_at"].isoformat()

    return {
        "pipeline_stats": stats,
        "top_unreported_jobs": top_jobs,
    }


@mcp.tool()
def fetch_unreported_jobs(limit: int = 15, min_score: float = 0.35) -> list[dict]:
    """
    Fetches the highest-scoring unreported jobs already stored in PostgreSQL
    without re-running the web scrapers.
    """
    jobs = get_top_unreported_jobs(limit=limit, min_score=min_score)
    for job in jobs:
        if job.get("created_at"):
            job["created_at"] = job["created_at"].isoformat()
    return jobs


@mcp.tool()
def mark_as_reported(job_ids: list[int]) -> dict:
    """
    Marks the specified job IDs as reported=True in PostgreSQL after presenting
    them to the user in the weekly report.
    """
    updated_count = mark_jobs_reported(job_ids)
    return {"marked_reported_count": updated_count, "job_ids": job_ids}


if __name__ == "__main__":
    mcp.run()