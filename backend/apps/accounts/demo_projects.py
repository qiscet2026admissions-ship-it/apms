"""The four walkthrough projects, one of each kind, and the files each Batch hands in.

Batch 1 is the strongest and Batch 4 the weakest. The numbers in each dossier are the ones that Batch would stand
behind in a review, and every document a Batch uploads is built from its own dossier.
"""

import io
import zipfile

from .demo_briefs import BRIEFS
from .demo_documents import document_pdf

RESUME, KIOSK, HOSTEL, FAKE_NEWS = "resume", "kiosk", "hostel", "fakenews"

DOSSIERS = {
    RESUME: {
        "batch": 1,
        "full": True,
        "definition": {
            "title": "Resume Screening Assistant",
            "description": (
                "Recruiters at Northgate Talent Services read every resume for campus and lateral hiring by hand, at "
                "about six minutes each, and the shortlists of two recruiters for the same opening often differ. The "
                "assistant extracts skills and experience from each resume and ranks candidates against the job "
                "description with a reason for every score."
            ),
            "abstract": (
                "The screening assistant for an Industry partner parses PDF and DOCX resumes, extracts skills with a "
                "curated skill graph, and ranks candidates against a job description. On 1,200 anonymised resumes "
                "for six roles, the skill-graph matcher agrees with the recruiters' shortlist 81 percent of the "
                "time, against 58 percent for keyword search, and reduces the reading time per resume from 6.0 to "
                "1.4 minutes. Names, photos and addresses are removed before ranking."
            ),
            "objectives": (
                "1. Parse PDF and DOCX resumes into skills, education and experience\n"
                "2. Rank candidates against a job description with a reason for each score\n"
                "3. Reach 80 percent agreement with the recruiters' shortlist on held-out roles\n"
                "4. Remove names, photos and addresses before ranking"
            ),
            "scope": (
                "Six roles the partner hires for each year; English resumes; the partner's own job "
                "descriptions. Interview scheduling and offer letters are out of scope."
            ),
        },
        "profile": {
            "project_type": "INDUSTRY",
            "domain": "AIML",
            "technologies": "Python, FastAPI, spaCy, PostgreSQL, React",
            "keywords": "resume parsing, candidate ranking, NLP, skill graph, recruitment",
            "repository_url": "https://git.example.edu/cse-4-ii/resume-screening",
            "demo_url": "https://demo.example.edu/resume-screening",
            "industry_partner": "Northgate Talent Services (demo partner)",
        },
        "trl": 5,
        "strength": 0.88,
        "context": [
            "Northgate Talent Services screens about 9,000 resumes a year for six roles: backend developer, "
            "data analyst, QA engineer, support engineer, sales associate and accounts executive. Two recruiters "
            "read each resume in full and keep a shortlist in a shared spreadsheet.",
            "Reading takes about six minutes per resume. When the same opening is screened by both recruiters, "
            "their shortlists agree on only 71 percent of candidates, so a candidate's chances depend on who "
            "read the file.",
        ],
        "people": [
            ("Recruiters (2)", "Read every resume in full", "Start from a ranked list with reasons"),
            ("Hiring managers", "Get a shortlist by email", "See why each candidate was ranked"),
            ("Candidates", "Wait two to three weeks", "Shortlisted within a week"),
        ],
        "criteria": [
            ("Agreement with recruiters", "Shortlist overlap on held-out roles", "≥ 80%"),
            ("Reading time", "Minutes per resume, timed by the partner", "≤ 2 min"),
            ("Parsing", "Resumes parsed without manual fixes", "≥ 95%"),
            ("Fairness", "Names, photos and addresses removed", "Always"),
        ],
        "out_of_scope": ["Interview scheduling", "Offer letters", "Resumes in languages other than English"],
        "survey": [
            (
                "Keyword filters in applicant tracking systems",
                "Match exact words from the job post",
                "Baseline to beat",
            ),
            ("TF-IDF similarity (Ramos, 2003)", "Weights rare terms higher", "Second baseline"),
            ("ESCO skills taxonomy (EU)", "13,900 skills with synonyms", "Seed for our skill graph"),
            ("spaCy entity recogniser", "Finds organisations and dates", "Experience timeline"),
            ("Fairness in hiring (Raghavan et al., 2020)", "Audits of screening tools", "Redaction before ranking"),
        ],
        "gap": (
            'Keyword filters miss synonyms ("Postgres" against "PostgreSQL") and reward stuffing. Taxonomies '
            "know synonyms but not how this partner weighs them. We join the two: a skill graph seeded from ESCO "
            "and tuned on the partner's past shortlists."
        ),
        "nodes": [
            "Upload portal",
            "Parser (PDF, DOCX)",
            "Redactor",
            "Skill extractor",
            "Matcher",
            "Ranked shortlist",
            "Recruiter review",
            "Feedback store",
        ],
        "edges": [(0, 1), (1, 2), (2, 3), (3, 4), (4, 5), (5, 6), (6, 7), (7, 4)],
        "components": [
            ("Parser", "Turns PDF and DOCX into text with section headings", "pdfminer, python-docx"),
            ("Redactor", "Removes names, photos, phone numbers and addresses", "spaCy NER, regex"),
            ("Skill extractor", "Maps phrases to skills in the graph", "spaCy matcher, skill graph"),
            ("Matcher", "Scores a resume against the job description", "Python, weighted overlap"),
            ("Review screen", "Shows the list, the reasons and an override", "React, FastAPI"),
        ],
        "data": [
            ("Resumes", "1,200", "Anonymised by the partner, six roles"),
            ("Job descriptions", "18", "Three per role, 2024 to 2026"),
            ("Past shortlists", "2,400 decisions", "Ground truth for agreement"),
            ("Skill graph", "1,450 skills", "ESCO seed plus 210 partner terms"),
        ],
        "features": [
            ("Upload and parse", "Working", "196 of 200 test PDFs parsed"),
            ("Redaction", "Working", "No names left in a 100-resume audit"),
            ("Ranking with reasons", "Working", "Top five skills shown per candidate"),
            ("Recruiter override", "In progress", "Saved, not yet fed back"),
        ],
        "modules": [
            ("Parser", "Done", 34),
            ("Redactor", "Done", 22),
            ("Skill graph", "Done", 41),
            ("Matcher", "Done", 38),
            ("Review screen", "Testing", 29),
            ("Feedback loop", "Building", 12),
        ],
        "tests": [
            ("T1", "200 PDF resumes", "196 parsed, 4 scanned images flagged", "Pass"),
            ("T2", "60 DOCX resumes", "60 parsed", "Pass"),
            ("T3", "Redaction audit, 100 resumes", "0 names, 0 phone numbers left", "Pass"),
            ("T4", "Agreement, two held-out roles", "81% overlap with recruiters", "Pass"),
            ("T5", "Reading time, partner trial", "1.4 min per resume", "Pass"),
        ],
        "results_caption": "Shortlist agreement with recruiters (held-out roles)",
        "results": [("Keyword filter", 58), ("TF-IDF similarity", 69), ("Skill-graph matcher", 81)],
        "unit": "%",
        "risks": [
            "Scanned resumes have no text layer; they are flagged for a recruiter, not guessed.",
            "The graph favours skills the partner has hired for before; we review new terms monthly.",
        ],
        "references": [
            "ESCO: European Skills, Competences, Qualifications and Occupations, v1.1.",
            "J. Ramos, Using TF-IDF to determine word relevance in document queries, 2003.",
            "M. Raghavan et al., Mitigating bias in algorithmic hiring, FAccT 2020.",
            "spaCy 3 documentation: rule-based matching and named entities.",
        ],
        "source": (
            "matcher.py",
            '''"""Score a redacted resume against a job description, with the reasons a recruiter sees."""

from dataclasses import dataclass


@dataclass
class Score:
    total: float
    reasons: list


def score(resume_skills, job_skills, weights):
    """resume_skills and job_skills are sets of skill ids; weights maps a skill id to its importance."""
    matched = resume_skills & job_skills
    missing = job_skills - resume_skills
    possible = sum(weights.get(s, 1.0) for s in job_skills) or 1.0
    total = sum(weights.get(s, 1.0) for s in matched) / possible
    reasons = [f"has {s}" for s in sorted(matched, key=lambda s: -weights.get(s, 1.0))[:5]]
    reasons += [f"missing {s}" for s in sorted(missing, key=lambda s: -weights.get(s, 1.0))[:2]]
    return Score(round(total * 100, 1), reasons)
''',
        ),
    },
    KIOSK: {
        "batch": 2,
        "full": True,
        "definition": {
            "title": "Face-Recognition Attendance Kiosk",
            "description": (
                "Roll call in a 50-minute lab takes six to eight minutes, and proxy attendance is common. A kiosk at "
                "the lab door recognises the face of each student at entry, distinguishes a live face from a "
                "photograph, and sends the attendance to the faculty member's sheet before the lab starts."
            ),
            "abstract": (
                "A Raspberry Pi 4 kiosk with a camera and a 7-inch screen recognises students at the lab door. "
                "Faces are matched with 128-dimension embeddings against photos taken at enrolment, and a blink "
                "check rejects printed photos. Over three weeks in Lab 3 with 60 students, the kiosk marked "
                "96.8 percent of entries correctly, accepted a wrong person 0.4 percent of the time, and took "
                "2.1 seconds per student, so a full class passes in under three minutes."
            ),
            "objectives": (
                "1. Recognise an enrolled student in under three seconds at the lab door\n"
                "2. Reject printed photos and phone screens with a liveness check\n"
                "3. Send the attendance to the faculty sheet before the lab starts\n"
                "4. Run without the internet and sync when the network is back"
            ),
            "scope": (
                "One kiosk in Lab 3 for IV CSE Sections I and II. Enrolment photos are taken in the lab. "
                "Exam halls and hostel gates are out of scope."
            ),
        },
        "profile": {
            "project_type": "PRODUCT",
            "domain": "IOT",
            "technologies": "Raspberry Pi 4, Python, OpenCV, dlib, SQLite, Flask",
            "keywords": "face recognition, attendance, liveness detection, edge device, kiosk",
            "repository_url": "https://git.example.edu/cse-4-ii/attendance-kiosk",
            "demo_url": "https://demo.example.edu/attendance-kiosk",
            "industry_partner": "",
        },
        "trl": 4,
        "strength": 0.80,
        "context": [
            "Lab 3 seats 60 students. The faculty member calls the roll at the start of each lab, which takes six "
            "to eight minutes, and friends answer for absent students. The attendance register is typed into the "
            "college portal at the end of the week.",
            "A kiosk at the door can mark each student as they arrive, so the lab starts on time and the register "
            "is right the same day.",
        ],
        "people": [
            ("Lab faculty", "Calls the roll, types it in weekly", "Sees the list before the lab starts"),
            ("Students", "Wait through roll call", "Walk in; 2 seconds at the kiosk"),
            ("Exam cell", "Chases missing registers", "Gets the register the same day"),
        ],
        "criteria": [
            ("Recognition", "Correct marks over three weeks", "≥ 95%"),
            ("Wrong person accepted", "False accepts per 1,000 entries", "≤ 5"),
            ("Speed", "Seconds per student at the door", "≤ 3 s"),
            ("Offline", "Marks kept when the network is down", "All"),
        ],
        "out_of_scope": ["Exam halls", "Hostel gates", "Students who decline face enrolment (manual list instead)"],
        "survey": [
            ("Viola-Jones face detector", "Fast Haar cascades", "Rejected: misses tilted faces"),
            ("HOG + linear SVM (Dalal and Triggs)", "Robust detection on a CPU", "Used on the Pi"),
            ("FaceNet embeddings (Schroff et al., 2015)", "128-d vectors per face", "Matching method"),
            ("Eye blink liveness (Soukupova, 2016)", "Eye aspect ratio over frames", "Liveness check"),
            ("RFID card attendance", "Cards can be lent to a friend", "The problem we avoid"),
        ],
        "gap": (
            "Published systems run on a server with a GPU. A lab door has a power socket and an unreliable "
            "network, so we needed matching and liveness on a Pi, with sync later."
        ),
        "nodes": [
            "Camera",
            "Face detector (HOG)",
            "Liveness (blink)",
            "Embedding",
            "Matcher",
            "Local store (SQLite)",
            "Sync service",
            "Faculty sheet",
        ],
        "edges": [(0, 1), (1, 2), (2, 3), (3, 4), (4, 5), (5, 6), (6, 7)],
        "components": [
            ("Detector", "Finds the face in the camera frame", "OpenCV, dlib HOG"),
            ("Liveness", "Asks for a blink; rejects photos", "Eye aspect ratio"),
            ("Matcher", "Compares embeddings with enrolment", "dlib ResNet, 0.5 threshold"),
            ("Store and sync", "Keeps marks offline; pushes every 5 min", "SQLite, Flask"),
            ("Kiosk screen", "Shows name, photo and a tick", "Tkinter, 7-inch display"),
        ],
        "data": [
            ("Enrolled students", "60", "Three photos each, lab lighting"),
            ("Entries recorded", "1,914", "Three weeks, nine lab sessions"),
            ("Spoof attempts", "120", "Printed photos and phone screens"),
        ],
        "features": [
            ("Detection and matching", "Working", "2.1 s per student"),
            ("Blink liveness", "Working", "118 of 120 spoofs rejected"),
            ("Offline store", "Working", "Two network cuts, no marks lost"),
            ("Faculty sheet sync", "In progress", "Manual export works; push pending"),
        ],
        "modules": [
            ("Detector", "Done", 26),
            ("Matcher", "Done", 31),
            ("Liveness", "Done", 24),
            ("Store and sync", "Testing", 27),
            ("Kiosk screen", "Done", 18),
            ("Enclosure", "Building", 15),
        ],
        "tests": [
            ("T1", "Bright lab lighting, 60 students", "98.9% correct", "Pass"),
            ("T2", "Evening, lights half on", "95.1% correct", "Pass"),
            ("T3", "Spectacles on and off", "96.4% correct", "Pass"),
            ("T4", "Printed photos and phone screens", "118 of 120 rejected", "Pass"),
            ("T5", "Backlit doorway at 4 pm", "88.0% correct", "Fail: add a hood"),
        ],
        "results_caption": "Correct marks by lighting (percent)",
        "results": [("Bright", 98.9), ("Evening", 95.1), ("Spectacles", 96.4), ("Backlit doorway", 88.0)],
        "unit": "%",
        "risks": [
            "Backlight from the doorway at 4 pm drops accuracy to 88 percent; a hood over the camera is being built.",
            "Face photos are personal data: they stay on the kiosk and are deleted at the end of the semester.",
        ],
        "references": [
            "N. Dalal and B. Triggs, Histograms of oriented gradients for human detection, CVPR 2005.",
            "F. Schroff et al., FaceNet: A unified embedding for face recognition, CVPR 2015.",
            "T. Soukupova and J. Cech, Real-time eye blink detection using facial landmarks, 2016.",
            "dlib 19 documentation: face recognition model.",
        ],
        "source": (
            "kiosk.py",
            '''"""Mark one student at the lab door: detect, check liveness, match, store."""

import math

THRESHOLD = 0.5  # embedding distance; lower is stricter
BLINK_EAR = 0.21  # eye aspect ratio below this counts as closed


def distance(a, b):
    return math.sqrt(sum((x - y) ** 2 for x, y in zip(a, b)))


def best_match(embedding, enrolled):
    """enrolled maps roll number to a list of embeddings. Returns (roll, distance) or (None, None)."""
    best = (None, None)
    for roll, vectors in enrolled.items():
        d = min(distance(embedding, v) for v in vectors)
        if d <= THRESHOLD and (best[1] is None or d < best[1]):
            best = (roll, d)
    return best


def blinked(ear_series):
    """True when the eyes close and open again within the frames seen."""
    closed = [ear < BLINK_EAR for ear in ear_series]
    return any(closed) and not closed[-1]
''',
        ),
    },
    HOSTEL: {
        "batch": 3,
        "full": False,
        "definition": {
            "title": "Hostel Complaint Management App",
            "description": (
                "Hostel residents report broken fans, leaking taps and Wi-Fi faults in a paper register at the "
                "warden's office, without information on who is responsible or when a fault is repaired. The app "
                "records each complaint with a photo, assigns it to the responsible staff member, and lists open "
                "complaints for the warden."
            ),
            "abstract": "",
            "objectives": (
                "1. Let a resident raise a complaint with a category, room and photo\n"
                "2. Route each complaint to the staff member for that category\n"
                "3. Show the warden open complaints by age and block"
            ),
            "scope": "Block B of the boys' hostel (180 residents) for the pilot.",
        },
        "profile": {"project_type": "APPLICATION"},
        "trl": 3,
        "strength": 0.70,
        "context": [
            "Block B has 180 residents and one paper complaint register. The register for August had 212 entries; "
            "the median complaint was closed after six days, and 31 entries have no closing date at all.",
            "Electricians and plumbers visit the office once a day to read the register, so a complaint made at "
            "night waits until the next afternoon before anyone sees it.",
        ],
        "people": [
            ("Residents", "Write in the register, then ask again", "Raise from the phone; see progress"),
            ("Maintenance staff", "Read the register once a day", "Get their own list as it comes in"),
            ("Warden", "Cannot tell what is pending", "Open complaints by age and block"),
        ],
        "criteria": [
            ("Resolution time", "Median days to close, pilot block", "≤ 3 days"),
            ("Lost complaints", "Complaints with no closing date", "0"),
            ("Adoption", "Residents who raised one in the pilot", "≥ 30%"),
        ],
        "out_of_scope": ["Mess complaints", "Room allotment", "Payments for damages"],
        "survey": [
            ("Municipal grievance portals", "Category routing and status", "Routing idea"),
            ("Help-desk tools (ticket queues)", "Assignment and ageing", "Warden dashboard"),
            ("Firebase Cloud Messaging", "Push notifications", "Status updates to residents"),
        ],
        "gap": "Help-desk tools assume staff at computers; hostel staff have phones and work in shifts.",
        "nodes": ["Resident app", "Complaint API", "Routing rules", "Staff app", "Warden dashboard", "Notifications"],
        "edges": [(0, 1), (1, 2), (2, 3), (3, 1), (1, 4), (1, 5), (5, 0)],
        "components": [
            ("Resident app", "Raise and follow a complaint", "Flutter"),
            ("Complaint API", "Stores complaints and status changes", "Node.js, MongoDB"),
            ("Routing", "Category to staff member, by shift", "Rule table"),
            ("Warden dashboard", "Open complaints by age and block", "React"),
        ],
        "data": [
            ("August register", "212 complaints", "Typed in for the baseline"),
            ("Pilot residents", "180", "Block B"),
            ("Categories", "7", "Electrical, plumbing, Wi-Fi, carpentry, cleaning, furniture, other"),
        ],
        "features": [
            ("Raise a complaint", "Working", "64 raised in the first two weeks"),
            ("Routing to staff", "Working", "Electrical and plumbing only"),
            ("Warden dashboard", "Partly", "List works; ageing chart not yet"),
            ("Escalation", "Not started", "Rules not agreed with the warden"),
        ],
        "modules": [
            ("Resident app", "Done", 30),
            ("Complaint API", "Done", 26),
            ("Routing", "Partly", 14),
            ("Warden dashboard", "Partly", 12),
            ("Escalation", "Not started", 0),
        ],
        "tests": [
            ("T1", "Raise with photo on 4G", "Saved in 3 s", "Pass"),
            ("T2", "Electrical complaint at night", "Reached the night electrician", "Pass"),
            ("T3", "Wi-Fi complaint", "Went to nobody", "Fail: no Wi-Fi rule"),
        ],
        "results_caption": "Median days to close a complaint",
        "results": [("Paper register (August)", 6), ("App pilot (two weeks)", 2.5)],
        "unit": " days",
        "risks": [
            "Escalation rules are not agreed with the warden yet.",
            "Only two of seven categories have a routing rule.",
        ],
        "references": [
            "Flutter documentation: forms and image picker.",
            "Firebase Cloud Messaging documentation.",
            "Hostel complaint register, Block B, August 2026.",
        ],
        "source": (
            "routing.js",
            """// Send a complaint to the staff member on shift for its category.
const RULES = {
  electrical: { day: 'electrician-1', night: 'electrician-2' },
  plumbing: { day: 'plumber-1', night: 'plumber-1' },
};

function onShift(hour) {
  return hour >= 8 && hour < 20 ? 'day' : 'night';
}

function assignee(category, hour) {
  const rule = RULES[category];
  return rule ? rule[onShift(hour)] : null; // TODO: Wi-Fi, carpentry, cleaning, furniture
}

module.exports = { assignee };
""",
        ),
    },
    FAKE_NEWS: {
        "batch": 4,
        "full": False,
        "definition": {
            "title": "Fake News Detection: Comparing NLP Models",
            "description": (
                "Fact-checking sites publish verdicts days after a viral claim has spread. The study compares three "
                "model families on short news claims and determines how reliably each flags a false claim and where "
                "each one fails."
            ),
            "abstract": "",
            "objectives": (
                "1. Build a labelled set of short claims from public fact-check sites\n"
                "2. Compare TF-IDF with logistic regression, a BiLSTM and DistilBERT\n"
                "3. Report precision and recall per class, not only accuracy"
            ),
            "scope": "English claims from 2020 to 2026; text only, no images or video.",
        },
        "profile": {"project_type": "RESEARCH"},
        "trl": 3,
        "strength": 0.58,
        "context": [
            "A false claim spreads on messaging apps within hours; the fact-check appears days later. A model "
            "that flags a claim as likely false could tell a reader to wait for a check.",
            "Published results are mostly on the LIAR dataset of US political statements. We want to know how "
            "the same models do on claims checked by Indian fact-check sites.",
        ],
        "people": [
            ("Readers", "See the claim before any check", "A warning to wait for a check"),
            ("Fact-checkers", "Choose claims by hand", "A ranked list of likely-false claims"),
        ],
        "criteria": [
            ("Dataset", "Labelled claims, two annotators", "3,000"),
            ("Comparison", "Models trained and evaluated", "3"),
            ("Report", "Precision and recall per class", "All models"),
        ],
        "out_of_scope": ["Images and video", "Real-time monitoring", "Languages other than English"],
        "survey": [
            ("LIAR dataset (Wang, 2017)", "12,800 political statements, 6 labels", "Benchmark"),
            ("TF-IDF + logistic regression", "Strong linear baseline", "Baseline"),
            ("BiLSTM classifiers", "Word order and context", "Second model"),
            ("DistilBERT (Sanh et al., 2019)", "Smaller BERT, 97% of its accuracy", "Third model"),
        ],
        "gap": "Few studies test on Indian fact-check data, where claims mix English with transliterated words.",
        "nodes": ["Fact-check sites", "Scraper", "Labelled claims", "Preprocess", "Models (3)", "Evaluation"],
        "edges": [(0, 1), (1, 2), (2, 3), (3, 4), (4, 5)],
        "components": [
            ("Scraper", "Collects claims and verdicts", "Python, requests"),
            ("Labelling", "Two annotators per claim", "Spreadsheet"),
            ("Models", "Three families on the same split", "scikit-learn, PyTorch"),
            ("Evaluation", "Per-class precision and recall", "scikit-learn"),
        ],
        "data": [
            ("Claims collected", "3,412", "Four fact-check sites"),
            ("Labelled so far", "1,860", "Two annotators, 0.71 agreement"),
            ("Class balance", "68% false, 32% true", "Imbalanced"),
        ],
        "features": [
            ("Scraper", "Working", "3,412 claims"),
            ("Labelling", "Partly", "1,860 of 3,000"),
            ("Logistic regression", "Trained", "F1 0.61"),
            ("BiLSTM", "Trained", "F1 0.64"),
            ("DistilBERT", "Not started", "Waiting for GPU time"),
        ],
        "modules": [("Scraper", "Done", 20), ("Labelling", "Partly", 16), ("Models", "Partly", 14)],
        "tests": [
            ("E1", "Logistic regression, 5-fold", "Macro F1 0.61", "Done"),
            ("E2", "BiLSTM, 5-fold", "Macro F1 0.64", "Done"),
            ("E3", "DistilBERT", "Not run", "Blocked"),
        ],
        "results_caption": "Macro F1 so far (5-fold cross-validation)",
        "results": [("TF-IDF + logistic regression", 0.61), ("BiLSTM", 0.64)],
        "unit": "",
        "risks": [
            "Only 1,860 of the planned 3,000 claims are labelled.",
            "DistilBERT needs GPU time that has not been booked yet.",
            "The classes are imbalanced; accuracy alone would look better than the models are.",
        ],
        "references": [
            "W. Y. Wang, Liar, liar pants on fire: a new benchmark dataset for fake news detection, ACL 2017.",
            "V. Sanh et al., DistilBERT, a distilled version of BERT, 2019.",
            "S. Hochreiter and J. Schmidhuber, Long short-term memory, 1997.",
        ],
        "source": (
            "baseline.py",
            '''"""TF-IDF with logistic regression: the baseline every other model has to beat."""

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import cross_val_score
from sklearn.pipeline import make_pipeline


def baseline():
    return make_pipeline(
        TfidfVectorizer(ngram_range=(1, 2), min_df=2),
        LogisticRegression(max_iter=1000, class_weight="balanced"),
    )


def macro_f1(claims, labels):
    return cross_val_score(baseline(), claims, labels, cv=5, scoring="f1_macro").mean()
''',
        ),
    },
}
# Both Batches of IV Year CSE Section IV describe the Resume Screening Assistant's idea in their own words, so the
# similar-ideas check has a repeat to find. Batch 1's Mentor approved it; Batch 2 sent it as a revision yesterday and
# it waits for its Mentor.
REPEAT_SECTION = (4, "CSE", "IV")
REPEATS = {
    1: {
        "title": "Smart Resume Shortlisting Tool",
        "description": (
            "HR teams at partner companies screen hundreds of resumes for each campus drive by hand, and two screeners "
            "often shortlist the same job differently. The tool reads each resume, extracts the candidate's skills and "
            "experience, and scores it against the job description, so the HR team starts from a ranked shortlist "
            "with a reason for every score."
        ),
        "abstract": (
            "The shortlisting tool reads PDF and Word resumes, extracts skills, education and experience "
            "with NLP, and ranks candidates against a job description. On 900 anonymised resumes for four roles, its "
            "top-ranked list matches the HR team's shortlist 78 percent of the time, against 55 percent for keyword "
            "matching, and screening time per resume falls from five minutes to about one. Personal details are "
            "hidden before scoring."
        ),
        "objectives": (
            "1. Extract skills, education and experience from PDF and Word resumes\n"
            "2. Score each candidate against the job description and explain the score\n"
            "3. Match the HR team's shortlist on at least 75 percent of candidates\n"
            "4. Hide names, photos and contact details before scoring"
        ),
        "scope": (
            "Four entry-level roles at one partner company; resumes in English. Interview scheduling and offer "
            "letters are not covered."
        ),
    },
    2: {
        "title": "AI-Based Resume Ranking for Campus Hiring",
        "description": (
            "Recruiters spend several minutes reading every resume by hand during campus hiring, and their "
            "shortlists for the same job often disagree. The proposed system reads each resume, identifies the "
            "candidate's skills and experience, and ranks the candidates against the job description with an "
            "explanation, so recruiters review a short ranked list instead of every resume."
        ),
        "abstract": (
            "The system converts PDF and DOCX resumes to text, extracts skills with a skill dictionary and a language "
            "model, and ranks candidates by how well they fit the job description. Its shortlist is compared with "
            "the recruiters' own on past campus drives, with a target of 75 percent agreement, and the reading time "
            "saved is measured. Names and photos are removed before ranking."
        ),
        "objectives": (
            "1. Read PDF and DOCX resumes and extract skills and experience\n"
            "2. Rank candidates against a job description with a reason for each rank\n"
            "3. Agree with the recruiters' shortlist on at least 75 percent of past drives\n"
            "4. Remove names and photos before ranking"
        ),
        "scope": (
            "Campus hiring for three roles with the college's placement cell; English resumes only. Interview "
            "scheduling and offer letters are out of scope."
        ),
    },
}
REPEAT_PROFILE = {
    "project_type": "INDUSTRY",
    "domain": "AIML",
    "technologies": "Python, spaCy, scikit-learn, Django",
    "keywords": "resume parsing, candidate ranking, NLP, recruitment",
}

