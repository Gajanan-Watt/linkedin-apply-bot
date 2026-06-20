import os
import re
import json
import time
from groq import Groq
from src.paths import LEARNED_QA_PATH, DATA_DIR

_client = None
_learned_cache: list = []
_learned_mtime: float = 0.0


def _get_client() -> Groq:
    global _client
    if _client is None:
        _client = Groq(api_key=os.getenv("GROQ_API_KEY"))
    return _client


SYSTEM_PROMPT = """You are filling out a job application form on behalf of the candidate.
Given a form question and the candidate's profile, respond with ONLY the answer — no explanation, no punctuation around it, no extra text.
Keep answers short and professional.
Rules:
- Yes/No questions: reply with just 'Yes' or 'No'
- Numeric fields (years, salary, CTC, months): reply with ONLY the number — no units, no currency symbols, no extra words (e.g. '6' not '6 years', '2500000' not '2500000 INR')
- URL fields: reply with only the full URL
- Short text fields: one concise sentence maximum"""


def answer_question(question: str, profile: dict, job_context: dict = None) -> str:
    context_parts = [
        f"Candidate name: {profile['personal']['name']}",
        f"Total experience: {profile['experience']['total_years']} years",
        f"Location: {profile['personal']['location']}",
        f"Work authorization: {'Yes' if profile['work_authorization']['authorized'] else 'No'}",
        f"Requires sponsorship: {'Yes' if profile['work_authorization']['require_sponsorship'] else 'No'}",
        f"Expected salary: {profile['salary'].get('expected_inr', '')} INR / {profile['salary'].get('expected_usd', '')} USD",
        f"Notice period: 30 days",
        f"Portfolio URL: {profile['personal'].get('portfolio_url', '')}",
        f"GitHub: {profile['personal'].get('github_url', '')}",
        f"LinkedIn: {profile['personal'].get('linkedin_url', '')}",
    ]
    if job_context:
        context_parts.append(f"Job title being applied to: {job_context.get('title', '')}")
        context_parts.append(f"Company: {job_context.get('company', '')}")
        if job_context.get("description"):
            context_parts.append(f"Job description summary: {job_context['description'][:1000]}")

    context = "\n".join(context_parts)
    last_err = None
    for attempt in range(4):
        try:
            response = _get_client().chat.completions.create(
                model="llama-3.3-70b-versatile",
                messages=[
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": f"Candidate profile:\n{context}\n\nQuestion: {question}"},
                ],
                max_tokens=100,
                temperature=0.2,
            )
            return response.choices[0].message.content.strip()
        except Exception as e:
            last_err = e
            wait = 2 ** attempt
            print(f"[ai] Groq error (attempt {attempt + 1}/4): {e}. Retrying in {wait}s...")
            time.sleep(wait)
    raise RuntimeError(f"Groq API failed after 4 attempts: {last_err}")


def _load_learned() -> list:
    """Load learned_qa.json, re-reading only when the file has changed since last call."""
    global _learned_cache, _learned_mtime
    try:
        mtime = os.path.getmtime(LEARNED_QA_PATH)
        if _learned_cache and mtime == _learned_mtime:
            return _learned_cache
        with open(LEARNED_QA_PATH) as f:
            _learned_cache = json.load(f)
        _learned_mtime = mtime
    except Exception:
        _learned_cache = []
    return _learned_cache


def find_pre_answered(question: str, pre_answers: list) -> str | None:
    q = re.sub(r'[\n\r]+', ' ', question).lower().strip().rstrip('*').strip()
    q = re.sub(r'\s*(required|optional)\s*$', '', q).strip()

    # Extract options list if present (e.g. "Phone Type. Options: Home, Work, Mobile")
    opts_match = re.search(r'\.?\s*options?:\s*(.+)$', q, re.IGNORECASE)
    options_lower = []
    if opts_match:
        options_lower = [o.strip().lower() for o in opts_match.group(1).split(',')]
        q = q[:opts_match.start()].strip()

    for entry in pre_answers:
        key = re.sub(r'[\n\r]+', ' ', entry["q"]).lower().strip()
        if key in q or q in key:
            val = str(entry.get("a", "")).lower()
            # If the question has a fixed option list, reject answers that aren't in it
            if options_lower and not any(val in opt or opt in val for opt in options_lower):
                continue
            return entry["a"]
    return None


