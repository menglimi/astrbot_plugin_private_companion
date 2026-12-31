"""AstrBot-native delivery for non-OneBot platforms such as QQ Official.

The platform adapter, not this plugin, owns the transport payload.  This
sender serializes the already-sealed V2 component plan into AstrBot's
``MessageChain`` and delegates the actual send to
``Platform.send_by_session``.  That keeps QQ Official login, markdown,
C2C/group openids and media upload rules inside AstrBot.
"""

import asyncio
from datetime import datetime, timezone
import logging
from time import perf_counter
from uuid import uuid4

from astrbot.core.message.components import At, Face, Image, Plain, Record
from astrbot.core.message.message_event_result import MessageChain
from astrbot.core.platform.message_session import MessageSession
from astrbot.core.platform.message_type import MessageType

from companion_v2.conversation.delivery import DeliveryReceipt, LocalSender
from companion_v2.delivery.components import build_component_plan
from companion_v2.delivery.media import ImageDeliveryEnvelope, payload_hash
from companion_v2.delivery.models import DeliveryEnvelope
from companion_v2.execution.models import TaskError, digest, require
from companion_v2.foundation.outcome import Outcome
from companion_v2.foundation.refs import ScopeKind

from .discord_private import DiscordNotSent, send_private_chain


logger = logging.getLogger(__name__)


def _telegram_refusal(error, chain):
    """Name a refusal that proves nothing was sent, or ``None`` when unsure."""
    # AstrBot reports no progress between Bot API calls. Earlier components or
    # text chunks may already be visible when a later call is refused.
    from astrbot.core.platform.sources.telegram.tg_event import TelegramPlatformEvent
    from telegram.error import BadRequest, Forbidden, InvalidToken, RetryAfter

    if len(chain.chain) != 1:
        return None
    component = chain.chain[0]
    if isinstance(component, Plain) and len(component.text) > TelegramPlatformEvent.MAX_MESSAGE_LENGTH:
        return None
    if isinstance(error, Forbidden):
        return "telegram_bot_blocked" if "bot was blocked" in error.message.lower() else "telegram_forbidden"
    if isinstance(error, BadRequest):
        return "telegram_chat_not_found" if error.message.lower() == "chat not found" else "telegram_bad_request"
    if isinstance(error, InvalidToken):
        return "telegram_invalid_token"
    if isinstance(error, RetryAfter):
        return "telegram_rate_limited"
    return None


