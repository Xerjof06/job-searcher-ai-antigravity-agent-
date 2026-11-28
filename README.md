# Job Searcher AI

Automated entry-level and internship tech job discovery pipeline with semantic ranking (`pgvector` + `all-MiniLM-L6-v2`) and agentic integration via `FastMCP`.

Instead of manually browsing multiple job boards and filtering out senior roles, **Job Searcher AI** scrapes curated sources, filters listings with strict regex and location rules, deduplicates postings in PostgreSQL, ranks them by cosine similarity against your candidate profile (`profile.md`), and exposes MCP tools so an AI assistant can run scans and generate non-repeating job digests.

---

## Architecture & Data Flow

```text
+-------------------------------------------------------------------+
|  1. Multi-Source Scraping (scraper.py)                            |
|     Indeed & LinkedIn (JobSpy) | Greenhouse | Lever | PeViitor    |
|     Remotive                                                      |
+---------------------------------+---------------------------------+
                                  |
                                  v
+-------------------------------------------------------------------+
|  2. Regex & Rule-Based Filtering (scraper.py)                     |
|     - Strip HTML & exclude Senior/Mid/Lead/Non-tech roles         |
|     - Require entry-level/intern + technical title signals        |
|     - Reject 3+ years experience & non-target regions             |
+---------------------------------+---------------------------------+
                                  |
                                  v
+-------------------------------------------------------------------+
|  3. SHA-256 Deduplication & Persistence (db.py)                   |
|     - Hash: SHA-256(title | company | url) -> external_hash       |
|     - PostgreSQL INSERT ... ON CONFLICT (external_hash) DO NOTHING|
+---------------------------------+---------------------------------+
                                  |
                                  v
+-------------------------------------------------------------------+
|  4. Semantic Ranking (matcher.py + pgvector)                      |
|     - Encode profile.md & unembedded jobs with all-MiniLM-L6-v2   |
|     - Compute cosine similarity & store 384-dim vectors           |
|     - Flag jobs with similarity_score >= 0.35 as relevant         |
+---------------------------------+---------------------------------+
                                  |
                                  v
+-------------------------------------------------------------------+
|  5. Agentic Reporting via FastMCP (mcp_server.py)                 |
|     - scan_and_rank_new_jobs | fetch_unreported_jobs              |
|     - mark_as_reported (prevents duplicate digests)               |
+-------------------------------------------------------------------+
```

### Pipeline Stages

1. **Multi-Source Scraping (`scraper.py`)**: Collects job listings from Indeed & LinkedIn (via `python-jobspy`), public Greenhouse and Lever ATS boards, PeViitor.ro, and the Remotive API.
2. **Regex & Rule-Based Filtering (`scraper.py`)**: Cleans HTML descriptions, blocks senior/mid/lead/management and non-tech titles, enforces entry-level/internship + tech signals, filters out postings asking for 3+ years of experience, and keeps roles accessible in Romania, Europe, or Remote.
3. **SHA-256 Deduplication (`db.py`)**: Computes a deterministic `SHA-256` hash over normalized `title|company|url` (`external_hash`) and persists new records in PostgreSQL using `ON CONFLICT (external_hash) DO NOTHING`.
4. **Semantic Ranking (`matcher.py` + PostgreSQL `pgvector`)**: Encodes `profile.md` and unembedded job descriptions into 384-dimensional normalized vectors using `sentence-transformers` (`all-MiniLM-L6-v2`), computes cosine similarity, stores the embeddings in `pgvector`, and marks jobs with `similarity_score >= 0.35` as `is_relevant = TRUE`.
5. **Agentic Reporting (`mcp_server.py`)**: Exposes a `FastMCP` server (`JobSearcherAI`) so MCP-compatible AI clients can trigger scans, inspect top unreported matches, and mark jobs as reported.

---

## Project Structure

