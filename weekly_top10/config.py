from __future__ import annotations

TARGET_CHAT_ID = -1002463214035
TARGET_THREAD_ID = 28522
MANAGER_RECIPIENT_USERNAME = "kuzminmaaxim"

NETWORK_LABELS = {
    "kit": "Take&Wake",
    "telemetron": "CUPSLOCKER",
}

KIT_EXCLUDED_COMPANY_IDS = frozenset({384502})
TELEMETRON_EXCLUDED_REQUISITE_IDS = frozenset({892, 2045, 2054})
TELEMETRON_RANKING_EXCLUDED_MACHINE_IDS = frozenset({70550, 70700})
EXCLUDED_NAME_MARKERS = (
    "управляющая компания",
    "екимов андрей",
    "золотухин андрей",
    "михайлов владимир",
)

MAX_PLAUSIBLE_SINGLE_SALE = 1_000
MIN_ANOMALOUS_REVENUE = 10_000
MIN_ANOMALOUS_SHARE = 0.20
TOP_SIZE = 10
TELEMETRON_WORKERS = 6

SCHEDULE_TASK_NAME = "Codex Weekly Partner TOP-10"
