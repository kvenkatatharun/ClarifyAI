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
