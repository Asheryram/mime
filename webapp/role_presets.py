"""
Starting answers for the step-by-step role setup, one set per profession.

Each answer is a draft the user edits, never sent as-is: anything only they
know (their school, numbers, workplaces) is written in [square brackets], and
role_from_form() refuses to save a role while any [bracket] is left. Add a
profession by adding an entry; "other" is the fallback and must stay last.

{company} and {role} in letter text are filled in per company at send time.
"""

ROLE_PRESETS = [
    {
        "id": "nutrition",
        "label": "Nutrition and dietetics",
        "role_title": "Nutritionist",
        "interest_area": "nutrition and dietetics",
        "credentials": "a registered nutritionist with a [BSc in Nutrition and Dietetics] from [University], "
                       "experienced in patient nutrition assessment, counselling and meal planning",
        "highlights": [
            "Assessed and counselled [80+] patients a month at [hospital or clinic], including diabetic and "
            "hypertensive cases",
            "Designed individual meal plans for [30+] [antenatal / renal / weight-management] clients, working "
            "with doctors and nurses",
            "Ran [10+] nutrition education sessions in [community or school], reaching [300+] people",
        ],
        "followup_expertise": "nutrition assessment, meal planning for conditions like diabetes and hypertension, "
                              "and nutrition education",
        "keywords": "nutrition, nutritionist, dietitian, dietetics, dietary, clinical nutrition, meal plan, "
                    "menu planning, wellness programme, weight management, diabetes, hypertension, antenatal, "
                    "maternal health, child nutrition, catering, food service, food safety, public health",
        "bullets": [("Clinical assessment", "Assessed [80+] patients a month at [hospital or clinic]."),
                    ("Counselling and education", "Counselled patients one-to-one and ran [10+] group sessions.")],
    },
    {
        "id": "nursing",
        "label": "Nursing and health",
        "role_title": "Registered Nurse",
        "interest_area": "nursing and patient care",
        "credentials": "a registered nurse with a [BSc in Nursing] from [University], experienced in "
                       "[ward / emergency / maternity] care",
        "highlights": [
            "Cared for [20+] patients a shift on the [ward name] ward at [hospital]",
            "Trained [5] new nurses on [infection control / record keeping] during my [rotation / national service]",
            "Helped cut [medication errors / patient waiting time] by [X%] through [what you did]",
        ],
        "followup_expertise": "patient care, clinical procedures and teamwork with doctors and families",
        "keywords": "nursing, nurse, patient care, ward, clinic, hospital, maternity, emergency, theatre, "
                    "outpatient, midwifery, occupational health, staff clinic, home care, healthcare",
        "bullets": [("Patient care", "Cared for [20+] patients a shift at [hospital]."),
                    ("Teamwork", "Worked with doctors and families on [what you did].")],
    },
    {
        "id": "accounting",
        "label": "Accounting and finance",
        "role_title": "Accountant",
        "interest_area": "accounting and finance",
        "credentials": "an accountant with a [BSc in Accounting] from [University] and [ICAG / ACCA part-qualified], "
                       "experienced in bookkeeping, reconciliations and reporting",
        "highlights": [
            "Prepared monthly accounts and bank reconciliations for [X] clients at [firm]",
            "Cut month-end closing from [10] to [5] days by [what you changed]",
            "Prepared VAT and PAYE returns for [X] businesses with no penalties",
        ],
        "followup_expertise": "bookkeeping, financial reporting and tax compliance",
        "keywords": "accounting, accountant, audit, bookkeeping, finance, tax, payroll, reconciliation, "
                    "financial reporting, quickbooks, sage, ifrs, accounts payable, accounts receivable",
        "bullets": [("Reporting", "Prepared monthly accounts for [X] clients at [firm]."),
                    ("Compliance", "Filed VAT and PAYE returns for [X] businesses on time.")],
    },
    {
        "id": "teaching",
        "label": "Teaching and education",
        "role_title": "Teacher",
        "interest_area": "teaching",
        "credentials": "a trained teacher with a [B.Ed in Mathematics] from [University], experienced in teaching "
                       "[JHS / SHS / primary] pupils",
        "highlights": [
            "Taught [subject] to [3] classes of [40] pupils at [school]",
            "Raised my class's [BECE / WASSCE] pass rate from [60%] to [85%]",
            "Started a [reading / maths / coding] club that [X] pupils joined",
        ],
        "followup_expertise": "lesson planning, classroom management and helping pupils improve their results",
        "keywords": "school, teaching, teacher, education, pupils, students, curriculum, classroom, academy, "
                    "tutoring, learning, international school, montessori, cambridge, igcse",
        "bullets": [("Teaching", "Taught [subject] to [X] pupils at [school]."),
                    ("Results", "Raised pass rates from [X%] to [Y%].")],
    },
    {
        "id": "software",
        "label": "Software and tech",
        "role_title": "Software Engineer",
        "interest_area": "software engineering",
        "credentials": "a software engineer with a [BSc in Computer Science] from [University], experienced in "
                       "building [web / mobile] applications",
        "highlights": [
            "Built [what] with [technologies], now used by [X] people",
            "Cut [page load / build] time by [X%] by [what you changed]",
            "Shipped [feature] for [company], [result]",
        ],
        "followup_expertise": "[technologies you're strongest in] and shipping reliable features",
        "keywords": "software, developer, engineering, react, node.js, python, javascript, typescript, saas, "
                    "web application, mobile app, api, fintech",
        "bullets": [("What I build", "Built [what] with [technologies]."),
                    ("Results", "Cut [what] by [X%].")],
    },
    {
        "id": "other",
        "label": "Something else",
        "role_title": "[Your job title]",
        "interest_area": "[your field]",
        "credentials": "a [your title] with a [qualification] from [school], experienced in [what you do best]",
        "highlights": [
            "[What you did] at [where], [the result, with a number]",
            "[What you did] at [where], [the result, with a number]",
        ],
        "followup_expertise": "[2 or 3 of your strengths]",
        "keywords": "",
        "bullets": [("[Short heading]", "[What you did, where, and the result.]"),
                    ("[Short heading]", "[What you did, where, and the result.]")],
    },
]

LETTER_INTRO = ("I am writing to apply for the {role} position at {company}. I believe my experience and "
                "commitment would make me a valuable addition to your team.")
LETTER_CLOSING = ("Thank you for your time and consideration. I would welcome the chance to discuss how I could "
                  "contribute to {company}.")
