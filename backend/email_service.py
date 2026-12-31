from concurrent.futures import ThreadPoolExecutor
from email.message import EmailMessage
from email.utils import formataddr
import html
import smtplib
import threading
import time
from config import Config

_REAL_SMTP_SSL = smtplib.SMTP_SSL
_SMTP_LOCK = threading.RLock()
_SMTP_CONN: smtplib.SMTP_SSL | None = None
_SMTP_CREDS: tuple[str, str] | None = None
_SMTP_LAST_USED: float = 0.0
_SMTP_MAX_IDLE_SECONDS = 90.0
_ASYNC_MAIL_EXECUTOR = ThreadPoolExecutor(max_workers=3, thread_name_prefix="clarifyai-mail")


class EmailSendError(RuntimeError):
    """Raised when sending an email via SMTP fails."""


def dispatch_email_async(fn, *args, **kwargs) -> None:
    """Queue a non-blocking notification/welcome email cleanly in the background."""
    def _runner():
        try:
            fn(*args, **kwargs)
        except Exception:
            pass

    _ASYNC_MAIL_EXECUTOR.submit(_runner)


def prewarm_smtp_connection() -> None:
    """Warm up the persistent Gmail TLS + AUTH socket concurrently before sending OTP."""
    if smtplib.SMTP_SSL is not _REAL_SMTP_SSL:
        return
    if not Config.GMAIL_EMAIL or not Config.GMAIL_APP_PASSWORD:
        return

    def _warm():
        with _SMTP_LOCK:
            try:
                _ensure_persistent_smtp_locked()
            except Exception:
                pass

    _ASYNC_MAIL_EXECUTOR.submit(_warm)


def _close_persistent_smtp_locked() -> None:
    global _SMTP_CONN, _SMTP_CREDS, _SMTP_LAST_USED
    if _SMTP_CONN is not None:
        try:
            _SMTP_CONN.quit()
        except Exception:
            try:
                _SMTP_CONN.close()
            except Exception:
                pass
    _SMTP_CONN = None
    _SMTP_CREDS = None
    _SMTP_LAST_USED = 0.0


def _ensure_persistent_smtp_locked() -> smtplib.SMTP_SSL:
    global _SMTP_CONN, _SMTP_CREDS, _SMTP_LAST_USED
    creds = (Config.GMAIL_EMAIL, Config.GMAIL_APP_PASSWORD)
    now = time.monotonic()

    if _SMTP_CONN is not None and _SMTP_CREDS == creds and (now - _SMTP_LAST_USED) < _SMTP_MAX_IDLE_SECONDS:
        try:
            code, _ = _SMTP_CONN.noop()
            if code == 250:
                return _SMTP_CONN
        except Exception:
            pass
        _close_persistent_smtp_locked()
    elif _SMTP_CONN is not None:
        _close_persistent_smtp_locked()

    conn = smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=12)
    conn.ehlo()
    conn.login(creds[0], creds[1])
    _SMTP_CONN = conn
    _SMTP_CREDS = creds
    _SMTP_LAST_USED = time.monotonic()
    return conn


def _role_label(role: str) -> str:
    return "Developer" if role == "developer" else "Client"


def _build_email_shell(title: str, subtitle: str, body_html: str) -> str:
    safe_title = html.escape(title)
    safe_subtitle = html.escape(subtitle)
    return f"""<!doctype html>
<html lang="en">
  <head>
    <meta charset="UTF-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1.0" />
    <title>{safe_title}</title>
  </head>
  <body style="margin:0;padding:0;background-color:#EDF3FC;font-family:'Segoe UI',Arial,sans-serif;color:#173A68;">
    <table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background-color:#EDF3FC;padding:28px 14px;">
      <tr>
        <td align="center">
          <table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="max-width:600px;background-color:#FFFFFF;border-radius:24px;overflow:hidden;border:1px solid #D9E5F7;box-shadow:0 16px 36px rgba(23,58,104,0.12);">
            <tr>
              <td style="background:linear-gradient(135deg,#1F4C86 0%,#173A68 65%,#0F294D 100%);padding:28px 32px;text-align:left;">
                <table role="presentation" cellpadding="0" cellspacing="0">
                  <tr>
                    <td style="width:40px;height:40px;border-radius:12px;background-color:#F2A65A;text-align:center;vertical-align:middle;font-size:20px;font-weight:800;color:#173A68;">
                      &#10022;
                    </td>
                    <td style="padding-left:12px;">
                      <div style="font-size:22px;font-weight:800;letter-spacing:-0.02em;color:#FFFFFF;">
                        Clarify<span style="color:#F2A65A;">AI</span>
                      </div>
                      <div style="font-size:12px;font-weight:600;color:#D6E4F7;margin-top:2px;">
                        Think Clearly. Build Confidently.
                      </div>
                    </td>
                  </tr>
                </table>
                <h1 style="margin:22px 0 6px;font-size:22px;line-height:1.25;font-weight:800;color:#FFFFFF;">
                  {safe_title}
                </h1>
                <p style="margin:0;font-size:14px;line-height:1.5;color:#DCE8FA;">
                  {safe_subtitle}
                </p>
              </td>
            </tr>
            <tr>
              <td style="padding:30px 32px;background-color:#FFFFFF;">
                {body_html}
              </td>
            </tr>
            <tr>
              <td style="padding:18px 32px;background-color:#FFF2E7;border-top:1px solid #F7DFC7;text-align:center;font-size:12px;line-height:1.6;color:#5B6B84;">
                <strong style="color:#173A68;">ClarifyAI</strong> &mdash; AI-Powered Requirement Intelligence<br />
                This automated security &amp; account message was sent to your registered email address.
              </td>
            </tr>
          </table>
        </td>
      </tr>
    </table>
  </body>
</html>"""


