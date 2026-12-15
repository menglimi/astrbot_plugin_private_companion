"""Private, durable phone procedures learned from observed screen transitions."""

from dataclasses import dataclass
from datetime import datetime, timedelta
import json
import re
import unicodedata

from companion_v2.execution.models import TaskError, digest, encode
from companion_v2.role_work.state.ownership import role_owner

from .checkout import MEITUAN_PACKAGE, checkout_boundary, checkout_visible, tap_position
from .decider import summary_text
from .review import PHONE_TASK_PREFIX
from .session import PhoneAction


PREFIX = "phone.skill.v1:"
PRACTICE_PREFIX = "phone.practice.v1:"
PRACTICE_STATES = frozenset({"enabled", "disabled", "removed"})
MAX_SKILLS = 64
MAX_TAPS = 40
FAILURE_PREFIX = "phone.skill.noop.v1:"
FAILURE_MAX_AGE = timedelta(days=7)
FINGERPRINT = re.compile(r"[0-9a-f]{64}")
TAKEOUT_TERMS = ("美团", "外卖", "点餐", "点单", "奶茶", "饮品", "杨枝甘露", "沪上阿姨", "送餐", "夜宵", "点菜")
TAKEOUT_GUIDE = """手机技能「美团外卖点单」：美团已安装时可用 com.sankuai.meituan 启动。用户指定别的入口时沿用指定入口。
美团首页进入「外卖」。有活动弹窗时先关闭。找店和商品优先用外卖首页、外卖搜索及标有配送的结果；进入团购券、直播或到店页时，返回外卖入口。需要输入时，在外卖搜索框填写店名或饮品名，搜索框内浅色推荐词是占位词。
看店头、返回路径和列表内容，先辨认搜索范围。画面仍在其他门店、该店的规格弹窗或店内商品搜索时，关闭弹窗并返回外卖搜索结果，再查指定商家。搜索框里的店名只是已输入的文字。全站搜索结果中独立显示的门店卡片才是进店入口。提交后仍出现原门店的商品时，优先返回上一层换搜索范围。
进店后，带「请输入商品名」或「热门搜索」的店内搜索页用于找该店的饮品或菜品。优先点菜单、热门或历史搜索中与目标匹配的商品，例如「杨枝甘露」。需要输入时只填商品名，确认文字写入后再点「搜索」。写不进去时可以返回店铺菜单，按可见分类找商品。
找到商品后点「选规格」。例如沪上阿姨有「杨枝甘露经典版」与「杨枝甘露清爽版」，「蔗糖换0卡糖」在「换糖」下，甜度单独选择。按本次要求核对「已选规格」，未指定规格可用合适的默认项。加购后原按钮可能变为「减号、数量、加号」。数量已符合目标（如「− 1 +」）表示加购成功，此时点可见的关闭按钮退出规格弹窗，去看购物车底栏。仍显示数量控件时优先检查购物车，避免继续滑动找加购按钮或重复添加。
有「去结算」时进入订单确认页。若底栏显示「差 ¥N 起送」，在操作依据或结果中记下差额。用户允许随机选店且剩余步数足以换店时，可选能单份配送的店并保持原规格、数量和预算；保留指定商家。无法按原要求送达或购物车混有其他商品时，用 fail 交代已完成的加购、当前阻碍和还需用户决定的事项，避免自行凑单。
进入结账页后先核对收货地址，换地址后再核对配送、优惠和实付。美团「1对1急送」是图片标题时，优先点 observation 中同一卡片的「专人直送」。
在结账页用 observation 里的「美团红包」行进入选券。底部「点击使用 X 元红包」可能是绘制的提示；文字节点缺失时直接用红包行或它在截图中的坐标。已显示实际抵扣时保留当前优惠。
优先按用户要求选券，否则选让本单实付最低的可用红包。已勾选合适的券时，核对底部「红包优惠」并点「确认」。入口尝试后仍打不开，目标允许不用券时可按可见实付继续，并在确认单写明优惠情况。跳过「购神券包立减」和会员等付费促销。
回到结账页核对实际抵扣和最新实付。购物车的预计到手价不能用作实付。按结账协议填写 confirm_checkout，amount 填核实后的实付，options 写上实际生效的红包抵扣。用户要求用红包但没有可用红包时，在回执里说明，并遵循用户设定的用券条件。"""


def _label(text):
    return " ".join(unicodedata.normalize("NFKC", text).casefold().split())


