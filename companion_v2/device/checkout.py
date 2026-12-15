"""Bind payment to the order verified in the original private task."""

from dataclasses import dataclass
from decimal import Decimal
import hashlib
from io import BytesIO
import re
import unicodedata

from PIL import Image

from companion_v2.conversation.media.models import CapturedImage, ImageDescriptor, MAX_IMAGE_BYTES, MAX_IMAGE_PIXELS
from companion_v2.execution.models import digest

from .adb import AdbError, select_elements
from .session import PhoneAction, parse_action


PAY_LABEL = re.compile(
    r"提交订单|确认下单|立即下单|确认订单并|下单并支付|确认支付|立即支付|极速支付|去支付|确认付款|立即付款|去付款"
    r"|先用后付|免密支付|(?:付款|支付)[¥￥]|\b(?:pay now|place order)\b", re.I)
CHECKOUT_PAGE = re.compile(r"确认订单|订单确认|提交订单|支付方式|实付金额|应付金额|合计[¥￥]", re.I)
AMOUNT = re.compile(r"[0-9]{1,5}(?:\.[0-9]{1,2})?")
APPROVAL_COMMAND = "确认手机订单"
QUICK_APPROVAL = "确认支付"
CANCEL_COMMAND = "取消手机订单"
REVIEW_COMMAND = "已核对手机订单"
CHECKOUT_OUTCOME_UNKNOWN = "phone_checkout_outcome_unknown"
MEITUAN_PACKAGE = "com.sankuai.meituan"
MEITUAN_EXPRESS_PAYMENT = "极速支付"
MEITUAN_CUTLERY_SUBMIT = "确认并提交订单"
MEITUAN_PAID_LABELS = {"支付成功", "付款成功", "订单已支付", "等待商家接单", "商家已接单"}
PAYMENT_LABELS = MEITUAN_PAID_LABELS - {"等待商家接单", "商家已接单"}
_COUNTDOWN_LABEL = re.compile(r"(?:剩余|倒计时)(?:\d{1,2}(?::\d{2}){1,2}|\d{1,2}分\d{1,2}秒)")
_QUANTITY = re.compile(r"\s*[×xX*]\s*(\d+)$")
_TOTAL_LABEL = re.compile(r"(?:实付|应付|合计|总计)(?:金额)?")
_CURRENCY_VALUE = re.compile(r"(?:¥|实付|应付|合计|总计)(?:金额)?[:：]?¥?(\d+(?:\.\d{1,2})?)(?![.\d])")
_COUPON_HINT = re.compile(r"(?:点击|点此)使用\s*(?:[¥￥]\s*)?\d+(?:\.\d{1,2})?\s*元?红包")


@dataclass(frozen=True)
class CheckoutDecision:
    merchant: str
    item: str
    options: str
    amount: str
    address_hint: str
    button: PhoneAction
    confirmation: str | None = None

    @classmethod
    def parse(cls, value):
        fields = {"merchant", "item", "options", "amount", "address_hint", "button"}
        if (type(value) is not dict or not fields <= value.keys()
                or value.keys() - (fields | {"confirmation"})):
            raise ValueError("checkout needs visible order details and its button")
        details = {}
        for name in fields - {"button"}:
            field = value[name]
            if name == "amount" and type(field) in (float, int):
                field = str(field)
            if type(field) is not str or not field.strip() or len(field) > 120:
                raise ValueError("checkout details must be short visible text")
            details[name] = " ".join(field.split())
        if not AMOUNT.fullmatch(details["amount"]):
            raise ValueError("checkout requires a visible RMB total")
        button = parse_action(value["button"])
        if button.kind not in ("tap", "tap_text") or not PAY_LABEL.search(button.text):
            raise ValueError("checkout requires the visible label of a submit or pay button")
        if len(details["address_hint"]) > 32 or re.search(r"\d{5,}", details["address_hint"]):
            raise ValueError("use a shortened delivery address without contact details")
        confirmation = value.get("confirmation")
        if "confirmation" in value and confirmation not in ("user", "automatic"):
            raise ValueError("checkout confirmation must be user or automatic")
        return cls(**details, button=button, confirmation=confirmation)

    def document(self):
        document = {"merchant": self.merchant, "item": self.item, "options": self.options,
                    "amount": self.amount, "address_hint": self.address_hint, "button": self.button.document()}
        if self.confirmation is not None:
            document["confirmation"] = self.confirmation
        return document

    def permits_automatic_payment(self, policy):
        if policy == "never":
            return self.confirmation != "user"
        return policy == "assistant_decides" and self.confirmation == "automatic"


