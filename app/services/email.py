import os
import smtplib
import ssl
from email.headerregistry import Address
from email.message import EmailMessage
from html import escape
from urllib.parse import urlsplit

from app.agent.email_agent import EmailDigestResponse
from app.settings import load_settings


def send_email(subject: str, body_text: str, body_html: str | None = None):
    load_settings()
    sender = os.getenv("MY_EMAIL", "").strip()
    recipient = os.getenv("DIGEST_RECIPIENT", "").strip()
    if not sender or not recipient:
        raise ValueError("Set MY_EMAIL and DIGEST_RECIPIENT to deliver the digest")

    host = os.getenv("SMTP_HOST", "smtp.gmail.com")
    security = os.getenv("SMTP_SECURITY", "ssl").lower()
    default_ports = {"ssl": 465, "starttls": 587, "none": 1025}
    if security not in default_ports:
        raise ValueError("SMTP_SECURITY must be ssl, starttls, or none")
    port = int(os.getenv("SMTP_PORT") or default_ports[security])
    if not host or not 1 <= port <= 65535:
        raise ValueError("Set a valid SMTP_HOST and SMTP_PORT")
    password = os.getenv("APP_PASSWORD", "")
    username = os.getenv("SMTP_USERNAME", "").strip() or (sender if password else "")
    if username and not password:
        raise ValueError("Set APP_PASSWORD when SMTP_USERNAME is configured")
    if password and security == "none":
        raise ValueError("SMTP credentials require ssl or starttls")

    message = EmailMessage()
    message["Subject"] = subject
    message["From"] = Address(addr_spec=sender)
    message["To"] = Address(addr_spec=recipient)
    message.set_content(body_text)
    if body_html:
        message.add_alternative(body_html, subtype="html")

    context = ssl.create_default_context()
    connection = (
        smtplib.SMTP_SSL(host, port, timeout=30, context=context)
        if security == "ssl" else smtplib.SMTP(host, port, timeout=30)
    )
    with connection as smtp:
        if security == "starttls":
            smtp.starttls(context=context)
        if username:
            smtp.login(username, password)
        smtp.send_message(message)


def is_source_url(url: str) -> bool:
    try:
        parsed = urlsplit(url)
        return parsed.scheme in {"http", "https"} and bool(parsed.hostname) and not any(
            character.isspace() or ord(character) < 32 for character in url
        )
    except ValueError:
        return False


def format_digest(digest: EmailDigestResponse) -> tuple[str, str]:
    greeting = digest.introduction.greeting
    introduction = digest.introduction.introduction
    text = [greeting, introduction]
    html = [
        '<!doctype html><html lang="en"><meta charset="utf-8"><body>',
        '<main style="max-width:640px;margin:auto;font:16px/1.5 Arial,sans-serif">',
        f"<h1>Daily AI News Digest</h1><p>{escape(greeting)}</p><p>{escape(introduction)}</p>",
    ]
    for index, article in enumerate(digest.articles, 1):
        if not is_source_url(article.url):
            raise ValueError("Digest contains an invalid source URL")
        text.append(f"{index}. {article.title}\n{article.summary}\n{article.url}")
        html.append(
            f"<h2>{index}. {escape(article.title)}</h2><p>{escape(article.summary)}</p>"
            f'<p><a href="{escape(article.url)}">Read the original</a></p>'
        )
    html.append("</main></body></html>")
    return "\n\n".join(text), "\n".join(html)