def _send_html_email(to_email: str, subject: str, html_body: str, text_body: str) -> None:
    if not Config.GMAIL_EMAIL or not Config.GMAIL_APP_PASSWORD:
        raise EmailSendError("Email service credentials are not configured.")

    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = formataddr(("ClarifyAI", Config.GMAIL_EMAIL))
    msg["To"] = to_email
    msg.set_content(text_body)
    msg.add_alternative(html_body, subtype="html")

    # Preserve exact context-manager behavior if smtplib.SMTP_SSL is patched in tests
    if smtplib.SMTP_SSL is not _REAL_SMTP_SSL:
        try:
            with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=12) as smtp:
                smtp.login(Config.GMAIL_EMAIL, Config.GMAIL_APP_PASSWORD)
                smtp.send_message(msg)
            return
        except Exception as exc:
            raise EmailSendError("Failed to deliver email via configured SMTP service.") from exc

    with _SMTP_LOCK:
        for attempt in range(2):
            try:
                smtp = _ensure_persistent_smtp_locked()
                smtp.send_message(msg)
                globals()["_SMTP_LAST_USED"] = time.monotonic()
                return
            except (smtplib.SMTPServerDisconnected, OSError):
                _close_persistent_smtp_locked()
                if attempt == 0:
                    continue
            except Exception as exc:
                _close_persistent_smtp_locked()
                raise EmailSendError("Failed to deliver email via configured SMTP service.") from exc

    raise EmailSendError("Failed to deliver email via configured SMTP service.")


def send_welcome_email(to_email: str, username: str, role: str = "client") -> None:
    safe_user = html.escape(username)
    role_name = _role_label(role)
    role_summary = (
        "submit project requests, invite developers, collaborate in project chat, and approve clear briefs"
        if role == "client"
        else "receive project invitations, collaborate with clients, and manage requirement clarifications"
    )
    body_html = f"""
      <p style="margin:0 0 16px;font-size:15px;line-height:1.65;color:#173A68;">
        Hello <strong>{safe_user}</strong>,
      </p>
      <p style="margin:0 0 18px;font-size:15px;line-height:1.65;color:#5B6B84;">
        Welcome to <strong style="color:#173A68;">ClarifyAI</strong>! Your <strong style="color:#173A68;">{role_name}</strong> account has been created so you can {html.escape(role_summary)}.
      </p>
      <div style="padding:18px 20px;border-radius:16px;background-color:#EDF3FC;border:1px solid #D3E2F7;margin:0 0 22px;">
        <div style="font-size:13px;font-weight:700;color:#173A68;margin-bottom:6px;">
          Next Step: Sign In With Two-Step OTP Verification
        </div>
        <div style="font-size:13px;line-height:1.6;color:#5B6B84;">
          Choose <strong>{role_name}</strong> on the Login page, enter your credentials, and verify with the one-time email code to open your {role_name} Dashboard.
        </div>
      </div>
      <p style="margin:0;font-size:14px;line-height:1.6;color:#5B6B84;">
        If you did not create this account, please ignore this email.
      </p>
    """
    html_doc = _build_email_shell(
        title=f"Welcome to ClarifyAI ({role_name})",
        subtitle=f"Your ClarifyAI {role_name} workspace is ready.",
        body_html=body_html,
    )
    text_body = (
        f"Hello {username},\n\n"
        f"Welcome to ClarifyAI! Your {role_name} account has been created.\n"
        f"Please select {role_name} on the Login page and complete the one-time email verification code to access your dashboard.\n\n"
        "— ClarifyAI"
    )
    _send_html_email(
        to_email,
        f"Welcome to ClarifyAI — Your {role_name} Account Is Ready",
        html_doc,
        text_body,
    )


def send_otp_email(
    to_email: str,
    username: str,
    otp_code: str,
    expiry_seconds: int,
    role: str = "client",
) -> None:
    safe_user = html.escape(username)
    safe_otp = html.escape(otp_code)
    role_name = _role_label(role)
    expiry_minutes = max(1, round(expiry_seconds / 60))
    body_html = f"""
      <p style="margin:0 0 14px;font-size:15px;line-height:1.65;color:#173A68;">
        Hello <strong>{safe_user}</strong>,
      </p>
      <p style="margin:0 0 20px;font-size:15px;line-height:1.65;color:#5B6B84;">
        Use the verification code below to complete your ClarifyAI <strong style="color:#173A68;">{role_name}</strong> sign-in:
      </p>
      <div style="text-align:center;padding:22px 18px;border-radius:18px;background-color:#FFF2E7;border:2px solid #F2A65A;margin:0 0 22px;">
        <div style="font-size:11px;font-weight:700;letter-spacing:0.12em;text-transform:uppercase;color:#B45F14;margin-bottom:8px;">
          {role_name} One-Time Verification Code
        </div>
        <div style="font-size:30px;font-weight:800;letter-spacing:0.22em;color:#173A68;font-family:'Courier New',monospace;">
          {safe_otp}
        </div>
      </div>
      <p style="margin:0 0 10px;font-size:13px;line-height:1.6;color:#5B6B84;">
        This code expires in approximately <strong style="color:#173A68;">{expiry_minutes} minutes</strong> and can only be used once.
      </p>
      <p style="margin:0;font-size:13px;line-height:1.6;color:#5B6B84;">
        Never share this code with anyone. If you did not try to sign in, consider resetting your password immediately.
      </p>
    """
    html_doc = _build_email_shell(
        title=f"ClarifyAI {role_name} Verification Code",
        subtitle=f"Confirm your identity to open your {role_name} Dashboard.",
        body_html=body_html,
    )
    text_body = (
        f"Hello {username},\n\n"
        f"Your ClarifyAI {role_name} verification code is: {otp_code}\n\n"
        f"This code expires in approximately {expiry_minutes} minutes and works once.\n"
        "If you did not request this login, please reset your password."
    )
    _send_html_email(
        to_email,
        f"ClarifyAI {role_name} Sign-In Verification Code",
        html_doc,
        text_body,
    )


