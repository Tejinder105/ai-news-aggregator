import os
import smtplib
import ssl
from dataclasses import dataclass
from email.headerregistry import Address
from email.message import EmailMessage
from html import escape
from urllib.parse import urlsplit

from app.agent.email_agent import EmailDigestResponse
from app.settings import load_settings


class AmbiguousDeliveryError(Exception):
    """The connection failed after submission began and acceptance is unknown."""


@dataclass(frozen=True)
class SubscriptionLinks:
    manage: str
    unsubscribe: str


def send_email(subject: str, body_text: str, body_html: str | None = None, *, recipient: str | None = None):
    load_settings()
    sender = os.getenv("MY_EMAIL", "").strip()
    explicit_recipient = recipient is not None
    recipient = (recipient if explicit_recipient else os.getenv("DIGEST_RECIPIENT", "")).strip()
    if not sender or not recipient:
        if explicit_recipient:
            raise ValueError("Set MY_EMAIL and provide a recipient to deliver the digest")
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
    accepted = False
    uncertain = False
    try:
        with connection as smtp:
            if security == "starttls":
                smtp.starttls(context=context)
            if username:
                smtp.login(username, password)
            try:
                smtp.send_message(message)
            except (smtplib.SMTPResponseException, smtplib.SMTPRecipientsRefused, smtplib.SMTPNotSupportedError):
                raise
            except OSError:
                uncertain = True
                raise
            accepted = True
    except OSError as exc:
        if explicit_recipient and uncertain:
            raise AmbiguousDeliveryError("SMTP acceptance could not be confirmed") from exc
        if not (explicit_recipient and accepted):
            raise


def is_source_url(url: str) -> bool:
    try:
        parsed = urlsplit(url)
        return parsed.scheme in {"http", "https"} and bool(parsed.hostname) and not any(
            character.isspace() or ord(character) < 32 for character in url
        )
    except ValueError:
        return False


def format_digest(digest: EmailDigestResponse, *, links: SubscriptionLinks | None = None) -> tuple[str, str]:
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
    if links is not None:
        text.extend([f"Manage preferences: {links.manage}", f"Unsubscribe: {links.unsubscribe}"])
        html.append(
            f'<footer><p><a href="{escape(links.manage)}">Manage preferences</a> · '
            f'<a href="{escape(links.unsubscribe)}">Unsubscribe</a></p></footer>'
        )
    html.append("</main></body></html>")
    return "\n\n".join(text), "\n".join(html)
