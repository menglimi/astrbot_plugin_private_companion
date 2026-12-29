"""One explicit composition root for governed conversations and private domains.

The host supplies authenticated input, model/tool/sender ports and V2 storage.
All ports must be trusted cooperative async implementations. No AstrBot import,
production entry point or data discovery lives here. Explicit domain schedules
share the host wake loop and lifecycle.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from logging import getLogger
from pathlib import Path
from time import monotonic
import json
import threading
import traceback

from companion_v2.agenda.background import AgendaBackground, AgendaDispatchPolicy, OWNER as AGENDA_OWNER
from companion_v2.agenda.service import AgendaService
from companion_v2.agenda.calendar import CalendarService
from companion_v2.agenda.planning import CalendarPlanning
from companion_v2.role_work.soul_profile import (
    PersonaSoulProfileStore,
    SoulConfigurationOwner,
    soul_configuration_fields,
)
from companion_v2.role_work.state.configuration import (
    StateConfigurationOwner, configuration_fields as state_configuration_fields, migrate_presence_to_role,
)
from companion_v2.role_work.state.service import RoleStateService
from companion_v2.role_work.state.maintenance import StateMaintenance
from companion_v2.capabilities.ownership import DEFAULT_MEMORY_OWNER
from companion_v2.capabilities.memory_push import DEFAULT_MEMORY_PUSH
from companion_v2.capabilities.read_providers import ReadProviderRegistry
from companion_v2.conversation.growth_context import ConversationRoleGrowthContext
from companion_v2.conversation.self_review_context import ConversationSelfReviewContext, SELF_REVIEW_INSTRUCTION
from companion_v2.conversation.style_context import ConversationExpressionStyleContext, EXPRESSION_STYLE_INSTRUCTION
from companion_v2.conversation.open_items_context import OpenItemsReader
from companion_v2.configuration.models import ConfigurationError
from companion_v2.storage.image_migration import migrate_image_payloads_in_background
from companion_v2.storage.runtime import StorageReaderBusyError
from companion_v2.configuration.service import ConfigurationService
from companion_v2.conversation.delivery import LocalConversationDelivery
from companion_v2.conversation.pokes import PokeReplyModel
from companion_v2.conversation.flow import ConversationFlow, ConversationPolicy
from companion_v2.conversation.generation import LocalReplyGenerator, single_part
from companion_v2.conversation.voice_reply import VoiceReplyPolicy
from companion_v2.conversation.segmentation import SegmentationPolicy
from companion_v2.conversation.reply_settings import ReplyConfigurationOwner, ReplySettings, configuration_fields as reply_configuration_fields
from companion_v2.conversation import busy_gate
from companion_v2.conversation.busy_gate import (BusyGateConfigurationOwner,
    configuration_fields as busy_gate_configuration_fields)
from companion_v2.conversation.participation import (GroupParticipationConfigurationOwner,
    configuration_fields as group_participation_configuration_fields)
from companion_v2.conversation.perception_settings import (PerceptionConfigurationOwner, PerceptionSettings,
    configuration_fields as perception_configuration_fields)
from companion_v2.conversation.media.quota import (ImageQuotaConfigurationOwner,
    configuration_fields as image_quota_configuration_fields)
from companion_v2.conversation.media.output_settings import (ImageOutputConfigurationOwner,
    configuration_fields as image_output_configuration_fields)
from companion_v2.conversation.media.review import (ImageReviewConfigurationOwner, GroupImageReview,
    configuration_fields as image_review_configuration_fields)
from companion_v2.conversation.media.review_service import GroupImageReviewService, image_review_profile
from companion_v2.conversation.media.image_narration import PrivateImageNarrationService
from companion_v2.conversation.media.video.narration import NativeVideoNarrationService
from companion_v2.conversation.media.context_caption import ContextImageCaptionService
from companion_v2.conversation.content.authoring_workflow import ContentAuthoringWorkflow
from companion_v2.conversation.media.fallback import ImageReviewFallback, OWNER as FALLBACK_OWNER
from companion_v2.conversation.messages import ConversationMessages, DELIVERY_KIND, REPLY_ACTION, REPLY_KIND
from companion_v2.conversation.tool_loop import LocalRoleTools
from companion_v2.diagnostics.service import DiagnosticService
from companion_v2.delivery.service import DeliveryOwner, DeliveryRequest, OutboundDelivery
from companion_v2.delivery.history import BackgroundHistory
from companion_v2.execution.models import Lane, SideEffect, SupervisorLimits, TaskDefinition, TaskError, TaskRegistration, require, stamp
from companion_v2.execution.runner import ExactTaskRunner
from companion_v2.execution.waiting import BackgroundTaskQueue
from companion_v2.execution.service import TaskSupervisor, outcome
from companion_v2.foundation.outcome import Outcome
from companion_v2.foundation.refs import ScopeKind, normalize_utc
from companion_v2.foundation.worker_reaping import is_supervisor_fencing_error, reap_done_workers
from companion_v2.conversation.reset import boundary as reset_boundary
from companion_v2.host.background import BackgroundCoordinator
from companion_v2.model_gateway.budget import BudgetLedger, configuration_fields as budget_configuration_fields
from companion_v2.model_gateway.routing import CONSUMER, ModelRouter
from companion_v2.model_gateway.service import LocalModelGateway
from companion_v2.role_work.ledger import PersistentRoleLifeLedger
from companion_v2.role_work.growth import PersistentRoleGrowthLedger, RoleGrowthContextReader
from companion_v2.role_work.growth.configuration import (GrowthConfigurationOwner,
    SkillConfigurationOwner, configuration_fields as growth_configuration_fields,
    skill_configuration_fields)
from companion_v2.role_profile.configuration import (RoleProfileConfigurationOwner,
    configuration_fields as role_profile_configuration_fields)
from companion_v2.relationships.profile import (RelationshipProfileConfigurationOwner,
    configuration_fields as relationship_profile_configuration_fields)
from companion_v2.role_work.growth.progress import GrowthProgressService
from companion_v2.role_work.night_burst import NightBurstCoalescer
from companion_v2.role_work.reading import RoleReadingService
from companion_v2.role_work.reader import RoleReader
from companion_v2.role_work.life.coordinator import RoleLifeCoordinator
from companion_v2.role_work.life.context import RoleLifeContextReader
from companion_v2.role_work.life.configuration import (
    LifeConfigurationOwner,
    configuration_fields as life_configuration_fields,
    migrate_life_timezone_to_role,
)
from companion_v2.role_work.timeline import RoleTimeline
from companion_v2.configuration.registry import FieldRegistry
from companion_v2.role_work.journal import (RoleActivityJournalMaterialProducer, RoleConversationJournalMaterialProducer, RoleJournalService,
                                            RoleTextArtifactJournalMaterialProducer)
from companion_v2.role_work.journal.writing import RoleJournalWriter
from companion_v2.role_work.journal.collection import JournalMaterialCollector
from companion_v2.role_work.journal.reading_materials import RoleReadingJournalMaterialProducer
from companion_v2.screen.repositories import ScreenRepository
from companion_v2.screen.journal_materials import ScreenJournalMaterialProducer
from companion_v2.screen.configuration import (ScreenConfigurationOwner, ScreenSettings,
    configuration_fields as screen_configuration_fields)
from companion_v2.screen.interpretation import ScreenInterpretationService
from companion_v2.screen.peek import ScreenPeekService
from companion_v2.device.action_service import KIND as PHONE_KIND, NOTICE_OWNER as PHONE_NOTICE_OWNER, PhoneActionService
from companion_v2.conversation.relay_settings import (RelayConfigurationOwner, RelaySettings,
    configuration_fields as relay_configuration_fields)
from companion_v2.conversation.recall_settings import (RecallConfigurationOwner, RecallSettings,
    configuration_fields as recall_configuration_fields)
from companion_v2.conversation.web_understanding import (WebUnderstandingConfigurationOwner,
    WebUnderstandingSettings, configuration_fields as web_configuration_fields)
from companion_v2.library.configuration import (LibraryConfigurationOwner, LibrarySettings,
    configuration_fields as library_configuration_fields)
from companion_v2.library.provider import (CATALOG_CAPABILITY as LIBRARY_CATALOG_CAPABILITY,
    READ_CAPABILITY as LIBRARY_READ_CAPABILITY, make_catalog_provider as make_library_catalog_provider,
    make_read_provider as make_library_read_provider)
from companion_v2.references.configuration import (ReferenceConfigurationOwner, ReferenceSettings,
    configuration_fields as reference_configuration_fields)
from companion_v2.references.daily_outfit import DailyOutfitPhotos
from companion_v2.references.service import ReferenceAssetService
from companion_v2.references.wardrobe import (WardrobeConfigurationOwner, WardrobeSettings,
    configuration_fields as wardrobe_configuration_fields)
from companion_v2.qzone.capability import EXTENSION as QZONE_EXTENSION
from companion_v2.qzone.configuration import (GROUP as QZONE_GROUP, QzoneConfigurationOwner, QzoneSettings,
    configuration_fields as qzone_configuration_fields)
from companion_v2.qzone.diagnostics import qzone_capability_probe
from companion_v2.qzone.life_images import QzoneLifeImageGenerator
from companion_v2.conversation.content.cover_generator import WorkCoverGenerator
from companion_v2.device.configuration import (PhoneConfigurationOwner, PhoneSettingsReader,
    configuration_fields as phone_configuration_fields)
from companion_v2.qzone.service import QzoneService
from companion_v2.system_prompts.configuration import (
    RoleSystemPromptConfigurationOwner, configuration_fields as system_prompt_configuration_fields)
from companion_v2.relationships.private_access import (PrivateAccessSettings,
    configuration_fields as private_access_configuration_fields)
from companion_v2.relationships.group_access import (GroupAccessConfigurationOwner, GroupAccessSettings,
    configuration_fields as group_access_configuration_fields)
from companion_v2.relationships.private_notice import PrivateAccessGate, PrivateRefusalNotice
from companion_v2.library.service import ReadingArchiveService
from companion_v2.role_work.journal.triggers import JournalTriggers
from companion_v2.role_work.journal.scheduling import JournalScheduleDriver
from companion_v2.memory.activity_receipts import RoleReceiptReader
from companion_v2.expression.style_evidence import ExpressionSampleCatalog
from companion_v2.expression.style_service import ExpressionStyleService
from companion_v2.expression.review import ExpressionDraftReview
from companion_v2.expression.style_management import ExpressionStyleManagement
from companion_v2.expression.configuration import (ExpressionConfigurationOwner,
    GroupExpressionConfigurationOwner, PrivateExpressionConfigurationOwner,
    configuration_fields as expression_configuration_fields,
    group_configuration_fields as expression_group_configuration_fields,
    private_configuration_fields as expression_private_configuration_fields)
from companion_v2.expression.reaction_configuration import (ReactionConfigurationOwner,
    configuration_fields as reaction_configuration_fields)
from companion_v2.knowledge.configuration import (KnowledgeConfigurationOwner,
    configuration_fields as knowledge_configuration_fields)
from companion_v2.conversation.content.authoring_service import (
    configuration_fields as content_authoring_configuration_fields)
from companion_v2.conversation.content.cover_assets import (
    configuration_fields as content_cover_configuration_fields)
from companion_v2.knowledge.context import knowledge_context
from companion_v2.role_work.life import rest_gate
from companion_v2.role_work.journal.self_review_evidence import SelfReviewEvidenceCatalog
from companion_v2.role_work.journal.self_review_service import SelfReviewService
from companion_v2.role_work.journal.self_review_management import SelfReviewManagement
from companion_v2.relationships.service import RelationshipMemoryService
from companion_v2.memory.service import MemoryService
from companion_v2.memory.provider import CAPABILITY as MEMORY_QUERY_CAPABILITY, make_provider as make_memory_query_provider
from companion_v2.memory.provider import (OPERATION_CAPABILITY as MEMORY_OPERATION_CAPABILITY,
    make_operation_provider as make_memory_operation_provider, make_commands as make_memory_commands,
    make_subscriptions as make_memory_subscriptions)
from companion_v2.memory.stream_consumer import MemoryReferenceConsumer
from companion_v2.memory.models import MemoryPolicy
from companion_v2.memory.reflection import MemoryReflection
from companion_v2.memory.scheduling import MemorySchedule
from companion_v2.memory.configuration import extend_registry
from companion_v2.memory.person.configuration import (AcquaintanceSettings,
    configuration_fields as person_configuration_fields,
    learning_configuration_fields as person_learning_configuration_fields)
from companion_v2.role_work.awareness import RoleAwareness
from companion_v2.conversation.awareness_context import ConversationAwarenessContext
from companion_v2.host.role_attention import RoleAttention
from companion_v2.host.tick_budget import StagedOffload, TickScheduler, TickUnit
from companion_v2.host.tick_offload import (
    advance_background_async,
    advance_calendar_planning_async,
    advance_daily_outfit_async,
    advance_growth_progress_async,
    advance_journal_schedule_async,
    advance_life_runtime_async,
    advance_memory_schedule_async,
    advance_phone_actions_async,
    advance_presence_async,
    advance_self_review_async,
    advance_state_maintenance_async,
    stage_background,
    stage_calendar_planning,
    stage_daily_outfit,
    stage_growth_progress,
    stage_journal_schedule,
    stage_life_runtime,
    stage_memory_schedule,
    stage_phone_actions,
    stage_presence,
    stage_self_review,
    stage_state_maintenance,
    uses_default_method,
)
from companion_v2.proactive.cache_sharing import ForegroundPrefixCache
from companion_v2.proactive.reactive_continuation import ReactivePrefixStore
from companion_v2.proactive.configuration import ContactConfigurationOwner, GROUP as CONTACT_GROUP, with_contact_fields
from companion_v2.proactive.rhythm_configuration import migrate_legacy_intensity
from companion_v2.proactive.service import ProactiveContacts
from companion_v2.proactive.scheduling import ContactSchedule


logger = getLogger(__name__)


@dataclass(frozen=True)
class StartupReport:
    task_generation: int
    model_generation: int
    recovered_tasks: int
    unresolved_deliveries: int
    released_worker_slots: int = 0


@dataclass(frozen=True)
class ShutdownReport:
    state: str
    pending_handles: tuple[str, ...]
    storage_closed: bool


class CompanionApplication:
    WAL_CHECKPOINT_INTERVAL_SECONDS = 30.0
    TELEMETRY_RETENTION_INITIAL_DELAY_SECONDS = 600.0
    TELEMETRY_RETENTION_INTERVAL_SECONDS = 21600.0
    TELEMETRY_RETENTION_VACUUM_PAGES = 512
    CONTACT_SCHEDULE_INTERVAL_SECONDS = 2.0
    CONTACT_DELIVERY_INTERVAL_SECONDS = 1.0
    DRIVER_RESTART_DELAYS_SECONDS = (2.0, 5.0, 15.0, 60.0, 300.0)
    DRIVER_RESTART_WINDOW_SECONDS = 600.0
    _DRIVER_RECOVERY_LOOKBACK = timedelta(hours=24)
    _RECONCILE_CONTACT_WINDOW = timedelta(hours=24)
    _RECONCILE_WATERMARK_KEY = "reconcile.contact_reactions.watermark.v1"
    _LIVE_DELIVERY_MAX_AGE = timedelta(hours=2)
    # How long one drive pass may occupy the loop before the rest of the
    # maintenance rotation moves to the next pass. The units are small reads, so a
    # healthy pass finishes well inside this; a pass that reaches it already has a
    # backlog, and the user is waiting on intake, timers and page reads behind it.
    # 60 ms is far below the 1 s the runtime already calls a slow operation, and far
    # above what the rotation needs when the store is healthy.
    TICK_BUDGET_SECONDS = 0.06
    # Maximum idle wait when no deadline is nearer.  Operators or tests may tune
    # this cadence without altering immediate wakeups via ``notify()``.
    IDLE_TICK_INTERVAL_SECONDS = 1.0
    # Bounded cooperative yield when a tick overflows ``TICK_BUDGET_SECONDS`` or
    # defers on a transient SQLite lock.  Instead of spinning with ``timeout=0``
    # (``await asyncio.sleep(0)``) and starving sibling HTTP/WebUI handlers on the
    # shared event loop, the driver yields via ``_wake.wait()`` with bounded
    # exponential backoff so foreground intake still wakes immediately while
    # deferred background slices drain smoothly without spin storms.
    MAINTENANCE_OVERFLOW_YIELD_MIN_SECONDS = 0.02
    MAINTENANCE_OVERFLOW_YIELD_MAX_SECONDS = 0.25
    SQLITE_DEFERRED_YIELD_SECONDS = 0.05
    # Cap consecutive 0 ms continuation turns even when background units report
    # ready pages or a deadline is already due, preventing unbounded loop starvation.
    IMMEDIATE_SPIN_BURST_LIMIT = 2
    COOPERATIVE_SPIN_YIELD_SECONDS = 0.01
    # Names of the units whose result means "this owner has more ready pages". The
    # sleep calculation reads their results by prefix.
    BACKGROUND_UNIT_PREFIX = "background-"
    # Expired model reservations only become eligible after twice their task
    # timeout, so a one-minute maintenance pass never competes with live work.
    BUDGET_RECLAIM_INTERVAL_SECONDS = 60.0

    def __init__(self, runtime, *, registry, profiles, providers, budget, sender, external=None,
                 policy=ConversationPolicy(), limits=SupervisorLimits(), split=single_part,
                 now=None, owns_runtime=False, agenda_policy=AgendaDispatchPolicy(), memory_policy=MemoryPolicy(),
                 runtime_identity=None, presence_port=None, segmentation=SegmentationPolicy(), voice_policy=None,
                 group_debounce=None,
                 weather_port=None, weather_alert_port=None, balance_port=None, news_port=None,
                 solar_term_port=None, budget_soft=None, capability_owners=(),
                 qzone_transport=None, default_provider_resolver=None, default_fallback_resolver=None,
                 reasoning_policy_resolver=None,
                 thinking_output_cap_resolver=None, streaming_policy_resolver=None, provider_lookup=None,
                 live_provider_ids=None, catalog_signature=None,
                 knowledge=None, memory_owner=DEFAULT_MEMORY_OWNER, memory_push=DEFAULT_MEMORY_PUSH,
                 external_memory_reader=None, wake_port=None,
                 search_port_factory=None, configuration_store=None, reference_owner_resolver=None):
        if type(owns_runtime) is not bool or not any(p.kind == REPLY_KIND and p.lane is Lane.FOREGROUND for p in profiles):
            raise ValueError("assembly requires a foreground reply profile and explicit runtime ownership")
        if external is not None and (external.runtime is not runtime or external.messages is not None):
            raise ValueError("external executor must be unattached and use this V2 runtime")
        external = external if external is not None and external.registrations else None
        if external is not None and limits.foreground_slots < 2:
            raise ValueError("external tools need capacity for both parent and child")
        self.runtime, self.owns_runtime = runtime, owns_runtime
        self.configuration_store = configuration_store if configuration_store is not runtime else None
        if self.configuration_store is not None:
            runtime.attach_configuration_store(self.configuration_store)
        configuration_runtime = configuration_store or runtime
        self.now = now or (lambda: datetime.now(timezone.utc))
        # 关键词材料（如服务余额）只有登记项自己需要时才会去取；端口留着由它按需调用。
        self.balance_port = balance_port
        self.keyword_materials = None
        self.role_attention = RoleAttention()
        self.external = external
        self.semantics = None
        # Optional Laya resolver is attached by the host after assembly.  It is
        # resolved per conversation context so one shared application can serve
        # multiple targets and roles without sharing credentials.
        self.laya_decision_resolver = None
        self.decision_provider_resolver = None
        self.image_review = None
        # Reserve a child slot for each concurrently running parent when tools are installed.
        self.worker_limit = limits.foreground_slots // 2 if external is not None else limits.foreground_slots
        registry = extend_registry(registry, memory_policy)
        reply_provider = next(p.default_provider for p in profiles if p.kind == REPLY_KIND)
        streaming = next(p.default_streaming for p in providers if p.binding.provider == reply_provider)
        extra = tuple(f for f in (*life_configuration_fields(), *growth_configuration_fields(),
                                 *skill_configuration_fields(), *role_profile_configuration_fields(),
                                 *relationship_profile_configuration_fields(),
                                 *state_configuration_fields(),
                                 *soul_configuration_fields(),
            *reply_configuration_fields(segmentation, streaming, policy.part_gap_seconds, voice_policy),
            *perception_configuration_fields(), *person_configuration_fields(),
            *person_learning_configuration_fields(),
            *image_quota_configuration_fields(), *image_review_configuration_fields(),
            *image_output_configuration_fields(),
            *expression_configuration_fields(), *expression_private_configuration_fields(),
            *expression_group_configuration_fields(), *reaction_configuration_fields(),
            *busy_gate_configuration_fields(), *group_participation_configuration_fields(),
            *knowledge_configuration_fields(), *budget_configuration_fields(),
            *screen_configuration_fields(), *recall_configuration_fields(),
            *web_configuration_fields(),
            *library_configuration_fields(),
            *reference_configuration_fields(),
            *wardrobe_configuration_fields(),
            *qzone_configuration_fields(),
            *phone_configuration_fields(),
            *private_access_configuration_fields(),
            *group_access_configuration_fields(),
            *relay_configuration_fields(),
            *system_prompt_configuration_fields(),
            *(field for owner in capability_owners for field in owner.fields),
            *content_authoring_configuration_fields(), *content_cover_configuration_fields()) if f.field_id not in registry.fields)
        if extra:
            registry = FieldRegistry(version=registry.version, fields=tuple(registry.fields.values()) + extra)
        reference_configuration_owner = ReferenceConfigurationOwner(runtime)
        migrate_legacy_intensity(configuration_runtime)
        self.configuration = ConfigurationService(runtime, with_contact_fields(registry), store=configuration_runtime,
            owners=(ContactConfigurationOwner(runtime), GrowthConfigurationOwner(runtime),
                SkillConfigurationOwner(runtime), RoleProfileConfigurationOwner(runtime),
                RelationshipProfileConfigurationOwner(runtime),
                StateConfigurationOwner(runtime),
                    SoulConfigurationOwner(runtime),
                    LifeConfigurationOwner(runtime),
                    ReplyConfigurationOwner(runtime, voice_policy, group_debounce=group_debounce),
                    PerceptionConfigurationOwner(runtime), ImageQuotaConfigurationOwner(runtime),
                    ImageOutputConfigurationOwner(runtime),
                    ImageReviewConfigurationOwner(runtime), ExpressionConfigurationOwner(runtime),
                    PrivateExpressionConfigurationOwner(runtime), GroupExpressionConfigurationOwner(runtime),
                    ReactionConfigurationOwner(runtime), BusyGateConfigurationOwner(runtime),
                    GroupParticipationConfigurationOwner(runtime), KnowledgeConfigurationOwner(runtime),
                    ScreenConfigurationOwner(runtime), RecallConfigurationOwner(runtime),
                    WebUnderstandingConfigurationOwner(runtime),
                    RelayConfigurationOwner(runtime),
                    GroupAccessConfigurationOwner(runtime),
                    LibraryConfigurationOwner(runtime),
                    reference_configuration_owner,
                    WardrobeConfigurationOwner(runtime),
                    QzoneConfigurationOwner(runtime),
                    PhoneConfigurationOwner(runtime),
                    RoleSystemPromptConfigurationOwner(runtime),
                    *capability_owners))
        try:
            migrate_presence_to_role(configuration_runtime)
        except Exception as error:
            logger.warning("[CompanionV2] QQ presence scope migration failed error_type=%s", type(error).__name__)
        try:
            migrate_life_timezone_to_role(configuration_runtime)
        except Exception as error:
            logger.warning("[CompanionV2] role.life.timezone scope migration failed error_type=%s", type(error).__name__)
        self.reply_settings = ReplySettings(self.configuration)
        self.perception_settings = PerceptionSettings(self.configuration)
        self.screen_settings = ScreenSettings(self.configuration)
        self.recall_settings = RecallSettings(self.configuration)
        self.relay_settings = RelaySettings(self.configuration)
        self.library_settings = LibrarySettings(self.configuration)
        self.reference_settings = ReferenceSettings(reference_configuration_owner,
                                                    owner_resolver=reference_owner_resolver)
        self.wardrobe_settings = WardrobeSettings(self.configuration,
                                                 target_resolver=self.reference_settings.target)
        self.qzone_settings = QzoneSettings(self.configuration)
        # Without a host transport the extension is simply absent: no credentials,
        # no session and no partially usable Zone path.
        self.qzone = (QzoneService(runtime, self.qzone_settings, qzone_transport, now=self.now)
                      if qzone_transport is not None else None)
        self.proactive = ProactiveContacts(self.configuration, memory_push=memory_push)
        self.foreground_prefix_cache = ForegroundPrefixCache(runtime)
        self.proactive.foreground_prefix_cache = self.foreground_prefix_cache
        self.reactive_prefix_store = ReactivePrefixStore(runtime)
        self.proactive.reactive_prefix_store = self.reactive_prefix_store
        self.soul_profiles = PersonaSoulProfileStore(runtime)
        self.proactive.soul_profiles = self.soul_profiles
        self.memory_push = memory_push
        self.role_life = PersistentRoleLifeLedger(runtime, now=self.now)
        self.role_growth = PersistentRoleGrowthLedger(runtime, now=self.now)
        self.relationship_memories = RelationshipMemoryService(runtime, now=self.now)
        self.role_journal = RoleJournalService(runtime, now=self.now)
        self.journal_writer = RoleJournalWriter(self.role_journal, memory_push=memory_push)
        self.memory_reflection = MemoryReflection(runtime, notify=self.notify)
        self.role_reader = RoleReader(self.role_life)
        self.state_maintenance = StateMaintenance(runtime)
        self.calendar_planning = CalendarPlanning(runtime, weather_port=weather_port)
        self.daily_outfit = DailyOutfitPhotos(runtime, weather_port)
        self.qzone_life_images = QzoneLifeImageGenerator(runtime)
        self.work_covers = WorkCoverGenerator(runtime)
        self.growth_progress = GrowthProgressService(runtime)
        self.self_review = SelfReviewService(runtime)
        self.night_burst = NightBurstCoalescer()
        self.expression_style = ExpressionStyleService(runtime)
        self.expression_draft_review = ExpressionDraftReview(runtime)
        self.agenda = AgendaService(runtime)
        self.phone_settings = PhoneSettingsReader(self.configuration, fallback_root=runtime.data_root)
        self.phone_actions = PhoneActionService(runtime, notify=self.notify, settings_reader=self.phone_settings)
        self.outbound = OutboundDelivery(runtime, sender, (
            DeliveryOwner(AGENDA_OWNER, "reminder.deliver", lambda request, at: self.agenda_background.delivery_text(request, at),
                lambda request, at: self.agenda_background.history_text(request, at),
                history_prefetch=lambda requests, context, at: self.agenda_background.prefetch_history(requests, context, at)),
            DeliveryOwner(CONTACT_GROUP, CONTACT_GROUP, self.proactive.delivery_text, self.proactive.history_text,
                history_prefetch=self.proactive.prefetch_history),
            DeliveryOwner(FALLBACK_OWNER, "conversation.reply", lambda request, at: self.image_fallback.read(request, at)),
            DeliveryOwner(PHONE_NOTICE_OWNER, PHONE_KIND, self.phone_actions.delivery_content,
                self.phone_actions.history_text, history_keys=self.phone_actions.current_notice_keys),
        ), concurrency=limits.background_slots)
        self.outbound.on_delivered = self._mark_contact_sent
        self.outbound.on_receipt = self._record_contact_delivery_receipt
        self.outbound.on_terminal_failure = self._record_delivery_terminal_failure
        # The review executor only needs the runtime until its app is attached; the
        # conversation owner binds the real review instance once messages exist.
        self.image_review_service = GroupImageReviewService(runtime, notify=self.notify)
        self.context_image_caption = ContextImageCaptionService(runtime, notify=self.notify)
        self.image_narration = PrivateImageNarrationService(runtime, notify=self.notify)
        self.video_narration = NativeVideoNarrationService(runtime, notify=self.notify)
        self.screen_interpretation = ScreenInterpretationService(runtime, notify=self.notify)
        self.screen_peek = ScreenPeekService(runtime, notify=self.notify)
        self.authoring = ContentAuthoringWorkflow(runtime)
        self.scheduled_authoring = None
        self.poke_reply_model = PokeReplyModel(runtime, now=self.now)
        self.poke_context_tasks = set()
        registrations = (
            TaskRegistration(TaskDefinition(REPLY_KIND, "conversation", REPLY_ACTION, Lane.FOREGROUND,
                timeout_seconds=600, max_attempts=1, concurrency=self.worker_limit),
                lambda spec, at: self.messages.validate_generation(spec, at)),
            TaskRegistration(TaskDefinition(DELIVERY_KIND, "conversation.delivery", REPLY_ACTION, Lane.FOREGROUND,
                side_effect=SideEffect.MESSAGE_DELIVERY, binding=sender.binding, timeout_seconds=30,
                max_attempts=1, concurrency=self.worker_limit), lambda spec, at: self.delivery.validate(spec, at)),
        ) + self.poke_reply_model.registrations + self.journal_writer.registrations + self.memory_reflection.registrations + self.role_reader.registrations + self.state_maintenance.registrations + self.calendar_planning.registrations + self.growth_progress.registrations + self.self_review.registrations + self.expression_style.registrations + self.proactive.registrations + self.outbound.registrations + self.image_review_service.registrations + self.context_image_caption.registrations + self.image_narration.registrations + self.video_narration.registrations + self.screen_interpretation.registrations + self.screen_peek.registrations + self.phone_actions.registrations + self.authoring.registrations + (external.registrations + external.core_tool_registrations if external is not None else ())
        registrations += (
            self.expression_draft_review.registrations
            + self.daily_outfit.registrations
            + self.qzone_life_images.registrations
            + self.work_covers.registrations
        )
        self.tasks = TaskSupervisor(runtime, registrations, limits=limits, now=self.now)
        # Reference material shares this runtime and the supervisor that owns it, so
        # it is constructed here rather than with the other settings readers above.
        self.references = ReferenceAssetService(runtime, self.tasks, settings=self.reference_settings,
                                                wardrobe=self.wardrobe_settings,
                                                require_running=self.require_running,
                                                daily_outfit=self.daily_outfit)
        self.role_state = RoleStateService(self.tasks, self.configuration, self.role_life)
        self.calendar = CalendarService(self.tasks, self.agenda, self.role_state)
        self.outbound.attach(self.tasks)
        # 私聊用户权限：默认值来自配置；权限本身仍只看 grant。
        # 拒绝的判定在核心，**发送在宿主层**（那里才有平台客户端，也才覆盖得了陌生号）。
        self.private_access_settings = PrivateAccessSettings(self.configuration)
        self.group_access_settings = GroupAccessSettings(self.configuration)
        self.private_notice = PrivateRefusalNotice(runtime, self.tasks, settings=self.private_access_settings)
        self.private_access_gate = PrivateAccessGate(self.tasks, self.private_notice)
        self.agenda_background = AgendaBackground(self.agenda, self.tasks, self.outbound, policy=agenda_policy, calendar=self.calendar)
        self.memory = MemoryService(self.tasks, policy=memory_policy, configuration=self.configuration,
                                    owner=memory_owner)
        self.provider_registry = ReadProviderRegistry(self.tasks, require_running=self.require_running)
        # Standalone assembly must supply its own identity before exposing wire
        # scope. In-process memory consumers do not need a fabricated identity.
        self.memory_provider_registration = None
        self.memory_operation_registration = None
        self.memory_commands = None
        self.memory_subscriptions = None
        self.memory_reference_views = None
        self.library = ReadingArchiveService(runtime, self.tasks, self.configuration,
                                             require_running=self.require_running)
        self.library_catalog_registration = None
        self.library_read_registration = None
        if runtime_identity is not None:
            self.memory_provider_registration = self.provider_registry.register(
                "companion_v2.memory", MEMORY_QUERY_CAPABILITY,
                lambda binding: make_memory_query_provider(self.memory, binding, runtime_identity=runtime_identity),
            )
            self.memory_operation_registration = self.provider_registry.register(
                "companion_v2.memory", MEMORY_OPERATION_CAPABILITY,
                lambda binding: make_memory_operation_provider(self.memory, binding, runtime_identity=runtime_identity),
            )
            self.memory_commands = make_memory_commands(self.memory, runtime_identity=runtime_identity,
                                                        require_running=self.require_running)
            self.memory_subscriptions = make_memory_subscriptions(self.memory, runtime_identity=runtime_identity,
                                                                  require_running=self.require_running)
            self.memory_reference_views = MemoryReferenceConsumer(self.memory_subscriptions)
            self.library_catalog_registration = self.provider_registry.register(
                "companion_v2.library", LIBRARY_CATALOG_CAPABILITY,
                lambda binding: make_library_catalog_provider(self.library, binding,
                                                              runtime_identity=runtime_identity),
            )
            self.library_read_registration = self.provider_registry.register(
                "companion_v2.library", LIBRARY_READ_CAPABILITY,
                lambda binding: make_library_read_provider(self.library, binding,
                                                           runtime_identity=runtime_identity),
            )
        self.life_context = RoleLifeContextReader(self.role_life, self.role_journal, self.tasks)
        self.memory.attach_life(self.life_context, require_running=self.require_running)
        self.role_growth_context = ConversationRoleGrowthContext(
            RoleGrowthContextReader(self.role_growth, self.tasks, sources=self.role_journal.sources))
        self.role_timeline = RoleTimeline(self.life_context, self.role_growth_context.reader)
        self.open_items = OpenItemsReader(self.agenda, self.tasks)
        self.role_self_review_evidence = SelfReviewEvidenceCatalog(
            runtime, RoleReceiptReader(self.life_context))
        self.role_self_review_context = ConversationSelfReviewContext(self.role_self_review_evidence)
        self.expression_samples = ExpressionSampleCatalog(runtime)
        self.expression_style_context = ConversationExpressionStyleContext(self.expression_samples)
        self.messages = ConversationMessages(self.tasks, relationships=self.relationship_memories,
                                             memory=self.memory, life=self.life_context, open_items=self.open_items,
                                             role_growth=self.role_growth_context, role_state=self.role_state,
                                             role_self_review=self.role_self_review_context,
                                             expression_style=self.expression_style_context,
                                             calendar=self.calendar,
                                             reference_materials=self.references,
                                             knowledge=knowledge_context(runtime) if knowledge is None else knowledge,
                                             solar_term_port=solar_term_port)
        self.role_self_review_evidence.attach(self.messages)
        self.expression_samples.attach(self.messages)
        self.background_history = BackgroundHistory(self.outbound, messages=self.messages,
                                                    verify_platform_message=self.messages.recalls.check_reply)
        self.messages.background_history = self.background_history
        self.journal_material_producer = RoleActivityJournalMaterialProducer(self.role_life)
        self.journal_artifact_material_producer = RoleTextArtifactJournalMaterialProducer(self.role_life, tasks=self.tasks)
        self.journal_conversation_material_producer = RoleConversationJournalMaterialProducer(self.messages)
        self.screen_repository = ScreenRepository(runtime, authorizer=self.tasks.identity)
        self.journal_screen_material_producer = ScreenJournalMaterialProducer(
            self.tasks, self.screen_repository, settings=self.screen_settings)
        self.role_reading = RoleReadingService(self.role_life, self.tasks, require_running=self.require_running)
        self.journal_reading_material_producer = RoleReadingJournalMaterialProducer(self.role_life, self.tasks)
        self.journal_material_collector = JournalMaterialCollector(self.tasks, self.role_life,
            activities=self.journal_material_producer, artifacts=self.journal_artifact_material_producer,
            readings=self.journal_reading_material_producer, conversations=self.journal_conversation_material_producer,
            screens=self.journal_screen_material_producer,
            require_running=self.require_running)
        self.delivery = LocalConversationDelivery(self.messages, sender)
        self.messages.reply_images.enabled = sender.supports_images
        self.messages.reply_pokes = sender.supports_poke
        self.router = ModelRouter(self.configuration, profiles, providers,
                                  default_provider_resolver=default_provider_resolver,
                                  default_fallback_resolver=default_fallback_resolver,
                                  reasoning_policy_resolver=reasoning_policy_resolver,
                                  thinking_output_cap_resolver=thinking_output_cap_resolver,
                                  streaming_policy_resolver=streaming_policy_resolver,
                                  provider_lookup=provider_lookup,
                                  live_provider_ids=live_provider_ids,
                                  catalog_signature=catalog_signature)
        self.gateway = LocalModelGateway(self.router, BudgetLedger(runtime, budget, budget_soft), self.tasks)
        self.background_waiting = BackgroundTaskQueue(self.tasks)
        self.authoring.attach(self.gateway, require_running=self.require_running, waiting=self.background_waiting)
        self.poke_reply_model.attach(self)
        self.image_review = GroupImageReview(self.messages)
        self.image_review_service.attach_review(self.image_review)
        self.image_fallback = ImageReviewFallback(self.messages, self.delivery)
        self.messages.image_review = self.image_review
        self.messages.context_image_caption = self.context_image_caption
        self.messages.image_narration = self.image_narration
        self.messages.expression_draft_review = self.expression_draft_review
        self.messages.video_narration = self.video_narration
        self.messages.image_fallback = self.image_fallback
        self.messages.outbound_delivery = self.outbound
        self.image_review_service.attach(self)
        self.context_image_caption.attach(self)
        self.image_narration.attach(self)
        self.video_narration.attach(self)
        self.screen_interpretation.attach(self)
        self.screen_peek.attach(self)
        self.phone_actions.attach(self)
        self.background = BackgroundCoordinator(self.tasks, self.outbound,
                                                (self.agenda_background, self.image_review_service,
                                                 self.screen_interpretation, self.screen_peek), notify=self.notify)
        self.state_maintenance.attach(self)
        self.calendar_planning.attach(self)
        self.daily_outfit.attach(self)
        self.qzone_life_images.attach(self)
        self.work_covers.attach(self)
        self.growth_progress.attach(self)
        self.self_review.attach(self)
        self.expression_style.attach(self)
        self.expression_draft_review.attach(self)
        self.journal_writer.attach(self.gateway, require_running=self.require_running, waiting=self.background_waiting)
        self.memory_reflection.attach(self.memory, self.gateway, require_running=self.require_running)
        self.proactive.attach(self.gateway, self.outbound, require_running=self.require_running, notify=self.notify)
        self.proactive.images.quota = self.messages.image_quota
        self.proactive.images.app = self
        self.proactive.history = self.background_history
        self.messages.proactive_inspirations = self.proactive.inspirations
        # The contact worker reads the same memory the reply path reads, so a
        # proactive body cannot contradict a stored fact. Memory stays optional:
        # an unwired host keeps generating contacts without it.
        self.proactive.attach_memory(self.memory)
        if external_memory_reader is not None:
            self.proactive.attach_external_memory(external_memory_reader)
        self.proactive.role_state = self.role_state
        self.proactive.life_context = self.life_context
        self.proactive.calendar = self.calendar
        self.proactive.expression_context = self.expression_style_context
        self.proactive.expression_review = self.expression_draft_review
        self.contact_schedule = ContactSchedule(self.proactive, self.messages, role_life=self.role_life,
                                                role_growth=self.role_growth,
                                                role_journal=self.role_journal, calendar=self.calendar,
                                                role_bindings=lambda: self.state_maintenance.bindings,
                                                daily_outfit=self.daily_outfit,
                                                relationships=self.relationship_memories,
                                                role_state=self.role_state, weather_port=weather_port,
                                                weather_alert_port=weather_alert_port, balance_port=balance_port,
                                                news_port=news_port, screen_peek=self.screen_peek, wake_port=wake_port,
                                                health_settings=lambda context, at: self.perception_settings.capture(
                                                    context, at)["settings"],
                                                notify=self.notify)
        self.proactive.schedule = self.contact_schedule
        from companion_v2.proactive.reminder_events import ReminderVoiceEvents
        def _on_reminder_voice_pending():
            self.contact_schedule.mark_urgent_reminder()
            self.notify()
        self.reminder_events = ReminderVoiceEvents(
            self.proactive, self.agenda, self.agenda_background,
            on_pending=_on_reminder_voice_pending,
        )
        self.agenda_background.reminder_voice = self.reminder_events
        self.agenda_background.proactive_preferences = self.proactive.preferences
        self.contact_schedule.reminder_events = self.reminder_events
        self.role_reader.attach(self.gateway, self.role_reading, require_running=self.require_running,
                                waiting=self.background_waiting, calendar=self.calendar)
        self.journal_triggers = JournalTriggers(self.journal_writer, self.journal_material_collector,
                                                require_running=self.require_running)
        self.journal_schedule = JournalScheduleDriver(self.journal_triggers, notify=self.notify)
        self.journal_schedule.night_burst = self.night_burst
        self.memory_schedule = MemorySchedule(self.memory_reflection, notify=self.notify)
        self.life_runtime = RoleLifeCoordinator(self)
        self.journal_schedule.invoke = self.life_runtime.scheduled_diary
        self.diagnostics = DiagnosticService(self.configuration, now=self.now, tasks=self.tasks,
                                             models=self.gateway, messages=self.messages)
        self.diagnostics.register_capability_probe(QZONE_EXTENSION, qzone_capability_probe(self))
        if external is not None:
            external.attach(self.messages)
        self.tools = LocalRoleTools(self.messages, diagnostics=self.diagnostics, external=external, memory=self.memory,
                                   growth=self.role_growth_context.reader, timeline=self.role_timeline, calendar=self.calendar,
                                   relationships=self.relationship_memories, weather_port=weather_port,
                                   role_state=self.role_state, authoring=self.authoring,
                                   web_search_factory=search_port_factory,
                                   configuration=self.configuration)
        from companion_v2.conversation.media.vision_cache import GroupVisionCacheService
        from companion_v2.storage.tuning_config import (
            active_group_vision_max_concurrency,
            active_group_vision_thumb_cache_mb,
        )
        _group_part = getattr(self.tools, "group_participation", None)
        _lurking_buf = getattr(getattr(_group_part, "admission", None), "lurking_buffer", None)
        self.vision_cache = GroupVisionCacheService(
            runtime,
            max_concurrency=active_group_vision_max_concurrency(),
            thumb_cache_mb=active_group_vision_thumb_cache_mb(),
            lurking_buffer=_lurking_buf,
            now_fn=self.now,
        )
        self.messages.reply_settings = self.reply_settings
        self.messages.perception_settings = self.perception_settings
        self.acquaintance_settings = AcquaintanceSettings(self.configuration)
        self.messages.acquaintance.settings = self.acquaintance_settings
        self.role_attention.settings = self.acquaintance_settings
        self.cross_window = RoleAwareness(runtime, acquaintance=self.messages.acquaintance,
                                          source_validator=self.messages.sources, recalled=self.messages.recalls.recalled)
        self.messages.cross_window = self.cross_window
        self.messages.cross_window_context = ConversationAwarenessContext(self.cross_window)
        self.generator = LocalReplyGenerator(self.messages, self.gateway, split=split, segmentation=segmentation,
                                             voice_policy=voice_policy)
        self.flow = ConversationFlow(self.messages, self.delivery, policy=policy)
        self.runner = ExactTaskRunner(self.tasks, frozenset({REPLY_KIND, DELIVERY_KIND}), self._execute)
        from companion_v2.conversation.streaming_reply import send_stream_part

        async def stream_sender(run, part_id, settings):
            await send_stream_part(self.delivery, self.runner, run, part_id, settings)

        if limits.foreground_slots >= 2:
            self.generator.send_stream_part = stream_sender
        self.state = "new"
        self._started_monotonic: float | None = None
        self.failure_code = None
        self.failure_detail = None
        self._wake = asyncio.Event()
        self._driver = None
        self._driver_retrying = False
        self._driver_failure_reason = None
        self._driver_recoveries: tuple[datetime, ...] = ()
        self._wal_checkpoint_worker = None
        self._telemetry_retention_worker = None
        self._thread_futures = set()
        # Built by the first drive pass, once every component exists and the loop
        # that will time the slices is running.
        self._maintenance = None
        self._next_contact_delivery_check = 0.0
        self._workers = {}
        self._post_delivery_tasks = set()
        self._confirmed_in_receipt_tx = set()
        self._confirmed_in_receipt_tx_lock = threading.Lock()
        self._last_reconcile_contact_stats = {"confirmed_scanned": 0, "reactions_scanned": 0}
        self.on_background_delivery_confirmed = None
        self.on_driver_fault = None
        self._storage_closed = False
        self._image_migration_task = None
        self._closing = asyncio.Lock()
        from companion_v2.delivery.presence import PresenceCoordinator
        self.presence = PresenceCoordinator(self, presence_port) if presence_port is not None else None
        if self.presence is not None:
            self.contact_schedule.rhythm.native_reply_activity = self.presence.native_reply_activity

    def require_running(self):
        if self.state != "running":
            raise TaskError("host_not_running", "host intake is not active")
        require(self.tasks.check_generation())

    def driver_health(self, *, now):
        recoveries = self._recent_driver_recoveries(now)
        return {
            "retrying": self.state == "running" and self._driver_retrying,
            "recovered_count_24h": len(recoveries),
            "last_recovered_at": stamp(recoveries[-1]) if recoveries else None,
            "failure_code": self.failure_code if self.state == "faulted" else None,
            "failure_reason": self._driver_failure_reason if self.state == "faulted" else None,
        }

    def _recent_driver_recoveries(self, now):
        cutoff = now - self._DRIVER_RECOVERY_LOOKBACK
        return tuple(at for at in self._driver_recoveries if at > cutoff)

    def clear_caches(self):
        """Drop regenerable in-process caches; stored data is never touched.

        The maintenance page exposes this as the only safe "clear cache"
        action: image descriptions, failed description attempts and diagnostic
        reports are rebuilt on demand, while conversations, memories, journals
        and sent media stay exactly as they were.
        """
        cleared = {}
        narration = getattr(self, "image_narration", None)
        cache = getattr(narration, "cache", None)
        if cache is not None:
            cleared["image_narration"] = len(cache)
            cache.clear()
        failures = getattr(narration, "failures", None)
        if failures is not None:
            cleared["image_narration_failures"] = len(failures)
            failures.clear()
        window_captions = getattr(narration, "window_captions", None)
        if window_captions is not None:
            wc_lock = getattr(narration, "_window_captions_lock", None)
            if wc_lock is not None:
                with wc_lock:
                    cleared["image_narration_window_captions"] = len(window_captions)
                    window_captions.clear()
            else:
                cleared["image_narration_window_captions"] = len(window_captions)
                window_captions.clear()
        clear_vision = getattr(self, "clear_extension_vision_cache", None)
        if callable(clear_vision):
            cleared["cep_vision_captions"] = clear_vision()
        reports = getattr(getattr(self, "diagnostics", None), "_reports", None)
        if isinstance(reports, dict):
            cleared["diagnostics"] = len(reports)
            reports.clear()
        return cleared

    def _record_failure(self, error, fallback):
        self.failure_code = error.code if isinstance(error, TaskError) else fallback
        frames = traceback.extract_tb(error.__traceback__)[-10:]
        location = " > ".join(f"{Path(frame.filename).name}:{frame.lineno}:{frame.name}" for frame in frames)
        self.failure_detail = {"code": self.failure_code, "error_type": type(error).__name__, "location": location}
        logger.error("[CompanionV2] 宿主运行失败 code=%s error_type=%s location=%s",
                     self.failure_code, type(error).__name__, location)

    def attach_semantics(self, port, *, reaction_role_count=0):
        from companion_v2.expression.semantic_service import SemanticService
        if self.semantics is not None:
            raise ValueError("semantic service already attached")
        self.semantics = SemanticService(self, port, reaction_role_count=reaction_role_count)
        self.tools.semantic = self.semantics
        self.tools.actions |= self.semantics.actions
        self.messages.semantics = self.semantics
        self.proactive.attach_semantics(self.semantics)
        if self.state == "running":
            self._reconcile_contact_reactions()
        return self.semantics

    def attach_laya_decision(self, resolver):
        """Attach the optional semantic decision resolver supplied by the host."""
        if resolver is not None and not callable(resolver):
            raise ValueError("Laya decision resolver must be callable or None")
        self.laya_decision_resolver = resolver
        self.messages.laya_decision_resolver = resolver
        self.proactive.laya_decision_resolver = resolver

    def attach_decision_provider(self, resolver):
        """Attach an optional host SystemOne/JEV decision provider resolver (zero hard dependency)."""
        if resolver is not None and not callable(resolver):
            raise ValueError("decision provider resolver must be callable or None")
        self.decision_provider_resolver = resolver
        self.proactive.decision_provider_resolver = resolver

    async def start(self, *, expected_task_generation, expected_model_generation):
        async with self._closing:
            return await self._start(expected_task_generation, expected_model_generation)

    async def _start(self, expected_task_generation, expected_model_generation):
        if self.state != "new":
            return Outcome.failed("host_already_started", "assembly has a single startup lifecycle")
        self.state = "starting"
        try:
            # Neither generation can be taken over if the other CAS fails.
            with self.runtime.transaction():
                generation = require(self.tasks.start(expected_generation=expected_task_generation))
                model_generation = self.router.start(expected_generation=expected_model_generation)
                self.proactive.start()
                if self.qzone is not None:
                    self.qzone_settings.start()
        except (TaskError, ConfigurationError) as error:
            self.tasks.generation = self.router.generation = None
            self.qzone_settings.generation = None
            self.configuration._active_generations.pop(CONSUMER, None)
            self.configuration._active_generations.pop(CONTACT_GROUP, None)
            self.configuration._active_generations.pop(QZONE_GROUP, None)
            self.state = "new"
            return Outcome.failed(error.code, str(error))
        except Exception:
            self.tasks.generation = self.router.generation = None
            self.qzone_settings.generation = None
            self.configuration._active_generations.pop(CONSUMER, None)
            self.configuration._active_generations.pop(CONTACT_GROUP, None)
            self.configuration._active_generations.pop(QZONE_GROUP, None)
            self.state = "new"
            return Outcome.failed("host_startup_failed", "startup transaction failed; intake remains closed")
        try:
            recovered = unresolved = released_slots = 0
            while True:
                page = require(self.tasks.recover(limit=32))
                recovered += len(page)
                if len(page) < 32:
                    break
                await asyncio.sleep(0)
            after_attempt_id = None
            while True:
                page = require(self.tasks.recover_stopped_workers(limit=32, after_attempt_id=after_attempt_id))
                released_slots += len(page.released_tasks)
                if page.scanned < 32:
                    break
                after_attempt_id = page.last_attempt_id
                await asyncio.sleep(0)
            # Original model reservations are fenced by attempt generation, so they
            # are settled here rather than by the task recovery above. Anything a
            # dead process left behind, or any call that ended without a usage
            # receipt, is returned to its account once it clearly outlived its task.
            recovered += self.gateway.ledger.recover(self.tasks)
            self.gateway.ledger.reclaim_expired(self.tasks, limit=1000)
            while True:
                page = self.background_waiting.recover(limit=32)
                recovered += len(page)
                if len(page) < 32:
                    break
                await asyncio.sleep(0)
            while True:
                page = require(self.delivery.recover_dispatches(limit=32))
                unresolved += len(page)
                if len(page) < 32:
                    break
                await asyncio.sleep(0)
            while True:
                page = require(self.outbound.recover_dispatches(limit=32))
                unresolved += len(page)
                if len(page) < 32:
                    break
                await asyncio.sleep(0)
            require(self.tasks.check_generation())
            try:
                stats = self.tasks.storage_stats()
                if stats["total"] >= int(stats["retained_tasks"] * 0.85):
                    post_prune = self.tasks.prune_terminal_tasks(
                        emergency_evict=stats["total"] >= stats["retained_tasks"],
                    )
                    if post_prune.tasks_deleted:
                        logger.info(
                            "[CompanionV2] 启动恢复后终态任务清理完成 pruned=%d child_rows=%d remaining=%d limit=%d",
                            post_prune.tasks_deleted,
                            post_prune.child_rows_deleted,
                            post_prune.remaining_total,
                            self.tasks.limits.retained_tasks,
                        )
            except Exception as error:
                logger.warning(
                    "[CompanionV2] 启动恢复后终态任务清理跳过 error_type=%s",
                    type(error).__name__,
                )
            self.state = "running"
            self._started_monotonic = monotonic()
            self._image_migration_task = asyncio.create_task(
                migrate_image_payloads_in_background(self.runtime),
                name="companion-v2:image-payload-migration",
            )
            self._reconcile_contact_reactions()
            self.memory_schedule.start_recovery()
            self._driver = asyncio.create_task(self._drive(), name="companion:conversation-host")
            self.notify()
            return Outcome.success(StartupReport(generation, model_generation, recovered, unresolved, released_slots))
        except asyncio.CancelledError:
            self.state = "faulted"
            self.provider_registry.close()
            self.failure_code = "startup_cancelled"
            raise
        except Exception as error:
            self.state = "faulted"
            self.provider_registry.close()
            self._record_failure(error, "host_recovery_failed")
            return Outcome.failed(self.failure_code, "host recovery did not complete; intake remains closed")

    @outcome
    def accept(self, context, event, *, role_instruction):
        self.require_running()
        # 私聊对话权限（按人）：没有权限就不进对话。回话由宿主层的准入检查负责
        # （那里有平台路由、且在收下消息之前），这里只兜底判定，避免同一条回两次。
        self.private_access_gate.guard(context)
        batch_id = require(self.flow.accept(context, event, role_instruction=role_instruction,
                                            defer_seconds=max(self.busy_deferral(context, event),
                                                              self.rest_deferral(context, event))))
        if context.scope.kind is ScopeKind.GROUP:
            self.notify()
            return batch_id
        self.reminder_events.cancel_on_user_reply(context.scope, at=event.received_at)
        # Schedule persistence is optional for reply admission and can wait until
        # the intake transaction has committed.
        self.memory_schedule.schedule_configuration(context, role_instruction)
        try:
            self.state_maintenance.bind(context, role_instruction)
            if self.presence is not None:
                self.presence.bind(context)
        except (TaskError, ValueError, KeyError):
            self.state_maintenance.results["configuration"] = {"state": "blocked", "code": "state_configuration"}
        self.notify()
        return batch_id

    def busy_deferral(self, context, event, *, turn_intent_bundle=None):
        """How long this private window delays its own passive reply.

        The delay is judged from the role's accepted schedule and is written into
        the durable batch timer, so a restart keeps the same wait and no intake
        coroutine ever sleeps. An unreadable schedule or source never blocks an
        accepted message: the reply simply keeps its normal timing.
        """
        if context.scope.kind is not ScopeKind.PRIVATE:
            return 0.0
        try:
            record = self.messages._read_source(event.source, context, event.capability, self.now())
            text = record.payload if record.content_hash == event.input_hash else ""
            return busy_gate.deferral(self.runtime, context, text=text, now=self.now(),
                                      turn_intent_bundle=turn_intent_bundle)
        except (TaskError, ValueError, KeyError, TypeError):
            return 0.0

    def rest_deferral(self, context, event, *, turn_intent_bundle=None):
        """How long this private window holds a reply while the role is resting.

        The rest gate decides inside its own sleep window whether to answer now;
        a held input is deferred through the same durable timer as the busy gate
        and becomes visible again as a bounded backlog once the role wakes. An
        unreadable sleep receipt or source never blocks an accepted message.
        """
        if context.scope.kind is not ScopeKind.PRIVATE:
            return 0.0
        try:
            record = self.messages._read_source(event.source, context, event.capability, self.now())
            text = record.payload if record.content_hash == event.input_hash else ""
            return rest_gate.deferral(self.runtime, context, text=text, now=self.now(),
                                      event_key=event.scoped_key, source=event.source,
                                      capability=event.capability,
                                      body_clock=self.role_state.body_clock,
                                      turn_intent_bundle=turn_intent_bundle)
        except (TaskError, ValueError, KeyError, TypeError):
            return 0.0

    @outcome
    def platform_recall(self, notice):
        self.require_running()
        result = require(self.messages.recalls.accept(notice))
        participation = getattr(self.tools, "group_participation", None)
        if participation is not None:
            try:
                participation.admission.withdraw_observation(notice)
            except Exception:
                pass
        if getattr(self, "vision_cache", None) is not None:
            try:
                self.vision_cache.withdraw_message(notice)
            except Exception:
                pass
        if self.presence is not None and result.get("cancelled", 0):
            self.presence.stop_native_scope(
                notice.platform, notice.account_id, notice.kind, notice.native_scope_id)
        self.notify()
        return result

    @outcome
    def withdraw(self, context, event_key):
        self.require_running()
        batch_id = require(self.messages.withdraw(context, event_key))
        self.notify()
        return batch_id

    @outcome
    def cancel(self, context, batch_id):
        self.require_running()
        result = require(self.flow.cancel(context, batch_id))
        self.notify()
        return result

    @outcome
    def reset_conversation_window(self, window, *, reset_id):
        from companion_v2.conversation.reset import reset_window

        result = reset_window(self.runtime, window, reset_id=reset_id, at=self.now())
        if getattr(self, "foreground_prefix_cache", None) is not None:
            self.foreground_prefix_cache.invalidate_window(
                window,
                reset_at=str(result.get("reset_at") or ""),
            )
        if getattr(self, "reactive_prefix_store", None) is not None:
            self.reactive_prefix_store.invalidate_window(
                window,
                reset_at=str(result.get("reset_at") or ""),
            )
        batches = set(result["batches"])
        for work, worker in tuple(self._workers.values()):
            if work.batch_id in batches:
                worker.cancel()
        participation = getattr(self.tools, "group_participation", None)
        reset_at = str(result.get("reset_at") or "")
        if participation is not None:
            if not result["replayed"]:
                participation.admission.reset_window(window, reset_at=reset_at)
            for batch_id in batches:
                participation._frozen_turns.pop(batch_id, None)
        if not result["replayed"] and getattr(self, "vision_cache", None) is not None:
            try:
                self.vision_cache.reset_window(window, reset_at=reset_at)
            except Exception:
                pass
        if self.state == "running":
            for batch_id in batches:
                for task_id in self.flow._batch_tasks(batch_id):
                    require(self.tasks.discard_queued(task_id, reason="owner_closed"))
                self.flow._resolve(batch_id, "context_reset", expected=False)
        self.notify()
        return result

    def record_receipt(self, receipt):
        # This trusted accounting hook remains usable during draining, while storage is held.
        if self._storage_closed:
            return Outcome.failed("host_storage_closed", "receipt owner storage has been closed")
        owner = self.outbound if self.outbound.contains(receipt.part_id) else self.delivery
        result = owner.record_receipt(receipt)
        if owner is self.delivery and result.is_success and result.unwrap() == "delivered":
            self._mark_reaction_sent(receipt.part_id)
        self.notify()
        return result

    @outcome
    def reconcile_delivery(self, context, part_id):
        self.require_running()
        result = require(self.outbound.reconcile_task(context, part_id) if self.outbound.contains(part_id)
                         else self.flow.reconcile_delivery(context, part_id))
        if self.outbound.contains(part_id):
            self._mark_contact_sent(part_id, live_delivery=(getattr(result, "state", None) == "succeeded"))
        else:
            self._mark_reaction_sent(part_id)
        self.notify()
        return result

    def _mark_reaction_sent(self, part_id):
        if self.semantics is None:
            return
        try:
            if self.semantics.reactions.mark_sent(part_id):
                self.semantics.errors.pop("reaction_usage", None)
        except Exception as exc:
            # A confirmed platform receipt remains valid if accounting fails.
            self.semantics.errors["reaction_usage"] = getattr(exc, "code", type(exc).__name__)

    _POST_DELIVERY_SCHEDULED = object()

    def _spawn_post_delivery_task(self, coro, *, label="post_delivery"):
        """Track a bounded async side-channel task on the active loop without leaking."""
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            loop = self._driver.get_loop() if self._driver is not None else None
        if loop is None or loop.is_closed():
            if hasattr(coro, "close"):
                coro.close()
            return None

        def _attach():
            if loop.is_closed() or self._storage_closed:
                if hasattr(coro, "close"):
                    coro.close()
                return None
            task = loop.create_task(coro)
            self._post_delivery_tasks.add(task)

            def _done(done_task):
                self._post_delivery_tasks.discard(done_task)
                if done_task.cancelled():
                    return
                try:
                    done_task.result()
                except Exception as exc:
                    logger.warning(
                        "[CompanionV2] 投递后回调异常 label=%s error_type=%s",
                        label, type(exc).__name__,
                    )

            task.add_done_callback(_done)
            return task

        try:
            current_loop = asyncio.get_running_loop()
        except RuntimeError:
            current_loop = None
        if current_loop is loop:
            return _attach()
        try:
            handle = loop.call_soon_threadsafe(_attach)
            return handle if handle is not None else self._POST_DELIVERY_SCHEDULED
        except RuntimeError:
            if hasattr(coro, "close"):
                coro.close()
        return None

    def _extract_confirmed_background_delivery(self, delivery_id, *, check_freshness: bool = True):
        """Extract immutable confirmed-delivery display metadata for host sync & continuity.

        Enforces both ``/reset`` (``background_sequence`` + ``reset_at``) and live freshness
        (``<= 2h``) guardrails so stale or pre-reset historical deliveries never leak into
        active conversations or continuity buffers.
        """
        row = self.runtime.read_one(
            "SELECT rowid AS _rowid, * FROM background_deliveries WHERE delivery_id = ?",
            (delivery_id,),
        )
        if row is None or row["state"] != "delivered" or not row["delivered_at"]:
            return None
        owner = row["owner"]
        if owner not in (CONTACT_GROUP, AGENDA_OWNER, PHONE_NOTICE_OWNER, "device.notice"):
            return None
        try:
            request = DeliveryRequest.restore(row["request_json"])
            delivered_at = datetime.fromisoformat(row["delivered_at"])
            delivered_utc = normalize_utc(delivered_at, field="delivered_at")
            now_utc = normalize_utc(self.now(), field="live delivery clock")
        except (TypeError, ValueError, KeyError):
            return None
        if check_freshness and (now_utc - delivered_utc) > self._LIVE_DELIVERY_MAX_AGE:
            return None
        router = getattr(self.outbound, "private_account_router", None)
        actual_context = router.actual_context(delivery_id) if router is not None else None
        latest_reset_at = None
        seen_scopes = []
        for candidate_ctx in (request.context, actual_context):
            scope = getattr(candidate_ctx, "scope", None)
            if scope is None or scope in seen_scopes:
                continue
            seen_scopes.append(scope)
            try:
                saved_reset = reset_boundary(self.runtime, scope)
            except TaskError:
                return None
            if saved_reset is not None:
                if row["_rowid"] <= saved_reset["background_sequence"]:
                    return None
                try:
                    reset_utc = normalize_utc(datetime.fromisoformat(saved_reset["reset_at"]), field="reset_at")
                except (TypeError, ValueError, KeyError):
                    return None
                if delivered_utc <= reset_utc:
                    return None
                if latest_reset_at is None or saved_reset["reset_at"] > latest_reset_at:
                    latest_reset_at = saved_reset["reset_at"]
        owner_spec = self.outbound.owners.get(owner)
        if owner_spec is None or owner_spec.history_read is None:
            return None
        read_result = owner_spec.history_read(request, delivered_at)
        if not read_result.is_success:
            return None
        body = read_result.unwrap()
        return {
            "delivery_id": delivery_id,
            "owner": owner,
            "context": request.context,
            "actual_context": actual_context or request.context,
            "delivered_at": row["delivered_at"],
            "observed_at": stamp(now_utc),
            "reset_at": latest_reset_at,
            "text": body.text,
            "image_count": len(body.image_manifests),
            "image_caption": getattr(body, "image_caption", "") or "",
            "voice_speech": getattr(body, "voice_speech", "") or "",
            "voice_delivery_mode": getattr(body, "voice_delivery_mode", "") or "",
            "sequence": request.sequence + 1,
            "part_count": request.part_count,
        }

    def _record_proactive_self_utterance(self, confirmed):
        """Record confirmed background utterance into role-state self-utterance continuity."""
        if not isinstance(confirmed, dict):
            return ()
        text = (confirmed.get("text") or "").strip()
        if not text:
            text = (confirmed.get("voice_speech") or "").strip()
        if not text:
            return ()
        context = confirmed.get("actual_context") or confirmed.get("context")
        if context is None:
            return ()
        from companion_v2.role_work.state import continuity
        try:
            delivered_at = datetime.fromisoformat(confirmed["delivered_at"])
        except (TypeError, ValueError, KeyError):
            delivered_at = self.now()
        return continuity.record_self_utterance(
            self.runtime,
            context,
            text,
            at=delivered_at,
            scope_kind=context.scope.kind.value,
        )

    def _record_reaction_sent(self, delivery_id) -> bool:
        if self.semantics is None:
            return True
        try:
            if self.semantics.reactions.mark_contact_sent(delivery_id):
                self.semantics.errors.pop("reaction_usage", None)
            return True
        except Exception as exc:
            self.semantics.errors["reaction_usage"] = getattr(exc, "code", type(exc).__name__)
            return False

    async def _run_live_delivery_post_hooks(self, delivery_id):
        """Run off-loop post-delivery hooks (state stale, memory push, self-utterance, host sync)."""
        if self._storage_closed:
            return
        try:
            confirmed = await asyncio.to_thread(self._extract_confirmed_background_delivery, delivery_id)
        except Exception as exc:
            logger.debug("[CompanionV2] 主动投递元数据读取跳过 delivery=%s error_type=%s",
                         delivery_id, type(exc).__name__)
            return
        if confirmed is None or self._storage_closed:
            return
        if confirmed["owner"] == CONTACT_GROUP:
            mark_delivered = getattr(self.state_maintenance, "mark_proactive_delivered", None)
            if callable(mark_delivered):
                try:
                    await asyncio.to_thread(mark_delivered, delivery_id)
                except Exception as exc:
                    logger.debug("[CompanionV2] 主动投递状态刷新回调跳过 delivery=%s error_type=%s",
                                 delivery_id, type(exc).__name__)
            if not self._storage_closed:
                try:
                    await self.proactive.push_delivered_contact(delivery_id)
                except Exception as exc:
                    logger.warning("[CompanionV2] 主动投递记忆推送异常 delivery=%s error_type=%s",
                                   delivery_id, type(exc).__name__)
        if not self._storage_closed:
            try:
                await asyncio.to_thread(self._record_proactive_self_utterance, confirmed)
            except Exception as exc:
                logger.warning("[CompanionV2] 主动自述连续性写入失败 delivery=%s error_type=%s",
                               delivery_id, type(exc).__name__)
        callback = self.on_background_delivery_confirmed
        if callable(callback):
            try:
                outcome_cb = callback(confirmed)
                if asyncio.iscoroutine(outcome_cb):
                    await outcome_cb
            except Exception as exc:
                logger.warning(
                    "[CompanionV2] 主动投递宿主同步回调失败 delivery=%s error_type=%s",
                    delivery_id, type(exc).__name__,
                )

    def _run_live_delivery_post_hooks_sync(self, delivery_id):
        """Fallback live post-delivery hooks when invoked synchronously without a running event loop."""
        if self._storage_closed:
            return
        try:
            confirmed = self._extract_confirmed_background_delivery(delivery_id)
        except Exception as exc:
            logger.debug("[CompanionV2] 主动投递元数据读取跳过 delivery=%s error_type=%s",
                         delivery_id, type(exc).__name__)
            return
        if confirmed is None:
            return
        if confirmed["owner"] == CONTACT_GROUP:
            mark_delivered = getattr(self.state_maintenance, "mark_proactive_delivered", None)
            if callable(mark_delivered):
                try:
                    mark_delivered(delivery_id)
                except Exception as exc:
                    logger.debug("[CompanionV2] 主动投递状态刷新回调跳过 delivery=%s error_type=%s",
                                 delivery_id, type(exc).__name__)
        try:
            self._record_proactive_self_utterance(confirmed)
        except Exception as exc:
            logger.warning("[CompanionV2] 主动自述连续性写入失败 delivery=%s error_type=%s",
                           delivery_id, type(exc).__name__)
        callback = self.on_background_delivery_confirmed
        if callable(callback):
            try:
                outcome_cb = callback(confirmed)
                if asyncio.iscoroutine(outcome_cb):
                    outcome_cb.close()
            except Exception as exc:
                logger.warning(
                    "[CompanionV2] 主动投递宿主同步回调失败 delivery=%s error_type=%s",
                    delivery_id, type(exc).__name__,
                )

    def _mark_contact_sent(self, delivery_id, *, live_delivery: bool = True):
        with self._confirmed_in_receipt_tx_lock:
            already_confirmed = delivery_id in self._confirmed_in_receipt_tx
            if already_confirmed:
                self._confirmed_in_receipt_tx.discard(delivery_id)
        if not already_confirmed:
            self.proactive.delivery_confirmed(delivery_id)
        reaction_ok = self._record_reaction_sent(delivery_id)
        if not live_delivery:
            self.agenda_background.release_queue_pressure(at=self.now())
            return reaction_ok
        if self._spawn_post_delivery_task(
            self._run_live_delivery_post_hooks(delivery_id),
            label="live_delivery_post_hooks",
        ) is None:
            self._run_live_delivery_post_hooks_sync(delivery_id)
        self.agenda_background.release_queue_pressure(at=self.now())
        self.notify()
        return reaction_ok

    def _record_contact_delivery_receipt(self, request, receipt):
        if request.owner == CONTACT_GROUP:
            self.proactive.record_delivery_receipt(request, receipt)
            if receipt.status == "delivered":
                try:
                    self.proactive.delivery_confirmed(receipt.part_id)
                    with self._confirmed_in_receipt_tx_lock:
                        if len(self._confirmed_in_receipt_tx) > 512:
                            self._confirmed_in_receipt_tx.clear()
                        self._confirmed_in_receipt_tx.add(receipt.part_id)
                except Exception as error:
                    logger.warning(
                        "[CompanionV2] 主动投递事务内确认续排降级 delivery=%s error_type=%s",
                        receipt.part_id, type(error).__name__,
                    )
        elif request.owner == AGENDA_OWNER and receipt.status in ("not_sent", "failed", "cancelled", "expired", "dead_letter"):
            self.agenda_background.on_delivery_terminal_failure(
                request, reason=receipt.failure_code or receipt.status, at=self.now(),
            )

    def _record_delivery_terminal_failure(self, request, reason):
        if request.owner == AGENDA_OWNER:
            self.agenda_background.on_delivery_terminal_failure(request, reason=reason, at=self.now())
        elif request.owner == CONTACT_GROUP:
            self.proactive.record_delivery_terminal_failure(request, reason=reason)

    def _checkpoint_wal_stores(self):
        """Checkpoint main runtime WAL and any attached split configuration store."""
        result = None
        checkpoint = getattr(self.runtime, "checkpoint_passive", None)
        if callable(checkpoint):
            result = checkpoint()
        config_store = getattr(self.runtime, "configuration_store", None)
        if config_store is not None and config_store is not self.runtime:
            config_checkpoint = getattr(config_store, "checkpoint_passive", None)
            if callable(config_checkpoint):
                try:
                    config_checkpoint()
                except Exception as error:
                    logger.warning(
                        "[CompanionV2] Configuration SQLite WAL checkpoint failed error_type=%s",
                        type(error).__name__,
                    )
        return result

    @staticmethod
    def _report_wal_checkpoint(task):
        if task.cancelled():
            return
        try:
            task.result()
        except Exception as error:
            logger.warning("[CompanionV2] SQLite WAL checkpoint failed error_type=%s", type(error).__name__)

    def _run_periodic_telemetry_retention(self):
        """Archive cold telemetry, prune expired ephemeral metadata and terminal tasks, and incrementally reclaim pages."""
        from companion_v2.execution.retention import (
            DEFAULT_RETENTION_DAYS,
            PERIODIC_HIGH_WATER_RATIO,
            PERIODIC_LOW_WATER_RATIO,
        )
        from companion_v2.storage.history_archive import (
            DEFAULT_HISTORY_ARCHIVE_DAYS,
            archive_cold_history,
        )
        from companion_v2.storage.telemetry_archive import (
            DEFAULT_TELEMETRY_TTL_DAYS,
            archive_cold_telemetry,
            prune_expired_runtime_metadata,
        )
        from companion_v2.storage.tuning_config import active_telemetry_ttl_days

        now_at = self.now()
        from companion_v2.references.album_schedule import advance_album_schedules
        try:
            advance_album_schedules(self, now_at)
        except Exception as error:
            logger.warning("[CompanionV2] 定期检查相册副本失败 error_type=%s", type(error).__name__)
        ttl_days = active_telemetry_ttl_days(default=DEFAULT_TELEMETRY_TTL_DAYS)
        task_retention_days = max(DEFAULT_RETENTION_DAYS, int(ttl_days))
        archive_stats = archive_cold_telemetry(self.runtime, ttl_days=ttl_days, now=now_at)
        history_archive_stats = archive_cold_history(
            self.runtime,
            ttl_days=max(DEFAULT_HISTORY_ARCHIVE_DAYS, int(ttl_days)),
            now=now_at,
        )
        metadata_stats = prune_expired_runtime_metadata(self.runtime, ttl_days=ttl_days, now=now_at)
        task_prune = self.tasks.prune_terminal_tasks(
            retention_days=task_retention_days,
            high_water_ratio=PERIODIC_HIGH_WATER_RATIO,
            low_water_ratio=PERIODIC_LOW_WATER_RATIO,
            now=now_at,
        )
        freed_pages = 0
        did_work = (
            archive_stats.get("core_rows_archived", 0) > 0
            or archive_stats.get("live_core_rows_slimmed", 0) > 0
            or archive_stats.get("laya_payloads_archived", 0) > 0
            or history_archive_stats.get("total_archived", 0) > 0
            or metadata_stats.get("total_pruned", 0) > 0
            or task_prune.tasks_deleted > 0
        )
        has_freelist = False
        if not did_work:
            try:
                row = self.runtime.read_one("PRAGMA freelist_count", ())
                has_freelist = bool(row and int(row[0] or 0) > 0)
            except Exception:
                has_freelist = False
        if did_work or has_freelist:
            inc_vacuum = getattr(self.runtime, "incremental_vacuum", None)
            if callable(inc_vacuum):
                try:
                    freed_pages = int(inc_vacuum(self.TELEMETRY_RETENTION_VACUUM_PAGES) or 0)
                except Exception as error:
                    logger.warning(
                        "[CompanionV2] 定时增量页回收跳过 error_type=%s",
                        type(error).__name__,
                    )
            if did_work or freed_pages > 0:
                self._checkpoint_wal_stores()
        if did_work or freed_pages > 0:
            logger.info(
                "[CompanionV2] 定时冷遥测归档与历史清理完成 core_archived=%d live_slimmed=%d laya_archived=%d "
                "metadata_pruned=%d tasks_pruned=%d task_child_rows=%d freed_pages=%d ttl_days=%d",
                archive_stats.get("core_rows_archived", 0),
                archive_stats.get("live_core_rows_slimmed", 0),
                archive_stats.get("laya_payloads_archived", 0),
                metadata_stats.get("total_pruned", 0),
                task_prune.tasks_deleted,
                task_prune.child_rows_deleted,
                freed_pages,
                ttl_days,
            )
        return {
            "archive": archive_stats,
            "metadata_prune": metadata_stats,
            "task_prune": task_prune.as_dict(),
            "freed_pages": freed_pages,
        }

    @staticmethod
    def _report_telemetry_retention(task):
        if task.cancelled():
            return
        try:
            task.result()
        except Exception as error:
            logger.warning(
                "[CompanionV2] 定时冷遥测归档与元数据清理失败 error_type=%s",
                type(error).__name__,
            )

    def _load_reconcile_watermark(self) -> dict[str, str]:
        row = self.runtime.read_one(
            "SELECT value FROM runtime_metadata WHERE key = ?",
            (self._RECONCILE_WATERMARK_KEY,),
        )
        if row is None or not row["value"]:
            return {}
        try:
            saved = json.loads(row["value"])
        except (TypeError, ValueError):
            return {}
        if not isinstance(saved, dict):
            return {}
        return {
            key: str(value)
            for key, value in saved.items()
            if isinstance(key, str) and isinstance(value, str)
        }

    def _save_reconcile_watermark(self, watermark: dict[str, str]) -> None:
        with self.runtime.transaction() as connection:
            connection.execute(
                """INSERT INTO runtime_metadata(key, value) VALUES (?, ?)
                   ON CONFLICT(key) DO UPDATE SET value = excluded.value""",
                (self._RECONCILE_WATERMARK_KEY, json.dumps(watermark, ensure_ascii=False, sort_keys=True)),
            )

    def _query_reconcile_deliveries(self, *, cutoff: str, cursor_at: str, cursor_id: str):
        return self.runtime.read_all(
            """SELECT delivery_id, delivered_at FROM background_deliveries
               WHERE owner = ? AND state = 'delivered'
                 AND delivered_at IS NOT NULL AND delivered_at >= ?
                 AND (delivered_at > ? OR (delivered_at = ? AND delivery_id > ?))
               ORDER BY delivered_at ASC, delivery_id ASC LIMIT 32""",
            (CONTACT_GROUP, cutoff, cursor_at, cursor_at, cursor_id),
        )

    def _reconcile_contact_reactions(self):
        """Idempotently reconcile recent (<=24h) delivery & reaction accounting on startup/attach.

        Strictly uses ``live_delivery=False`` so restarts NEVER replay historical proactive
        messages into native conversations, external memory push, or self-utterance continuity.
        """
        watermark = self._load_reconcile_watermark()
        initial_watermark = dict(watermark)
        cutoff = stamp(normalize_utc(self.now(), field="reconcile clock") - self._RECONCILE_CONTACT_WINDOW)

        conf_at = watermark.get("confirmed_at", "")
        conf_id = watermark.get("confirmed_id", "")
        react_at = watermark.get("reactions_at", "")
        react_id = watermark.get("reactions_id", "")

        confirmed_scanned = 0
        reactions_scanned = 0

        if self.semantics is not None and (conf_at, conf_id) == (react_at, react_id):
            cur_at, cur_id = conf_at, conf_id
            reactions_ok = True
            while True:
                rows = self._query_reconcile_deliveries(cutoff=cutoff, cursor_at=cur_at, cursor_id=cur_id)
                if not rows:
                    break
                for row in rows:
                    delivery_id = row["delivery_id"]
                    delivered_at = row["delivered_at"]
                    confirmed_scanned += 1
                    reactions_scanned += 1
                    ok = self._mark_contact_sent(delivery_id, live_delivery=False)
                    cur_at, cur_id = delivered_at, delivery_id
                    watermark["confirmed_at"] = cur_at
                    watermark["confirmed_id"] = cur_id
                    if reactions_ok and ok:
                        watermark["reactions_at"] = cur_at
                        watermark["reactions_id"] = cur_id
                    elif not ok:
                        reactions_ok = False
                if len(rows) < 32:
                    break
        else:
            cur_at, cur_id = conf_at, conf_id
            while True:
                rows = self._query_reconcile_deliveries(cutoff=cutoff, cursor_at=cur_at, cursor_id=cur_id)
                if not rows:
                    break
                for row in rows:
                    confirmed_scanned += 1
                    self.proactive.delivery_confirmed(row["delivery_id"])
                    cur_at, cur_id = row["delivered_at"], row["delivery_id"]
                    watermark["confirmed_at"] = cur_at
                    watermark["confirmed_id"] = cur_id
                if len(rows) < 32:
                    break

            if self.semantics is not None:
                cur_at, cur_id = react_at, react_id
                reactions_ok = True
                while True:
                    rows = self._query_reconcile_deliveries(cutoff=cutoff, cursor_at=cur_at, cursor_id=cur_id)
                    if not rows:
                        break
                    for row in rows:
                        reactions_scanned += 1
                        ok = self._record_reaction_sent(row["delivery_id"])
                        cur_at, cur_id = row["delivered_at"], row["delivery_id"]
                        if reactions_ok and ok:
                            watermark["reactions_at"] = cur_at
                            watermark["reactions_id"] = cur_id
                        elif not ok:
                            reactions_ok = False
                    if len(rows) < 32:
                        break

        if watermark != initial_watermark:
            self._save_reconcile_watermark(watermark)
        self._last_reconcile_contact_stats = {
            "confirmed_scanned": confirmed_scanned,
            "reactions_scanned": reactions_scanned,
        }
        return self._last_reconcile_contact_stats

    def notify(self):
        """Wake the owning loop after a committed change, including worker writes."""
        loop = self._driver.get_loop() if self._driver is not None else None
        try:
            current_loop = asyncio.get_running_loop()
        except RuntimeError:
            current_loop = None
        if loop is not None and loop is not current_loop:
            # SQLite observations also notify from a worker. Event.set() must
            # run on its loop so waiter callbacks and cancellation stay valid.
            try:
                loop.call_soon_threadsafe(self._wake.set)
            except RuntimeError:
                if not loop.is_closed():
                    raise
            return
        self._wake.set()

    async def _execute(self, run):
        # The supervisor remembers only that a worker stopped; the turn's own
        # reply diagnosis needs the code the owner actually raised.
        lease, attention_note = None, ""
        try:
            if run.task.spec.kind == REPLY_KIND:
                attention = getattr(self, "role_attention", None)
                if attention is not None:
                    context = run.task.spec.context
                    lease = await attention.acquire(context, run.task.spec.task_id,
                                                    window=context.scope.kind.value)
                    attention_note = attention.note(lease)
                result = await self.generator.generate(run, attention_note=attention_note)
                if self.semantics is not None:
                    self.semantics.schedule_memory(run.task.spec.context)
                return result
            result = await self.delivery.deliver(run)
        except TaskError as error:
            self.flow.note_failure(run.task.task_id, error.code)
            raise
        finally:
            if lease is not None:
                self.role_attention.finish(lease)
        if result.result_ref:
            self._mark_reaction_sent(result.result_ref)
        if result.status == "succeeded" and run.task.spec.context.scope.kind is ScopeKind.PRIVATE:
            await self._consume_private_rest_backlog_after_reply(run.task.spec.context)
        return result

    async def _consume_private_rest_backlog_after_reply(self, context):
        """Clear any wake backlog once a real-time private reply is delivered while awake."""
        if self._storage_closed or context is None or context.scope.kind is not ScopeKind.PRIVATE:
            return

        def _consume_sync():
            from companion_v2.role_work.life import rest_gate

            now = self.now()
            if rest_gate.active_sleep_execution(self.runtime, context, now=now)["resting"]:
                return ()
            return rest_gate.consume(self.runtime, context, now=now, force=True)

        try:
            await asyncio.to_thread(_consume_sync)
        except Exception as exc:
            logger.warning(
                "[CompanionV2] 私聊回复后清算睡眠积压失败 error_type=%s",
                type(exc).__name__,
            )

    async def _run_in_thread(self, fn, *args, **kwargs):
        """Run blocking maintenance off-loop while tracking the worker thread for safe shutdown."""
        future = asyncio.ensure_future(asyncio.to_thread(fn, *args, **kwargs))
        self._thread_futures.add(future)

        def _discard(done_future):
            self._thread_futures.discard(done_future)
            if not done_future.cancelled():
                done_future.exception()

        future.add_done_callback(_discard)
        return await asyncio.shield(future)

    def _maintenance_rotation(self, loop) -> TickScheduler:
        """The ordered maintenance units of one drive pass, and its slice bound.

        These are exactly the calls this loop used to make unconditionally, in the
        same order and with the same deferred yields between them; only the bound
        is new. Units whose result means "more pages are ready right now" are named
        with ``BACKGROUND_UNIT_PREFIX`` so the sleep calculation still finds them.
        """

        def stage_bound_activity() -> StagedOffload:
            windows = tuple(self.state_maintenance.bindings.values())
            if not self.memory.activity.has_due_bindings(windows):
                return StagedOffload("skip")
            return StagedOffload("offload", scan=lambda: self.memory.activity.advance_bound(windows))

        async def bound_activity() -> None:
            windows = tuple(self.state_maintenance.bindings.values())
            if not self.memory.activity.has_due_bindings(windows):
                return
            await self._run_in_thread(self.memory.activity.advance_bound, windows)

        def stage_reflection() -> StagedOffload | None:
            tools = self.messages.tools
            participation = getattr(tools, "group_participation", None) if tools is not None else None
            if participation is None:
                return StagedOffload("skip")
            from companion_v2.conversation.participation import GroupParticipation, day_key as participation_day_key
            if not uses_default_method(participation, GroupParticipation, "advance_reflection"):
                return None
            day = participation_day_key(participation.tasks.now(), participation.messages.timezone_name)
            if day == participation._reflection_day:
                return StagedOffload("skip")
            return StagedOffload("offload", scan=participation.advance_reflection)

        async def advance_reflection() -> None:
            tools = self.messages.tools
            participation = getattr(tools, "group_participation", None) if tools is not None else None
            if participation is None:
                return
            from companion_v2.conversation.participation import GroupParticipation, day_key as participation_day_key

            if uses_default_method(participation, GroupParticipation, "advance_reflection"):
                day = participation_day_key(participation.tasks.now(), participation.messages.timezone_name)
                if day == participation._reflection_day:
                    return
                await asyncio.to_thread(participation.advance_reflection)
                return
            participation.advance_reflection()

        def stage_expression_style() -> StagedOffload | None:
            svc = self.expression_style
            if ("advance" in svc.__dict__
                    or type(svc).advance is not ExpressionStyleService.advance):
                return None
            if svc.closed or svc._advancing:
                return StagedOffload("skip")
            svc._reap_workers()
            from companion_v2.expression.style_service import KIND as EXPRESSION_KIND
            if svc.workers or EXPRESSION_KIND not in svc.gateway.router.profiles:
                return StagedOffload("skip")
            at = svc.tasks.now()
            if svc._next_discovery_at is not None and at < svc._next_discovery_at:
                return StagedOffload("skip")
            prev_discovery = svc._next_discovery_at
            svc._next_discovery_at = at + timedelta(seconds=60)
            bindings = tuple(svc.app.state_maintenance.bindings.values())
            svc._advancing = True

            def apply_expression(to_launch):
                svc._advancing = False
                if svc.closed or not to_launch:
                    return
                for work_key, context, instruction in to_launch:
                    existing = svc.workers.get(work_key)
                    if existing is not None and not existing.done():
                        continue
                    worker = asyncio.create_task(
                        svc.run(context, instruction), name="companion:expression-learn"
                    )
                    svc.workers[work_key] = worker
                    worker.add_done_callback(lambda done: svc.app.notify())

            def cleanup_expression():
                svc._advancing = False
                svc._next_discovery_at = prev_discovery

            return StagedOffload(
                "offload",
                scan=lambda: svc._discover_and_scan_sync(bindings, at, defer_launch=True),
                apply=apply_expression,
                cleanup=cleanup_expression,
            )

        async def advance_expression_style():
            # Honor tests that patch ``application.expression_style.advance`` directly.
            if ("advance" not in self.expression_style.__dict__
                    and type(self.expression_style).advance is ExpressionStyleService.advance):
                return await self.expression_style.advance_async()
            return self.expression_style.advance()

        async def advance_presence() -> None:
            await advance_presence_async(self.presence)

        def stage_contact_deliveries() -> StagedOffload:
            now = loop.time()
            if now < self._next_contact_delivery_check:
                return StagedOffload("skip", value=None)
            prev_check = self._next_contact_delivery_check
            self._next_contact_delivery_check = now + self.CONTACT_DELIVERY_INTERVAL_SECONDS
            return StagedOffload(
                "offload",
                scan=self.proactive.advance_deliveries,
                cleanup=lambda: setattr(self, "_next_contact_delivery_check", prev_check),
            )

        async def advance_contact_deliveries():
            # One second is the cadence the unconditional call already had; keeping
            # the gate inside the unit means a deferred slice delays it, not skips it.
            now = loop.time()
            if now < self._next_contact_delivery_check:
                return None
            self._next_contact_delivery_check = now + self.CONTACT_DELIVERY_INTERVAL_SECONDS
            return await asyncio.to_thread(self.proactive.advance_deliveries)

        return TickScheduler((
            TickUnit(self.BACKGROUND_UNIT_PREFIX + "planners",
                     lambda: advance_background_async(self.background, planners=False),
                     stage=lambda: stage_background(self.background, planners=False)),
            TickUnit("memory-schedule", lambda: advance_memory_schedule_async(self.memory_schedule),
                     stage=lambda: stage_memory_schedule(self.memory_schedule)),
            TickUnit("life-runtime", lambda: advance_life_runtime_async(self.life_runtime),
                     stage=lambda: stage_life_runtime(self.life_runtime)),
            TickUnit("phone-actions", lambda: advance_phone_actions_async(self.phone_actions),
                     stage=lambda: stage_phone_actions(self.phone_actions)),
            TickUnit("state-maintenance", lambda: advance_state_maintenance_async(self.state_maintenance),
                     stage=lambda: stage_state_maintenance(self.state_maintenance)),
            TickUnit("memory-activity", bound_activity, stage=stage_bound_activity),
            TickUnit("calendar-planning", lambda: advance_calendar_planning_async(self.calendar_planning),
                     stage=lambda: stage_calendar_planning(self.calendar_planning)),
            TickUnit("daily-outfit", lambda: advance_daily_outfit_async(self.daily_outfit),
                     stage=lambda: stage_daily_outfit(self.daily_outfit)),
            TickUnit("growth-progress", lambda: advance_growth_progress_async(self.growth_progress),
                     stage=lambda: stage_growth_progress(self.growth_progress)),
            TickUnit("self-review", lambda: advance_self_review_async(self.self_review),
                     stage=lambda: stage_self_review(self.self_review)),
            TickUnit("group-participation", advance_reflection, stage=stage_reflection),
            TickUnit("expression-style", advance_expression_style, stage=stage_expression_style),
            TickUnit("presence", advance_presence, stage=lambda: stage_presence(self.presence)),
            TickUnit("proactive-deliveries", advance_contact_deliveries, stage=stage_contact_deliveries),
            TickUnit("journal-schedule", lambda: advance_journal_schedule_async(self.journal_schedule),
                     stage=lambda: stage_journal_schedule(self.journal_schedule)),
            TickUnit(self.BACKGROUND_UNIT_PREFIX + "deliveries",
                     lambda: advance_background_async(self.background, planners=True),
                     stage=lambda: stage_background(self.background, planners=True)),
        ), budget_seconds=self.TICK_BUDGET_SECONDS, clock=loop.time)

    async def _reclaim_expired_reservations(self):
        """Return expired model reservations without owning the event loop.

        The pass reads every unconfirmed model call and follows its task and
        request rows, so on a long-lived store it is seconds of SQLite work in one
        transaction. It is maintenance, and the events, timers and page reads
        behind it must keep running, which is the same reason ``checkpoint_passive``
        already runs on a worker thread. ``StorageRuntime`` opens its connection
        with ``check_same_thread=False`` and serialises every statement on one
        RLock, so a worker thread is the supported shape; the driver awaits it
        rather than leaving it behind, which keeps the pass ordered with the rest
        of the loop and makes its fence check and released holds one transaction.

        A failed pass is never a reason to stop the companion: the holds it would
        have returned stay held until the next pass or the next startup, which is
        the state a superseded controller already leaves them in.
        """

        try:
            await self._run_in_thread(self.gateway.ledger.reclaim_expired, self.tasks)
        except TaskError as error:
            logger.debug("[CompanionV2] 模型过期预留回收跳过 code=%s", error.code)
        except Exception as error:
            logger.warning("[CompanionV2] 模型过期预留回收失败 error_type=%s", type(error).__name__)

    def _admit_foreground_work(self, active, limit):
        def slots_for(work):
            batch = self.messages.batch(work.batch_id)
            values = json.loads(batch["contributions_json"]).get("reply_settings", {}).get("settings", {})
            if (batch["generation_task_id"] == work.task_id and values.get("enabled", False)
                    and values.get("streaming_mode", "buffered") == "incremental"
                    and values.get("streaming", False) and self.tasks.limits.foreground_slots >= 2):
                return 2
            return 1

        used = sum(slots_for(work) for work in active)
        admitted = []
        for work in require(self.flow.advance(limit=limit, excluded=tuple(work.batch_id for work in active))):
            slots = slots_for(work)
            if used + slots > self.tasks.limits.foreground_slots:
                self.flow.defer(work.batch_id)
                continue
            used += slots
            admitted.append(work)
        return admitted

    async def _advance_foreground(self):
        require(await self._run_in_thread(self.tasks.check_generation))
        failed_foreground = []
        reaped = reap_done_workers(
            self._workers,
            extract=lambda pair: pair[1],
            on_error=lambda _task_id, pair, exc: failed_foreground.append(
                (pair[0], getattr(exc, "code", None) or "foreground_worker_failed")
            ),
            log=logger,
            label="foreground_worker",
        )
        for _task_id, (work, _worker), result in reaped:
            await self._run_in_thread(self.flow.completed, work.batch_id, result)
        for work, code in failed_foreground:
            await self._run_in_thread(
                self.flow.completed,
                work.batch_id,
                Outcome.failed(code, "foreground worker raised an unexpected exception"),
            )
        available = self.worker_limit - len(self._workers)
        if available > 0:
            active = tuple(work for work, _ in self._workers.values())
            for work in await self._run_in_thread(self._admit_foreground_work, active, available):
                worker = asyncio.create_task(self.runner.run(work.context, work.task_id),
                                             name="companion:flow:" + work.batch_id)
                self._workers[work.task_id] = (work, worker)
                worker.add_done_callback(lambda done: self.notify())

    def _next_drive_wake(self, excluded, *, check_flow):
        candidates = (
            self.flow.next_wake(excluded=excluded) if check_flow else None,
            self.memory_schedule.next_wake(),
            self.journal_schedule.next_wake(),
        )
        return min((deadline for deadline in candidates if deadline is not None), default=None)

    def _next_drive_wait(self, *, maintenance, deadline, now, overflow_streak: int, spin_streak: int):
        """Compute ``(timeout_seconds, next_overflow_streak, next_spin_streak, force_cooperative_yield)``.

        A slice that overflowed ``TICK_BUDGET_SECONDS`` or deferred on a transient
        SQLite lock never falls into a 0 ms busy-spin loop: it returns a bounded
        positive backoff so the shared asyncio loop can serve WebUI/HTTP I/O
        while still waking immediately on foreground ``self.notify()``.
        """
        sqlite_deferred = any(
            isinstance(value, dict) and value.get("deferred") == "sqlite_operational_error"
            for value in maintenance.results.values()
        )
        has_more_pages = any(
            bool(value) for name, value in maintenance.results.items()
            if name.startswith(self.BACKGROUND_UNIT_PREFIX)
        )
        raw_deadline = max(0.0, (deadline - now).total_seconds()) if deadline is not None else None
        deadline_due = raw_deadline is not None and raw_deadline <= 0.0

        max_yield = max(0.005, float(self.MAINTENANCE_OVERFLOW_YIELD_MAX_SECONDS))
        if not maintenance.completed:
            next_overflow = overflow_streak + 1
            base = (
                float(self.SQLITE_DEFERRED_YIELD_SECONDS)
                if sqlite_deferred
                else float(self.MAINTENANCE_OVERFLOW_YIELD_MIN_SECONDS)
            )
            yield_seconds = min(max_yield, max(0.005, base) * (2 ** min(next_overflow - 1, 4)))
            return yield_seconds, next_overflow, 0, next_overflow >= 3

        if has_more_pages or deadline_due:
            next_spin = spin_streak + 1
            if next_spin <= int(self.IMMEDIATE_SPIN_BURST_LIMIT):
                return 0.0, 0, next_spin, False
            base_spin = max(0.005, float(self.COOPERATIVE_SPIN_YIELD_SECONDS))
            yield_seconds = min(
                max_yield,
                base_spin * (2 ** min(next_spin - int(self.IMMEDIATE_SPIN_BURST_LIMIT) - 1, 4)),
            )
            return yield_seconds, 0, next_spin, next_spin >= int(self.IMMEDIATE_SPIN_BURST_LIMIT) + 3

        idle_cap = max(0.05, float(self.IDLE_TICK_INTERVAL_SECONDS))
        wait_seconds = min(raw_deadline, idle_cap) if raw_deadline is not None else idle_cap
        return wait_seconds, 0, 0, False

    async def _drive(self):
        loop = asyncio.get_running_loop()
        restarts = []
        while self.state == "running":
            try:
                if restarts:
                    require(await self._run_in_thread(self.tasks.check_generation))
                await self._drive_once()
                return
            except Exception as error:
                if self.state != "running":
                    return
                now = loop.time()
                restarts = [at for at in restarts if now - at < self.DRIVER_RESTART_WINDOW_SECONDS]
                fenced = is_supervisor_fencing_error(error)
                if fenced or len(restarts) >= len(self.DRIVER_RESTART_DELAYS_SECONDS):
                    self._fault_driver(error, reason="fenced" if fenced else "retry_exhausted")
                    if not fenced and self.on_driver_fault is not None:
                        try:
                            await asyncio.wait_for(self.on_driver_fault(self.failure_detail), timeout=8.0)
                        except Exception as notice_error:
                            logger.warning("[CompanionV2] 宿主故障通知未确认 error_type=%s",
                                           type(notice_error).__name__)
                    return
                delay = self.DRIVER_RESTART_DELAYS_SECONDS[len(restarts)]
                restarts.append(now)
                self._driver_retrying = True
                logger.warning(
                    "[CompanionV2] 后台循环异常，准备恢复 error_type=%s attempt=%d retry_seconds=%.1f",
                    type(error).__name__, len(restarts), delay,
                )
                await asyncio.sleep(delay)

    async def _drive_once(self):
        loop = asyncio.get_running_loop()
        if self._maintenance is None:
            self._maintenance = self._maintenance_rotation(loop)
        next_contact_schedule_check = 0.0
        next_wal_checkpoint = loop.time()
        next_telemetry_retention = loop.time() + self.TELEMETRY_RETENTION_INITIAL_DELAY_SECONDS
        next_budget_reclaim = loop.time() + self.BUDGET_RECLAIM_INTERVAL_SECONDS
        overflow_streak = 0
        spin_streak = 0
        while self.state == "running":
            self._wake.clear()
            try:
                await self._advance_foreground()
                # Receipt notifications first release completed delivery workers
                # and admit due parts. Planners run below, after send work starts.
                # The whole maintenance rotation is one bounded slice: the units and
                # their order are unchanged, but a pass that runs long leaves the
                # rest for the next one instead of holding the loop (see
                # ``companion_v2.host.tick_budget``). Every deadline below is read
                # from durable state, so it can be computed even when the unit that
                # would refresh that state was deferred.
                maintenance = await self._maintenance.advance()
                excluded = tuple(work.batch_id for work, _ in self._workers.values())
                deadline = await self._run_in_thread(
                    self._next_drive_wake, excluded, check_flow=len(self._workers) < self.worker_limit,
                )
                await asyncio.sleep(0)
                if loop.time() >= next_contact_schedule_check or self.contact_schedule.consume_urgent_reminder():
                    await self.contact_schedule.advance_async()
                    next_contact_schedule_check = loop.time() + self.CONTACT_SCHEDULE_INTERVAL_SECONDS
                await asyncio.sleep(0)
                if loop.time() >= next_wal_checkpoint:
                    checkpoint = getattr(self.runtime, "checkpoint_passive", None)
                    config_store = getattr(self.runtime, "configuration_store", None)
                    has_config_checkpoint = (
                        config_store is not None
                        and config_store is not self.runtime
                        and callable(getattr(config_store, "checkpoint_passive", None))
                    )
                    worker = self._wal_checkpoint_worker
                    if (callable(checkpoint) or has_config_checkpoint) and (worker is None or worker.done()):
                        worker = asyncio.create_task(asyncio.to_thread(self._checkpoint_wal_stores),
                                                     name="companion:sqlite-wal-checkpoint")
                        worker.add_done_callback(self._report_wal_checkpoint)
                        self._wal_checkpoint_worker = worker
                    next_wal_checkpoint = loop.time() + self.WAL_CHECKPOINT_INTERVAL_SECONDS
                if loop.time() >= next_telemetry_retention:
                    retention_worker = self._telemetry_retention_worker
                    if retention_worker is None or retention_worker.done():
                        retention_worker = asyncio.create_task(
                            asyncio.to_thread(self._run_periodic_telemetry_retention),
                            name="companion:sqlite-telemetry-retention",
                        )
                        retention_worker.add_done_callback(self._report_telemetry_retention)
                        self._telemetry_retention_worker = retention_worker
                    next_telemetry_retention = loop.time() + self.TELEMETRY_RETENTION_INTERVAL_SECONDS
                if loop.time() >= next_budget_reclaim:
                    # Maintenance, not a request path: a superseded or shutting-down
                    # controller simply leaves reclamation to the next startup.
                    await self._reclaim_expired_reservations()
                    next_budget_reclaim = loop.time() + self.BUDGET_RECLAIM_INTERVAL_SECONDS
                delivery_deadline = await self._run_in_thread(self.background.next_wake)
                if delivery_deadline is not None:
                    deadline = min(deadline, delivery_deadline) if deadline else delivery_deadline
                now = self.now()
                timeout, overflow_streak, spin_streak, force_yield = self._next_drive_wait(
                    maintenance=maintenance,
                    deadline=deadline,
                    now=now,
                    overflow_streak=overflow_streak,
                    spin_streak=spin_streak,
                )
                if self._driver_retrying:
                    self._driver_recoveries = (*self._recent_driver_recoveries(now), now)
                    self._driver_retrying = False
                if timeout == 0:
                    await asyncio.sleep(0)  # Bounded burst pages yield to intake, cancellation and other routes.
                    continue
                if force_yield and self._wake.is_set():
                    # Even if workers keep calling notify() during sustained budget
                    # overflow, yield a real timer slice so HTTP/WebUI handlers run.
                    await asyncio.sleep(min(timeout, float(self.MAINTENANCE_OVERFLOW_YIELD_MIN_SECONDS)))
                    continue
                try:
                    await asyncio.wait_for(self._wake.wait(), timeout=timeout)
                except asyncio.TimeoutError:
                    pass
            except StorageReaderBusyError:
                await asyncio.sleep(0.25)

    def _fault_driver(self, error, *, reason):
        self._driver_failure_reason = reason
        self.state = "faulted"
        self._record_failure(error, "host_dispatch_failed")
        # A failed coordinator closes intake and fences its live wrappers. It never retries effects.
        for _, worker in self._workers.values():
            worker.cancel()
        self.journal_schedule.cancel_running()
        self.memory_schedule.cancel_running()
        self.journal_triggers.cancel_running()
        self.life_runtime.cancel_running()
        self.state_maintenance.cancel_running()
        self.calendar_planning.cancel_running()
        self.daily_outfit.cancel_running()
        self.qzone_life_images.cancel_running()
        self.work_covers.cancel_running()
        self.growth_progress.cancel_running()
        self.self_review.cancel_running()
        self.expression_style.cancel_running()
        self.image_review_service.cancel_running()
        self.screen_interpretation.cancel_running()
        self.screen_peek.cancel_running()
        self.phone_actions.cancel_running()
        self.memory.activity.close()
        if self.memory.game is not None:
            self.memory.game.close()
        if self.presence is not None:
            self.presence.cancel_running()
        self.background.cancel()
        self.proactive.cancel_running()
        self.contact_schedule.cancel_running()
        self.provider_registry.close()

    @property
    def active_handles(self):
        return ((self.semantics.active_handles if self.semantics else ()) + self.runner.active_handles + self.journal_writer.active_handles + self.memory_reflection.active_handles
                + self.role_reader.active_handles + self.life_runtime.active_handles
                + self.state_maintenance.active_handles + self.calendar_planning.active_handles + self.daily_outfit.active_handles
                + self.qzone_life_images.active_handles
                + self.work_covers.active_handles
                + self.growth_progress.active_handles
                + self.self_review.active_handles
                + self.expression_style.active_handles
                + self.expression_draft_review.active_handles
                + (self.presence.active_handles if self.presence else ())
                + self.background.active_handles + self.memory_schedule.active_handles
                + self.proactive.active_handles + self.contact_schedule.active_handles
                + self.journal_triggers.active_handles + self.journal_schedule.active_handles
                + self.image_review_service.active_handles
                + self.image_narration.active_handles
                + self.video_narration.active_handles
                + self.poke_reply_model.active_handles + tuple(self.poke_context_tasks)
                + self.screen_interpretation.active_handles
                + self.screen_peek.active_handles
                + self.phone_actions.active_handles
                + self.authoring.active_handles
                + (self.external.runner.active_handles if self.external else ()))

    async def close(self, *, grace_seconds=0.1):
        if type(grace_seconds) not in (int, float) or not 0 <= grace_seconds <= 2:
            raise ValueError("shutdown grace must be bounded")
        async with self._closing:
            if self.state == "stopped":
                return ShutdownReport(self.state, (), self._storage_closed)
            self.state = "draining"
            if self.semantics is not None:
                await self.semantics.close()
            self.provider_registry.close()
            if self._driver is not None:
                self._driver.cancel()
                await asyncio.gather(self._driver, return_exceptions=True)
            if self._wal_checkpoint_worker is not None:
                await asyncio.gather(self._wal_checkpoint_worker, return_exceptions=True)
                self._wal_checkpoint_worker = None
            if self._telemetry_retention_worker is not None:
                await asyncio.gather(self._telemetry_retention_worker, return_exceptions=True)
                self._telemetry_retention_worker = None
            pending_threads = tuple(future for future in self._thread_futures if not future.done())
            if pending_threads:
                await asyncio.wait(pending_threads, timeout=5.0)
            workers = tuple(worker for _, worker in self._workers.values())
            if workers:
                _, pending = await asyncio.wait(workers, timeout=grace_seconds)
                for worker in pending:
                    worker.cancel()
                if pending:
                    await asyncio.wait(pending, timeout=0.25)
            await self.runner.close()
            if self.poke_context_tasks:
                await asyncio.wait(tuple(self.poke_context_tasks), timeout=1.0)
            if self._post_delivery_tasks:
                _, pending_post = await asyncio.wait(tuple(self._post_delivery_tasks), timeout=1.0)
                for post_task in pending_post:
                    post_task.cancel()
                if pending_post:
                    await asyncio.wait(pending_post, timeout=0.25)
            await self.poke_reply_model.close()
            await self.authoring.close()
            await self.background.close(grace_seconds=grace_seconds)
            await self.life_runtime.close()
            await self.state_maintenance.close()
            await self.calendar_planning.close()
            await self.daily_outfit.close()
            await self.qzone_life_images.close()
            await self.work_covers.close()
            await self.growth_progress.close()
            await self.self_review.close()
            await self.expression_style.close()
            await self.expression_draft_review.close()
            await self.image_review_service.close()
            await self.context_image_caption.close()
            await self.image_narration.close()
            if getattr(self, "vision_cache", None) is not None:
                await self.vision_cache.close()
            await self.video_narration.close()
            await self.screen_interpretation.close()
            await self.screen_peek.close()
            await self.phone_actions.close()
            self.memory.activity.close()
            if self.memory.game is not None:
                self.memory.game.close()
            if self.presence is not None:
                await self.presence.close()
            await self.role_reader.close()
            await self.journal_schedule.close()
            await self.memory_schedule.close()
            await self.journal_triggers.close()
            await self.journal_writer.close()
            await self.memory_reflection.close()
            await self.proactive.close()
            await self.contact_schedule.close()
            if getattr(self, "foreground_prefix_cache", None) is not None:
                await self.foreground_prefix_cache.close()
            if getattr(self, "reactive_prefix_store", None) is not None:
                await self.reactive_prefix_store.close()
            if self._image_migration_task is not None and not self._image_migration_task.done():
                self._image_migration_task.cancel()
                await asyncio.gather(self._image_migration_task, return_exceptions=True)
            self._image_migration_task = None
            if self.external is not None:
                await self.external.close()
            for task_id, (_, worker) in tuple(self._workers.items()):
                if worker.done():
                    self._workers.pop(task_id, None)
                    if not worker.cancelled():
                        worker.exception()
            handles = self.active_handles
            if not handles and not self._workers and not self.background.pending:
                self.state = "stopped"
                if self.owns_runtime:
                    # Draining readers can take seconds; never do it on the loop.
                    await asyncio.to_thread(self.runtime.close)
                    self._storage_closed = True
                # An externally owned runtime keeps both stores for stopped views.
            return ShutdownReport(self.state, handles, self._storage_closed)
