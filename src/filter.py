def is_relevant_job(job: dict, description: str, prefs: dict) -> tuple[bool, str]:
    relevance = prefs.get("relevance", {})
    must_match = [k.lower() for k in relevance.get("must_match_one", [])]
    exclude_if = [k.lower() for k in relevance.get("exclude_if_found", [])]

    title = job.get("title", "").lower()
    desc = description.lower()
    combined = f"{title} {desc}"

    # Hard exclude — check BOTH title and description
    for keyword in exclude_if:
        if keyword in title:
            return False, f"excluded keyword in title: '{keyword}'"
        if keyword in desc:
            return False, f"excluded keyword in description: '{keyword}'"

    # If description could not be extracted, trust the title alone
    if not desc.strip():
        for keyword in must_match:
            if keyword in title:
                return True, f"title matched '{keyword}' (no description available)"
        return False, f"no description extracted and title '{title}' didn't match any keyword"

    # Normal check — title + description
    if must_match:
        for keyword in must_match:
            if keyword in combined:
                return True, f"matched '{keyword}'"
        return False, f"no relevant keywords found — title: '{title}'"

    return True, "no filter configured"
