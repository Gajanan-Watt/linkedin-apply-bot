import time
import urllib.parse
from playwright.sync_api import Page


def build_search_url(keyword: str, location: str, prefs: dict) -> str:
    remote_only       = prefs["search"].get("remote_only", False)
    easy_apply_only   = prefs["search"].get("easy_apply_only", True)
    experience_levels = prefs["filters"].get("experience_level", [])

    exp_map = {
        "Internship":      "1",
        "Entry level":     "2",
        "Associate":       "3",
        "Mid-Senior level":"4",
        "Director":        "5",
        "Executive":       "6",
    }
    f_exp = ",".join(exp_map[e] for e in experience_levels if e in exp_map)

    params = {
        "keywords": keyword,
        "location": location,
        "f_TP":     "1",    # past 24 hours
        "sortBy":   "DD",   # date posted
    }
    if easy_apply_only:
        params["f_LF"] = "f_AL"
    if f_exp:
        params["f_E"] = f_exp
    if remote_only:
        params["f_WT"] = "2"

    return "https://www.linkedin.com/jobs/search/?" + urllib.parse.urlencode(params)


def get_job_listings(page: Page, prefs: dict) -> list[dict]:
    keywords            = prefs["search"]["keywords"]
    locations           = prefs["search"].get("locations") or [prefs["search"].get("location", "India")]
    blacklist_companies = [c.lower() for c in prefs["blacklist"].get("companies", [])]
    blacklist_keywords  = [k.lower() for k in prefs["blacklist"].get("keywords_in_title", [])]

    jobs     = []
    seen_ids = set()

    for location in locations:
        for keyword in keywords:
            url = build_search_url(keyword, location, prefs)
            print(f"[search] Searching: {keyword} in {location}")
            try:
                page.goto(url, timeout=30000)
            except Exception as e:
                print(f"[search] Skipping '{keyword}' in {location} — page load failed: {e}")
                continue
            time.sleep(3)

            for _ in range(3):
                page.keyboard.press("End")
                time.sleep(1.5)

            cards = page.query_selector_all(".job-card-container")
            print(f"[search] Found {len(cards)} listings for '{keyword}' in {location}")

            for card in cards:
                try:
                    job_id = card.get_attribute("data-job-id") or card.get_attribute("data-occludable-job-id")
                    if not job_id or job_id in seen_ids:
                        continue

                    link_el = card.query_selector("a[href*='/jobs/view/']")
                    title   = link_el.inner_text().strip() if link_el else ""

                    if not title:
                        for sel in [
                            ".job-card-list__title",
                            ".job-card-container__primary-description",
                            ".artdeco-entity-lockup__title",
                            "strong",
                        ]:
                            el = card.query_selector(sel)
                            if el:
                                title = el.inner_text().strip()
                                if title:
                                    break
                    if not title:
                        title = "Unknown Title"

                    company_el = card.query_selector(
                        ".job-card-container__company-name, "
                        ".artdeco-entity-lockup__subtitle, "
                        ".job-card-container__primary-description"
                    )
                    company = company_el.inner_text().strip() if company_el else "Unknown Company"
                    job_url = link_el.get_attribute("href") if link_el else ""
                    if job_url and not job_url.startswith("http"):
                        job_url = "https://www.linkedin.com" + job_url

                    if company.lower() in blacklist_companies:
                        continue
                    if any(kw in title.lower() for kw in blacklist_keywords):
                        continue

                    # Detect whether the card shows Easy Apply or an external apply button.
                    # LinkedIn renders "Easy Apply" as visible text on the card footer
                    # when the job supports the in-platform modal; external jobs don't.
                    card_text = (card.inner_text() or "").lower()
                    apply_type = "easy_apply" if "easy apply" in card_text else "external"

                    seen_ids.add(job_id)
                    jobs.append({
                        "job_id":     job_id,
                        "title":      title,
                        "company":    company,
                        "url":        job_url,
                        "location":   location,
                        "apply_type": apply_type,
                    })
                except Exception:
                    continue

    return jobs