def tap_position(observation, action):
    if action.kind == "tap_text":
        matches = select_elements(observation.elements, action.text)
        matches = tuple(item for item in matches if item.enabled)
        if matches:
            return next((item for item in matches if item.clickable), matches[0]).center
    if action.kind == "tap" and 0 <= action.x < observation.width and 0 <= action.y < observation.height:
        return action.x, action.y
    return None


def checkout_visible(observation):
    return any(CHECKOUT_PAGE.search(node.label) or PAY_LABEL.search(node.label)
               for node in observation.elements if node.label)


def checkout_boundary(observation, action):
    """Use the label of the actual tap target, including labeled coordinate taps."""
    if action.kind == "key":
        return action.key.upper() in {"ENTER", "DPAD_CENTER"} and checkout_visible(observation)
    if action.kind not in ("tap", "tap_text"):
        return False
    if PAY_LABEL.search(action.text) or PAY_LABEL.search(action.reason):
        return True
    position = tap_position(observation, action)
    if position is None:
        return action.kind == "tap" and checkout_visible(observation)
    x, y = position
    for node in observation.elements:
        left, top, right, bottom = node.bounds
        if left <= x < right and top <= y < bottom:
            if PAY_LABEL.search(node.label) or (node.label in ("确认", "确定", "支付", "付款")
                                                and checkout_visible(observation)):
                return True
    return False


def meituan_express_at(observation, x, y):
    return any(node.package == MEITUAN_PACKAGE and node.enabled
               and node.label == MEITUAN_EXPRESS_PAYMENT
               and node.bounds[0] <= x < node.bounds[2] and node.bounds[1] <= y < node.bounds[3]
               for node in observation.elements)


def payment_package(observation, position, label):
    x, y = position
    label = _checkout_text(label)
    packages = {node.package for node in observation.elements if node.enabled
                and node.package and _checkout_text(node.label) == label
                and node.bounds[0] <= x < node.bounds[2] and node.bounds[1] <= y < node.bounds[3]}
    return next(iter(packages)) if len(packages) == 1 else ""


def meituan_coupon_target(observation, action):
    """Resolve a drawn coupon hint through the real row on the same checkout."""
    if (action.kind != "tap_text" or not _COUPON_HINT.fullmatch(action.text)
            or tap_position(observation, action) is not None):
        return action
    nodes = [node for node in observation.elements if node.package == MEITUAN_PACKAGE]
    entries = {node.center for node in nodes if node.label == "美团红包" and node.enabled}
    if len(entries) == 1 and any(PAY_LABEL.search(node.label) for node in nodes):
        return PhoneAction("tap_text", text="美团红包", reason="打开当前结账页的红包选项")
    return action


def address_picker_visible(observation):
    return any(node.label.startswith(("选择收货地址", "切换收货地址"))
               for node in observation.elements)


def meituan_cutlery_action(observation, *, choose, needs_cutlery):
    """Resolve only controls in the cutlery sheet opened by express payment."""
    nodes = [node for node in observation.elements if node.package == MEITUAN_PACKAGE]
    if not any("是否需要餐具" in node.label or "请选择餐具数量" in node.label for node in nodes):
        return None
    options = [node for node in nodes if node.label in ("需要餐具", "无需餐具")]
    if {node.label for node in options} != {"需要餐具", "无需餐具"}:
        return None
    bottom = max(node.bounds[3] for node in options)
    submit = {node.center for node in nodes if node.label == MEITUAN_CUTLERY_SUBMIT
              and node.enabled and node.bounds[1] >= bottom}
    if len(submit) == 1:
        x, y = submit.pop()
        return PhoneAction("tap", text=MEITUAN_CUTLERY_SUBMIT, x=x, y=y)
    if choose and not submit and any(node.label == "保存" and node.bounds[1] >= bottom for node in nodes):
        label = "需要餐具" if needs_cutlery else "无需餐具"
        positions = {node.center for node in options if node.label == label and node.enabled}
        if len(positions) == 1:
            x, y = positions.pop()
            return PhoneAction("tap", text=label, x=x, y=y)
    return None


