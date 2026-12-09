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
MEITUAN_PACKAGE = "com.sankuai.meituan"
MEITUAN_EXPRESS_PAYMENT = "极速支付"
MEITUAN_CUTLERY_SUBMIT = "确认并提交订单"
MEITUAN_PAID_LABELS = {"支付成功", "付款成功", "订单已支付", "等待商家接单", "商家已接单"}
PAYMENT_LABELS = MEITUAN_PAID_LABELS - {"等待商家接单", "商家已接单"}
_COUNTDOWN_LABEL = re.compile(r"(?:剩余|倒计时)(?:\d{1,2}(?::\d{2}){1,2}|\d{1,2}分\d{1,2}秒)")
_QUANTITY = re.compile(r"\s*[×xX*]\s*(\d+)$")
_TOTAL_LABEL = re.compile(r"(?:实付|应付|合计|总计)(?:金额)?")
_CURRENCY_VALUE = re.compile(r"(?:¥|实付|应付|合计|总计)(?:金额)?[:：]?¥?(\d+(?:\.\d{1,2})?)(?![.\d])")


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
            if name == "amount" and type(field) in (int, float):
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


def payment_result(observation, package):
    if not package:
        return None
    labels = {node.label for node in observation.elements if node.package == package}
    if labels & {"全部订单", "我的订单"}:
        return None
    paid = sorted(labels & PAYMENT_LABELS)
    if paid:
        return paid[0]
    if package == MEITUAN_PACKAGE:
        return next((label for label in ("商家已接单", "等待商家接单") if label in labels), None)
    return None


def _checkout_text(value):
    return "".join(unicodedata.normalize("NFKC", value).casefold().split())


def payment_package(observation, position, button_label):
    x, y = position
    label = _checkout_text(button_label)
    packages = {
        node.package for node in observation.elements
        if node.package and _checkout_text(node.label) == label
        and node.enabled
        and node.bounds[0] <= x < node.bounds[2]
        and node.bounds[1] <= y < node.bounds[3]
    }
    return next(iter(packages)) if len(packages) == 1 else None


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
    item = _QUANTITY.sub(r"×\1", decision.item)
    options = [option.strip() for option in re.split(r"[，,、；;·]", decision.options) if option.strip()]
    anchors = set(buttons)
    for field in (decision.merchant, item, address, *options):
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


def checkout_matches(observation, client, checkout, decision):
    """Recheck an approved target against the evidence collected at checkout."""
    top = checkout.get("status_bar_height")
    if top is not None and checkout_status_bar(client, observation) != top:
        return False
    proof = checkout.get("semantic_proof")
    try:
        if proof and not observation.ui_dump_degraded:
            current = checkout_semantic_proof(observation, decision, checkout["position"], status_bar_height=top)
            if current != proof:
                return False
        elif checkout["frame"] != checkout_frame(observation, form=checkout.get("form_frame") is True,
                                                 status_bar_height=top):
            return False
        package = checkout.get("payment_package")
        return not package or client.foreground_package() == package
    except (AdbError, OSError, ValueError):
        return False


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