class AstrBotPlatformSender:
    """Send through AstrBot's public session transport for one admitted route."""

    supports_images = True

    def __init__(self, bridge, *, binding, version, reverse_api_type, authorize, now=None, voice=None,
                 voice_delivery=None, reaction_image_format=None):
        # version/reverse_api_type are accepted for the common sender factory.
        del version, reverse_api_type, reaction_image_format
        if not callable(authorize):
            raise ValueError("platform delivery requires a current authorization callback")
        self.bridge, self.binding = bridge, binding
        self.authorize = authorize
        self.now = now or (lambda: datetime.now(timezone.utc))
        self.voice, self.voice_delivery = voice, voice_delivery

    def local_sender(self):
        return LocalSender(self.binding, self.send, supports_images=self.supports_images, supports_poke=False)

    def _receipt(self, envelope, status, platform_ref=None, failure_code=None):
        return DeliveryReceipt(
            envelope.part_id, envelope.operation_id, envelope.context.key,
            envelope.payload_hash, self.binding, status,
            "astrbot-session-ack-" + uuid4().hex, platform_ref,
            self.now() if status == "delivered" else None, failure_code,
        )

    def _session(self, scope, *, platform_name=""):
        norm_name = str(platform_name or "").strip().casefold()
        kind = MessageType.GROUP_MESSAGE if scope.kind is ScopeKind.GROUP else MessageType.FRIEND_MESSAGE
        session_id = (scope.session_id if scope.kind is ScopeKind.GROUP or norm_name in {"wechat_native", "discord", "webchat"}
                      else scope.native_scope_id)
        return MessageSession(scope.platform, kind, session_id)

    @staticmethod
    def _chain(component_plan, *, platform_name=""):
        norm_name = str(platform_name or "").strip().casefold()
        chain = []
        for component in component_plan.components:
            if component.kind == "text":
                chain.append(Plain(text=component.value))
            elif component.kind == "image":
                chain.append(Image.fromBase64(component.value.data_base64))
            elif component.kind == "voice":
                value = component.value
                data = value.get("data") if isinstance(value, dict) else None
                file_value = data.get("file") if isinstance(data, dict) else None
                if not isinstance(file_value, str) or not file_value.strip():
                    raise ValueError("voice component has no native file")
                if norm_name == "telegram":
                    from .telegram_wire import TelegramVoice
                    chain.append(TelegramVoice(file=file_value))
                else:
                    chain.append(Record(file=file_value))
            elif component.kind == "at":
                chain.append(At(qq=str(component.value)))
            elif component.kind == "face":
                chain.append(Plain(text=f"[QQ表情 {component.value}]")
                             if norm_name not in ("aiocqhttp", "qq_official", "qq_official_webhook", "lark", "weixin_oc", "discord")
                             else Face(id=int(component.value)))
            else:
                raise ValueError("component kind is unsupported by the AstrBot session transport")
        return MessageChain(chain=chain)

    async def _render_voice(self, envelope, scope, context):
        if self.voice is None or not envelope.text:
            return None, None, "not_applicable"
        if envelope.voice is not None:
            plan = {
                "speech": envelope.voice.speech,
                "provider_id": envelope.voice.provider_id,
                "timeout_seconds": envelope.voice.timeout_seconds,
                "position": envelope.voice.position,
                "delivery_mode": envelope.voice.delivery_mode,
            }
            try:
                segment = await self.voice(
                    context, plan["speech"], provider_id=plan["provider_id"],
                    timeout_seconds=plan["timeout_seconds"])
            except Exception:
                return None, None, "failed"
            return plan, segment, "ready" if segment is not None else "failed"
        if self.voice_delivery is None:
            plan = {
                "speech": envelope.text,
                "provider_id": "",
                "timeout_seconds": 30,
                "position": "after_media",
                "delivery_mode": "voice_only" if envelope.voice_required else "voice_and_text",
            }
            try:
                segment = await self.voice(context, envelope.text)
            except Exception:
                return plan, None, "failed"
            return plan, segment, "ready" if segment is not None else "failed"
        plan = self.voice_delivery.claim(envelope)
        if plan is None:
            return None, None, "cooldown"
        try:
            segment = await self.voice(
                context, plan["speech"], provider_id=plan["provider_id"],
                timeout_seconds=plan["timeout_seconds"])
        except Exception:
            return plan, None, "failed"
        return plan, segment, "ready" if segment is not None else "failed"

    async def send(self, envelope):
        started = perf_counter()
        stage = "envelope_validation"
        voice_plan = None

        def not_sent(reason):
            logger.warning("V2 platform delivery not sent part=%s stage=%s reason=%s elapsed_ms=%d",
                           getattr(envelope, "part_id", "unknown"), stage, reason,
                           round((perf_counter() - started) * 1000))
            if voice_plan is not None and envelope.voice is None and self.voice_delivery is not None:
                self.voice_delivery.release(voice_plan, envelope.part_id)
            return self._receipt(envelope, "not_sent", failure_code=reason)

        try:
            context, scope = envelope.context, envelope.context.scope
            principal = context.actor.principal
            if type(envelope) not in (DeliveryEnvelope, ImageDeliveryEnvelope):
                return not_sent("unsupported_envelope_type")
            images = envelope.images if isinstance(envelope, ImageDeliveryEnvelope) else ()
            image_position = envelope.image_position if isinstance(envelope, ImageDeliveryEnvelope) else "after_text"
            if images:
                envelope.__post_init__()
            has_message_content = bool(envelope.text.strip()) or bool(images)
            if (envelope.sender != self.binding
                    or payload_hash(envelope.text, images, image_position=image_position) != envelope.payload_hash
                    or (not has_message_content and envelope.poke is None)
                    or (not envelope.text.strip() and envelope.text != "" and not images)
                    or len(envelope.text) > 65536
                    or principal.host_id != self.bridge.host_id
                    or principal.installation_id != scope.installation_id
                    or principal.platform != scope.platform
                    or principal.bot_id != scope.bot_id
                    or principal.account_id != scope.account_id):
                return not_sent("envelope_binding_mismatch")
            if envelope.poke is not None:
                # QQ Official has no OneBot poke action. Text/images remain valid;
                # the best-effort poke is omitted rather than failing the reply.
                logger.info("V2 platform delivery omitted unsupported poke part=%s", envelope.part_id)
            stage = "route_authorization"
            authorization = self.authorize()
            if isinstance(authorization, Outcome):
                require(authorization)
            route_bridge = (getattr(self.bridge, "groups", self.bridge)
                            if scope.kind is ScopeKind.GROUP else self.bridge)
            lease = route_bridge.connections.acquire(route_bridge.account(scope))
            await route_bridge.verify_role(scope, context.role_binding)
            platform = route_bridge.connections.assert_current(lease).platform
            route_bridge.client(scope)
            if not callable(getattr(platform, "send_by_session", None)):
                return not_sent("platform_session_transport_unavailable")

            norm_platform_name = str(getattr(platform.meta(), "name", "") or "").strip().casefold()
            session = self._session(scope, platform_name=norm_platform_name)
            stage = "voice_render"
            voice_plan, voice_segment, render_state = await self._render_voice(envelope, scope, context)
            if voice_plan is not None and voice_segment is None:
                if envelope.voice_required:
                    return not_sent("required_voice_unavailable")
                if self.voice_delivery is not None and envelope.voice is None:
                    self.voice_delivery.release(voice_plan, envelope.part_id)
                voice_plan = None
            stage = "message_preparation"
            component_plan = (build_component_plan(
                envelope.text,
                images,
                voice_segment,
                position=voice_plan["position"] if voice_plan is not None else "after_media",
                image_position=image_position,
                voice_only=(voice_plan is not None and voice_plan["delivery_mode"] == "voice_only"),
                speech=voice_plan["speech"] if voice_plan is not None else None,
                order=envelope.plan.order if envelope.plan is not None else (),
                mentions=envelope.plan.mentions if envelope.plan is not None else (),
                faces=envelope.plan.faces if envelope.plan is not None else (),
            ) if has_message_content else None)
            if voice_plan is not None and component_plan is not None and not component_plan.voice_included:
                if envelope.voice_required:
                    return not_sent("required_voice_unavailable")
                if self.voice_delivery is not None and envelope.voice is None:
                    self.voice_delivery.release(voice_plan, envelope.part_id)
                voice_plan = None
            if self.voice_delivery is not None and envelope.voice is None:
                self.voice_delivery.record(
                    envelope.part_id, render_state,
                    component_plan.kinds if component_plan is not None else (),
                    component_plan.text_hidden if component_plan is not None else False)
            if not has_message_content:
                return not_sent("empty_message")
            chain = self._chain(component_plan, platform_name=norm_platform_name)

            # Re-read the live route and authorization immediately before the
            # platform-owned side effect. This mirrors the OneBot dispatch fence.
            stage = "final_dispatch_check"
            authorization = self.authorize()
            if isinstance(authorization, Outcome):
                require(authorization)
            await route_bridge.verify_role(scope, context.role_binding)
            route_bridge.client(scope)
            if envelope.before_dispatch is None:
                return not_sent("dispatch_fence_missing")
            discord_ids = ()
            discord = norm_platform_name == "discord"
            dispatched = False
            if not discord:
                envelope.before_dispatch()
            platform = route_bridge.connections.assert_current(lease).platform
            stage = "platform_send"
            try:
                if discord:
                    async def before_send():
                        nonlocal dispatched
                        current = self.authorize()
                        if isinstance(current, Outcome):
                            require(current)
                        route_bridge.client(scope)
                        route_bridge.connections.assert_current(lease)
                        if not dispatched:
                            envelope.before_dispatch()
                            dispatched = True

                    discord_ids = await send_private_chain(platform, scope, chain, before_send=before_send)
                else:
                    await platform.send_by_session(session, chain)
            except DiscordNotSent as error:
                return not_sent(error.code)
            except Exception as error:
                if discord and not dispatched:
                    return not_sent(error.code if isinstance(error, TaskError) else "discord_preparation_failed")
                if norm_platform_name == "vocechat" and len(chain.chain) == 1:
                    from aiohttp import ClientResponseError
                    # A previous component may already have been delivered in a longer chain.
                    if isinstance(error, ClientResponseError) and error.status in (400, 401, 403, 404, 413, 429):
                        return not_sent("vocechat_rejected")
                try:
                    reason = _telegram_refusal(error, chain) if norm_platform_name == "telegram" else None
                except Exception:  # noqa: BLE001 - dispatch already started
                    reason = None
                if reason:
                    return not_sent(reason)
                logger.warning("V2 platform delivery outcome unknown part=%s error_type=%s",
                               envelope.part_id, type(error).__name__)
                return self._receipt(envelope, "unknown")
            if discord_ids:
                platform_ref = "discord-message:" + digest([scope.platform, scope.session_id, discord_ids])
            else:
                platform_ref = "astrbot-session:" + digest([
                    scope.platform, scope.account_id, scope.session_id, envelope.part_id,
                ])
            if self.voice_delivery is not None and envelope.voice is None and voice_plan is not None:
                self.voice_delivery.record(
                    envelope.part_id, "ready", component_plan.kinds, component_plan.text_hidden)
            return self._receipt(envelope, "delivered", platform_ref)
        except asyncio.CancelledError:
            raise
        except TaskError as error:
            return not_sent(error.code)
        except Exception:
            return not_sent("platform_delivery_failed")