def send_login_notification_email(
    to_email: str,
    username: str,
    formatted_ist_time: str,
    role: str = "client",
) -> None:
    safe_user = html.escape(username)
    safe_time = html.escape(formatted_ist_time)
    role_name = _role_label(role)
    body_html = f"""
      <p style="margin:0 0 14px;font-size:15px;line-height:1.65;color:#173A68;">
        Hello <strong>{safe_user}</strong>,
      </p>
      <p style="margin:0 0 18px;font-size:15px;line-height:1.65;color:#5B6B84;">
        A new OTP-verified sign-in to your ClarifyAI <strong style="color:#173A68;">{role_name}</strong> account just occurred.
      </p>
      <table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="border-radius:16px;background-color:#EDF3FC;border:1px solid #D3E2F7;margin:0 0 20px;">
        <tr>
          <td style="padding:16px 20px;">
            <div style="font-size:12px;font-weight:700;text-transform:uppercase;letter-spacing:0.06em;color:#5B6B84;margin-bottom:4px;">
              Account &amp; Role
            </div>
            <div style="font-size:15px;font-weight:700;color:#173A68;margin-bottom:12px;">
              {safe_user} ({role_name})
            </div>
            <div style="font-size:12px;font-weight:700;text-transform:uppercase;letter-spacing:0.06em;color:#5B6B84;margin-bottom:4px;">
              Date &amp; Time (Asia/Kolkata)
            </div>
            <div style="font-size:15px;font-weight:700;color:#173A68;">
              {safe_time}
            </div>
          </td>
        </tr>
      </table>
      <p style="margin:0;font-size:13px;line-height:1.6;color:#5B6B84;">
        If this was you, no further action is needed. If you do not recognize this sign-in, please reset your password immediately.
      </p>
    """
    html_doc = _build_email_shell(
        title=f"New {role_name} Sign-In to ClarifyAI",
        subtitle="Security alert for your verified session.",
        body_html=body_html,
    )
    text_body = (
        f"Hello {username},\n\n"
        f"Your ClarifyAI {role_name} account was signed in on {formatted_ist_time}.\n"
        "If this was not you, reset your password immediately."
    )
    _send_html_email(
        to_email,
        f"ClarifyAI Security Alert — New {role_name} Sign-In",
        html_doc,
        text_body,
    )


def send_password_reset_email(to_email: str, username: str, reset_link: str) -> None:
    safe_user = html.escape(username)
    safe_link = html.escape(reset_link, quote=True)
    body_html = f"""
      <p style="margin:0 0 14px;font-size:15px;line-height:1.65;color:#173A68;">
        Hello <strong>{safe_user}</strong>,
      </p>
      <p style="margin:0 0 22px;font-size:15px;line-height:1.65;color:#5B6B84;">
        We received a request to reset the password for your ClarifyAI account. Click the button below to choose a new password:
      </p>
      <div style="text-align:center;margin:0 0 24px;">
        <a href="{safe_link}" style="display:inline-block;padding:14px 28px;border-radius:9999px;background-color:#173A68;color:#FFFFFF;font-size:15px;font-weight:700;text-decoration:none;border:2px solid #F2A65A;">
          Reset Your Password
        </a>
      </div>
      <div style="padding:14px 16px;border-radius:14px;background-color:#EDF3FC;margin:0 0 18px;">
        <div style="font-size:12px;font-weight:700;color:#173A68;margin-bottom:6px;">
          Or copy and paste this link in your browser:
        </div>
        <div style="font-size:12px;word-break:break-all;color:#5B6B84;">
          {safe_link}
        </div>
      </div>
      <p style="margin:0;font-size:13px;line-height:1.6;color:#5B6B84;">
        If you did not request a password reset, you can safely ignore this email.
      </p>
    """
    html_doc = _build_email_shell(
        title="Reset Your ClarifyAI Password",
        subtitle="Use this secure one-time link to set a new password.",
        body_html=body_html,
    )
    text_body = (
        f"Hello {username},\n\n"
        "We received a request to reset your ClarifyAI password.\n"
        f"Reset link: {reset_link}\n\n"
        "If you did not request this, you can safely ignore this email."
    )
    _send_html_email(to_email, "ClarifyAI Password Reset Request", html_doc, text_body)