BY_BATCH = {d["batch"]: key for key, d in DOSSIERS.items()}
BY_TITLE = {d["definition"]["title"]: key for key, d in DOSSIERS.items()}


def for_batch(number):
    return DOSSIERS.get(BY_BATCH.get(number))


def for_project(project):
    key = BY_TITLE.get((getattr(project, "title", "") or "").strip())
    return DOSSIERS.get(key)


# ------------------------------------------------------------------ documents


def _problem(d):
    return [
        ("h", "Context"),
        *[("p", text) for text in d["context"]],
        ("table", "Table 1. Who is affected and what changes", ["Who", "Today", "With the project"], d["people"]),
        ("h", "Problem"),
        ("p", d["definition"]["description"]),
        ("table", "Table 2. How we will know it worked", ["Criterion", "Measure", "Target"], d["criteria"]),
        ("h", "Scope"),
        ("p", d["definition"]["scope"]),
        ("bullets", [f"Out of scope: {item}" for item in d["out_of_scope"]]),
    ]


def _survey(d):
    return [
        ("h", "How we searched"),
        (
            "p",
            "We read the sources below in the order we found them useful, and kept a note of what each one "
            "did and what we take from it into our own design.",
        ),
        ("table", "Table 1. Sources read", ["Source", "What it did", "What we take"], d["survey"]),
        ("h", "The gap"),
        ("p", d["gap"]),
        ("h", "References"),
        ("bullets", d["references"]),
    ]


