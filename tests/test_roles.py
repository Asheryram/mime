"""
Per-role (track) CVs and dashboard-managed roles.

Run from the repo root:  python3 -m unittest discover tests
No network and no real email: SMTP and the GitHub-backed state repo are faked.
"""
import csv
import importlib
import io
import json
import os
import shutil
import sys
import tempfile
import unittest
from email import message_from_bytes, policy

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "webapp"))

os.environ.setdefault("SENDER_EMAIL", "me@example.com")
os.environ.setdefault("GMAIL_APP_PASSWORD", "x" * 16)
os.environ.setdefault("FLASK_SECRET_KEY", "test")

PDF = b"%PDF-1.4\n%fake\n"


class InTempDir(unittest.TestCase):
    """Each test runs in an empty working dir, like a fresh CI checkout."""

    def setUp(self):
        self._cwd = os.getcwd()
        self.dir = tempfile.mkdtemp()
        os.chdir(self.dir)

    def tearDown(self):
        os.chdir(self._cwd)
        shutil.rmtree(self.dir)
        # Leave the pipeline modules as a fresh import would: a test that
        # loaded its own tracks.json or profile.json must not leak them into
        # whichever test runs next.
        if "applicant" in sys.modules:
            self.reload_pipeline()

    def reload_pipeline(self):
        """applicant reads tracks.json at import, so reload after changing files."""
        import applicant, cover_letter_generator, email_sender, outreach_pipeline, followup_pipeline
        for m in (applicant, cover_letter_generator, email_sender, outreach_pipeline, followup_pipeline):
            importlib.reload(m)
        return applicant, outreach_pipeline, followup_pipeline


class FakeSMTP:
    def __init__(self):
        self.sent = []

    def install(self, smtp_client):
        class Conn:
            def quit(self):
                pass
        smtp_client.connect = lambda: (Conn(), None)
        smtp_client.send = lambda msg, to: self.sent.append((to, msg))


def write_file(path, data):
    with open(path, "wb") as f:
        f.write(data)


def add_ops_role(applicant):
    """A third role with its own CV, for tests that need more than the two built-ins."""
    tracks = json.loads(json.dumps(applicant.TRACKS))
    tracks["sysadmin"] = dict(tracks["devops"], cv_path="cv_sysadmin.pdf",
                              subject_area="IT and Systems Administration")
    with open("tracks.json", "w") as f:
        json.dump(tracks, f)


def write_queue(op, rows):
    with open(op.QUEUE_FILE, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=op.QUEUE_FIELDS)
        w.writeheader()
        for r in rows:
            full = {k: "" for k in op.QUEUE_FIELDS}
            full.update(r)
            w.writerow(full)


class TracksFileTests(InTempDir):
    def test_defaults_used_without_tracks_json(self):
        applicant, _, _ = self.reload_pipeline()
        self.assertEqual(set(applicant.TRACKS), {"devops", "software"})
        self.assertEqual(applicant.DEFAULT_TRACK, "devops")

    def test_tracks_json_overrides_defaults(self):
        applicant, _, _ = self.reload_pipeline()
        tracks = json.loads(json.dumps(applicant.TRACKS))
        tracks["platform"] = dict(tracks["devops"], cv_path="cv_platform.pdf", role_title="Platform Engineer")
        with open("tracks.json", "w") as f:
            json.dump(tracks, f)
        applicant, _, _ = self.reload_pipeline()
        self.assertIn("platform", applicant.TRACKS)
        self.assertEqual(applicant.cv_path_for("platform"), "cv_platform.pdf")

    def test_malformed_tracks_json_fails_loudly(self):
        applicant, _, _ = self.reload_pipeline()
        bad_cases = [
            {"x": {}},                                                       # missing fields
            {"Bad Key": dict(applicant.TRACKS["devops"])},                   # key with space
            {"ok": dict(applicant.TRACKS["devops"], cv_path="../etc/x.pdf")},  # path traversal
            {"ok": dict(applicant.TRACKS["devops"], letter={"intro": "hi"})},  # letter w/o closing
        ]
        for case in bad_cases:
            with self.subTest(case=list(case)):
                with open("tracks.json", "w") as f:
                    json.dump(case, f)
                with self.assertRaises(ValueError):
                    applicant.load_tracks()

    def test_hold_reasons(self):
        applicant, _, _ = self.reload_pipeline()
        self.assertIn("no CV", applicant.track_hold_reason("software"))
        self.assertIn("unknown", applicant.track_hold_reason("nope"))
        write_file(applicant.cv_path_for("software"), PDF)
        self.assertIsNone(applicant.track_hold_reason("software"))
        applicant.TRACKS["software"]["active"] = False
        self.assertIn("switched off", applicant.track_hold_reason("software"))
        # Unknown tracks never borrow the default CV.
        self.assertIsNone(applicant.cv_path_for("nope"))