def meituan_payment_result(observation):
    return payment_result(observation, MEITUAN_PACKAGE)


def payment_result(observation, package):
    if not package:
        return None
    nodes = {node.label for node in observation.elements if node.package == package}
    if nodes.intersection({"全部订单", "我的订单"}):
        return None
    direct = nodes & PAYMENT_LABELS
    if direct:
        return sorted(direct)[0]
    if package == MEITUAN_PACKAGE:
        return next((label for label in ("商家已接单", "等待商家接单") if label in nodes), None)
    return None


def _compact_text(text):
    return "".join(text.split()).replace("￥", "¥")


def meituan_checkout_proof(observation, decision, position):
    """Bind an order to readable details and the live form's control states."""
    if observation.ui_dump_degraded or payment_package(observation, position, decision.button.text) != MEITUAN_PACKAGE:
        return ""
    nodes = [node for node in observation.elements if node.bounds[1] >= observation.height // 36]
    labels = [(node, _compact_text(node.label)) for node in nodes
              if node.package == MEITUAN_PACKAGE and node.label]
    address = decision.address_hint.split(" · ", 1)[-1].removeprefix("配送到").strip()
    item = re.sub(r"\s*[×xX*]\s*(\d+)$", r"×\1", decision.item)
    options = re.split(r"[，,、；;·]", decision.options)
    anchors = set()
    for field in (decision.merchant, item, address, *options):
        detail = _compact_text(field)
        matches = [node.bounds for node, label in labels if detail and detail in label]
        if not matches:
            return ""
        anchors.update(matches)
    amount = Decimal(decision.amount)
    totals = {
        node.bounds for node, label in labels
        if (label.startswith(("实付", "应付")) or node.bounds[1] <= position[1] < node.bounds[3])
        and any(Decimal(value) == amount for value in
                re.findall(r"(?:实付|应付|¥)\s*¥?(\d+(?:\.\d{1,2})?)(?![.\d])", label))
    }
    if not totals:
        return ""
    anchors.update(totals)
    anchors.update(node.bounds for node, label in labels if label == _compact_text(decision.button.text))
    with Image.open(BytesIO(observation.screenshot)) as image:
        width, height = image.size
        if (image.size != (observation.width, observation.height)
                or any(not (0 <= left < right <= width and 0 <= top < bottom <= height)
                       for left, top, right, bottom in anchors)):
            return ""
        rgb = image.convert("RGB")
        content = [hashlib.sha256(rgb.crop(bounds).tobytes()).hexdigest() for bounds in sorted(anchors)]
    # Keep selected delivery/promotion controls and all text/bounds in the form.
    # A known countdown may change while the requester replies.
    return digest([observation.width, observation.height, position, content, [
        (node.package, node.class_name, node.bounds, node.clickable, node.enabled, node.checked, node.selected,
         "" if _COUNTDOWN_LABEL.fullmatch(node.label) else _compact_text(node.label))
        for node in nodes
    ]])
def _checkout_text(value):
    return "".join(unicodedata.normalize("NFKC", value).casefold().split())


def _item_bounds(labels, item):
    """Bind a separate quantity badge only when the item and count are unambiguous."""
    detail = _QUANTITY.sub(r"×\1", _checkout_text(item))
    quantity = _QUANTITY.search(detail)
    if not quantity:
        return {node.bounds for node, label in labels if detail and detail in label}
    product_with_count = re.compile(re.escape(detail) + r"(?!\d)")
    combined = {node.bounds for node, label in labels if product_with_count.search(_QUANTITY.sub(r"×\1", label))}
    if combined:
        return combined
    name = detail[:quantity.start()]
    if _QUANTITY.search(name):
        return set()
    products = [node for node, label in labels if name and label == name]
    counts = [(node, match.group(1)) for node, label in labels if (match := _QUANTITY.fullmatch(label))]
    if len(products) != 1 or len(counts) != 1 or counts[0][1] != quantity.group(1):
        return set()
    return {products[0].bounds, counts[0][0].bounds}


def checkout_semantic_proof(observation, decision, position, *, status_bar_height=None):
    """Fingerprint readable checkout details, control states and the matching image regions."""
    if observation.ui_dump_degraded:
        return None
    package = payment_package(observation, position, decision.button.text)
    if not package:
        return None

    top = status_bar_height if status_bar_height is not None else observation.height // 36
    nodes = [node for node in observation.elements if node.bounds[1] >= top]
    labels = [(node, _checkout_text(node.label)) for node in nodes if node.package == package and node.label]
    x, y = position
    buttons = {node.bounds for node, label in labels if label == _checkout_text(decision.button.text)
               and node.enabled and node.bounds[0] <= x < node.bounds[2] and node.bounds[1] <= y < node.bounds[3]}
    if len(buttons) != 1:
        return None
    address = decision.address_hint.split(" · ", 1)[-1].removeprefix("配送到").strip()
    options = [option.strip() for option in re.split(r"[，,、；;·]", decision.options) if option.strip()]
    products = _item_bounds(labels, decision.item)
    if not products or not options:
        return None
    anchors = buttons | products
    for field in (decision.merchant, address, *options):
        detail = _checkout_text(field)
        matches = {node.bounds for node, label in labels if detail and detail in _QUANTITY.sub(r"×\1", label)}
        if not matches:
            return None
        anchors.update(matches)
    amount = Decimal(decision.amount)
    totals = {node.bounds for node, label in labels
              if (_TOTAL_LABEL.match(label) or node.bounds[1] <= y < node.bounds[3])
              and any(Decimal(value) == amount for value in _CURRENCY_VALUE.findall(label))}
    if not totals:
        return None
    anchors.update(totals)
    with Image.open(BytesIO(observation.screenshot)) as image:
        width, height = image.size
        if (image.size != (observation.width, observation.height)
                or any(not (0 <= left < right <= width and top <= start < bottom <= height)
                       for left, start, right, bottom in anchors)):
            return None
        rgb = image.convert("RGB")
        pixels = [hashlib.sha256(rgb.crop(bounds).tobytes()).hexdigest() for bounds in sorted(anchors)]
    return digest([width, height, position, package, sorted(anchors), pixels, [
        (node.package, node.class_name, node.bounds, node.clickable, node.enabled, node.checked, node.selected,
         "" if node.package == package and _COUNTDOWN_LABEL.fullmatch(_checkout_text(node.label))
         else _checkout_text(node.label))
        for node in nodes
    ]])


def checkout_status_bar(client, observation):
    height = client.status_bar_height(observation.width, observation.height)
    return height if type(height) is int and 0 < height <= observation.height // 8 else None


def checkout_mismatch(observation, client, checkout, decision):
    """Return the failed check without exposing any personal order details."""
    x, y = checkout["position"]
    if not observation.screenshot or not (0 <= x < observation.width and 0 <= y < observation.height):
        return "button_unavailable"
    top = checkout.get("status_bar_height")
    proof = checkout.get("semantic_proof")
    reason = None
    try:
        if top is not None and checkout_status_bar(client, observation) != top:
            return "status_bar_changed"
        if proof and not observation.ui_dump_degraded:
            if decision is None:
                return "order_unreadable"
            current = checkout_semantic_proof(observation, decision, checkout["position"], status_bar_height=top)
            if current != proof:
                reason = "order_details_changed" if current else "order_unreadable"
        elif checkout["frame"] != checkout_frame(observation, form=checkout.get("form_frame") is True,
                                                 status_bar_height=top):
            reason = "frame_changed"
        package = checkout.get("payment_package")
        if package and client.foreground_package() != package:
            return "foreground_changed"
    except AdbError:
        return "foreground_unavailable"
    except (OSError, ValueError):
        return "order_unreadable"
    return reason


def checkout_matches(observation, client, checkout, decision):
    return checkout_mismatch(observation, client, checkout, decision) is None


def recheck_checkout(observation, session, checkout, decision):
    """An unstable capture gets one more read, always against the original approval."""
    reason = checkout_mismatch(observation, session.client, checkout, decision)
    if reason not in {"frame_changed", "order_unreadable"}:
        return observation, reason
    if observation.stable and not observation.ui_dump_degraded:
        return observation, reason
    try:
        fresh = session.observe(observation.step, read_only=True)
    except AdbError:
        return observation, "order_unreadable"
    return fresh, checkout_mismatch(fresh, session.client, checkout, decision)


def checkout_pause_notice(reason):
    message = {
        "approval_expired": "这次订单确认已过期",
        "device_or_permission_changed": "手机或操作权限发生了变化",
        "button_unavailable": "我没能在原位置核实付款按钮",
        "status_bar_changed": "手机显示区域变了，我没法核实原来的付款位置",
        "foreground_changed": "手机已切到其他应用",
        "foreground_unavailable": "我没能确认手机当前打开的应用",
        "order_unreadable": "我没能读全当前的订单明细",
        "order_details_changed": "当前订单明细或选项和确认时对不上",
        "frame_changed": "结账画面和确认时有变化，我没法核实是不是同一单",
    }.get(reason, "我没能核实当前订单")
    return message + "，还没点击支付。请打开原订单的结账页，回复「继续」，我会重新核对并发给你确认。"


def checkout_frame(observation, *, form=False, status_bar_height=None):
    """Bind approval to the pixels beneath the system bar and any recognized banner."""
    with Image.open(BytesIO(observation.screenshot)) as image:
        width, height = image.size
        top = height // 36
        if status_bar_height is not None and image.size == (observation.width, observation.height):
            top = status_bar_height
        if form:
            nodes = [node for node in observation.elements if node.package == MEITUAN_PACKAGE]
            tabs = [node for node in nodes if node.label in ("外卖配送", "到店自取")]
            if {node.label for node in tabs} == {"外卖配送", "到店自取"}:
                tab_top = min(node.bounds[1] for node in tabs)
                tab_bottom = max(node.bounds[3] for node in tabs)
                if any(PAY_LABEL.search(node.label) and node.bounds[1] >= tab_bottom for node in nodes):
                    # The full-width delivery tabs start the checkout sheet. Its
                    # rotating promotional banner lives outside that container.
                    top = max((node.bounds[1] for node in nodes
                               if node.class_name == "android.widget.FrameLayout"
                               and node.bounds[0] == 0 and node.bounds[2] == width
                               and top < node.bounds[1] <= tab_top <= tab_bottom <= node.bounds[3]),
                              default=top)
        content = image.crop((0, top, width, height)).convert("RGB")
        geometry = f"{width}x{height}:{top}:".encode("ascii") if form else b""
        return hashlib.sha256(geometry + content.tobytes()).hexdigest()


def checkout_screenshot(png):
    """Prepare the exact observed checkout screen for the private image sender."""
    with Image.open(BytesIO(png)) as image:
        if image.format != "PNG":
            raise ValueError("checkout screenshot must come from the ADB PNG capture")
        width, height = image.size
        if (len(png) <= MAX_IMAGE_BYTES and max(width, height) <= 8192
                and width * height <= MAX_IMAGE_PIXELS):
            content, mime_type = png, "image/png"
        else:
            resized = image.convert("RGB")
            resized.thumbnail((2560, 2560), Image.Resampling.LANCZOS)
            width, height = resized.size
            buffer = BytesIO()
            resized.save(buffer, "JPEG", quality=90, subsampling=0)
            content, mime_type = buffer.getvalue(), "image/jpeg"
    descriptor = ImageDescriptor(0, mime_type, width, height, len(content),
                                 hashlib.sha256(content).hexdigest())
    return CapturedImage(descriptor, content)