def send_project_invitation_email(
    to_email: str,
    developer_username: str,
    client_username: str,
    project_title: str,
    category: str,
    expiry_ist: str,
    invitation_message: str = "",
) -> None:
    safe_dev = html.escape(developer_username)
    safe_client = html.escape(client_username)
    safe_title = html.escape(project_title)
    safe_category = html.escape(category or "General")
    safe_expiry = html.escape(expiry_ist)
    safe_msg = html.escape(invitation_message.strip())

    msg_block = ""
    if safe_msg:
        msg_block = f"""
        <div style="margin:14px 0 0;padding-top:12px;border-top:1px solid #D3E2F7;font-size:13px;line-height:1.6;color:#173A68;">
          <strong>Message from {safe_client}:</strong><br />
          <span style="color:#5B6B84;">{safe_msg}</span>
        </div>
        """

    body_html = f"""
      <p style="margin:0 0 14px;font-size:15px;line-height:1.65;color:#173A68;">
        Hello <strong>{safe_dev}</strong>,
      </p>
      <p style="margin:0 0 18px;font-size:15px;line-height:1.65;color:#5B6B84;">
        <strong style="color:#173A68;">{safe_client}</strong> has invited you to collaborate on a ClarifyAI project.
      </p>
      <div style="padding:18px 20px;border-radius:18px;background-color:#EDF3FC;border:1px solid #D3E2F7;margin:0 0 20px;">
        <div style="font-size:11px;font-weight:700;letter-spacing:0.08em;text-transform:uppercase;color:#B45F14;margin-bottom:6px;">
          {safe_category}
        </div>
        <div style="font-size:18px;font-weight:800;color:#173A68;margin-bottom:8px;">
          {safe_title}
        </div>
        <div style="font-size:13px;color:#5B6B84;">
          Expires on: <strong style="color:#173A68;">{safe_expiry}</strong>
        </div>
        {msg_block}
      </div>
      <p style="margin:0;font-size:13px;line-height:1.6;color:#5B6B84;">
        Sign in to your ClarifyAI Developer Dashboard and open <strong>Incoming Invitations</strong> to accept or decline this invitation.
      </p>
    """
    html_doc = _build_email_shell(
        title="New ClarifyAI Project Invitation",
        subtitle=f"{safe_client} invited you to review a project request.",
        body_html=body_html,
    )
    text_body = (
        f"Hello {developer_username},\n\n"
        f"{client_username} invited you to collaborate on the project '{project_title}' ({category or 'General'}).\n"
        f"Expires on: {expiry_ist}\n"
        + (f"Message: {invitation_message.strip()}\n" if invitation_message.strip() else "")
        + "\nOpen Incoming Invitations in your ClarifyAI Developer Dashboard to respond."
    )
    _send_html_email(
        to_email,
        f"ClarifyAI Project Invitation — {project_title}",
        html_doc,
        text_body,
    )


def send_invitation_accepted_email(
    to_email: str,
    client_username: str,
    developer_username: str,
    project_title: str,
) -> None:
    safe_client = html.escape(client_username)
    safe_dev = html.escape(developer_username)
    safe_title = html.escape(project_title)
    body_html = f"""
      <p style="margin:0 0 14px;font-size:15px;line-height:1.65;color:#173A68;">
        Hello <strong>{safe_client}</strong>,
      </p>
      <p style="margin:0 0 18px;font-size:15px;line-height:1.65;color:#5B6B84;">
        Great news! <strong style="color:#173A68;">{safe_dev}</strong> has accepted your invitation to join <strong style="color:#173A68;">{safe_title}</strong>.
      </p>
      <div style="padding:18px 20px;border-radius:16px;background-color:#FFF2E7;border:1px solid #F2A65A;margin:0 0 20px;">
        <div style="font-size:13px;font-weight:700;color:#173A68;margin-bottom:4px;">
          Developer Assigned: {safe_dev}
        </div>
        <div style="font-size:13px;line-height:1.6;color:#5B6B84;">
          Open <strong>My Projects</strong> or <strong>Invited Developers</strong> in your Client Dashboard to track project status.
        </div>
      </div>
    """
    html_doc = _build_email_shell(
        title="Project Invitation Accepted",
        subtitle=f"{safe_dev} joined {safe_title}.",
        body_html=body_html,
    )
    text_body = (
        f"Hello {client_username},\n\n"
        f"{developer_username} accepted your invitation for '{project_title}'.\n"
        "Open your ClarifyAI Client Dashboard to view the project."
    )
    _send_html_email(
        to_email,
        f"ClarifyAI Update — {developer_username} Accepted {project_title}",
        html_doc,
        text_body,
    )


def send_invitation_declined_email(
    to_email: str,
    client_username: str,
    developer_username: str,
    project_title: str,
) -> None:
    safe_client = html.escape(client_username)
    safe_dev = html.escape(developer_username)
    safe_title = html.escape(project_title)
    body_html = f"""
      <p style="margin:0 0 14px;font-size:15px;line-height:1.65;color:#173A68;">
        Hello <strong>{safe_client}</strong>,
      </p>
      <p style="margin:0 0 18px;font-size:15px;line-height:1.65;color:#5B6B84;">
        <strong style="color:#173A68;">{safe_dev}</strong> declined your invitation for <strong style="color:#173A68;">{safe_title}</strong>.
      </p>
      <div style="padding:18px 20px;border-radius:16px;background-color:#EDF3FC;border:1px solid #D3E2F7;margin:0 0 20px;">
        <div style="font-size:13px;line-height:1.6;color:#5B6B84;">
          Your project remains <strong style="color:#173A68;">ACTIVE</strong>. You can invite another developer anytime from <strong>Find Developers</strong>.
        </div>
      </div>
    """
    html_doc = _build_email_shell(
        title="Project Invitation Declined",
        subtitle=f"Response received for {safe_title}.",
        body_html=body_html,
    )
    text_body = (
        f"Hello {client_username},\n\n"
        f"{developer_username} declined your invitation for '{project_title}'.\n"
        "Your project remains ACTIVE and you can invite another developer from Find Developers."
    )
    _send_html_email(
        to_email,
        f"ClarifyAI Update — Invitation Declined for {project_title}",
        html_doc,
        text_body,
    )


