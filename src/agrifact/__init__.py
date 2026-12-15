"""Time-aware verification of plant protection product authorisations in Poland."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
REGISTER_DB = ROOT / "data" / "pl-ppp-validity-register.sqlite"
FORUM_DB = ROOT / "data" / "pl-ppp-validity-forum.sqlite"
STATUS_QUESTIONS = ROOT / "data" / "pl-ppp-validity-status-questions.csv"
RESULTS_DB = ROOT / "data" / "pl-ppp-validity-results.sqlite"
WARNING_CHECK = ROOT / "data" / "pl-ppp-validity-warning-check.xlsx"
UNDATED_CHECK = ROOT / "data" / "pl-ppp-validity-undated-check.xlsx"