class SendTests(InTempDir):
    def test_each_role_gets_its_own_cv_and_missing_cv_is_held(self):
        applicant, _, _ = self.reload_pipeline()
        add_ops_role(applicant)
        applicant, op, _ = self.reload_pipeline()
        import smtp_client
        fake = FakeSMTP(); fake.install(smtp_client)
        op.time.sleep = lambda s: None

        write_file(applicant.cv_path_for("devops"), b"%PDF-devops")
        write_file(applicant.cv_path_for("sysadmin"), b"%PDF-sysadmin")
        # software CV deliberately missing
        write_queue(op, [
            {"company_name": "Soft Co", "email": "a@soft.co", "status": "Approved", "track": "software",
             "company_type": "general_startup", "recipient_name": "The Team"},
            {"company_name": "Dev Co", "email": "a@dev.co", "status": "Approved", "track": "devops",
             "company_type": "fintech", "recipient_name": "The Team"},
            {"company_name": "Sys Co", "email": "a@sys.co", "status": "Approved", "track": "sysadmin",
             "company_type": "bank", "recipient_name": "The Team"},
        ])
        op.run_send_emails()

        by_rcpt = {to: msg for to, msg in fake.sent}
        self.assertEqual(set(by_rcpt), {"a@dev.co", "a@sys.co"})
        for to, expected_cv in [("a@dev.co", b"%PDF-devops"), ("a@sys.co", b"%PDF-sysadmin")]:
            msg = message_from_bytes(by_rcpt[to].as_bytes(), policy=policy.default)
            atts = {p.get_filename(): p.get_payload(decode=True) for p in msg.iter_attachments()}
            self.assertIn(applicant.CV_ATTACHMENT_NAME, atts, "CV goes out under the neutral name")
            self.assertEqual(atts[applicant.CV_ATTACHMENT_NAME], expected_cv)
            self.assertFalse(any("cv_" in n for n in atts), "internal per-role filename must not leak")
        self.assertIn("IT and Systems Administration", by_rcpt["a@sys.co"]["Subject"])

        status = {r["company_name"]: r["status"] for r in op.load_queue()}
        self.assertEqual(status, {"Soft Co": "Approved", "Dev Co": "Sent", "Sys Co": "Sent"})

    def test_cv_only_role_sends_just_the_cv(self):
        applicant, _, _ = self.reload_pipeline()
        tracks = json.loads(json.dumps(applicant.TRACKS))
        tracks["software"]["attach_letter"] = False
        with open("tracks.json", "w") as f:
            json.dump(tracks, f)
        applicant, op, _ = self.reload_pipeline()
        import smtp_client
        fake = FakeSMTP(); fake.install(smtp_client)
        op.time.sleep = lambda s: None
        write_file(applicant.cv_path_for("software"), b"%PDF-software")
        write_file(applicant.cv_path_for("devops"), b"%PDF-devops")
        write_queue(op, [
            {"company_name": "Soft Co", "email": "a@soft.co", "status": "Approved", "track": "software",
             "recipient_name": "Team"},
            {"company_name": "Ops Co", "email": "b@ops.co", "status": "Approved", "track": "devops",
             "recipient_name": "Team"},
        ])
        op.run_generate_letters()
        self.assertFalse(os.path.exists(op.letter_path("Soft Co")), "no letter built for a CV-only role")
        op.run_send_emails()
        sent = {to: msg for to, msg in fake.sent}
        soft = sent["a@soft.co"]
        self.assertEqual([p.get_filename() for p in soft.iter_attachments()], [applicant.CV_ATTACHMENT_NAME])
        body = soft.get_body(preferencelist=("plain",)).get_content()
        self.assertIn("I have attached my CV.", body)
        self.assertNotIn("cover letter", body)
        # A role that attaches a letter still does.
        self.assertEqual(len(list(sent["b@ops.co"].iter_attachments())), 2)
        self.assertIn("a tailored cover letter",
                      sent["b@ops.co"].get_body(preferencelist=("plain",)).get_content())

    def test_held_rows_dont_use_up_the_daily_cap(self):
        applicant, op, _ = self.reload_pipeline()
        import smtp_client
        fake = FakeSMTP(); fake.install(smtp_client)
        op.time.sleep = lambda s: None
        op.DAILY_SEND_LIMIT = 2
        write_file(applicant.cv_path_for("devops"), PDF)
        rows = [{"company_name": f"Soft {i}", "email": f"s{i}@x.co", "status": "Approved", "track": "software",
                 "recipient_name": "The Team"} for i in range(5)]
        rows += [{"company_name": f"Dev {i}", "email": f"d{i}@x.co", "status": "Approved", "track": "devops",
                  "recipient_name": "The Team"} for i in range(3)]
        write_queue(op, rows)
        op.run_send_emails()
        self.assertEqual([to for to, _ in fake.sent], ["d0@x.co", "d1@x.co"])

    def test_followup_reattaches_same_role_cv_and_holds_missing(self):
        applicant, _, _ = self.reload_pipeline()
        add_ops_role(applicant)
        applicant, op, fp = self.reload_pipeline()
        import smtp_client
        fake = FakeSMTP(); fake.install(smtp_client)
        fp.time.sleep = lambda s: None
        write_file(applicant.cv_path_for("sysadmin"), b"%PDF-sysadmin")
        write_queue(op, [
            {"company_name": "Sys Co", "email": "a@sys.co", "status": "Sent", "track": "sysadmin",
             "date_sent": "2020-01-01 09:00:00", "message_id": "<m1@x>", "recipient_name": "The Team"},
            {"company_name": "Soft Co", "email": "a@soft.co", "status": "Sent", "track": "software",
             "date_sent": "2020-01-01 09:00:00", "message_id": "<m2@x>", "recipient_name": "The Team"},
        ])
        fp.run_followups(dry_run=False)
        self.assertEqual([to for to, _ in fake.sent], ["a@sys.co"])
        msg = message_from_bytes(fake.sent[0][1].as_bytes(), policy=policy.default)
        atts = {p.get_filename(): p.get_payload(decode=True) for p in msg.iter_attachments()}
        self.assertEqual(atts, {applicant.CV_ATTACHMENT_NAME: b"%PDF-sysadmin"})

    def test_search_queries_carry_a_role(self):
        _, op, _ = self.reload_pipeline()
        with open("search_queries.txt", "w") as f:
            f.write("# c\nfintech Accra | 5 | software\nbanks Ghana | 7\nisps | 3 | nonsense\n")
        self.assertEqual(op.load_search_queries(),
                         [("fintech Accra", 5, "software"), ("banks Ghana", 7, None)])


