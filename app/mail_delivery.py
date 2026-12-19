"""Shared SMTP transport for codes and opted-in operational notices."""
import smtplib
import ssl
from email.message import EmailMessage


def send_email(settings, address, subject, body):
    if not settings.estate_smtp_host or not settings.estate_smtp_from:
        raise ValueError('email_not_configured')
    message=EmailMessage()
    message['From']=settings.estate_smtp_from
    message['To']=address
    message['Subject']=subject
    message.set_content(body)
    context=ssl.create_default_context()
    secure=settings.estate_smtp_port==465
    cls=smtplib.SMTP_SSL if secure else smtplib.SMTP
    with cls(settings.estate_smtp_host,settings.estate_smtp_port,timeout=15,**({'context':context} if secure else {})) as smtp:
        if not secure:smtp.starttls(context=context)
        if settings.estate_smtp_user:
            smtp.login(settings.estate_smtp_user,settings.estate_smtp_password.get_secret_value())
        refused=smtp.send_message(message)
        if refused:raise smtplib.SMTPRecipientsRefused(refused)
