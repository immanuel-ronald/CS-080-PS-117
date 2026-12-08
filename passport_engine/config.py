"""Central configuration for the passport appointment engine."""

from datetime import time

# Slot configuration (BR-01)
DAY_START = time(9, 0)
SLOT_MINUTES = 15
NUM_SLOTS = 28

# Daily quota percentages (BR-03)
QUOTA_PCT = {
    "TATKAL": 20,
    "SM": 15,
    "PCC": 10,
}

# Capacity rules
OVERBOOK_PCT = 10
WALKIN_PCT = 10

# Quota release (BR-04)
RELEASE_DAYS_BEFORE = 2
RELEASE_TIME = time(17, 0)

# Booking windows
NORMAL_MIN_WORKING_DAYS = 2
NORMAL_MAX_DAYS = 45

TATKAL_MAX_WORKING_DAYS = 3

PCC_MAX_DAYS = 30

# Document scoring (BR-12)
# Default: count the best status once per recognised document type.
SCORE_MODE = "BEST_PER_TYPE"
