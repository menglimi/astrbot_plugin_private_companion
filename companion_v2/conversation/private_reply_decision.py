"""Settings for the optional private-chat reply decision."""

from dataclasses import dataclass


DEFAULTS = {
    "private_reply_decision_enabled": False,
    "private_reply_decision_min_confidence": 0.7,
    "private_reply_decision_wait_seconds": 8,
    "private_reply_decision_max_silent_per_hour": 3,
}
LIMITS = {
    "private_reply_decision_min_confidence": (0.5, 1.0),
    "private_reply_decision_wait_seconds": (1, 90),
    "private_reply_decision_max_silent_per_hour": (1, 12),
}


@dataclass(frozen=True)
class Settings:
    enabled: bool
    min_confidence: float
    wait_seconds: int
    max_silent_per_hour: int

    @classmethod
    def from_values(cls, values):
        settings = DEFAULTS | values
        enabled = settings["private_reply_decision_enabled"]
        confidence = settings["private_reply_decision_min_confidence"]
        wait_seconds = settings["private_reply_decision_wait_seconds"]
        max_silent = settings["private_reply_decision_max_silent_per_hour"]
        if type(enabled) is not bool or type(confidence) not in (int, float):
            raise ValueError("invalid private reply decision setting")
        if type(wait_seconds) is not int or type(max_silent) is not int:
            raise ValueError("private reply decision limits must be integers")
        if any(not low <= settings[field] <= high for field, (low, high) in LIMITS.items()):
            raise ValueError("private reply decision setting out of range")
        return cls(enabled, confidence, wait_seconds, max_silent)