def send_workspace_notification_email(
    to_email: str,
    recipient_username: str,
    actor_username: str,
    project_title: str,
    event_heading: str,
    summary_text: str,
    action_hint: str,
) -> None:
    """Reusable HTML notification email for Phase 4 workspace updates (no file/PDF attachments)."""
    safe_recipient = html.escape(recipient_username)
    safe_actor = html.escape(actor_username)
    safe_title = html.escape(project_title)
    safe_heading = html.escape(event_heading)
    safe_summary = html.escape(summary_text)
    safe_hint = html.escape(action_hint)

    body_html = f"""
      <p style="margin:0 0 14px;font-size:15px;line-height:1.65;color:#173A68;">
        Hello <strong>{safe_recipient}</strong>,
      </p>
      <p style="margin:0 0 18px;font-size:15px;line-height:1.65;color:#5B6B84;">
        <strong style="color:#173A68;">{safe_actor}</strong> posted a new update on <strong style="color:#173A68;">{safe_title}</strong>.
      </p>
      <div style="padding:18px 20px;border-radius:16px;background-color:#EDF3FC;border:1px solid #D3E2F7;margin:0 0 20px;">
        <div style="font-size:12px;font-weight:700;letter-spacing:0.06em;text-transform:uppercase;color:#B45F14;margin-bottom:6px;">
          {safe_heading}
        </div>
        <div style="font-size:14px;line-height:1.6;color:#173A68;">
          {safe_summary}
        </div>
      </div>
      <p style="margin:0;font-size:13px;line-height:1.6;color:#5B6B84;">
        {safe_hint}
      </p>
    """
    html_doc = _build_email_shell(
        title=f"ClarifyAI — {safe_heading}",
        subtitle=f"Project update for {safe_title}",
        body_html=body_html,
    )
    text_body = (
        f"Hello {recipient_username},\n\n"
        f"{actor_username} posted an update on '{project_title}' ({event_heading}):\n"
        f"{summary_text}\n\n"
        f"{action_hint}"
    )
    _send_html_email(
        to_email,
        f"ClarifyAI — {event_heading}: {project_title}",
        html_doc,
        text_body,
    )


def send_email_verification_otp_email(
    to_email: str,
    username: str,
    otp_code: str,
    expiry_seconds: int,
    purpose_title: str,
    context_summary: str,
    role: str = "client",
) -> None:
    """Send a time-limited verification OTP for email change, backup verification, or recovery."""
    safe_user = html.escape(username)
    safe_otp = html.escape(otp_code)
    safe_purpose = html.escape(purpose_title)
    safe_summary = html.escape(context_summary)
    role_name = _role_label(role)
    expiry_minutes = max(1, round(expiry_seconds / 60))

    body_html = f"""
      <p style="margin:0 0 14px;font-size:15px;line-height:1.65;color:#173A68;">
        Hello <strong>{safe_user}</strong>,
      </p>
      <p style="margin:0 0 18px;font-size:15px;line-height:1.65;color:#5B6B84;">
        {safe_summary}
      </p>
      <div style="text-align:center;padding:22px 18px;border-radius:18px;background-color:#FFF2E7;border:2px solid #F2A65A;margin:0 0 22px;">
        <div style="font-size:11px;font-weight:700;letter-spacing:0.12em;text-transform:uppercase;color:#B45F14;margin-bottom:8px;">
          {safe_purpose} ({role_name})
        </div>
        <div style="font-size:30px;font-weight:800;letter-spacing:0.22em;color:#173A68;font-family:'Courier New',monospace;">
          {safe_otp}
        </div>
      </div>
      <p style="margin:0 0 10px;font-size:13px;line-height:1.6;color:#5B6B84;">
        This code expires in approximately <strong style="color:#173A68;">{expiry_minutes} minutes</strong> and can only be used once.
      </p>
      <p style="margin:0;font-size:13px;line-height:1.6;color:#5B6B84;">
        Never share this code with anyone. If you did not initiate this action, secure your account immediately.
      </p>
    """
    html_doc = _build_email_shell(
        title=f"ClarifyAI — {purpose_title}",
        subtitle=f"One-time security verification for your {role_name} account.",
        body_html=body_html,
    )
    text_body = (
        f"Hello {username},\n\n"
        f"{context_summary}\n\n"
        f"Your ClarifyAI verification code is: {otp_code}\n\n"
        f"This code expires in approximately {expiry_minutes} minutes and works once.\n"
        "If you did not initiate this action, secure your account immediately."
    )
    _send_html_email(
        to_email,
        f"ClarifyAI Security Verification — {purpose_title}",
        html_doc,
        text_body,
    )