def _design(d, detailed=False):
    blocks = [
        ("h", "Overview"),
        (
            "p",
            f"Figure 1 shows the parts of the {d['definition']['title']} and how data moves between them. "
            "Each box is a module the Batch owns; arrows show the direction data flows.",
        ),
        ("diagram", "Figure 1. System overview", d["nodes"], d["edges"]),
        ("h", "Components"),
        ("table", "Table 1. Components", ["Component", "Responsibility", "Built with"], d["components"]),
        ("h", "Data"),
        ("table", "Table 2. Data used", ["Data", "Size", "Notes"], d["data"]),
    ]
    if detailed:
        blocks += [
            ("h", "Build status"),
            ("table", "Table 3. What runs today", ["Feature", "State", "Evidence"], d["features"]),
        ]
    blocks += [("h", "Risks"), ("bullets", d["risks"])]
    return blocks


def _prototype(d):
    return [
        ("h", "What runs end to end"),
        ("table", "Table 1. Features shown at the walkthrough", ["Feature", "State", "Evidence"], d["features"]),
        ("diagram", "Figure 1. The path the walkthrough followed", d["nodes"], d["edges"]),
        ("h", "What comes next"),
        ("bullets", d["risks"]),
    ]


def _implementation(d):
    rows = [(name, state, f"{hours} h") for name, state, hours in d["modules"]]
    return [
        ("h", "Modules"),
        ("table", "Table 1. Module status", ["Module", "State", "Effort so far"], rows),
        ("bars", "Figure 1. Effort by module (hours)", [(name, hours) for name, _, hours in d["modules"]], " h"),
        ("h", "Open issues"),
        ("bullets", d["risks"]),
    ]


