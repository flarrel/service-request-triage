"""Deterministic fictional tickets and versioned operator runbooks."""
from collections import Counter
from random import Random

QUEUES = {
    "access": (
        "password reset after repeated login failures", "account login needs password recovery",
        "user password rejected during sign-in", "access group permission request",
        "multi-factor authentication blocks account login", "new employee account access",
    ),
    "device": (
        "laptop battery loses charge", "workstation screen stays black",
        "laptop keyboard stops responding", "device replacement for damaged hardware",
        "laptop charger overheats", "workstation printer hardware jam",
    ),
    "software": (
        "spreadsheet application crashes on export", "application install requests license",
        "desktop application freezes during startup", "software update fails installation",
        "application error after installing a plugin", "licensed application will not launch",
    ),
    "network": (
        "office wifi drops connection repeatedly", "network outage across office floor",
        "office ethernet cannot reach gateway", "remote VPN network timeout",
        "office wifi connected without internet", "slow internet on wired network",
    ),
}

RUNBOOKS = (
    ("access-reset", "1", "Account password reset",
     "For a locked account or forgotten password, send the approved self-service reset link. "
     "Verify account ownership through the help desk process before a manual reset. Never request a password."),
    ("access-mfa", "1", "Multi-factor authentication recovery",
     "For a lost authenticator or MFA prompt loop, verify account ownership. "
     "Request identity-team approval before changing an enrolled factor."),
    ("device-power", "1", "Laptop battery and charger",
     "For a laptop power complaint, disconnect an overheating charger. "
     "Record the device asset tag and route to desktop support for inspection."),
    ("device-display", "1", "Black monitor or display",
     "For a black screen or monitor, check display power and cable seating. "
     "Record the asset tag and route persistent hardware faults to desktop support."),
    ("software-install", "1", "Application installation and licensing",
     "Check the approved software catalog for application installation. "
     "Ask the software owner to confirm a license before installing a paid application."),
    ("software-crash", "1", "Application crashes and freezes",
     "Record the application version and a sanitized error summary. "
     "Try the current approved application update and escalate recurring crashes."),
    ("network-wifi", "1", "Office wireless connection",
     "For unstable office wifi, record the site and affected scope. "
     "If more than one user reports an outage, escalate to network operations."),
    ("network-vpn", "1", "Remote VPN timeout",
     "For a VPN timeout, confirm ordinary internet access and check the VPN service status. "
     "Escalate widespread VPN failures to network operations."),
)

OPENERS = ("Please help with", "Reported:", "Checking in about", "Can somebody review", "Need help with")
DETAILS = ("First noticed today.", "Still happening this morning.", "Started on the previous shift.",
           "It happened again.", "Observed on the second attempt.")
CHANNELS = ("portal", "email", "phone")
SITES = ("central", "east", "remote")


def tickets():
    random = Random(41)
    rows = []
    for queue, scenarios in QUEUES.items():
        for index, scenario in enumerate(scenarios):
            split = "train" if index < 4 else ("validation" if index == 4 else "test")
            family = f"{queue}-{index}"
            for opener in OPENERS:
                for detail in DETAILS:
                    rows.append({
                        "family": family,
                        "split": split,
                        "queue": queue,
                        "text": f"{opener} {scenario}. {detail}",
                        "channel": random.choice(CHANNELS),
                        "site": random.choice(SITES),
                    })
    return rows


def quality(rows):
    for row in rows:
        if not row["text"].strip() or row["queue"] not in QUEUES or row["site"] not in SITES:
            raise ValueError("Invalid fixture")
    if len({row["text"].casefold() for row in rows}) != len(rows):
        raise ValueError("Duplicate normalized ticket")
    families = {split: {row["family"] for row in rows if row["split"] == split}
                for split in ("train", "validation", "test")}
    if sum(map(len, families.values())) != len(set().union(*families.values())):
        raise ValueError("A scenario family spans multiple splits")
    return {"tickets": len(rows), "splits": dict(Counter(row["split"] for row in rows)),
            "queues": dict(Counter(row["queue"] for row in rows)),
            "families": {split: len(group) for split, group in families.items()}}