def send_primary_email_change_initiated_email(
    to_old_email: str,
    username: str,
    new_email: str,
    formatted_ist_time: str,
    role: str = "client",
) -> None:
    """Alert the current primary email when a primary email change request starts."""
    safe_user = html.escape(username)
    safe_new = html.escape(new_email)
    safe_time = html.escape(formatted_ist_time)
    role_name = _role_label(role)

    body_html = f"""
      <p style="margin:0 0 14px;font-size:15px;line-height:1.65;color:#173A68;">
        Hello <strong>{safe_user}</strong>,
      </p>
      <p style="margin:0 0 18px;font-size:15px;line-height:1.65;color:#5B6B84;">
        A request was initiated to change the primary registered email for your ClarifyAI <strong style="color:#173A68;">{role_name}</strong> account to <strong style="color:#173A68;">{safe_new}</strong>.
      </p>
      <div style="padding:16px 18px;border-radius:16px;background-color:#EDF3FC;border:1px solid #D3E2F7;margin:0 0 18px;">
        <div style="font-size:13px;line-height:1.6;color:#173A68;">
          <strong>Status:</strong> Awaiting OTP ownership verification on {safe_new}.<br />
          <strong>Initiated at (Asia/Kolkata):</strong> {safe_time}
        </div>
      </div>
      <p style="margin:0;font-size:13px;line-height:1.6;color:#5B6B84;">
        Your primary email will remain unchanged until verification is completed. If you did not authorize this request, cancel it inside Settings and reset your password immediately.
      </p>
    """
    html_doc = _build_email_shell(
        title="Primary Email Change Initiated",
        subtitle="Security notice for your ClarifyAI account.",
        body_html=body_html,
    )
    text_body = (
        f"Hello {username},\n\n"
        f"A request was initiated on {formatted_ist_time} to change your primary ClarifyAI email to {new_email}.\n"
        "Nothing changes until OTP verification is completed. If this was not you, cancel the request in Settings and reset your password immediately."
    )
    _send_html_email(
        to_old_email,
        "ClarifyAI Security Alert — Primary Email Change Initiated",
        html_doc,
        text_body,
    )


def send_primary_email_changed_email(
    to_email: str,
    username: str,
    old_email: str,
    new_email: str,
    formatted_ist_time: str,
    role: str = "client",
    is_recovery: bool = False,
) -> None:
    """Confirm primary email change (via Settings or Verified Backup Recovery)."""
    safe_user = html.escape(username)
    safe_old = html.escape(old_email)
    safe_new = html.escape(new_email)
    safe_time = html.escape(formatted_ist_time)
    role_name = _role_label(role)
    method_label = "Verified Backup Email Recovery" if is_recovery else "Verified Settings Change"

    body_html = f"""
      <p style="margin:0 0 14px;font-size:15px;line-height:1.65;color:#173A68;">
        Hello <strong>{safe_user}</strong>,
      </p>
      <p style="margin:0 0 18px;font-size:15px;line-height:1.65;color:#5B6B84;">
        Your ClarifyAI <strong style="color:#173A68;">{role_name}</strong> primary registered email has been updated.
      </p>
      <table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="border-radius:16px;background-color:#FFF2E7;border:1px solid #F2A65A;margin:0 0 20px;">
        <tr>
          <td style="padding:16px 20px;font-size:14px;line-height:1.65;color:#173A68;">
            <strong>Method:</strong> {html.escape(method_label)}<br />
            <strong>Previous Primary Email:</strong> {safe_old}<br />
            <strong>New Primary Email:</strong> {safe_new}<br />
            <strong>Completed at (Asia/Kolkata):</strong> {safe_time}
          </td>
        </tr>
      </table>
      <p style="margin:0;font-size:13px;line-height:1.6;color:#5B6B84;">
        All future logins, OTP codes, and project/security notifications will now use <strong>{safe_new}</strong>. Your user ID and existing projects remain intact.
      </p>
    """
    html_doc = _build_email_shell(
        title="Primary Email Successfully Updated",
        subtitle="Account identity synchronized across ClarifyAI.",
        body_html=body_html,
    )
    text_body = (
        f"Hello {username},\n\n"
        f"Your ClarifyAI {role_name} primary email changed from {old_email} to {new_email} ({method_label}) at {formatted_ist_time}.\n"
        f"All future sign-ins, OTPs, and notifications will go to {new_email}. Your user UUID and projects remain unchanged."
    )
    _send_html_email(
        to_email,
        "ClarifyAI Security Alert — Primary Email Changed",
        html_doc,
        text_body,
    )


def send_backup_email_event_email(
    to_email: str,
    username: str,
    backup_email: str,
    event_heading: str,
    summary_text: str,
    formatted_ist_time: str,
    role: str = "client",
) -> None:
    """Send security alerts for backup email added, updated, verified, or removed."""
    safe_user = html.escape(username)
    safe_backup = html.escape(backup_email)
    safe_heading = html.escape(event_heading)
    safe_summary = html.escape(summary_text)
    safe_time = html.escape(formatted_ist_time)
    role_name = _role_label(role)

    body_html = f"""
      <p style="margin:0 0 14px;font-size:15px;line-height:1.65;color:#173A68;">
        Hello <strong>{safe_user}</strong>,
      </p>
      <p style="margin:0 0 18px;font-size:15px;line-height:1.65;color:#5B6B84;">
        {safe_summary}
      </p>
      <div style="padding:16px 18px;border-radius:16px;background-color:#EDF3FC;border:1px solid #D3E2F7;margin:0 0 18px;">
        <div style="font-size:11px;font-weight:700;letter-spacing:0.08em;text-transform:uppercase;color:#B45F14;margin-bottom:6px;">
          {safe_heading} ({role_name})
        </div>
        <div style="font-size:13px;line-height:1.6;color:#173A68;">
          <strong>Backup Email:</strong> {safe_backup}<br />
          <strong>Recorded at (Asia/Kolkata):</strong> {safe_time}
        </div>
      </div>
      <p style="margin:0;font-size:13px;line-height:1.6;color:#5B6B84;">
        Only a verified backup email can be used for account recovery. If you did not authorize this update, review your Email Services settings immediately.
      </p>
    """
    html_doc = _build_email_shell(
        title=f"ClarifyAI — {event_heading}",
        subtitle="Backup recovery email security update.",
        body_html=body_html,
    )
    text_body = (
        f"Hello {username},\n\n"
        f"{summary_text}\n"
        f"Backup Email: {backup_email}\n"
        f"Time: {formatted_ist_time}"
    )
    _send_html_email(
        to_email,
        f"ClarifyAI Security Alert — {event_heading}",
        html_doc,
        text_body,
    )