def find_skill_years(question: str, profile: dict) -> str | None:
    """Return years of experience for a skill mentioned in the question."""
    skills = profile.get("experience", {}).get("skills", {})
    # Normalise: strip punctuation so "Next.js" → "nextjs", "Node.js" → "nodejs"
    q_raw = question.lower()
    q_norm = re.sub(r'[.\-_/]', '', q_raw)
    for skill, years in skills.items():
        if skill.lower() in q_raw or skill.lower() in q_norm:
            return str(years)
    aliases = {
        "react": "reactjs", "reactjs": "reactjs",
        "node": "nodejs",   "nodejs": "nodejs",
        "next": "nextjs",   "nextjs": "nextjs",
        "nest": "nestjs",   "nestjs": "nestjs",
        "js": "javascript", "ts": "typescript",
        "genai": "genai",   "gen ai": "genai",
        "openai": "openai", "llm": "llm",
    }
    for alias, skill_key in aliases.items():
        alias_norm = re.sub(r'[.\-_/]', '', alias)
        if alias_norm in q_norm.split() or f" {alias_norm} " in f" {q_norm} ":
            if skill_key in skills:
                return str(skills[skill_key])
    return None


def save_qa(question: str, answer: str):
    """Upsert a Q&A pair into learned_qa.json so the bot remembers it next run."""
    if not question or not answer:
        return
    os.makedirs(DATA_DIR, exist_ok=True)
    try:
        with open(LEARNED_QA_PATH) as f:
            learned = json.load(f)
    except Exception:
        learned = []
    q_norm = question.lower().strip()
    for entry in learned:
        if entry.get("q", "").lower().strip() == q_norm:
            entry["a"] = answer
            with open(LEARNED_QA_PATH, "w") as f:
                json.dump(learned, f, indent=2, ensure_ascii=False)
            print(f"[learned] Updated: '{question[:60]}' → '{answer}'")
            return
    learned.append({"q": question, "a": answer})
    with open(LEARNED_QA_PATH, "w") as f:
        json.dump(learned, f, indent=2, ensure_ascii=False)
    print(f"[learned] Saved: '{question[:60]}' → '{answer}'")


def _is_yesno_options(question: str) -> bool:
    """Return True if the question's only options are Yes and No (in either order)."""
    return bool(re.search(r'options?:\s*(yes,\s*no|no,\s*yes)\s*$', question, re.IGNORECASE))


def get_answer(question: str, profile: dict, job_context: dict = None) -> str:
    # Location-aware visa sponsorship — must run before any lookup
    if re.search(r'visa|sponsorship|sponsor', question, re.IGNORECASE):
        job_location = (job_context or {}).get('location', 'India')
        answer = 'No' if job_location.lower() == 'india' else 'Yes'
        print(f"[ai] Sponsorship ({job_location}): '{question}' → '{answer}'")
        return answer

    # Hybrid-learned answers take highest priority
    learned = _load_learned()
    if learned:
        matched = find_pre_answered(question, learned)
        if matched:
            print(f"[ai] Learned: '{question}' → '{matched}'")
            return matched

    # Skill-specific years ("years of experience with X") before generic lookup
    if re.search(r'years?.*(with|in)\s+\w', question, re.IGNORECASE):
        skill_years = find_skill_years(question, profile)
        if skill_years is not None:
            if _is_yesno_options(question):
                answer = "Yes" if int(skill_years) > 0 else "No"
            else:
                answer = skill_years
            print(f"[ai] Skill lookup: '{question}' → '{answer}'")
            return answer
        if re.search(r'\bwith\b', question, re.IGNORECASE):
            answer = "No" if _is_yesno_options(question) else "5"
            print(f"[ai] Unknown skill in '{question}' → '{answer}'")
            return answer

    # Profile pre-answered table
    pre_answers = profile.get("pre_answered_questions", [])
    matched = find_pre_answered(question, pre_answers)
    if matched:
        print(f"[ai] Pre-answered: '{question}' → '{matched}'")
        return matched

    # General skill years
    skill_years = find_skill_years(question, profile)
    if skill_years:
        if _is_yesno_options(question):
            answer = "Yes" if int(skill_years) > 0 else "No"
        else:
            answer = skill_years
        print(f"[ai] Skill lookup: '{question}' → '{answer}'")
        return answer

    # Groq fallback
    answer = answer_question(question, profile, job_context)
    answer_stripped = re.sub(r'\s*(INR|USD|EUR|GBP|CNY|LPA)\s*$', '', answer, flags=re.IGNORECASE).strip()
    if answer_stripped != answer:
        print(f"[ai] Stripped currency suffix: '{answer}' → '{answer_stripped}'")
        answer = answer_stripped
    print(f"[ai] Groq answered: '{question}' → '{answer}'")
    return answer