class FakeStateRepo:
    """In-memory stand-in for the GitHub contents API used by state_repo."""

    def __init__(self, state_repo):
        self.files = {}
        # Fake the raw GitHub layer, under the per-user scoping, so tests
        # exercise the real scoping code (state_repo._scoped).
        state_repo._raw_get = self.get
        state_repo._raw_put = self.put
        state_repo._raw_size = lambda p: len(self.files[p]) if p in self.files else None
        self.messages = []
        state_repo.latest_run = lambda wf: None

    def get(self, path):
        return (self.files[path], "sha") if path in self.files else (None, None)

    def put(self, path, data, sha, message):
        self.files[path] = data
        self.messages.append(message)
        return "sha"


class DashboardTests(unittest.TestCase):
    def setUp(self):
        import state_repo, app as webapp
        importlib.reload(state_repo); importlib.reload(webapp)
        self.fake = FakeStateRepo(state_repo)
        self.fake.files["outreach_queue.csv"] = (
            ",".join(state_repo.QUEUE_FIELDS) + "\n"
            + "Dev Co,https://dev.co,a@dev.co,fintech,The Team,,Approved,,,,,devops,,,,\n"
            + "Full Co,https://full.co,a@full.co,general_startup,The Team,,Approved,,,,,fullstack,,,,\n"
        ).encode()
        self.state_repo = state_repo
        self.app = webapp
        self.c = webapp.app.test_client()
        with self.c.session_transaction() as s:
            s["authed"] = True

    def tracks(self):
        return json.loads(self.fake.files["tracks.json"])

    def role_form(self, **over):
        form = {
            "key": "fullstack", "role_title": "Full-Stack Engineer", "headline": "Full-Stack Engineer",
            "subject_area": "Full-Stack Engineering", "interest_area": "full-stack engineering",
            "credentials": "a CS graduate who builds web products", "closing_skills": "product focus",
            "followup_expertise": "React and NestJS",
            "highlights": "- Built X with Y\n- Shipped Z\n",
            "letter_intro": "I want the {role} role at {company}.", "letter_lead_in": "",
            "bullet_title_1": "Frontend", "bullet_text_1": "React <app> & things",
            "bullet_title_2": "Backend", "bullet_text_2": "NestJS",
            "letter_closing": "Thanks, {company}.",
        }
        form.update(over)
        return form

    def test_pages_render(self):
        for url in ["/roles", "/roles/new", "/roles/devops", "/roles/software", "/settings", "/upcoming",
                    "/companies/new"]:
            with self.subTest(url=url):
                r = self.c.get(url)
                self.assertEqual(r.status_code, 200, r.data[:500])

    def test_add_role_starts_off_and_needs_cv_to_turn_on(self):
        r = self.c.post("/roles/new", data=self.role_form())
        self.assertEqual(r.status_code, 302)
        t = self.tracks()
        self.assertEqual(set(t), {"devops", "software", "fullstack"}, "defaults copied on first save")
        self.assertFalse(t["fullstack"]["active"])
        self.assertEqual(t["fullstack"]["cv_path"], "cv_fullstack.pdf")
        self.assertEqual(t["fullstack"]["highlights"], ["Built X with Y", "Shipped Z"])

        # Up next shows the fullstack company as held, not "goes out today".
        page = self.c.get("/upcoming").data.decode()
        self.assertIn("held: role is off", page)

        self.c.post("/roles/fullstack/active", data={"active": "on"})
        self.assertFalse(self.tracks()["fullstack"]["active"], "can't turn on without a CV")

        self.c.post("/roles/fullstack/cv", data={"cv": (io.BytesIO(PDF), "mine.pdf", "application/pdf")},
                    content_type="multipart/form-data")
        self.assertEqual(self.fake.files["cv_fullstack.pdf"], PDF)
        self.c.post("/roles/fullstack/active", data={"active": "on"})
        self.assertTrue(self.tracks()["fullstack"]["active"])

        # The pipeline accepts what the dashboard wrote.
        import applicant
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "tracks.json")
            write_file(p, self.fake.files["tracks.json"])
            loaded = applicant.load_tracks(p)
        self.assertEqual(loaded["fullstack"]["letter"]["bullets"][0]["text"], "React <app> & things")

    def test_role_form_rejects_bad_input(self):
        cases = [
            self.role_form(key="Full Stack"),
            self.role_form(key="devops"),                          # duplicate
            self.role_form(highlights="only one"),
            self.role_form(bullet_text_2=""),                      # title without text
            self.role_form(attach_letter="on", letter_intro="", letter_closing="", bullet_title_1="",
                           bullet_text_1="", bullet_title_2="", bullet_text_2=""),  # letter ticked but empty
            self.role_form(attach_letter="on", bullet_text_2="", bullet_title_2=""),  # ticked, 1 bullet
        ]
        for form in cases:
            with self.subTest(key=form["key"]):
                self.c.post("/roles/new", data=form)
                self.assertNotIn("Full Stack", self.fake.files.get("tracks.json", b"{}").decode())
        self.assertNotIn("tracks.json", self.fake.files)

    def test_new_role_is_cv_only_by_default(self):
        r = self.c.post("/roles/new", data=self.role_form(
            letter_intro="", letter_closing="", bullet_title_1="", bullet_text_1="",
            bullet_title_2="", bullet_text_2=""))
        self.assertEqual(r.status_code, 302)
        role = self.tracks()["fullstack"]
        self.assertFalse(role["attach_letter"])
        self.assertIsNone(role["letter"])
        preview = self.app.role_preview(role)
        self.assertIn("I have attached my CV.\n", preview["body"])
        self.assertNotIn("cover letter", preview["body"])
        self.assertIsNone(preview["letter"])
        page = self.c.get("/roles/fullstack").data.decode()
        self.assertIn("your CV only", page)

    # --- the step-by-step setup ------------------------------------------------------

    def wizard_form(self, **over):
        form = {"wizard": "1", "preset": "nutrition", "role_title": "Nutritionist", "subject_area": "Nutritionist",
                "interest_area": "nutrition and dietetics", "credentials": "a registered nutritionist from UCC",
                "highlights": "Counselled 80 patients a month\nRan 12 community talks",
                "followup_expertise": "meal planning", "keywords": "nutrition, dietitian", "attach_letter": ""}
        form.update(over)
        return form

    def test_new_role_opens_the_step_by_step_setup(self):
        page = self.c.get("/roles/new").data.decode()
        self.assertIn("What kind of work do you do?", page)
        self.assertIn("Nutrition and dietetics", page)
        self.assertIn("\u00a7credentials\u00a7", page, "the live preview is built from the real email")
        full = self.c.get("/roles/new?full=1").data.decode()
        self.assertIn("Give this role a short nickname", full, "the one-page form is still there")
        self.assertNotIn("What kind of work do you do?", full)

    def test_setup_names_the_role_from_its_title(self):
        r = self.c.post("/roles/new", data=self.wizard_form())
        self.assertEqual(r.status_code, 302)
        self.assertIn("/roles/nutritionist", r.headers["Location"])
        role = self.tracks()["nutritionist"]
        self.assertFalse(role["active"], "a new role starts switched off")
        self.assertEqual(role["cv_path"], "cv_nutritionist.pdf")
        self.assertEqual(role["highlights"], ["Counselled 80 patients a month", "Ran 12 community talks"])

    def test_setup_accepts_one_box_per_achievement_without_javascript(self):
        form = self.wizard_form(highlights="", highlight_1="Counselled 80 patients", highlight_2="",
                                highlight_3="Ran 12 talks")
        self.assertEqual(self.c.post("/roles/new", data=form).status_code, 302)
        self.assertEqual(self.tracks()["nutritionist"]["highlights"], ["Counselled 80 patients", "Ran 12 talks"])

    def test_setup_picks_a_free_name_when_the_title_is_taken(self):
        self.c.post("/roles/new", data=self.wizard_form())
        self.c.post("/roles/new", data=self.wizard_form())
        self.assertIn("nutritionist-2", self.tracks())
        self.assertEqual(self.tracks()["nutritionist-2"]["cv_path"], "cv_nutritionist-2.pdf")

    def test_example_placeholders_can_never_be_saved(self):
        for field, value in [("credentials", "a nutritionist from [University]"),
                             ("highlights", "Counselled [80+] patients\nRan talks")]:
            with self.subTest(field=field):
                r = self.c.post("/roles/new", data=self.wizard_form(**{field: value}))
                self.assertEqual(r.status_code, 200, "the setup re-opens instead of saving")
                self.assertIn("square brackets", r.data.decode())
                self.assertNotIn("tracks.json", self.fake.files)
        r = self.c.post("/roles/new", data=self.wizard_form(
            attach_letter="on", letter_intro="I want {role} at {company}.", letter_closing="Thanks, {company}.",
            bullet_title_1="Care", bullet_text_1="At [hospital]", bullet_title_2="Talks", bullet_text_2="Ran 12."))
        self.assertIn("[hospital]", r.data.decode())
        self.assertNotIn("tracks.json", self.fake.files)

    def test_every_preset_starts_with_placeholders_and_a_title(self):
        import role_presets
        ids = [p["id"] for p in role_presets.ROLE_PRESETS]
        self.assertEqual(ids[-1], "other")
        self.assertEqual(len(ids), len(set(ids)))
        for p in role_presets.ROLE_PRESETS:
            with self.subTest(preset=p["id"]):
                self.assertTrue(self.app.PLACEHOLDER_RE.search(p["credentials"]),
                                "examples must mark what only the user knows")
                self.assertGreaterEqual(len(p["highlights"]), 2)
                self.assertGreaterEqual(len(p["bullets"]), 2)

    def test_ticking_attach_letter_keeps_and_previews_it(self):
        self.c.post("/roles/new", data=self.role_form(attach_letter="on"))
        role = self.tracks()["fullstack"]
        self.assertTrue(role["attach_letter"])
        self.assertEqual(role["letter"]["closing"], "Thanks, {company}.")
        preview = self.app.role_preview(role)
        self.assertIn("my CV and a tailored cover letter", preview["body"])
        self.assertEqual(preview["letter"]["closing"], "Thanks, Acme Ltd.")
        # Unticking later keeps the written letter but stops attaching it.
        form = self.role_form(); form.pop("key")
        self.c.post("/roles/fullstack", data=form)
        role = self.tracks()["fullstack"]
        self.assertFalse(role["attach_letter"])
        self.assertIsNotNone(role["letter"])

    def test_devops_can_keep_sector_templates(self):
        form = self.role_form(attach_letter="on", letter_intro="", letter_closing="", bullet_title_1="",
                              bullet_text_1="", bullet_title_2="", bullet_text_2="")
        form.pop("key")
        r = self.c.post("/roles/devops", data=form)
        self.assertEqual(r.status_code, 302)
        self.assertIsNone(self.tracks()["devops"]["letter"])

    def test_query_roles_validated(self):
        self.c.post("/settings/queries", data={"queries": "fintech | 5 | nonsense"})
        self.assertNotIn("search_queries.txt", self.fake.files)
        self.c.post("/settings/queries", data={"queries": "fintech | 5 | software\nbanks"})
        self.assertIn(b"| software", self.fake.files["search_queries.txt"])

    def test_preview_matches_the_real_email(self):
        import applicant
        for key, role in self.state_repo.DEFAULT_TRACKS.items():
            with self.subTest(role=key):
                preview = self.app.role_preview(role, company="Acme Ltd")
                real = applicant.build_outreach_body("Acme Ltd", key)
                real = real.replace(applicant.FULL_NAME, "<your name>")
                self.assertTrue(real.startswith(preview["body"]), "preview drifted from build_outreach_body")
                self.assertEqual(preview["subject"],
                                 applicant.subject_for(key).replace(applicant.FULL_NAME, "<your name>"))


if __name__ == "__main__":
    unittest.main()


class PortfolioLinkTests(InTempDir):
    def test_signature_and_letterhead_include_portfolio(self):
        applicant, op, _ = self.reload_pipeline()
        sig = applicant.signature_block()
        self.assertIn("Portfolio: https://yramz.site", sig)
        self.assertIn("GitHub: https://github.com/Asheryram", sig)
        import cover_letter_generator, importlib
        importlib.reload(cover_letter_generator)
        import inspect
        self.assertIn("PORTFOLIO_URL", inspect.getsource(cover_letter_generator))
