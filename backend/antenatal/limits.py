"""The limits that records are checked against. Have a clinician confirm them against the national guidelines."""

# Only a caution, in cautions.py: the health worker can save anyway, with a reason
IPT_FROM_WEEKS = 16
IPT_GAP_DAYS = 28
DEWORMING_FROM_WEEKS = 16  # guide p.21
CHECK_AGE_UNDER, CHECK_AGE_OVER = 15, 50

# Refused, by the models
YOUNGEST_MOTHER = 10

# A private reminder for staff, in alerts.py
PROTECT_UNDER = 16

# Tests whose result never changes. A result from an earlier pregnancy keeps its own date.
UNCHANGING_TESTS = {"BLOOD_GROUP", "RH", "SICKLING", "G6PD"}
