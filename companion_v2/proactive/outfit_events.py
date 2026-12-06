"""A fresh, role-owned daily outfit photo can back a private life share."""

import base64
from datetime import datetime, timedelta
import hashlib
import io

from companion_v2.conversation.media.models import ImageDescriptor, MAX_IMAGE_BYTES, PromptImage
from companion_v2.execution.models import TaskError, digest, encode, require, stamp
from companion_v2.foundation.refs import SourceRef, VersionRef
from companion_v2.references.daily_outfit import load_daily_outfit_record
from companion_v2.relationships.private_access import REVOCABLE_ABSENCE_CODES
from companion_v2.sources.models import SourceRecord

from .contact_models import ContactIntent
from .models import EvidenceSnapshot, Opportunity, Thought, ThoughtKind


OUTFIT_SOURCE_OWNER = "proactive.daily_outfit"


class OutfitContactEvents:
    def __init__(self, contacts, photos):
        self.contacts, self.photos = contacts, photos
        self.runtime = contacts.runtime

    @staticmethod
    def _reference(context, photo):
        identifier = "outfit-source-" + digest([context.key, photo["image_id"], photo["content_hash"]])
        return SourceRef(identifier, OUTFIT_SOURCE_OWNER, context.scope, VersionRef(identifier, 1),
                         datetime.fromisoformat(photo["created_at"]))

    @staticmethod
    def _care(photo):
        raw = photo.get("cross_modal_care")
        if not isinstance(raw, dict):
            return None
        hint = raw.get("hint") if isinstance(raw.get("hint"), str) else ""
        voice_cue = raw.get("voice_cue") if isinstance(raw.get("voice_cue"), str) else ""
        reasons = [item for item in (raw.get("reasons") or ()) if isinstance(item, str) and item.strip()]
        if not (hint.strip() or voice_cue.strip()):
            return None
        return {"hint": hint.strip()[:240], "voice_cue": voice_cue.strip()[:120], "reasons": reasons[:8]}

    @classmethod
    def _marker(cls, photo, expires):
        marker = {"image_id": photo["image_id"], "content_hash": photo["content_hash"],
                  "purpose": "life", "expires_at": stamp(expires)}
        care = cls._care(photo)
        if care is not None and care["voice_cue"]:
            marker["voice_cue"] = care["voice_cue"]
        return marker

    def select(self, context, preferences, at):
        if preferences.reason("life") or not self.contacts.delivery.sender.supports_images:
            return None, False
        try:
            photo = self.photos.share_photo(context, at)
        except TaskError as error:
            if error.code in REVOCABLE_ABSENCE_CODES | {"daily_outfit_disabled", "daily_outfit_unavailable"}:
                return None, False
            raise
        if photo is None:
            return None, False
        ref = self._reference(context, photo)
        expires = ref.issued_at + timedelta(seconds=preferences.values["event_max_age_seconds"])
        if not ref.issued_at <= at < expires:
            return None, False
        opportunity = Opportunity("outfit-" + digest([context.key, photo["local_date"]]),
                                  context.scope, ref.issued_at, expires)
        task_id = self.contacts.task_id(context, opportunity)
        if (self.runtime.read_one("SELECT 1 FROM execution_tasks WHERE task_id=?", (task_id,))
                or self.runtime.read_one("SELECT 1 FROM proactive_contacts WHERE task_id=?", (task_id,))):
            return None, False
        marker = self._marker(photo, expires)
        care = self._care(photo)
        source_doc = {"kind": "当天生成的角色穿搭图", "local_date": photo["local_date"],
                      "weather": photo.get("weather"), "planned_activities": photo.get("activities", [])}
        if care is not None:
            if care["hint"]:
                source_doc["care_hint"] = care["hint"]
            if care["reasons"]:
                source_doc["care_reasons"] = care["reasons"]
        payload = encode(source_doc)
        require(self.contacts.sources.publish(SourceRecord(
            ref, context.audience, digest(payload), payload), observed_at=at))
        summary = (
            "角色今天的穿搭图已生成。适合时顺手分享一个搭配灵感或小感受，用随口说话的语气，不必强行以「刚」起头或追问。"
            "画面是角色的创作。行程只是安排，避免把它说成已经发生的经历。"
        )
        if care is not None and care["hint"]:
            summary += "结合天气或作息素材，如有需要可顺带一句自然不过度的关怀叮嘱。"
        thought = Thought(opportunity.opportunity_id, opportunity, ThoughtKind.CONVERSATION,
            summary, EvidenceSnapshot(context.scope, at, (ref,)), 1.0)
        return (opportunity, (ContactIntent("life", thought),), marker), False

    def validate(self, context, marker, at):
        photo = self.photos.share_photo(context, at)
        if photo is None:
            raise TaskError("contact_outfit_unavailable", "the original outfit photo is unavailable")
        preferences = require(self.contacts.preferences.read(context, observed_at=at))
        created = datetime.fromisoformat(photo["created_at"])
        expires = created + timedelta(seconds=preferences.values["event_max_age_seconds"])
        if marker != self._marker(photo, expires) or not created <= at < expires:
            raise TaskError("contact_outfit_changed", "the original outfit share changed or expired")
        preferences.require_contact("life")
        return photo

    @staticmethod
    def _fit_outfit_image_budget(original: dict) -> tuple[bytes, str, int, int, str]:
        """Ensure outfit photo bytes fit within ``MAX_IMAGE_BYTES`` (5 MiB) for proactive sharing."""
        content = original["content"]
        mime_type = original["mime_type"]
        width = original["width"]
        height = original["height"]
        content_hash = original["content_hash"]
        if len(content) <= MAX_IMAGE_BYTES:
            return content, mime_type, width, height, content_hash
        try:
            from PIL import Image
        except ImportError:
            raise TaskError("contact_outfit_oversized", "outfit image exceeds proactive share byte limit") from None
        with Image.open(io.BytesIO(content)) as img:
            img.load()
            has_alpha = "A" in img.getbands() or "transparency" in img.info
            candidates: list[tuple[bytes, str]] = []
            for quality in (92, 85, 78):
                try:
                    buf = io.BytesIO()
                    img.convert("RGBA" if has_alpha else "RGB").save(buf, format="WEBP", quality=quality, method=4)
                    data = buf.getvalue()
                    if len(data) <= MAX_IMAGE_BYTES:
                        candidates.append((data, "image/webp"))
                        break
                except Exception:
                    break
            if not candidates:
                rgb = img.convert("RGB")
                for quality in (92, 85, 78, 70):
                    buf = io.BytesIO()
                    rgb.save(buf, format="JPEG", quality=quality, optimize=True)
                    data = buf.getvalue()
                    if len(data) <= MAX_IMAGE_BYTES:
                        candidates.append((data, "image/jpeg"))
                        break
            if not candidates:
                # Last resort: downscale cleanly while preserving aspect ratio.
                scaled = img.convert("RGB")
                for max_edge in (2048, 1600, 1280):
                    copy_img = scaled.copy()
                    copy_img.thumbnail((max_edge, max_edge), Image.Resampling.LANCZOS)
                    buf = io.BytesIO()
                    copy_img.save(buf, format="JPEG", quality=85, optimize=True)
                    data = buf.getvalue()
                    if len(data) <= MAX_IMAGE_BYTES:
                        return (
                            data,
                            "image/jpeg",
                            copy_img.width,
                            copy_img.height,
                            hashlib.sha256(data).hexdigest(),
                        )
                raise TaskError("contact_outfit_oversized", "outfit image exceeds proactive share byte limit")
            encoded, encoded_mime = candidates[0]
            return encoded, encoded_mime, img.width, img.height, hashlib.sha256(encoded).hexdigest()

    def image(self, context, marker, at):
        photo = self.validate(context, marker, at)
        original = load_daily_outfit_record(self.runtime, self.photos.app.references.owner(context), photo["image_id"])
        if original is None or original["content_hash"] != marker["content_hash"]:
            raise TaskError("contact_outfit_unavailable", "the original outfit bytes are unavailable")
        content, mime_type, width, height, content_hash = self._fit_outfit_image_budget(original)
        parent = self._reference(context, photo)
        identifier = parent.source_id + "-image"
        source = SourceRef(identifier, "conversation.image", context.scope, VersionRef(identifier, 1),
                           parent.issued_at)
        descriptor = ImageDescriptor(0, mime_type, width, height, len(content), content_hash)
        return PromptImage(source, parent, descriptor, base64.b64encode(content).decode("ascii"))