def _tests(d):
    return [
        ("h", "Test plan and results"),
        ("table", "Table 1. Tests", ["ID", "Test", "Result", "Verdict"], d["tests"]),
        ("bars", f"Figure 1. {d['results_caption']}", d["results"], d["unit"]),
        ("h", "Still unverified"),
        ("bullets", d["risks"]),
    ]


def _slides(d, review):
    """The deck as a handout: one heading per slide, so it reads on a phone as well as on paper."""
    title = d["definition"]["title"]
    slides = [
        (f"{title}: Review {review}", [("bullets", [line[3:] for line in d["definition"]["objectives"].splitlines()])]),
        ("The problem", [("bullets", d["context"])]),
    ]
    if review == 1:
        survey = [(source, take) for source, _, take in d["survey"]]
        slides += [
            ("What others have done", [("table", "Sources", ["Source", "What we take"], survey)]),
            ("Plan to Review 2", [("diagram", "Planned system", d["nodes"], d["edges"])]),
        ]
    elif review == 2:
        slides += [
            ("Design", [("diagram", "System overview", d["nodes"], d["edges"])]),
            ("Progress", [("table", "What runs today", ["Feature", "State", "Evidence"], d["features"])]),
            ("Risks and asks", [("bullets", d["risks"])]),
        ]
    else:
        slides += [
            ("Results", [("bars", d["results_caption"], d["results"], d["unit"])]),
            ("Tests", [("table", "Tests", ["ID", "Test", "Result", "Verdict"], d["tests"])]),
        ]
    blocks = []
    for number, (heading, body) in enumerate(slides, start=1):
        blocks += [("h", f"Slide {number}. {heading}"), *body]
    return blocks