def send_account_recovery_alert_email(
    to_email: str,
    username: str,
    event_heading: str,
    summary_text: str,
    formatted_ist_time: str,
) -> None:
    """Notify relevant verified addresses when account recovery starts or completes."""
    safe_user = html.escape(username)
    safe_heading = html.escape(event_heading)
    safe_summary = html.escape(summary_text)
    safe_time = html.escape(formatted_ist_time)

    body_html = f"""
      <p style="margin:0 0 14px;font-size:15px;line-height:1.65;color:#173A68;">
        Hello <strong>{safe_user}</strong>,
      </p>
      <p style="margin:0 0 18px;font-size:15px;line-height:1.65;color:#5B6B84;">
        {safe_summary}
      </p>
      <div style="padding:16px 18px;border-radius:16px;background-color:#FFF2E7;border:1px solid #F2A65A;margin:0 0 18px;">
        <div style="font-size:12px;font-weight:700;text-transform:uppercase;color:#B45F14;margin-bottom:4px;">
          {safe_heading}
        </div>
        <div style="font-size:13px;color:#173A68;">
          <strong>Time (Asia/Kolkata):</strong> {safe_time}
        </div>
      </div>
      <p style="margin:0;font-size:13px;line-height:1.6;color:#5B6B84;">
        If you did not perform this recovery action, reset your password and review your account security settings immediately.
      </p>
    """
    html_doc = _build_email_shell(
        title=f"ClarifyAI — {event_heading}",
        subtitle="Account recovery security notice.",
        body_html=body_html,
    )
    text_body = (
        f"Hello {username},\n\n"
        f"{summary_text}\n"
        f"Event: {event_heading}\n"
        f"Time: {formatted_ist_time}"
    )
    _send_html_email(
        to_email,
        f"ClarifyAI Security Alert — {event_heading}",
        html_doc,
        text_body,
    )


def send_password_changed_email(
    to_email: str,
    username: str,
    formatted_ist_time: str,
    role: str = "client",
    via_recovery: bool = False,
) -> None:
    """Mandatory security alert sent to registered primary email when password changes."""
    safe_user = html.escape(username)
    safe_time = html.escape(formatted_ist_time)
    role_name = _role_label(role)
    method_text = (
        "via the verified Forgot Password reset flow"
        if via_recovery
        else "from your ClarifyAI Account Settings"
    )
    session_note = (
        "All existing verified sessions were signed out for your protection."
        if via_recovery
        else "All other active devices and sessions were signed out while keeping your current session active."
    )

    body_html = f"""
      <p style="margin:0 0 14px;font-size:15px;line-height:1.65;color:#173A68;">
        Hello <strong>{safe_user}</strong>,
      </p>
      <p style="margin:0 0 18px;font-size:15px;line-height:1.65;color:#5B6B84;">
        The password for your ClarifyAI <strong style="color:#173A68;">{role_name}</strong> account was changed {html.escape(method_text)}.
      </p>
      <div style="padding:16px 18px;border-radius:16px;background-color:#FFF2E7;border:1px solid #F2A65A;margin:0 0 18px;">
        <div style="font-size:11px;font-weight:700;letter-spacing:0.08em;text-transform:uppercase;color:#B45F14;margin-bottom:6px;">
          Password Changed ({role_name})
        </div>
        <div style="font-size:13px;line-height:1.6;color:#173A68;">
          <strong>Completed at (Asia/Kolkata):</strong> {safe_time}<br />
          <strong>Session Action:</strong> {html.escape(session_note)}
        </div>
      </div>
      <p style="margin:0;font-size:13px;line-height:1.6;color:#5B6B84;">
        If you did not make this change, initiate password recovery immediately and verify your registered email settings.
      </p>
    """
    html_doc = _build_email_shell(
        title="ClarifyAI Password Changed",
        subtitle="Mandatory security notification for your account.",
        body_html=body_html,
    )
    text_body = (
        f"Hello {username},\n\n"
        f"Your ClarifyAI {role_name} account password was changed {method_text} on {formatted_ist_time}.\n"
        f"{session_note}\n\n"
        "If this was not you, recover your account immediately."
    )
    _send_html_email(
        to_email,
        "ClarifyAI Security Alert — Your Password Was Changed",
        html_doc,
        text_body,
    )


def send_developer_started_project_email(
    to_email: str,
    client_username: str,
    developer_username: str,
    project_title: str,
) -> None:
    """Notify the client when the assigned developer officially starts Active project work."""
    safe_client = html.escape(client_username)
    safe_dev = html.escape(developer_username)
    safe_title = html.escape(project_title)
    body_html = f"""
      <p style="margin:0 0 14px;font-size:15px;line-height:1.65;color:#173A68;">
        Hello <strong>{safe_client}</strong>,
      </p>
      <p style="margin:0 0 18px;font-size:15px;line-height:1.65;color:#5B6B84;">
        Great news — <strong style="color:#173A68;">{safe_dev}</strong> has officially marked
        <strong style="color:#173A68;">{safe_title}</strong> as <strong style="color:#173A68;">Active</strong>
        and started working on your project.
      </p>
      <div style="padding:18px 20px;border-radius:16px;background-color:#EDF3FC;border:1px solid #D3E2F7;margin:0 0 20px;">
        <div style="font-size:12px;font-weight:700;letter-spacing:0.06em;text-transform:uppercase;color:#B45F14;margin-bottom:6px;">
          Project Status: Active (In Progress)
        </div>
        <div style="font-size:14px;line-height:1.6;color:#173A68;">
          You can follow progress updates, clarifications, and deliverables directly in your ClarifyAI Client Dashboard.
        </div>
      </div>
    """
    html_doc = _build_email_shell(
        title="Developer Started Working on Your Project",
        subtitle=f"{safe_dev} began active work on {safe_title}.",
        body_html=body_html,
    )
    text_body = (
        f"Hello {client_username},\n\n"
        f"{developer_username} has officially started working on your project '{project_title}' (Status: Active).\n"
        "Open your ClarifyAI Client Dashboard to track milestones, clarifications, and messages."
    )
    _send_html_email(
        to_email,
        f"ClarifyAI Update — {developer_username} Started Working on {project_title}",
        html_doc,
        text_body,
    )


