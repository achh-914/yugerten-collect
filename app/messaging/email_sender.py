"""Envoi SMTP (Gmail pour les essais). Mode TEST: tout part vers UNE seule adresse."""
import smtplib
import ssl
from email.message import EmailMessage
from typing import Callable


class EmailNotConfigured(RuntimeError):
    pass


class EmailSender:
    def __init__(
        self,
        host: str,
        port: int,
        user: str,
        password: str,
        from_name: str,
        test_recipient: str | None = None,
        smtp_factory: Callable[..., smtplib.SMTP] | None = None,
    ):
        self.host, self.port, self.user, self.password = host, port, user, password
        self.from_name = from_name.replace("\n", " ").replace("\r", " ")
        self.test_recipient = test_recipient
        self._factory = smtp_factory or smtplib.SMTP

    def send(self, to: str, subject: str, body: str) -> None:
        subject = subject.replace("\n", " ").replace("\r", " ")
        if self.test_recipient:
            # Sécurité d'essai: JAMAIS vers le vrai client tant que ce mode est actif
            subject = f"[TEST pour {to}] {subject}"
            to = self.test_recipient
        msg = EmailMessage()
        msg["From"] = f"{self.from_name} <{self.user}>"
        msg["To"] = to
        msg["Subject"] = subject
        msg.set_content(body)  # UTF-8 automatique (arabe, accents)
        with self._factory(self.host, self.port, timeout=20) as smtp:
            smtp.starttls(context=ssl.create_default_context())
            smtp.login(self.user, self.password)
            smtp.send_message(msg)


def build_sender() -> EmailSender:
    from app.core.config import settings

    if not (settings.smtp_user and settings.smtp_password):
        raise EmailNotConfigured("SMTP_USER / SMTP_PASSWORD manquants (voir .env.example)")
    return EmailSender(
        settings.smtp_host, settings.smtp_port, settings.smtp_user,
        settings.smtp_password, settings.smtp_from_name, settings.smtp_test_recipient,
    )