```text
job-searcher-ai/
├── run_pipeline.py    # End-to-end CLI entrypoint (scrape -> store -> rank)
├── scraper.py         # Multi-source scrapers and regex/location filters
├── matcher.py         # all-MiniLM-L6-v2 embeddings & cosine similarity scoring
├── db.py              # PostgreSQL + pgvector persistence and query helpers
├── mcp_server.py      # FastMCP server exposing agentic job discovery tools
├── schema.sql         # PostgreSQL + pgvector table & index definitions
├── profile.md         # Candidate profile used as the semantic matching anchor
├── requirements.txt   # Python dependencies
└── .env.example       # Environment variable template
```

---

## Tech Stack

- **Language:** Python 3.10+
- **Database & Vector Store:** PostgreSQL 16 + `pgvector` (Docker)
- **Embeddings & NLP:** `sentence-transformers` (`all-MiniLM-L6-v2`), `numpy`
- **Agentic Integration:** `FastMCP` (Model Context Protocol)
- **Scraping & HTTP:** `python-jobspy`, `httpx`, `BeautifulSoup4`
- **Database Driver & Config:** `psycopg[binary]` (v3), `pgvector`, `python-dotenv`

---

## Getting Started

### 1. Start PostgreSQL with `pgvector` (Docker)

Run a PostgreSQL container with the `pgvector` extension preinstalled:

```bash
docker run -d \
  --name job-searcher-db \
  -e POSTGRES_USER=postgres \
  -e POSTGRES_PASSWORD=postgres \
  -e POSTGRES_DB=job_searcher \
  -p 5432:5432 \
  pgvector/pgvector:pg16
```

Apply the database schema (`schema.sql`):

**macOS / Linux:**
```bash
docker exec -i job-searcher-db psql -U postgres -d job_searcher < schema.sql
```

**Windows (PowerShell):**
```powershell
Get-Content schema.sql | docker exec -i job-searcher-db psql -U postgres -d job_searcher
```

### 2. Set Up Virtual Environment & Configuration

Create and activate a virtual environment, then install dependencies:

**Windows (PowerShell):**
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
```

**macOS / Linux:**
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

Edit `.env` if your PostgreSQL host, port, or credentials differ from the default Docker settings, and tailor `profile.md` to match your own skills, target roles, and preferred locations.

### 3. Run the Pipeline Manually

Execute the full scraping, deduplication, and semantic ranking workflow:

```bash
python run_pipeline.py
```

The first run will download the `all-MiniLM-L6-v2` model from Hugging Face and compute embeddings for all newly discovered jobs.

### 4. MCP Server Configuration (`mcp_config.json`)

To integrate **Job Searcher AI** with an MCP-compatible AI client, add the server to your `mcp_config.json` using the Python executable inside your `.venv`:

```json
{
  "mcpServers": {
    "job-searcher-ai": {
      "command": "/path/to/job-searcher-ai/.venv/bin/python",
      "args": [
        "/path/to/job-searcher-ai/mcp_server.py"
      ]
    }
  }
}
```

> **Windows note:** Point `command` to your virtual environment Python path (e.g. `C:/path/to/job-searcher-ai/.venv/Scripts/python.exe`) and `args` to `C:/path/to/job-searcher-ai/mcp_server.py`.

#### Available MCP Tools

| Tool | Parameters | Description |
| :--- | :--- | :--- |
| `scan_and_rank_new_jobs` | `limit: int = 15`, `min_score: float = 0.35` | Runs the full scraping + `pgvector` semantic matching pipeline and returns pipeline stats along with the top unreported matching jobs. |
| `fetch_unreported_jobs` | `limit: int = 15`, `min_score: float = 0.35` | Queries the highest-scoring unreported jobs already stored in PostgreSQL without re-running the web scrapers. |
| `mark_as_reported` | `job_ids: list[int]` | Marks the specified job IDs as `reported = TRUE` in PostgreSQL so they are excluded from future reports. |