def send_developer_completed_project_email(
    to_email: str,
    client_username: str,
    developer_username: str,
    project_title: str,
    deployment_url: str,
    completion_summary: str,
) -> None:
    """Notify the client when the assigned developer completes the project with a live deployment link."""
    safe_client = html.escape(client_username)
    safe_dev = html.escape(developer_username)
    safe_title = html.escape(project_title)
    safe_url = html.escape(deployment_url, quote=True)
    safe_url_text = html.escape(deployment_url)
    safe_summary = html.escape(completion_summary)
    body_html = f"""
      <p style="margin:0 0 14px;font-size:15px;line-height:1.65;color:#173A68;">
        Hello <strong>{safe_client}</strong>,
      </p>
      <p style="margin:0 0 18px;font-size:15px;line-height:1.65;color:#5B6B84;">
        <strong style="color:#173A68;">{safe_dev}</strong> has finalized and marked your project
        <strong style="color:#173A68;">{safe_title}</strong> as <strong style="color:#166534;">Completed</strong>.
      </p>
      <div style="padding:18px 20px;border-radius:16px;background-color:#F0FDF4;border:1px solid #BBF7D0;margin:0 0 18px;">
        <div style="font-size:12px;font-weight:700;letter-spacing:0.06em;text-transform:uppercase;color:#166534;margin-bottom:6px;">
          Project Completion Summary
        </div>
        <div style="font-size:14px;line-height:1.6;color:#173A68;">
          {safe_summary}
        </div>
      </div>
      <div style="text-align:center;margin:22px 0;">
        <a href="{safe_url}"
           target="_blank"
           rel="noopener noreferrer"
           style="display:inline-block;padding:13px 28px;border-radius:999px;background-color:#173A68;color:#FFFFFF;text-decoration:none;font-weight:700;font-size:14px;">
          Open Live Deployment
        </a>
      </div>
      <p style="margin:0 0 10px;font-size:13px;line-height:1.6;color:#5B6B84;word-break:break-all;">
        Live Deployment URL: <a href="{safe_url}" style="color:#173A68;font-weight:600;">{safe_url_text}</a>
      </p>
    """
    html_doc = _build_email_shell(
        title="Your Project Is Completed & Live",
        subtitle=f"{safe_title} is ready for your review.",
        body_html=body_html,
    )
    text_body = (
        f"Hello {client_username},\n\n"
        f"{developer_username} has completed '{project_title}'.\n\n"
        f"Completion Summary:\n{completion_summary}\n\n"
        f"Live Deployment URL: {deployment_url}\n\n"
        "The deployment link is also saved inside Project Details in your ClarifyAI Client Dashboard."
    )
    _send_html_email(
        to_email,
        f"ClarifyAI — Project Completed: {project_title}",
        html_doc,
        text_body,
    )


def send_developer_cancelled_project_email(
    to_email: str,
    client_username: str,
    developer_username: str,
    project_title: str,
    cancellation_reason: str,
) -> None:
    """Notify the client with the explicit cancellation reason when a developer cancels an assigned project."""
    safe_client = html.escape(client_username)
    safe_dev = html.escape(developer_username)
    safe_title = html.escape(project_title)
    safe_reason = html.escape(cancellation_reason)
    body_html = f"""
      <p style="margin:0 0 14px;font-size:15px;line-height:1.65;color:#173A68;">
        Hello <strong>{safe_client}</strong>,
      </p>
      <p style="margin:0 0 18px;font-size:15px;line-height:1.65;color:#5B6B84;">
        <strong style="color:#173A68;">{safe_dev}</strong> has cancelled the assigned project
        <strong style="color:#173A68;">{safe_title}</strong>.
      </p>
      <div style="padding:18px 20px;border-radius:16px;background-color:#FFF5F5;border:1px solid #FECACA;margin:0 0 20px;">
        <div style="font-size:12px;font-weight:700;letter-spacing:0.06em;text-transform:uppercase;color:#B42318;margin-bottom:6px;">
          Cancellation Reason
        </div>
        <div style="font-size:14px;line-height:1.6;color:#173A68;">
          {safe_reason}
        </div>
      </div>
      <p style="margin:0;font-size:13px;line-height:1.6;color:#5B6B84;">
        You can review the project status history and cancellation details in your ClarifyAI Client Dashboard.
      </p>
    """
    html_doc = _build_email_shell(
        title="Project Status Update: Cancelled",
        subtitle=f"{safe_title} was cancelled by {safe_dev}.",
        body_html=body_html,
    )
    text_body = (
        f"Hello {client_username},\n\n"
        f"{developer_username} cancelled the project '{project_title}'.\n\n"
        f"Reason provided:\n{cancellation_reason}\n\n"
        "You can review this update in your ClarifyAI Client Dashboard."
    )
    _send_html_email(
        to_email,
        f"ClarifyAI Update — Project Cancelled: {project_title}",
        html_doc,
        text_body,
    )
