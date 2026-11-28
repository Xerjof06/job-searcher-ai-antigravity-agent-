import html
import random
import re
import time
import httpx
from bs4 import BeautifulSoup
from jobspy import scrape_jobs

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36"
}

# 1. Hard block for Senior, Mid, Lead, Management, Non-tech, and unwanted AI roles
EXCLUDED_TITLE_REGEX = re.compile(
    r"\b(?:senior|sr\.?|lead|principal|staff|manager|architect|director|head|vp|"
    r"mid|medior|middle|ii|iii|iv|sales|account\s+executive|customer\s+service|"
    r"travel|content|writer|reviewer|assistant|recruiter|hr|human\s+resources|"
    r"marketing|nurse|finance|financial|accountant|accounting|audit|auditor|"
    r"tax|payroll|billing|procurement|logistics|supply\s+chain|legal|banking|"
    r"treasury|ai\s+engineer|ml\s+engineer|generative\s+ai|machine\s+learning|"
    r"data\s+scientist|scrum\s+master|product\s+owner|business\s+analyst)\b",
    re.IGNORECASE,
)

# 2. Explicit entry-level signals in title
ENTRY_TITLE_REGEX = re.compile(
    r"\b(?:interns?|internships?|junior|jr\.?|entry[\s\-]?level|graduate|trainee|"
    r"working\s+student|student|praktikum|werkstudent|fresh|beginner|stagiu|stagiar|"
    r"practica|associate)\b",
    re.IGNORECASE,
)

# If True, a job is kept ONLY if its title explicitly says Intern/Junior/Trainee/etc.
# Set to False to also accept generic titles like "Python Developer".
REQUIRE_ENTRY_LEVEL_TITLE = True

# 3. Technical domain signals in title
TECH_TITLE_REGEX = re.compile(
    r"\b(?:software|developer|engineer|engineering|programmer|python|c\+\+|c#|"
    r"\.net|dotnet|angular|typescript|javascript|java|frontend|front\-end|"
    r"backend|back\-end|full[\s\-]?stack|web|cloud|devops|qa|test|testing|"
    r"automation|embedded|fpga|it|tech|sql|database)\b",
    re.IGNORECASE,
)

BLOCKED_LOCATIONS_ONLY = [
    "usa", "united states", "us only", "canada", "australia", "uk only", "latin america",
    "north america", "latam", "apac", "india", "japan", "singapore", "brazil", "mexico",
]

US_STATE_REGEX = re.compile(
    r",\s*(?:al|ak|az|ar|ca|co|ct|de|fl|ga|hi|id|il|in|ia|ks|ky|la|me|md|ma|mi|mn|ms|mo|"
    r"mt|ne|nv|nh|nj|nm|ny|nc|nd|oh|ok|or|pa|ri|sc|sd|tn|tx|ut|vt|va|wa|wv|wi|wy|dc)\b",
    re.IGNORECASE,
)

EUROPE_ROMANIA_SIGNALS = [
    "romania", "cluj", "bucharest", "bucuresti", "timisoara", "iasi", "brasov", "sibiu",
    "europe", "emea", "worldwide", "anywhere", "global", "remote",
]

# Public ATS boards (Greenhouse & Lever) for companies hiring in Cluj-Napoca / Romania / Europe
GREENHOUSE_BOARDS: list[tuple[str, str]] = [
    ("Bitdefender", "bitdefender"),
    ("UiPath", "uipath"),
    ("Bolt", "bolt"),
    ("Cloudflare", "cloudflare"),
    ("GitLab", "gitlab"),
    ("Datadog", "datadog"),
    ("Stripe", "stripe"),
    ("Wise", "wise"),
    ("Canonical", "canonical"),
    ("Snyk", "snyk"),
    ("Celonis", "celonis"),
    ("Grafana Labs", "grafanalabs"),
    ("SumUp", "sumup"),
    ("Adyen", "adyen"),
    ("Elastic", "elastic"),
    ("MongoDB", "mongodb"),
    ("Aircall", "aircall"),
]

LEVER_BOARDS: list[tuple[str, str]] = [
    ("Palantir", "palantir"),
    ("Spotify", "spotify"),
    ("Mistral AI", "mistral"),
    ("N26", "n26"),
    ("PayFit", "payfit"),
    ("Remote", "remote"),
    ("Veeva", "veeva"),
    ("Criteo", "criteo"),
    ("Netlify", "netlify"),
]