def _running_order(d):
    rows = [
        ("1", "0:00", "Problem in one sentence", d["context"][0][:90] + "..."),
        ("2", "0:40", "Live walkthrough", " → ".join(d["nodes"][:4])),
        ("3", "3:00", "Results", d["results_caption"]),
        ("4", "4:00", "What is still open", d["risks"][0]),
    ]
    return [("table", "Running order for the demo video", ["#", "At", "Shows", "Detail"], rows)]


def _final_report(d):
    return [
        ("h", "Abstract"),
        ("p", d["definition"]["abstract"] or d["definition"]["description"]),
        ("h", "1. Introduction"),
        *[("p", text) for text in d["context"]],
        ("h", "2. Objectives"),
        ("bullets", [line[3:] for line in d["definition"]["objectives"].splitlines()]),
        ("h", "3. Related work"),
        ("table", "Table 1. Sources", ["Source", "What it did", "What we take"], d["survey"]),
        ("p", d["gap"]),
        ("page",),
        ("h", "4. Design"),
        ("diagram", "Figure 1. System overview", d["nodes"], d["edges"]),
        ("table", "Table 2. Components", ["Component", "Responsibility", "Built with"], d["components"]),
        ("h", "5. Implementation"),
        ("table", "Table 3. Modules", ["Module", "State", "Effort"], [(n, s, f"{h} h") for n, s, h in d["modules"]]),
        ("page",),
        ("h", "6. Results"),
        ("bars", f"Figure 2. {d['results_caption']}", d["results"], d["unit"]),
        ("table", "Table 4. Tests", ["ID", "Test", "Result", "Verdict"], d["tests"]),
        ("h", "7. Limitations"),
        ("bullets", d["risks"]),
        ("h", "References"),
        ("bullets", d["references"]),
    ]