def takeout_guidance(goal, observation=None):
    in_meituan = observation is not None and any(
        element.package == MEITUAN_PACKAGE for element in observation.elements)
    return TAKEOUT_GUIDE if in_meituan or any(term in goal for term in TAKEOUT_TERMS) else ""


@dataclass(frozen=True)
class SkillScreen:
    key: str
    targets: dict[str, tuple[int, int]]
    checkout: bool

    @classmethod
    def capture(cls, observation):
        if not observation.stable or not observation.screenshot:
            return None
        labels, targets, packages = [], {}, set()
        for element in observation.elements:
            if element.package == "com.android.systemui":
                continue
            packages.add(element.package)
            if not element.label:
                continue
            label = _label(element.label)
            anchor = digest([element.package, label])
            labels.append((anchor, element.class_name, element.enabled, element.clickable))
            x, y = element.center
            if element.enabled and 0 <= x < observation.width and 0 <= y < observation.height:
                targets.setdefault(anchor, set()).add(element.center)
        if not labels:
            return None
        unique = {anchor: next(iter(positions)) for anchor, positions in targets.items() if len(positions) == 1}
        return cls(digest([sorted(packages), list(dict.fromkeys(labels))]), unique, checkout_visible(observation))

    def tap(self, observation, action):
        """Retain an unambiguous label at the observed tap, including coordinate taps."""
        if self.checkout or action.kind not in {"tap", "tap_text"}:
            return None
        position = tap_position(observation, action)
        if position is None:
            return None
        anchors = [anchor for anchor, center in self.targets.items() if center == position]
        if len(anchors) != 1:
            return None
        return {"screen": self.key, "target": anchors[0]}