HIGH_EXPERIENCE_REGEX = re.compile(
    r"\b(?:[3-9]|1\d)\s*(?:\+|\-\s*\d+)?\s*years?\b|"
    r"\b(?:minimum|at least|over|more than)\s+(?:[3-9]|1\d)\s+years?\b",
    re.IGNORECASE,
)


def clean_html(raw_html: str) -> str:
    """Strips HTML tags and collapses redundant whitespace."""
    soup = BeautifulSoup(raw_html or "", "html.parser")
    text = soup.get_text(separator=" ")
    return re.sub(r"\s+", " ", text).strip()


def is_valid_candidate_title(title: str, allow_regular_tech_titles: bool = not REQUIRE_ENTRY_LEVEL_TITLE) -> bool:
    """
    Title filter:
    - Always rejects Senior/Mid/Lead/Finance/HR/AI roles.
    - Requires a technical signal in the title.
    - Accepts explicit Entry/Intern/Junior titles. Generic tech titles
      (e.g. 'Python Developer') are accepted only if allow_regular_tech_titles=True.
    """
    if not title or EXCLUDED_TITLE_REGEX.search(title):
        return False
    if not TECH_TITLE_REGEX.search(title):
        return False
    if ENTRY_TITLE_REGEX.search(title):
        return True
    return allow_regular_tech_titles


def is_accessible_location(location: str) -> bool:
    """Keeps roles accessible from Romania / Europe / Worldwide."""
    loc_lower = (location or "").lower()
    if not loc_lower:
        return True
    if any(allowed in loc_lower for allowed in ["worldwide", "anywhere", "europe", "emea", "romania", "cluj"]):
        return True
    if any(blocked in loc_lower for blocked in BLOCKED_LOCATIONS_ONLY):
        return False
    return True


def is_europe_or_romania_location(location: str) -> bool:
    """Strict location check for global ATS boards (Greenhouse/Lever)."""
    loc_lower = (location or "").lower()
    if not loc_lower:
        return False
    if any(blocked in loc_lower for blocked in BLOCKED_LOCATIONS_ONLY):
        return False
    if US_STATE_REGEX.search(location):
        return False
    return any(sig in loc_lower for sig in EUROPE_ROMANIA_SIGNALS)


def matches_tech_keywords(title: str, description: str, tech_keywords: list[str]) -> bool:
    """Requires at least one whole-word technical keyword match."""
    searchable = f"{title} {description}".lower()
    for kw in tech_keywords:
        pattern = r"(?<!\w)" + re.escape(kw.lower()) + r"(?!\w)"
        if re.search(pattern, searchable):
            return True
    return False


def _collect_jobspy_rows(df, default_location: str, default_site: str, keywords: list[str]) -> list[dict]:
    """Filters and normalizes rows returned by jobspy.scrape_jobs."""
    collected = []
    if df is None or df.empty:
        return collected

    for _, row in df.iterrows():
        title = str(row.get("title") or "").strip()
        company = str(row.get("company") or "Unknown").strip()
        location = str(row.get("location") or default_location).strip()
        job_url = str(row.get("job_url") or "").strip()
        site = str(row.get("site") or default_site).capitalize()
        desc_val = row.get("description")
        raw_desc = (
            clean_html(str(desc_val))
            if desc_val and str(desc_val) != "nan"
            else f"{title} at {company} ({location})"
        )

        if not job_url or not is_valid_candidate_title(title):
            continue
        if HIGH_EXPERIENCE_REGEX.search(raw_desc):
            continue

        if matches_tech_keywords(title, raw_desc, keywords + ["software", "developer", "engineer", "intern", "student"]):
            collected.append({
                "title": title,
                "company": company,
                "location": location,
                "url": job_url,
                "source": site,
                "raw_description": raw_desc,
            })
    return collected


