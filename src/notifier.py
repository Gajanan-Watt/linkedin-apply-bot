import os
from twilio.rest import Client

_client = None


def _get_client():
    global _client
    if _client is None:
        _client = Client(os.getenv("TWILIO_ACCOUNT_SID"), os.getenv("TWILIO_AUTH_TOKEN"))
    return _client


def send_whatsapp(message: str):
    try:
        _get_client().messages.create(
            from_=os.getenv("TWILIO_WHATSAPP_FROM"),
            to=os.getenv("TWILIO_WHATSAPP_TO"),
            body=message,
        )
        print(f"[notify] WhatsApp sent: {message[:60]}...")
    except Exception as e:
        print(f"[notify] WhatsApp failed: {e}")


def notify_applied(job_title: str, company: str, job_url: str):
    send_whatsapp(
        f"✅ Applied!\n"
        f"*{job_title}* at *{company}*\n"
        f"{job_url}"
    )


def notify_run_summary(applied: int, skipped: int, failed: int):
    send_whatsapp(
        f"📊 Run complete\n"
        f"Applied: {applied} | Skipped: {skipped} | Failed: {failed}"
    )