def _objectives(d):
    return [
        ("h", "Objectives"),
        ("bullets", [line[3:] for line in d["definition"]["objectives"].splitlines()]),
        ("table", "How each objective is checked", ["Criterion", "Measure", "Target"], d["criteria"]),
    ]


def _references(d):
    return [("h", "References"), ("bullets", d["references"])]


BUILDERS = {
    "Problem statement": _problem,
    "Literature survey": _survey,
    "Survey notes": _survey,
    "System design": _design,
    "System diagram": _design,
    "Design document": lambda d: _design(d, detailed=True),
    "Prototype walkthrough": _prototype,
    "Implementation report": _implementation,
    "Test report": _tests,
    "Demo video": _running_order,
    "Final Project Report": _final_report,
    "Objectives": _objectives,
    "Objectives note": _objectives,
    "References": _references,
    "Reference list": _references,
}


def document(d, label, review=None):
    """(filename, pdf bytes) for this label, or None when the label is not one of ours."""
    if label == "Presentation slides":
        blocks = _slides(d, review or 1)
    elif label in BUILDERS:
        blocks = BUILDERS[label](d)
    else:
        return None
    title = d["definition"]["title"]
    heading = "Demo running order" if label == "Demo video" else label
    subtitle = f"Batch {d['batch']} · IV CSE Section II" + (f" · Review {review}" if review else "")
    return document_pdf(f"{heading}: {title}", blocks, subtitle=subtitle)


