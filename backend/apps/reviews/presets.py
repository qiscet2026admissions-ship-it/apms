"""Starting points the Head can apply and then change freely. Nothing here is enforced."""

from decimal import Decimal

M1_M2_RUBRIC = [
    {
        "code": "M1",
        "name": "Individual Evaluation",
        "kind": "INDIVIDUAL",
        "weight": Decimal("40"),
        "criteria": [
            ("Operational Knowledge", 5),
            ("System Monitoring & Analysis", 10),
            ("Individual Contribution", 10),
            ("Presentation", 5),
        ],
    },
    {
        "code": "M2",
        "name": "Group Evaluation",
        "kind": "GROUP",
        "weight": Decimal("60"),
        "criteria": [
            ("Operational Performance", 5),
            ("Performance Monitoring & Evaluation", 10),
            ("Deployment Documentation", 10),
            ("Presentation", 5),
        ],
    },
]

PRESETS = {
    "agreed-2026": {
        "label": "Reviews 1–2: Mentor 4 + Reviewer 6 · Review 3: Reviewer 80 · M1 Individual 40% / M2 Group 60%",
        "reviews": [
            {"mentor": Decimal("4"), "reviewer": Decimal("6"), "mode": "COMMON", "rubric": M1_M2_RUBRIC},
            {"mentor": Decimal("4"), "reviewer": Decimal("6"), "mode": "COMMON", "rubric": M1_M2_RUBRIC},
            {"mentor": Decimal("0"), "reviewer": Decimal("80"), "mode": "COMMON", "rubric": M1_M2_RUBRIC},
        ],
    },
}
