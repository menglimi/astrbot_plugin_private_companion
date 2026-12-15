"""Review phone receipts without opening the device or replaying an action."""

PHONE_TASK_PREFIX = "phone.task.v1:"
NAVIGATION_ACTIONS = frozenset({"tap", "tap_text", "key", "swipe"})
STEP_JUDGMENTS = frozenset({"", "effective", "ineffective", "pending"})
NO_PROGRESS_CODES = {
    "phone_action_ineffective": "操作前后截图一致",
    "adb_wait_timeout": "等待的文字未出现",
    "adb_text_not_found": "画面中未定位到要点击的文字",
}


def observed_app(observation):
    packages = {item.package for item in observation.elements
                if item.package and item.package not in ("android", "com.android.systemui")}
    return next(iter(packages)) if len(packages) == 1 else ""


def step_judgment(step):
    code = step.get("code")
    effect = (step.get("assessment") or {}).get("effect")
    kind = step["action"].get("kind")
    if code in ("phone_action_started", "phone_checkout_pending", "adb_timeout"):
        return "pending"
    if code in NO_PROGRESS_CODES or effect == "no_progress":
        return "ineffective"
    if kind == "fail":
        return "stopped"
    if not step.get("ok"):
        return "ineffective"
    if effect == "progress" or kind in ("done", "wait_text"):
        return "effective"
    return "transition" if step.get("skill_verified") else "executed"


def summarize_steps(history):
    ineffective, unconfirmed, practices = [], [], []
    latest_progress = {}
    for step in history:
        number, code = step.get("step"), step.get("code")
        if type(number) is not int:
            continue
        assessment = step.get("assessment") or {}
        if code == "phone_action_started":
            unconfirmed.append(number)
        elif code in NO_PROGRESS_CODES or assessment.get("effect") == "no_progress":
            ineffective.append({"step": number, "evidence": NO_PROGRESS_CODES.get(code) or assessment["evidence"]})
        elif step.get("ok") and assessment.get("effect") == "progress":
            latest_progress = {"step": number, "evidence": assessment["evidence"]}
            if assessment.get("practice"):
                practices.append({**assessment["practice"], "step": number, "evidence": assessment["evidence"]})
    return {"ineffective": ineffective, "unconfirmed": unconfirmed,
            "latest_progress": latest_progress, "practices": practices}