def source_zip(d):
    filename, code = d["source"]
    title = d["definition"]["title"]
    readme = (
        f"{title}\n\n"
        f"{d['definition']['description']}\n\n"
        f"Main module: {filename}\n"
        f"Built with: {d['profile'].get('technologies') or 'see the design document'}\n"
    )
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("README.md", readme)
        archive.writestr(f"src/{filename}", code)
    return buffer.getvalue()


# ------------------------------------------------------------- light profiles

BRANCH_PROFILE = {
    # branch: (domain codes, project types, technology sets)
    "CSE": (
        ["WEB", "AIML", "SEC", "MOBILE"],
        ["APPLICATION", "APPLICATION", "RESEARCH", "PRODUCT"],
        [
            "Django, PostgreSQL, Bootstrap",
            "Python, scikit-learn, Flask",
            "Flutter, Firebase",
            "React, Node.js, MongoDB",
        ],
    ),
    "IT": (
        ["WEB", "CLOUD", "MOBILE"],
        ["APPLICATION", "APPLICATION", "PRODUCT"],
        [
            "Spring Boot, MySQL, React",
            "AWS Lambda, DynamoDB",
            "Kotlin, Room, Retrofit",
        ],
    ),
    "ECE": (
        ["IOT", "VLSI", "NET"],
        ["HARDWARE", "PRODUCT", "HARDWARE"],
        [
            "ESP32, Arduino IDE, MQTT",
            "Verilog, Vivado, Basys 3",
            "Raspberry Pi, Python, LoRa",
        ],
    ),
    "EEE": (
        ["POWER", "IOT"],
        ["HARDWARE", "PRODUCT"],
        [
            "MATLAB Simulink, Arduino",
            "ESP32, current sensors, Blynk",
        ],
    ),
    "MECH": (["MECH", "ROBO"], ["HARDWARE", "PRODUCT"], ["SolidWorks, ANSYS", "Arduino, servo motors, 3D printing"]),
    "CIVIL": (["CIVIL"], ["RESEARCH", "APPLICATION"], ["AutoCAD, STAAD.Pro", "QGIS, Excel"]),
    "AIML": (["AIML"], ["RESEARCH", "APPLICATION"], ["PyTorch, OpenCV", "TensorFlow, Keras, Streamlit"]),
    "DS": (["DS"], ["RESEARCH", "APPLICATION"], ["pandas, scikit-learn, Power BI", "Python, Plotly Dash"]),
    "CSBS": (["WEB", "DS"], ["APPLICATION", "PRODUCT"], ["Django, PostgreSQL", "Power BI, SQL Server"]),
    "CHEM": (["OTHER"], ["RESEARCH", "HARDWARE"], ["Lab bench trials, Minitab", "Aspen Plus"]),
}
_DESCRIBE = {  # a topic without a brief of its own
    "APPLICATION": "{title}: an app for students and staff on campus, built and tested with real users.",
    "RESEARCH": "{title}: a study of what works, measured on real data from the region.",
    "PRODUCT": "{title}: a working prototype that students and staff can try on campus.",
    "HARDWARE": "{title}: built on the bench with sensors, a controller and a test report.",
    "INDUSTRY": "{title}, built with an industry partner.",
}
_STOP = {"for", "the", "of", "and", "with", "from", "to", "a", "an", "in", "on", "using", "based", "by"}


def light_profile(title, branch_code, seed):
    """Type, domain code, technologies, keywords and the brief for a title in this branch."""
    domains, types, techs = BRANCH_PROFILE.get(branch_code, BRANCH_PROFILE["CSE"])
    kind = types[seed % len(types)]
    words = [w.strip("-").lower() for w in title.replace("/", " ").split()]
    keywords = ", ".join(dict.fromkeys(w for w in words if w not in _STOP and len(w) > 2))
    description, objectives, scope = BRIEFS.get(title) or (_DESCRIBE[kind].format(title=title), (), "")
    return {
        "project_type": kind,
        "domain": domains[seed % len(domains)],
        "technologies": techs[seed % len(techs)],
        "keywords": keywords,
        "brief": {
            "description": description,
            "objectives": "\n".join(f"{n}. {line}" for n, line in enumerate(objectives, 1)),
            "scope": scope,
        },
    }
