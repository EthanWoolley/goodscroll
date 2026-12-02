"""Sending email (password reset codes).

Uses SMTP when SMTP_HOST is set; any provider with SMTP works (Resend,
Postmark, SES, Gmail). Without it, the message is written to the server log,
which is fine for local development but means users can't reset passwords in
production.
"""

import asyncio
import logging
import smtplib
from email.message import EmailMessage

from backend.config import get_settings

log = logging.getLogger(__name__)

# Tests replace this to capture outgoing mail.
outbox: list[EmailMessage] | None = None


def _send_sync(msg: EmailMessage) -> None:
    s = get_settings()
    with smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=15) as smtp:
        smtp.starttls()
        if s.smtp_user:
            smtp.login(s.smtp_user, s.smtp_password)
        smtp.send_message(msg)


async def send(to: str, subject: str, body: str) -> None:
    s = get_settings()
    msg = EmailMessage()
    msg["To"] = to
    msg["From"] = s.smtp_from or s.contact_email
    msg["Subject"] = subject
    msg.set_content(body)
    if outbox is not None:
        outbox.append(msg)
        return
    if not s.smtp_host:
        log.warning("SMTP is not configured; email to %s not sent:\n%s", to, body)
        return
    try:
        await asyncio.to_thread(_send_sync, msg)
    except Exception:
        log.exception("Failed to send email to %s", to)