def fetch_indeed_and_linkedin(keywords: list[str]) -> list[dict]:
    """Fetches entry-level & intern jobs from Indeed (Romania) + 1 light LinkedIn query."""
    collected = []

    # 1. Indeed Romania (reliable, no strict 429)
    indeed_configs = [
        ("Software Intern OR Junior Developer OR Working Student", "Cluj-Napoca, Romania"),
        ("Junior Python OR Junior Angular OR Junior .NET OR Software Intern", "Romania"),
    ]
    for idx, (query, loc) in enumerate(indeed_configs):
        try:
            df = scrape_jobs(
                site_name=["indeed"],
                search_term=query,
                location=loc,
                results_wanted=20,
                hours_old=336,  # Last 14 days so open internships aren't missed
                country_indeed="Romania",
            )
            collected.extend(_collect_jobspy_rows(df, loc, "Indeed", keywords))
        except Exception as e:
            print(f"      [Warning - Indeed ({query})]: {e}")

        if idx < len(indeed_configs) - 1:
            time.sleep(random.uniform(3.0, 5.0))

    # 2. LinkedIn: single short query after a long pause to minimize 429 risk
    time.sleep(random.uniform(12.0, 18.0))
    try:
        df_li = scrape_jobs(
            site_name=["linkedin"],
            search_term="Software Intern OR Junior Developer",
            location="Cluj-Napoca, Romania",
            results_wanted=10,
            hours_old=336,
            linkedin_fetch_description=False,
        )
        collected.extend(_collect_jobspy_rows(df_li, "Cluj-Napoca, Romania", "LinkedIn", keywords))
    except Exception as e:
        print(f"      [Warning - LinkedIn]: {e}")

    return collected


def fetch_greenhouse_jobs(keywords: list[str]) -> list[dict]:
    """Fetches entry-level & intern jobs directly from public Greenhouse Job Board APIs."""
    collected = []
    try:
        with httpx.Client(timeout=15.0, headers=HEADERS) as client:
            for company_name, board_token in GREENHOUSE_BOARDS:
                try:
                    url = f"https://boards-api.greenhouse.io/v1/boards/{board_token}/jobs"
                    resp = client.get(url, params={"content": "true"})
                    if resp.status_code != 200:
                        continue

                    for item in resp.json().get("jobs", []):
                        title = (item.get("title") or "").strip()
                        job_url = (item.get("absolute_url") or "").strip()
                        location = ((item.get("location") or {}).get("name") or "").strip()

                        if not job_url or not is_valid_candidate_title(title):
                            continue
                        if not is_europe_or_romania_location(location):
                            continue

                        raw_content = html.unescape(item.get("content") or "")
                        clean_desc = clean_html(raw_content) or f"{title} at {company_name} ({location})"
                        if HIGH_EXPERIENCE_REGEX.search(clean_desc):
                            continue

                        if matches_tech_keywords(
                            title, clean_desc, keywords + ["software", "developer", "engineer", "intern", "student"]
                        ):
                            collected.append({
                                "title": title,
                                "company": company_name,
                                "location": location,
                                "url": job_url,
                                "source": "Greenhouse",
                                "raw_description": clean_desc,
                            })
                except Exception as e:
                    print(f"      [Warning - Greenhouse ({company_name})]: {e}")
    except Exception as e:
        print(f"      [Warning - Greenhouse]: {e}")

    return collected


def fetch_lever_jobs(keywords: list[str]) -> list[dict]:
    """Fetches entry-level & intern jobs directly from public Lever Postings APIs."""
    collected = []
    try:
        with httpx.Client(timeout=15.0, headers=HEADERS) as client:
            for company_name, company_slug in LEVER_BOARDS:
                try:
                    url = f"https://api.lever.co/v0/postings/{company_slug}"
                    resp = client.get(url, params={"mode": "json"})
                    if resp.status_code != 200:
                        continue

                    postings = resp.json()
                    if not isinstance(postings, list):
                        continue

                    for item in postings:
                        title = (item.get("text") or "").strip()
                        job_url = (item.get("hostedUrl") or "").strip()
                        categories = item.get("categories") or {}
                        location = (categories.get("location") or "").strip()

                        if not job_url or not is_valid_candidate_title(title):
                            continue
                        if not is_europe_or_romania_location(location):
                            continue

                        desc_parts = [item.get("descriptionPlain") or clean_html(item.get("description") or "")]
                        for lst in item.get("lists") or []:
                            desc_parts.append(clean_html(lst.get("content") or ""))
                        clean_desc = re.sub(r"\s+", " ", " ".join(desc_parts)).strip()
                        if not clean_desc:
                            clean_desc = f"{title} at {company_name} ({location})"

                        if HIGH_EXPERIENCE_REGEX.search(clean_desc):
                            continue

                        if matches_tech_keywords(
                            title, clean_desc, keywords + ["software", "developer", "engineer", "intern", "student"]
                        ):
                            collected.append({
                                "title": title,
                                "company": company_name,
                                "location": location,
                                "url": job_url,
                                "source": "Lever",
                                "raw_description": clean_desc,
                            })
                except Exception as e:
                    print(f"      [Warning - Lever ({company_name})]: {e}")
    except Exception as e:
        print(f"      [Warning - Lever]: {e}")

    return collected


