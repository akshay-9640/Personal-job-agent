"""Minimal SMTP notification sender. No inbox/IMAP integration -- this is
one-way "notify me" email, not an email client.
"""
import smtplib
from email.mime.text import MIMEText

from . import crypto
from .models import AppSettings


def send_email(app_settings: AppSettings, to: str, subject: str, body: str) -> None:
    if not (app_settings.smtp_host and app_settings.smtp_username and to):
        raise RuntimeError("SMTP host/username and a recipient address are required")

    password = crypto.decrypt(app_settings.smtp_password_encrypted)

    msg = MIMEText(body)
    msg["Subject"] = subject
    msg["From"] = app_settings.smtp_username
    msg["To"] = to

    with smtplib.SMTP(app_settings.smtp_host, app_settings.smtp_port) as server:
        server.starttls()
        server.login(app_settings.smtp_username, password)
        server.sendmail(app_settings.smtp_username, [to], msg.as_string())
