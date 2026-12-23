import os
import sys
import time
import random
from email.message import EmailMessage
from email.utils import make_msgid, formatdate
from datetime import datetime, timedelta

from config import config
from outreach_pipeline import load_queue, save_queue
import applicant
import smtp_client
from smtp_client import GmailAuthError

# Wait this many days after the cold email before checking in.
FOLLOWUP_AFTER_DAYS = 6
FOLLOWUP_DAILY_LIMIT = 10

# Domains that hard-bounced. Add to this as bounces come in so the pipeline
# stops burning sender reputation on dead addresses.
BOUNCED_DOMAINS = []

# Companies that already replied - never chase these automatically.
# Substring match against the company name, lowercase.
REPLIED_COMPANIES = []


def get_followup_candidates(today=None):
    """Rows sent at least FOLLOWUP_AFTER_DAYS ago that have not replied or bounced."""
    queue = load_queue()
    candidates = []

    today = today or datetime.now()
    threshold_date = today - timedelta(days=FOLLOWUP_AFTER_DAYS)

    for r in queue:
        # Only chase a cold email that actually went out and was not answered.
        if r["status"] != "Sent" or not r["date_sent"]:
            continue

        comp_name_lower = r["company_name"].lower().strip()
        email_lower = r["email"].lower().strip()

        # Per-row flags set from the triage dashboard take priority; the
        # hardcoded lists below still work for anyone editing the CSV by hand.
        if r.get("replied", "").strip().lower() == "yes":
            continue
        if r.get("bounced", "").strip().lower() == "yes":
            continue

        if REPLIED_COMPANIES and any(rep in comp_name_lower for rep in REPLIED_COMPANIES):
            continue

        if BOUNCED_DOMAINS and any(b in email_lower for b in BOUNCED_DOMAINS):
            continue

        date_str = r["date_sent"].split()[0]
        try:
            sent_date = datetime.strptime(date_str, "%Y-%m-%d")
        except ValueError:
            print(f"[Followup] Skipping '{r['company_name']}': unparseable date_sent '{r['date_sent']}'")
            continue

        if sent_date <= threshold_date:
            # Held, not dropped: it becomes a candidate again once the CV exists.
            reason = applicant.track_hold_reason(r.get("track"))
            if reason:
                print(f"[Followup] Holding '{r['company_name']}': {reason}.")
                continue
            candidates.append(r)

    return candidates


def send_followup_email(sender_email, password, r, dry_run=False):
    recipient_email = r["email"]
    company_name = r["company_name"]
    recipient_name = r["recipient_name"]

    msg = EmailMessage()
    msg["From"] = sender_email
    msg["To"] = recipient_email
    # Must echo the subject the original pitch used, or Gmail treats the
    # follow-up as a new conversation even with the threading headers set.
    track = r.get("track") or applicant.DEFAULT_TRACK
    msg["Subject"] = f"Re: {applicant.subject_for(track)}"
    msg["Message-ID"] = make_msgid(domain=sender_email.split("@")[-1])
    msg["Date"] = formatdate(localtime=True)

    # Real threading: without these headers Gmail shows the follow-up as a new
    # conversation despite the "Re:" prefix. message_id is blank for rows sent
    # before this column existed, in which case we fall back to subject-only.
    original_id = r.get("message_id", "").strip()
    if original_id:
        msg["In-Reply-To"] = original_id
        msg["References"] = original_id

    msg.set_content(
        applicant.build_followup_body(company_name, recipient_name, r["date_sent"], track)
    )

    # Re-attach the same track's CV the original email carried, never the
    # default one: a software application must not be chased with a DevOps CV.
    cv_path = applicant.cv_path_for(track)
    if cv_path and os.path.exists(cv_path):
        with open(cv_path, "rb") as f:
            file_data = f.read()
        msg.add_attachment(file_data, maintype="application", subtype="pdf",
                           filename=applicant.CV_ATTACHMENT_NAME)
    else:
        print(f"Skipping follow-up to {company_name}: no CV for track '{track}' "
              f"(expected {cv_path or 'a known track'}). It goes out once that CV is added.")
        return False

    if dry_run:
        threading = "threaded" if original_id else "no message_id, will start a new thread"
        print(f"[DRY-RUN] Would send follow-up to {recipient_email} ({company_name}) - {threading}")
        return True

    last_error = None
    for attempt in range(2):  # one retry: a dropped connection is often transient
        try:
            smtp_client.send(msg, recipient_email)
            print(f"Successfully sent follow-up to {recipient_email}")
            return True
        except GmailAuthError:
            raise  # an account problem, not this recipient's; the caller stops the run
        except Exception as e:
            last_error = e
            if attempt == 0:
                print(f"SMTP Error sending follow-up to {recipient_email}: {e}. Retrying in 15s...")
                time.sleep(15)
    print(f"SMTP Error sending follow-up to {recipient_email} (gave up after retry): {last_error}")
    return False