def fetch_peviitor_ro_jobs(keywords: list[str]) -> list[dict]:
    """Fetches local Romanian tech jobs (Cluj-Napoca & Remote) via PeViitor API."""
    collected = []
    search_terms = ["intern", "internship", "junior", "student", "trainee", "stagiar",
                    "junior python", "junior angular", "junior .net", "junior c++"]

    try:
        with httpx.Client(timeout=15.0, headers=HEADERS) as client:
            for term in search_terms:
                resp = client.get(
                    "https://api.peviitor.ro/v3/search/",
                    params={"q": term, "country": "Romania", "page": 1},
                )
                if resp.status_code != 200:
                    continue

                jobs = resp.json().get("response", {}).get("docs", [])
                for item in jobs:
                    title = (item.get("job_title") or [""])[0] if isinstance(item.get("job_title"), list) else item.get("job_title", "")
                    company = (item.get("company") or ["Unknown"])[0] if isinstance(item.get("company"), list) else item.get("company", "Unknown")
                    cities = item.get("city") or []
                    city_str = ", ".join(cities) if isinstance(cities, list) else str(cities)
                    remote_info = item.get("remote") or []
                    remote_str = ", ".join(remote_info) if isinstance(remote_info, list) else str(remote_info)
                    job_url = (item.get("job_link") or [""])[0] if isinstance(item.get("job_link"), list) else item.get("job_link", "")

                    if not job_url or not is_valid_candidate_title(title):
                        continue

                    loc_combined = f"{city_str} ({remote_str})".strip(" ()")
                    if "cluj" not in loc_combined.lower() and "remote" not in loc_combined.lower():
                        continue

                    raw_desc = f"Role: {title} at {company}. Location: {loc_combined}."
                    if matches_tech_keywords(title, raw_desc, keywords + ["software", "developer", "engineer"]):
                        collected.append({
                            "title": title,
                            "company": company,
                            "location": loc_combined or "Romania",
                            "url": job_url,
                            "source": "PeViitor.ro",
                            "raw_description": raw_desc,
                        })
    except Exception as e:
        print(f"      [Warning - PeViitor.ro]: {e}")

    return collected


def fetch_remotive_jobs(keywords: list[str]) -> list[dict]:
    """Fetches remote tech jobs from the public Remotive API (excluding 3+ yrs exp)."""
    url = "https://remotive.com/api/remote-jobs?limit=150"
    collected = []

    try:
        with httpx.Client(timeout=15.0, headers=HEADERS) as client:
            resp = client.get(url)
            resp.raise_for_status()
            jobs = resp.json().get("jobs", [])

        for item in jobs:
            title = item.get("title", "")
            location = item.get("candidate_required_location", "Remote")
            clean_desc = clean_html(item.get("description", ""))

            if not is_accessible_location(location):
                continue
            if not is_valid_candidate_title(title):
                continue
            if HIGH_EXPERIENCE_REGEX.search(clean_desc):
                continue

            if matches_tech_keywords(title, clean_desc, keywords):
                collected.append({
                    "title": title,
                    "company": item.get("company_name", "Unknown"),
                    "location": location,
                    "url": item.get("url", ""),
                    "source": "Remotive",
                    "raw_description": clean_desc,
                })
    except Exception as e:
        print(f"      [Warning - Remotive]: {e}")

    return collected


def fetch_all_jobs(keywords: list[str]) -> list[dict]:
    """Aggregates job listings from all configured sources."""
    all_jobs = []
    print("      -> Scraping Indeed & LinkedIn (Cluj-Napoca & Romania)...")
    all_jobs.extend(fetch_indeed_and_linkedin(keywords))
    print("      -> Scraping Greenhouse public boards (Cluj-Napoca & Europe)...")
    all_jobs.extend(fetch_greenhouse_jobs(keywords))
    print("      -> Scraping Lever public boards (Europe & Remote)...")
    all_jobs.extend(fetch_lever_jobs(keywords))
    print("      -> Scraping PeViitor.ro...")
    all_jobs.extend(fetch_peviitor_ro_jobs(keywords))
    print("      -> Scraping Remotive...")
    all_jobs.extend(fetch_remotive_jobs(keywords))
    return all_jobs