class PhoneSkillMemory:
    def __init__(self, runtime):
        self.runtime = runtime

    @staticmethod
    def _prefix(context):
        # Private sessions can expose different apps and accounts on the same device.
        return PREFIX + digest([role_owner(context), context.actor.subject]) + ":"

    def _key(self, context, goal, shopping):
        return self._prefix(context) + digest([_label(goal), shopping])

    def _taps(self, key):
        row = self.runtime.read_one("SELECT value FROM runtime_metadata WHERE key = ?", (key,))
        return self._procedure(row["value"])[1] if row is not None else []

    @staticmethod
    def _procedure(value):
        try:
            saved = json.loads(value)
            taps = [tap for tap in saved["taps"] if _valid_tap(tap)][-MAX_TAPS:]
            return saved, taps
        except (ValueError, TypeError, KeyError):
            return {}, []

    def learned(self, context):
        prefix = self._prefix(context)
        rows = self.runtime.read_all("""SELECT value FROM runtime_metadata
            WHERE key >= ? AND key < ? AND json_valid(value)
            ORDER BY json_extract(value, '$.updated_at') DESC, key LIMIT ?""",
            (prefix, prefix + "\uffff", MAX_SKILLS))
        items = []
        for row in rows:
            value, taps = self._procedure(row["value"])
            if not taps:
                continue
            label = summary_text(value.get("goal")) if value.get("context_key") == context.key else ""
            reuses = value.get("reused", 0)
            items.append({"label": label, "updated_at": value.get("updated_at"),
                          "steps": len(taps), "reused": reuses if type(reuses) is int and reuses > 0 else 0})
        return items

    def recent_ineffective_count(self, context, at):
        return len(self._recent_failures(context, at)[1])

    def _learned_practices(self, context, *, package="", shopping=None):
        rows = self.runtime.read_all("""SELECT json_extract(value, '$.review.practices') AS practices,
                json_extract(value, '$.step_reviews') AS reviews,
                COALESCE(json_extract(value, '$.shopping'), 0) AS shopping
            FROM runtime_metadata WHERE key >= ? AND key < ? AND json_valid(value)
              AND json_extract(value, '$.archive_removed') IS NOT 1
              AND json_extract(value, '$.archive_context_key') = ?
              AND json_type(value, '$.review.practices[0]') = 'object'
            ORDER BY json_extract(value, '$.finished_at') DESC, key LIMIT ?""",
            (PHONE_TASK_PREFIX, PHONE_TASK_PREFIX + "\uffff", context.key, MAX_SKILLS))
        candidates = {}
        for row in rows:
            shopping_task = bool(row["shopping"])
            if shopping is not None and shopping_task != shopping:
                continue
            reviews = json.loads(row["reviews"]) if row["reviews"] else {}
            seen = set()
            for item in json.loads(row["practices"]):
                if package and item["package"] != package:
                    continue
                if reviews.get(str(item.get("step")), {}).get("judgment") in ("ineffective", "pending"):
                    continue
                identifier = digest([item["package"], shopping_task, _label(item["condition"])])
                key = (identifier, _label(item["method"]))
                practice = candidates.setdefault(key, {
                    "id": identifier, "package": item["package"], "shopping": shopping_task,
                    "condition": item["condition"], "steps": [item["method"]],
                    "check": item.get("evidence", ""), "avoid": [], "observations": 0,
                })
                if key not in seen:
                    practice["observations"] += 1
                    seen.add(key)
                avoid = item.get("avoid")
                if (avoid and reviews.get(str(avoid["step"]), {}).get("judgment") not in ("effective", "pending")
                        and avoid["method"] not in practice["avoid"] and len(practice["avoid"]) < 6):
                    practice["avoid"].append(avoid["method"])
        ranked = sorted(candidates.values(), key=lambda entry: entry["observations"], reverse=True)
        best = {}
        for practice in ranked:
            best.setdefault(practice["id"], practice)
        return best

    @staticmethod
    def _practice_prefix(context):
        return PRACTICE_PREFIX + context.key + ":"

    def _practices(self, context, *, package="", shopping=None):
        with self.runtime.read_snapshot():
            items = self._learned_practices(context, package=package, shopping=shopping)
            prefix = self._practice_prefix(context)
            rows = self.runtime.read_all("""SELECT value FROM runtime_metadata
                WHERE key >= ? AND key < ? AND json_valid(value) ORDER BY key""", (prefix, prefix + "\uffff"))
        for row in rows:
            saved = json.loads(row["value"])
            if ((package and saved["package"] != package)
                    or (shopping is not None and saved["shopping"] != shopping)):
                continue
            identifier = saved["id"]
            learned = items.get(identifier)
            # Keep explicit edits available when the source task is archived or removed.
            content = saved if saved["edited"] or learned is None else learned
            items[identifier] = {**content, "state": saved["state"], "edited": saved["edited"],
                                 "observations": learned["observations"] if learned else 0}
        result = []
        for item in items.values():
            state = item.get("state", "enabled")
            edited = item.get("edited", False)
            avoid = item.get("avoid", [])
            revision = digest([item["id"], state, edited, item["condition"], item["steps"], item["check"], avoid])
            eligible = bool(edited or item["observations"])
            result.append({**item, "state": state, "edited": edited, "avoid": avoid, "revision": revision,
                           "eligible": eligible})
        return sorted(result, key=lambda item: (item["edited"], item["observations"]), reverse=True)

    def practices(self, context, *, package="", shopping=None, managed=False):
        """Use ranked, enabled procedures as guidance for a fresh observation."""
        items = self._practices(context, package=package, shopping=shopping)
        if managed:
            return items
        return [{"package": item["package"], "condition": item["condition"],
                 "method": " → ".join(item["steps"]), "check": item["check"],
                 "avoid": item["avoid"], "observations": item["observations"]}
                for item in items if item["state"] == "enabled" and item["eligible"]][:4 if package else 12]

    def edit_practice(self, context, identifier, revision, *, state, condition, steps, check, avoid):
        if (type(identifier) is not str or not FINGERPRINT.fullmatch(identifier)
                or type(revision) is not str or not FINGERPRINT.fullmatch(revision)
                or type(state) is not str or state not in PRACTICE_STATES
                or type(condition) is not str or len(condition) > 120
                or type(check) is not str or len(check) > 180
                or type(steps) is not list or not 1 <= len(steps) <= 12
                or type(avoid) is not list or len(avoid) > 6
                or any(type(step) is not str or len(step) > 160 for step in (*steps, *avoid))):
            raise TaskError("phone_activity_request_invalid", "invalid phone practice")
        condition, check = summary_text(condition), summary_text(check)
        steps = [summary_text(step) for step in steps]
        avoid = [summary_text(step) for step in avoid]
        if not condition or not all((*steps, *avoid)):
            raise TaskError("phone_activity_request_invalid", "a practice needs a condition and operation steps")
        with self.runtime.transaction() as connection:
            item = next((entry for entry in self._practices(context) if entry["id"] == identifier), None)
            if item is None:
                raise TaskError("phone_activity_practice_unavailable", "this phone practice is unavailable")
            if item["revision"] != revision:
                raise TaskError("phone_activity_revision_conflict", "another review changed this phone practice")
            edited = item["edited"] or (condition, steps, check, avoid) != (
                item["condition"], item["steps"], item["check"], item["avoid"])
            saved = {"id": identifier, "state": state, "package": item["package"], "shopping": item["shopping"],
                     "condition": condition, "steps": steps, "check": check, "avoid": avoid, "edited": edited}
            connection.execute("""INSERT INTO runtime_metadata(key, value) VALUES (?, ?)
                ON CONFLICT(key) DO UPDATE SET value=excluded.value""",
                (self._practice_prefix(context) + identifier, encode(saved)))
        return next(entry for entry in self._practices(context) if entry["id"] == identifier)

    def recall(self, context, goal, shopping, screen, observation, history, *, avoided=()):
        if screen is None or screen.checkout:
            return None
        # Once the phone reports a tap at this screen, defer to the model if the
        # same screen appears again. This covers no-ops and intentional revisits.
        if any((item.get("skill_tap") or {}).get("screen") == screen.key for item in history):
            return None
        saved = self._taps(self._key(context, goal, shopping))
        for tap in reversed(saved):
            if tap["screen"] != screen.key or tap["target"] not in screen.targets or tap["target"] in avoided:
                continue
            x, y = screen.targets[tap["target"]]
            action = PhoneAction("tap", x=x, y=y, reason="复用已验证的手机操作")
            if not checkout_boundary(observation, action):
                return action
        return None

    def _recent_failures(self, context, at):
        key = FAILURE_PREFIX + context.key
        row = self.runtime.read_one("SELECT value FROM runtime_metadata WHERE key=?", (key,))
        if row is None:
            return key, []
        try:
            items = json.loads(row["value"])
            return key, [item for item in items if _valid_tap(item["tap"]) and
                         at - FAILURE_MAX_AGE <= datetime.fromisoformat(item["at"]) <= at][-MAX_TAPS:]
        except (ValueError, TypeError, KeyError):
            return key, []

    def ineffective_targets(self, context, screen, at):
        if screen is None or screen.checkout:
            return ()
        _, failures = self._recent_failures(context, at)
        return tuple(item["tap"]["target"] for item in failures
                     if item["tap"]["screen"] == screen.key and item["tap"]["target"] in screen.targets)

    def observe_tap(self, context, step, at):
        tap = step.get("skill_tap")
        if not _valid_tap(tap):
            return
        with self.runtime.transaction() as connection:
            key, failures = self._recent_failures(context, at)
            remaining = [item for item in failures if item["tap"] != tap]
            if step.get("code") == "phone_action_ineffective":
                remaining.append({"tap": tap, "at": at.isoformat()})
            elif remaining == failures:
                return
            connection.execute("""INSERT INTO runtime_metadata(key, value) VALUES (?, ?)
                ON CONFLICT(key) DO UPDATE SET value=excluded.value""", (key, encode(remaining[-MAX_TAPS:])))

    def remember(self, context, goal, shopping, history, at):
        verified = [item["skill_tap"] for item in history
                    if item.get("ok") and item.get("skill_verified") and _valid_tap(item.get("skill_tap"))]
        if not verified:
            return
        prefix = self._prefix(context)
        key = self._key(context, goal, shopping)
        with self.runtime.transaction() as connection:
            # Keep paths from alternative entry points. A newer verified tap
            # replaces the old one for the same screen.
            row = connection.execute("SELECT value FROM runtime_metadata WHERE key = ?", (key,)).fetchone()
            saved, taps = self._procedure(row["value"]) if row else ({}, [])
            previous = {tap["screen"]: tap for tap in taps}
            for tap in verified:
                previous.pop(tap["screen"], None)
                previous[tap["screen"]] = tap
            reused = saved.get("reused")
            reused = reused if type(reused) is int and reused > 0 else 0
            reused += sum(bool(item.get("ok") and item.get("skill_verified") and item.get("skill_reused"))
                          for item in history)
            document = {"updated_at": at.isoformat(), "taps": list(previous.values())[-MAX_TAPS:],
                        "context_key": context.key, "goal": summary_text(goal), "reused": reused}
            connection.execute("""INSERT INTO runtime_metadata(key, value) VALUES (?, ?)
                ON CONFLICT(key) DO UPDATE SET value=excluded.value""", (key, encode(document)))
            connection.execute("""DELETE FROM runtime_metadata WHERE key IN (
                SELECT key FROM runtime_metadata WHERE key >= ? AND key < ?
                ORDER BY json_extract(value, '$.updated_at') DESC, key LIMIT -1 OFFSET ?)""",
                (prefix, prefix + "\uffff", MAX_SKILLS))


def _valid_tap(tap):
    return (type(tap) is dict and tap.keys() == {"screen", "target"}
            and all(isinstance(value, str) and FINGERPRINT.fullmatch(value) for value in tap.values()))
