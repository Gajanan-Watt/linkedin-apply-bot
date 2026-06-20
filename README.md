# LinkedIn Easy Apply Bot

Automatically applies to LinkedIn Easy Apply jobs based on your profile and preferences. Uses a Groq LLM (free tier) to answer form questions and Twilio WhatsApp to send notifications.

## How it works

1. Logs in to LinkedIn with your credentials
2. Searches for jobs matching your keywords and location
3. Filters jobs by relevance (configurable keywords)
4. Opens each job page, clicks Easy Apply, and fills the multi-step form
5. Sends a WhatsApp message for each successful application (optional)

## Prerequisites

- Python 3.11+
- A [Groq API key](https://console.groq.com/) (free)
- A [Twilio account](https://www.twilio.com/) for WhatsApp notifications (optional)
- LinkedIn account

## Setup

### 1. Clone and install

```bash
git clone https://github.com/YOUR_USERNAME/linkedin-apply-bot.git
cd linkedin-apply-bot

python -m venv venv
source venv/bin/activate        # Windows: venv\Scripts\activate
pip install -r requirements.txt
playwright install chromium
```

### 2. Configure credentials

Copy the example env file and fill in your values:

```bash
cp .env.example .env
```

Edit `.env`:

```env
# LinkedIn credentials
LINKEDIN_EMAIL=your@email.com
LINKEDIN_PASSWORD=yourpassword

# Groq API (free at console.groq.com)
GROQ_API_KEY=gsk_xxxxxxxxxxxxxxxxxxxx

# Twilio WhatsApp notifications (optional — remove these lines to disable)
TWILIO_ACCOUNT_SID=ACxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx
TWILIO_AUTH_TOKEN=xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx
TWILIO_WHATSAPP_FROM=whatsapp:+14155238886
TWILIO_WHATSAPP_TO=whatsapp:+91XXXXXXXXXX
```

If you skip Twilio, the bot will print results to the terminal instead.

### 3. Set up your profile

Edit `config/profile.yaml` — replace all `YOUR_*` placeholders with your real information:

- **personal**: name, email, phone, LinkedIn URL, GitHub URL, portfolio URL
- **experience**: total years, current company, skills and years per skill
- **education**: degree, field, university
- **salary**: expected salary in INR and USD
- **pre_answered_questions**: short answers to common form questions (phone number, CTC, notice period, etc.)

### 4. Configure job preferences

Edit `config/job_prefs.yaml`:

- **keywords**: job titles to search for
- **locations**: cities or countries (e.g. `"India"`, `"Singapore"`, `"United Kingdom"`)
- **remote_only**: set `true` to only get remote jobs
- **limits**: max applications per run / per day, delay between applications
- **blacklist**: companies or job title keywords to skip
- **relevance**: keywords that must appear in the job (and keywords that trigger a skip)

### 5. Add your resume

Place your resume at `resume.pdf` in the project root. LinkedIn will use the resume already on your profile — this file is for your own reference.

## Running the bot

**Run once:**
```bash
source venv/bin/activate
python main.py
```

**Run on a schedule (every 2 hours):**
```bash
RUN_MODE=schedule python main.py
```

**Test a single job URL:**
```bash
JOB_URL="https://www.linkedin.com/jobs/view/1234567890" python main.py
```

## Twilio WhatsApp setup

1. Sign up at [twilio.com](https://www.twilio.com/)
2. Go to **Messaging > Try it out > Send a WhatsApp message**
3. Follow the sandbox instructions: send the join phrase to the Twilio number from your WhatsApp
4. Add your Account SID, Auth Token, and phone numbers to `.env`

The sandbox session expires every 72 hours — re-send the join phrase to reactivate it.

## Project structure

```
config/
  profile.yaml       # your personal info and pre-answered questions
  job_prefs.yaml     # search keywords, locations, filters
  cover_letter.txt   # cover letter template ({{job_title}} and {{company_name}} are replaced)
data/
  learned_qa.json    # auto-saved answers from previous runs (gitignored)
  jobs.db            # SQLite tracker — avoids re-applying to the same job (gitignored)
src/
  ai_answerer.py     # Groq LLM + skill lookup + learned Q&A
  auth.py            # LinkedIn login
  browser.py         # Playwright browser setup
  filter.py          # relevance filtering
  notifier.py        # Twilio WhatsApp notifications
  search.py          # LinkedIn job search
  tracker.py         # SQLite applied/failed job tracking
  handlers/
    easy_apply.py    # Easy Apply modal form handler
main.py              # entry point
```

## Notes

- The bot only applies to **LinkedIn Easy Apply** jobs (not external application links).
- It skips jobs you have already applied to (tracked in `data/jobs.db`).
- Answers to unusual form questions are saved in `data/learned_qa.json` and reused on future runs.
- LinkedIn may rate-limit aggressive usage. The default delay between applications is 30 seconds.