def run_followups(limit=FOLLOWUP_DAILY_LIMIT, dry_run=False):
    sender_email = config.get("SENDER_EMAIL")
    password = config.get("GMAIL_APP_PASSWORD")

    if not sender_email or not password:
        print("Error: SENDER_EMAIL or GMAIL_APP_PASSWORD missing from .env.")
        sys.exit(1)

    # The inbox check runs first in CI. If it couldn't run, a reply may be
    # sitting unseen, and chasing that person would look careless.
    from outreach_pipeline import INBOX_CHECK_FAILED_FILE
    if os.path.exists(INBOX_CHECK_FAILED_FILE) and not dry_run:
        with open(INBOX_CHECK_FAILED_FILE) as f:
            reason = f.read().strip()
        print(f"Skipping follow-ups: the inbox couldn't be checked for replies ({reason}).")
        return

    candidates = get_followup_candidates()
    print(f"Found {len(candidates)} total candidates for follow-ups.")

    if not candidates:
        print("No candidates to follow up with.")
        return

    # Per day, not per run: follow-ups already sent today count against the cap.
    from outreach_pipeline import sent_today
    limit = max(0, limit - sent_today(load_queue(), "date_followup"))
    if not limit:
        print("Today's follow-up cap is already used; the rest go out tomorrow.")
        return
    to_send = candidates[:limit]
    if len(candidates) > limit:
        print(f"Daily cap is {limit}; {len(candidates) - limit} candidates deferred to the next run.")
    print(f"Processing batch of {len(to_send)} follow-ups...")

    if not dry_run:
        try:
            smtp, _ = smtp_client.connect()
            smtp.quit()
        except GmailAuthError as e:
            print(f"Aborting before sending any follow-up: {e}")
            sys.exit(1)

    queue = load_queue()
    sent_count = 0

    for idx, c in enumerate(to_send):
        try:
            success = send_followup_email(sender_email, password, c, dry_run=dry_run)
        except GmailAuthError as e:
            print(f"Stopping: {e}")
            print(f"Sent {sent_count} follow-ups before the login failed; the rest go out next run.")
            sys.exit(1)

        if success and not dry_run:
            for q_row in queue:
                if q_row["company_name"] == c["company_name"] and q_row["email"] == c["email"]:
                    q_row["status"] = "Followup-Sent"
                    q_row["date_followup"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                    break
            save_queue(queue)
            sent_count += 1

        # Space out every attempt, not just successful ones - back-to-back
        # retries after a failure are exactly what trips Gmail's abuse
        # heuristics further.
        if not dry_run and idx < len(to_send) - 1:
            delay = random.randint(30, 60)
            print(f"Waiting {delay} seconds...")
            time.sleep(delay)

    if dry_run:
        print(f"Dry run complete. {len(to_send)} follow-ups would be sent. Run 'py followup_pipeline.py run' to send.")
    else:
        print(f"Follow-up batch completed. Sent: {sent_count}.")


if __name__ == "__main__":
    # Dry-run unless "run" is passed explicitly.
    is_live = len(sys.argv) > 1 and sys.argv[1] == "run"
    run_followups(dry_run=not is_live)
