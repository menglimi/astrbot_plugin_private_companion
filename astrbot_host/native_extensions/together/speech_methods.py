"""V2 together speech services."""
from __future__ import annotations
from .common import *
from companion_v2.runtime.windows_job_object import attach_process_to_host_job

_VOICE_POLICY_UNSET = object()
_HANGUL_RE = re.compile(r'[\uac00-\ud7af\u1100-\u11ff\u3130-\u318f]')
_KANA_RE = re.compile(r'[\u3040-\u30ff]')
_HAN_RE = re.compile(r'[\u4e00-\u9fff]')
_LATIN_RE = re.compile(r'[A-Za-z]')

_CALL_TTS_LANGUAGE_ALIASES = {
    '': CALL_TTS_LANGUAGE_FOLLOW,
    'follow': CALL_TTS_LANGUAGE_FOLLOW,
    'follow_plugin': CALL_TTS_LANGUAGE_FOLLOW,
    'follow_plugin_tts': CALL_TTS_LANGUAGE_FOLLOW,
    'plugin': CALL_TTS_LANGUAGE_FOLLOW,
    'default': CALL_TTS_LANGUAGE_FOLLOW,
    'zh': 'zh',
    'cn': 'zh',
    'chinese': 'zh',
    'zh-cn': 'zh',
    'zh-hans': 'zh',
    'zh-tw': 'zh',
    'ja': 'ja',
    'jp': 'ja',
    'japanese': 'ja',
    'ja-jp': 'ja',
    'en': 'en',
    'eng': 'en',
    'english': 'en',
    'en-us': 'en',
    'en-gb': 'en',
    'ko': 'ko',
    'kr': 'ko',
    'korean': 'ko',
    'ko-kr': 'ko',
    'auto': 'auto',
}

_TTS_LANGUAGE_META = {
    'zh': ('zh-CN', '中文'),
    'ja': ('ja-JP', '日语'),
    'en': ('en-US', '英语'),
    'ko': ('ko-KR', '韩语'),
}


class TogetherSpeechMethods:

    @staticmethod
    def _normalize_stt_mode(value: Any) -> str:
        mode = str(value or 'auto').strip().lower()
        return mode if mode in {'auto', 'browser', 'astrbot'} else 'auto'

    @staticmethod
    def _normalize_call_tts_language(value: Any) -> str:
        raw = str(value or '').strip().lower().replace('_', '-')
        if raw in _CALL_TTS_LANGUAGE_ALIASES:
            return _CALL_TTS_LANGUAGE_ALIASES[raw]
        underscored = raw.replace('-', '_')
        if underscored in _CALL_TTS_LANGUAGE_ALIASES:
            return _CALL_TTS_LANGUAGE_ALIASES[underscored]
        if raw.startswith('zh-'):
            return 'zh'
        if raw.startswith('ja-'):
            return 'ja'
        if raw.startswith('en-'):
            return 'en'
        if raw.startswith('ko-'):
            return 'ko'
        return CALL_TTS_LANGUAGE_FOLLOW

    @staticmethod
    def _detect_tts_script_language(text: str) -> str:
        raw = str(text or '').strip()
        if not raw:
            return ''
        # Strip bracketed FishAudio / stage cues like [落ち着いた声で] or <whisper> before script detection
        cleaned = re.sub(r'\[[^\]\r\n]{1,40}\]', ' ', raw)
        cleaned = re.sub(r'</?[a-zA-Z0-9_-]+[^>]*>', ' ', cleaned).strip()
        sample = cleaned or raw
        if _HANGUL_RE.search(sample):
            return 'ko'
        if _KANA_RE.search(sample):
            return 'ja'
        if _HAN_RE.search(sample):
            return 'zh'
        if len(_LATIN_RE.findall(sample)) >= 2:
            return 'en'
        return ''

    @staticmethod
    def _provider_stt_id(provider: Any) -> str:
        try:
            meta = provider.meta() if callable(getattr(provider, 'meta', None)) else None
        except Exception:
            meta = None
        config = getattr(provider, 'provider_config', None) or getattr(provider, 'config', None) or {}
        for value in (
            meta.get('id') if isinstance(meta, dict) else getattr(meta, 'id', ''),
            config.get('id') if isinstance(config, dict) else getattr(config, 'id', ''),
            config.get('provider_id') if isinstance(config, dict) else getattr(config, 'provider_id', ''),
            getattr(provider, 'provider_id', ''),
            getattr(provider, 'id', ''),
        ):
            cleaned = _single_line(value, 160)
            if cleaned:
                return cleaned
        return ''

    def _get_deepseek_asr_provider(self) -> Any | None:
        from .deepseek_asr import DeepSeekASRProvider, resolve_deepseek_asr_credentials
        creds = resolve_deepseek_asr_credentials(
            getattr(self, 'context', None),
            explicit_api_key=str(getattr(self, 'deepseek_asr_api_key', '') or '').strip(),
            explicit_api_base=str(getattr(self, 'deepseek_asr_api_base', '') or '').strip(),
        )
        if creds is None:
            return None
        api_key, api_base, proxy = creds
        probe = DeepSeekASRProvider(api_key=api_key, api_base=api_base, proxy=proxy)
        fingerprint = probe.credential_fingerprint()
        cached = getattr(self, '_deepseek_asr_provider_cache', None)
        if isinstance(cached, tuple) and len(cached) == 2 and cached[0] == fingerprint:
            return cached[1]
        self._deepseek_asr_provider_cache = (fingerprint, probe)
        return probe

    def _get_stt_provider_by_id(self, provider_id: str) -> Any | None:
        target = str(provider_id or '').strip()
        if not target:
            return None
        if target.lower() in {'deepseek_asr', 'builtin:deepseek_asr'}:
            provider = self._get_deepseek_asr_provider()
            if provider is None:
                warned = getattr(self, '_provider_warn_ids', None)
                if isinstance(warned, set) and target not in warned:
                    warned.add(target)
                    logger.warning('[TogetherCompanion] DeepSeek ASR 未找到可用 API Key，请检查 AstrBot 的 DeepSeek 提供方或填写专属密钥')
            return provider

        # 1. Inspect AstrBot's live STT provider inventory first without touching text providers
        #    or emitting AstrBot Core "[WARN] Provider not found" spam.
        pm = getattr(getattr(self, 'context', None), 'provider_manager', None)
        has_pm_stt_inventory = False
        if pm is not None:
            stt_insts = getattr(pm, 'stt_provider_insts', None)
            if isinstance(stt_insts, (list, tuple, set)):
                has_pm_stt_inventory = True
                for candidate in stt_insts:
                    if callable(getattr(candidate, 'get_text', None)) and self._provider_stt_id(candidate) == target:
                        return candidate
            inst_map = getattr(pm, 'inst_map', None)
            if isinstance(inst_map, dict):
                has_pm_stt_inventory = True
                mapped = inst_map.get(target)
                if mapped is not None and callable(getattr(mapped, 'get_text', None)):
                    return mapped

        # 2. When provider_manager is absent (or does not expose STT inventory), query context.get_provider_by_id
        #    directly rather than routing through kind='text' (which silently drops all STT providers).
        getter = getattr(getattr(self, 'context', None), 'get_provider_by_id', None)
        if not has_pm_stt_inventory and callable(getter):
            try:
                candidate = getter(target)
            except Exception as exc:
                logger.debug('[TogetherCompanion] 按 ID 查询 STT Provider 失败: id=%s error=%s', target[:80], exc)
                candidate = None
            if candidate is not None and callable(getattr(candidate, 'get_text', None)):
                return candidate
        elif not has_pm_stt_inventory:
            lister = getattr(getattr(self, 'context', None), 'get_all_stt_providers', None)
            if callable(lister):
                try:
                    for candidate in list(lister() or ()):
                        if callable(getattr(candidate, 'get_text', None)) and self._provider_stt_id(candidate) == target:
                            return candidate
                except Exception as exc:
                    logger.debug('[TogetherCompanion] 读取 STT Provider 列表失败: id=%s error=%s', target[:80], exc)

        warned = getattr(self, '_provider_warn_ids', None)
        if isinstance(warned, set) and target not in warned:
            warned.add(target)
            logger.warning('[TogetherCompanion] 配置的 STT Provider 不存在或已下线: id=%s', _single_line(target, 80))
        return None

    def _get_cep_stt_provider(self) -> Any | None:
        """Fallback STT adapter backed by enabled CEP v2 ``audio.transcribe`` service providers."""
        from pathlib import Path
        from astrbot_host.extension_bus import extension_bus_for

        ctx = getattr(self, 'context', None)
        controller = getattr(self, 'controller', None)
        bus = extension_bus_for(ctx) or (extension_bus_for(controller) if controller is not None else None)
        if bus is None or not hasattr(bus, 'service_providers') or not bus.service_providers.has_providers('audio.transcribe'):
            return None

        api = None
        if controller is not None and not getattr(controller, '_terminated', False):
            try:
                from astrbot_host.integration_registry import UnifiedCompanionExtensionAPI
                api = UnifiedCompanionExtensionAPI(controller, claim=False)
            except Exception:
                api = None

        if api is not None:
            services = api.list_service_providers('audio.transcribe')
            active_enabled = [item for item in services if item.get('active') and item.get('enabled')]
            if not active_enabled:
                return None
            primary = active_enabled[0]
            provider_id = str(primary.get('provider_id') or 'cep.audio.transcribe')
            display_name = str(primary.get('display_name') or provider_id)
        else:
            entries = bus.service_providers.active_entries('audio.transcribe')
            if not entries:
                return None
            provider_id = entries[0].provider_id
            display_name = entries[0].display_name

        class _CepAudioTranscribeProvider:
            def __init__(self, pid: str, label: str, host_api: Any, host_bus: Any):
                self._pid = pid
                self._label = label
                self._api = host_api
                self._bus = host_bus

            def meta(self) -> dict[str, str]:
                return {'id': self._pid, 'model': self._label, 'type': 'cep_audio_transcribe'}

            async def get_text(self, file_path: str) -> str:
                raw_bytes = b''
                try:
                    path = Path(str(file_path))
                    if path.is_file() and path.stat().st_size <= 15 * 1024 * 1024:
                        raw_bytes = await asyncio.to_thread(path.read_bytes)
                except OSError:
                    raw_bytes = b''
                req = {
                    'audio_bytes': raw_bytes,
                    'mime_type': 'audio/wav',
                    'file_path': str(file_path),
                    'mode': 'simple',
                    'purpose': 'together_call',
                    'timeout_seconds': 25.0,
                }
                if self._api is not None:
                    result = await self._api.invoke_service_provider('audio.transcribe', req, timeout_seconds=25.0)
                else:
                    result = await self._bus.invoke_service_provider('audio.transcribe', req, timeout_seconds=25.0)
                if isinstance(result, dict) and result.get('ok') is True:
                    return str(result.get('transcript') or result.get('rich_text') or '').strip()
                return ''

        return _CepAudioTranscribeProvider(provider_id, display_name, api, bus)

    def _room_stt_provider(self, room: RoomSession | None) -> Any | None:
        provider_id = str(getattr(self, 'stt_provider_id', '') or '').strip()
        if provider_id:
            return self._get_stt_provider_by_id(provider_id)
        if room is None or room.native_v2 is None:
            return self._get_stt_provider()
        getter = getattr(self.context, 'get_using_stt_provider', None)
        try:
            provider = getter(self._room_umo(room)) if callable(getter) else None
        except Exception:
            provider = None
        if callable(getattr(provider, 'get_text', None)):
            return provider
        return self._get_cep_stt_provider()

    @staticmethod
    def _provider_tts_id(provider: Any) -> str:
        try:
            meta = provider.meta() if callable(getattr(provider, 'meta', None)) else None
        except Exception:
            meta = None
        config = getattr(provider, 'provider_config', None) or getattr(provider, 'config', None) or {}
        for value in (
            meta.get('id') if isinstance(meta, dict) else getattr(meta, 'id', ''),
            config.get('id') if isinstance(config, dict) else getattr(config, 'id', ''),
            config.get('provider_id') if isinstance(config, dict) else getattr(config, 'provider_id', ''),
            getattr(provider, 'provider_id', ''),
            getattr(provider, 'id', ''),
        ):
            cleaned = _single_line(value, 160)
            if cleaned:
                return cleaned
        return ''

    def _get_tts_provider_by_id(self, provider_id: str) -> Any | None:
        from companion_v2.conversation.voice_reply import parse_tts_provider_chain

        candidates = parse_tts_provider_chain(provider_id)
        if not candidates:
            return None
        lister = getattr(self.context, 'get_all_tts_providers', None)
        lister_succeeded = False
        has_anonymous = False
        if callable(lister):
            try:
                providers = [
                    provider for provider in list(lister() or ())
                    if callable(getattr(provider, 'get_audio', None))
                ]
                lister_succeeded = True
            except Exception as exc:
                logger.debug('[TogetherCompanion] 读取 TTS Provider 列表失败: id=%s error=%s', str(provider_id)[:80], type(exc).__name__)
                providers = []
            by_id: dict[str, Any] = {}
            for provider in providers:
                pid = self._provider_tts_id(provider)
                if pid:
                    if pid not in by_id:
                        by_id[pid] = provider
                else:
                    has_anonymous = True
            for target in candidates:
                matched = by_id.get(target)
                if matched is not None:
                    return matched
        if len(candidates) == 1 and (not lister_succeeded or has_anonymous):
            provider = self._get_provider_by_id(candidates[0])
            return provider if provider is not None and callable(getattr(provider, 'get_audio', None)) else None
        return None

    def _companion_voice_policy(self, room: RoomSession | None) -> Any | None:
        controller = getattr(self, 'controller', None)
        if controller is None:
            return None
        try:
            from astrbot_host.native_extensions import together_voice_policy
            from .native_context import current_room_context

            application = context = None
            if room is not None and room.native_v2 is not None:
                resolved = current_room_context(self, room)
                if resolved is None:
                    return None
                application, context = resolved.application, resolved.context
            else:
                user_id = _single_line(getattr(room, 'user_id', '') if room is not None else '', 80) or self._resolve_primary_user_id()
                if user_id:
                    from astrbot_host.mobile_together import MobileTogetherBridge
                    target = MobileTogetherBridge(controller)._target_context(user_id)
                    if target is not None:
                        _session, application, context = target
                if application is None or context is None:
                    session = getattr(controller, 'session', None) or getattr(controller, 'last_session', None)
                    if session is not None:
                        application = getattr(session, 'application', None)
                        context = getattr(getattr(session, 'profile', None), 'target', None)
            now = controller.now() if callable(getattr(controller, 'now', None)) else None
            return together_voice_policy(application, context, now=now)
        except Exception as exc:
            logger.debug('[TogetherCompanion] 读取陪伴语音配置失败，回退默认 TTS 链路: %s', _single_line(exc, 160))
            return None

    def _room_call_tts_language_setting(self, room: RoomSession | None) -> str:
        if room is not None:
            raw = getattr(room, 'call_tts_language', '')
            if raw:
                return self._normalize_call_tts_language(raw)
        return self._normalize_call_tts_language(getattr(self, 'call_tts_language', CALL_TTS_LANGUAGE_FOLLOW))

    def _plugin_tts_language(self, room: RoomSession | None, *, policy: Any=_VOICE_POLICY_UNSET) -> str:
        resolved_policy = self._companion_voice_policy(room) if policy is _VOICE_POLICY_UNSET else policy
        if resolved_policy is not None:
            lang = self._normalize_call_tts_language(getattr(resolved_policy, 'language', ''))
            if lang in {'zh', 'ja', 'en', 'ko'}:
                return lang
        if room is not None and room.native_v2 is not None:
            lang = self._normalize_call_tts_language(getattr(room.native_v2, 'tts_language', ''))
            if lang in {'zh', 'ja', 'en', 'ko'}:
                return lang
        browser_lang = self._normalize_call_tts_language(getattr(self, 'browser_language', 'zh-CN'))
        return browser_lang if browser_lang in {'zh', 'ja', 'en', 'ko'} else 'zh'

    def _effective_room_tts_language(self, room: RoomSession | None, *, policy: Any=_VOICE_POLICY_UNSET) -> str:
        """Return effective target TTS language ('zh'|'ja'|'en'|'ko') or '' for 'auto'."""
        setting = self._room_call_tts_language_setting(room)
        if setting == 'auto':
            return ''
        if setting in {'zh', 'ja', 'en', 'ko'}:
            return setting
        return self._plugin_tts_language(room, policy=policy)

    def _room_voice_config(self, room: RoomSession | None, *, spoken_text: str='', policy: Any=_VOICE_POLICY_UNSET, target_language: str='') -> dict[str, Any]:
        if target_language in {'zh', 'ja', 'en', 'ko'}:
            return {'voice_language': target_language}
        if spoken_text:
            detected = self._detect_tts_script_language(spoken_text)
            if detected:
                return {'voice_language': detected}
        setting = self._room_call_tts_language_setting(room)
        if setting in {'zh', 'ja', 'en', 'ko'}:
            return {'voice_language': setting}
        if setting == 'auto':
            return self._companion_realtime_voice_config()
        resolved_policy = self._companion_voice_policy(room) if policy is _VOICE_POLICY_UNSET else policy
        if resolved_policy is not None:
            return {'voice_language': resolved_policy.language}
        if room is not None and room.native_v2 is not None:
            return {'voice_language': room.native_v2.tts_language}
        return self._companion_realtime_voice_config()

    def _room_tts_provider(self, room: RoomSession | None, *, spoken_text: str='', policy: Any=_VOICE_POLICY_UNSET, target_language: str='') -> Any | None:
        explicit_id = str(getattr(self, 'tts_provider_id', '') or '').strip()
        if explicit_id:
            explicit = self._get_tts_provider_by_id(explicit_id)
            if explicit is not None:
                return explicit
        resolved_policy = self._companion_voice_policy(room) if policy is _VOICE_POLICY_UNSET else policy
        if resolved_policy is not None:
            detected = self._detect_tts_script_language(spoken_text) if spoken_text else ''
            channel = (
                'group'
                if (room is not None and room.native_v2 is not None and room.native_v2.scope_kind == 'group')
                else 'private'
            )
            from companion_v2.conversation.voice_reply import parse_tts_provider_chain

            seen_ids: set[str] = set()
            ordered_chain: list[str] = []
            for language in (detected, target_language, resolved_policy.language):
                if not language:
                    continue
                chain_fn = getattr(resolved_policy, 'provider_chain_for_language', None)
                if callable(chain_fn):
                    chain = parse_tts_provider_chain(chain_fn(channel, language))
                else:
                    chain = parse_tts_provider_chain(resolved_policy.provider_for_language(channel, language))
                for candidate_id in chain:
                    if not candidate_id or candidate_id in seen_ids:
                        continue
                    seen_ids.add(candidate_id)
                    ordered_chain.append(candidate_id)
            if ordered_chain:
                provider = self._get_tts_provider_by_id(",".join(ordered_chain))
                if provider is not None:
                    return provider
        if room is None or room.native_v2 is None:
            return self._get_tts_provider()
        provider_id = room.native_v2.tts_provider_id
        if provider_id:
            provider = self._get_tts_provider_by_id(provider_id)
        else:
            getter = getattr(self.context, 'get_using_tts_provider', None)
            try:
                provider = getter(self._room_umo(room)) if callable(getter) else None
            except Exception:
                return None
        return provider if callable(getattr(provider, 'get_audio', None)) else None

    def _get_stt_provider(self) -> Any | None:
        provider_id = str(getattr(self, 'stt_provider_id', '') or '').strip()
        if provider_id:
            return self._get_stt_provider_by_id(provider_id)
        getter = getattr(self.context, 'get_using_stt_provider', None)
        try:
            provider = getter() if callable(getter) else None
        except Exception:
            provider = None
        if callable(getattr(provider, 'get_text', None)):
            return provider
        return self._get_cep_stt_provider()

    def _stt_unavailable_message(self) -> str:
        if str(getattr(self, 'stt_provider_id', '') or '').strip():
            return '选中的语音识别提供商当前不可用，请在陪伴小屋的「一起房间 → 语音链路」检查 STT 选择及提供商是否启用、加载成功。也可以先输入文字。'
        return '当前房间未接通语音识别。请在陪伴小屋的「一起房间 → 语音链路」选择 STT 提供商（支持 stepaudio_asr / deepseek_asr 等），或启用 AstrBot 当前会话的默认 STT。也可以先输入文字。'

    def _get_tts_provider(self) -> Any | None:
        provider = self._get_tts_provider_by_id(self.tts_provider_id)
        if provider is not None:
            return provider
        getter = getattr(self.context, 'get_using_tts_provider', None)
        try:
            provider = getter() if callable(getter) else None
            return provider if provider is not None and hasattr(provider, 'get_audio') else None
        except Exception:
            return None

    @staticmethod
    def _companion_tts_browser_language(config: Any) -> str:
        if not isinstance(config, dict) or config.get('available') is False:
            return DEFAULT_TTS_BROWSER_LANGUAGE
        browser_language = str(config.get('browser_language') or '').strip()
        if browser_language:
            return browser_language
        voice_language = str(config.get('voice_language') or '').strip().lower().replace('_', '-')
        if voice_language in {'ja', 'jp', 'japanese'} or voice_language.startswith('ja-'):
            return 'ja-JP'
        if voice_language in {'ko', 'kr', 'korean'} or voice_language.startswith('ko-'):
            return 'ko-KR'
        if voice_language in {'zh', 'cn', 'chinese'} or voice_language.startswith('zh-'):
            return 'zh-CN'
        if voice_language == 'en-gb':
            return 'en-GB'
        if voice_language in {'en', 'eng', 'english'} or voice_language.startswith('en-'):
            return 'en-US'
        return DEFAULT_TTS_BROWSER_LANGUAGE

    @staticmethod
    def _direct_voice_language(config: Any) -> tuple[str, str]:
        if not isinstance(config, dict) or config.get('available') is False:
            return ('', '')
        voice_language = str(config.get('voice_language') or '').strip().lower().replace('_', '-')
        browser_language = str(config.get('browser_language') or '').strip().lower().replace('_', '-')
        aliases = {
            'ja': ('ja-JP', '日语'), 'jp': ('ja-JP', '日语'), 'japanese': ('ja-JP', '日语'), 'ja-jp': ('ja-JP', '日语'),
            'en': ('en-US', '英语'), 'eng': ('en-US', '英语'), 'english': ('en-US', '英语'), 'en-us': ('en-US', '英语'), 'en-gb': ('en-GB', '英语'),
            'ko': ('ko-KR', '韩语'), 'kr': ('ko-KR', '韩语'), 'korean': ('ko-KR', '韩语'), 'ko-kr': ('ko-KR', '韩语'),
        }
        direct = aliases.get(voice_language)
        if direct:
            return direct
        if browser_language.startswith('ja'):
            return ('ja-JP', '日语')
        if browser_language.startswith('ko'):
            return ('ko-KR', '韩语')
        if browser_language.startswith('en'):
            return ('en-GB', '英语') if browser_language.startswith('en-gb') else ('en-US', '英语')
        return ('', '')

    def _voice_extra_prompt_for_target(self, policy: Any, target_lang: str) -> str:
        if policy is None or not target_lang:
            return ''
        policy_lang = self._normalize_call_tts_language(getattr(policy, 'language', ''))
        if policy_lang != target_lang:
            return ''
        extra = str(getattr(policy, 'extra_prompt', '') or '').strip()
        return extra[:1200] if extra else ''

    def _call_direct_speech_prompt(self, room: RoomSession, *, voice_policy: Any=_VOICE_POLICY_UNSET) -> str:
        if room.mode != 'call' or not room.call_active or not getattr(self, 'direct_multilingual_tts', True):
            return ''
        resolved_policy = self._companion_voice_policy(room) if voice_policy is _VOICE_POLICY_UNSET else voice_policy
        target_lang = self._effective_room_tts_language(room, policy=resolved_policy)
        if not target_lang:
            return ''
        if target_lang == 'zh':
            return '当前语音通话 TTS 目标语种为中文（zh-CN），请直接输出自然中文口语正文，不要输出 <pc_tts> 或外语语音标签。'
        language_code, language_label = self._direct_voice_language({'voice_language': target_lang})
        if not language_code:
            return ''
        prompt = CALL_DIRECT_SPEECH_PROMPT.format(
            language_code=language_code,
            language_label=language_label,
            fallback='系统会保留正文并按当前语音能力转换朗读' if room.native_v2 is not None else '系统会自动回退到原有语种转换链路',
        )
        extra = self._voice_extra_prompt_for_target(resolved_policy, target_lang)
        if extra:
            prompt += f'\n\n语音发音与语气补充规范（适用于 <pc_tts> 内的{language_label}台词）：\n{extra}'
        return prompt

    def _call_proactive_language_prompt(self, room: RoomSession, *, voice_policy: Any=_VOICE_POLICY_UNSET) -> str:
        if room.mode != 'call' or not room.call_active:
            return ''
        resolved_policy = self._companion_voice_policy(room) if voice_policy is _VOICE_POLICY_UNSET else voice_policy
        target_lang = self._effective_room_tts_language(room, policy=resolved_policy)
        if target_lang not in {'ja', 'en', 'ko'}:
            return ''
        language_code, language_label = _TTS_LANGUAGE_META[target_lang]
        prompt = CALL_PROACTIVE_FOREIGN_ADDENDUM.format(language_label=language_label, language_code=language_code)
        extra = self._voice_extra_prompt_for_target(resolved_policy, target_lang)
        if extra:
            prompt += f'\nspoken_utterance 请同时遵循以下发音与语气规范：\n{extra}'
        return prompt

    async def _prepare_call_spoken_text(
        self, room: RoomSession, text: str, *, target_lang: str, policy: Any,
    ) -> str:
        if (room.mode == 'call' and target_lang
                and self._detect_tts_script_language(text) != target_lang):
            return await self._translate_spoken_for_tts(room, text, target_lang=target_lang, policy=policy) or text
        return text

    async def _translate_spoken_for_tts(self, room: RoomSession, text: str, *, target_lang: str, policy: Any=None) -> str:
        """Convert plain spoken text into the target TTS language when the model did not emit it directly."""
        source = str(text or '').strip()
        if not source or target_lang not in _TTS_LANGUAGE_META:
            return source
        chat_getter = getattr(self, '_room_chat_provider', None)
        tracker = getattr(self, '_tracked_text_chat', None)
        if not callable(chat_getter) or not callable(tracker):
            return source
        provider = chat_getter(room)
        if provider is None or not callable(getattr(provider, 'text_chat', None)):
            return source
        language_code, language_label = _TTS_LANGUAGE_META[target_lang]
        sys_prompt = TTS_TRANSLATE_SPEECH_PROMPT.format(language_label=language_label, language_code=language_code)
        extra = self._voice_extra_prompt_for_target(policy, target_lang)
        if extra:
            sys_prompt += f'\n\n请遵循以下发音与表演标签规范：\n{extra}'
        try:
            response = await tracker(
                provider,
                task='together_tts_translate',
                prompt=source,
                contexts=[],
                system_prompt=sys_prompt,
                timeout=20,
            )
            raw = str(getattr(response, 'completion_text', '') or '').strip()
            cleaner = getattr(self, '_clean_model_text', None)
            if callable(cleaner):
                raw = cleaner(raw)
            spoken_part, _visible_part = self._split_tts_payload(raw)
            converted = re.sub(r'\s+', ' ', spoken_part or raw).strip()[:1200]
            if converted:
                logger.info('[TogetherCompanion] TTS 目标语种兜底转换完成: room=%s target=%s src_chars=%s dst_chars=%s',
                            room.room_id[:10], target_lang, len(source), len(converted))
                return converted
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.warning('[TogetherCompanion] TTS 目标语种兜底转换失败，回退原文: room=%s target=%s error=%s',
                           room.room_id[:10], target_lang, _single_line(exc, 160))
        return source

    async def _correct_stt_and_reply(self, room: RoomSession, text: str, *, source: str, alternatives: list[str] | None=None, image_data_url: str='', utterance_id: str='', speaker_label: str='') -> None:
        await self.send_room_payload(room, {'type': 'status', 'state': 'transcribing', 'text': '正在校对'})
        corrected = await self._correct_stt_transcript(room, text, source=source, alternatives=alternatives)
        self._append_user_watch_event(room, corrected, utterance_id=utterance_id)
        await self._reply_to_user(room, corrected, image_data_url=image_data_url, input_source=source, utterance_id=utterance_id, speaker_label=speaker_label)

    async def _correct_stt_transcript(self, room: RoomSession, text: str, *, source: str, alternatives: list[str] | None=None) -> str:
        original = str(text or '').strip()[:4000]
        if not original or not self.stt_correction_enabled:
            return original
        bot_name = self._room_bot_name(room)
        clean_alternatives = self._clean_stt_alternatives(original, alternatives)
        has_redaction = self._stt_contains_redaction_marker(original, clean_alternatives)
        if not has_redaction and (not self._stt_may_contain_bot_name(original, clean_alternatives, bot_name)):
            return original
        cache_key = (bot_name, original, tuple(clean_alternatives))
        cached = self._get_stt_correction_cache(cache_key)
        if cached is not None:
            return cached
        provider = self._room_chat_provider(room)
        if provider is None or not callable(getattr(provider, 'text_chat', None)):
            return original
        scene = {} if room.native_v2 is not None else self._companion_scene_cached(room.user_id)
        relationship = scene.get('relationship') if isinstance(scene.get('relationship'), dict) else {}
        user_name = _single_line(relationship.get('name'), 80)
        recent_lines = [f"{item.get('role', 'unknown')}: {_single_line(item.get('content'), 300)}" for item in room.history[-6:] if isinstance(item, dict) and _single_line(item.get('content'), 300)]
        request_data = {'bot_name': bot_name, 'user_name': user_name, 'source': source, 'room_mode': room.mode, 'call_active': bool(room.call_active), 'has_redaction_marker': has_redaction, 'transcript': original, 'alternatives': clean_alternatives, 'recent_dialogue': recent_lines}
        try:
            response = await self._tracked_text_chat(provider, task='together_stt_correction', prompt=json.dumps(request_data, ensure_ascii=False), contexts=[], system_prompt=STT_CORRECTION_PROMPT, timeout=18)
            corrected = self._parse_stt_correction(getattr(response, 'completion_text', ''), original)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.debug('[TogetherCompanion] STT 文本校对失败，保留原始转写: %s', exc)
            return original
        if corrected != original:
            logger.info('[TogetherCompanion] STT 已校对: source=%s raw=%s corrected=%s', source, _single_line(original, 160), _single_line(corrected, 160))
        self._set_stt_correction_cache(cache_key, corrected)
        return corrected

    @staticmethod
    def _clean_stt_alternatives(original: str, alternatives: list[str] | None) -> list[str]:
        clean: list[str] = []
        for candidate in list(alternatives or [])[:3]:
            candidate_text = str(candidate or '').strip()[:4000]
            if candidate_text and candidate_text != original and (candidate_text not in clean):
                clean.append(candidate_text)
        return clean

    @staticmethod
    def _stt_contains_redaction_marker(original: str, alternatives: list[str]) -> bool:
        return any((re.search('(?<![*＊])(?:\\*{2,8}|＊{2,8})(?![*＊])', str(candidate or '')) for candidate in (original, *alternatives)))

    @classmethod
    def _stt_may_contain_bot_name(cls, original: str, alternatives: list[str], bot_name: str) -> bool:
        name = str(bot_name or '').strip()
        if not name or name == 'Bot':
            return False
        candidates = [original, *alternatives]
        if any((name in candidate for candidate in candidates)):
            return True
        name_signature = cls._pinyin_signature(name)
        if not name_signature:
            return False
        name_length = len(re.sub('\\s+', '', name))
        has_pinyin = callable(lazy_pinyin)
        for candidate in candidates:
            compact = re.sub('[\\s，。！？、,.!?；：:（）()“”\\"\'「」【】]', '', candidate)
            if not compact:
                continue
            for size in range(max(1, name_length - 1), name_length + 2):
                if len(compact) < size:
                    continue
                for start in range(0, len(compact) - size + 1):
                    window = compact[start:start + size]
                    score = SequenceMatcher(None, name_signature, cls._pinyin_signature(window)).ratio()
                    if score >= 0.82:
                        return True
                    if not has_pinyin and size == name_length and (name_length >= 3) and (SequenceMatcher(None, name, window).ratio() >= 0.66):
                        return True
        return False

    def _get_stt_correction_cache(self, key: tuple[str, str, tuple[str, ...]]) -> str | None:
        cache = getattr(self, '_stt_correction_cache', None)
        if not isinstance(cache, dict):
            cache = {}
            self._stt_correction_cache = cache
        item = cache.get(key)
        if not isinstance(item, tuple) or len(item) != 2:
            return None
        if time.monotonic() - float(item[0] or 0.0) > 900:
            cache.pop(key, None)
            return None
        cache.pop(key, None)
        cache[key] = item
        logger.debug('[TogetherCompanion] STT 校对缓存命中')
        return str(item[1] or '')

    def _set_stt_correction_cache(self, key: tuple[str, str, tuple[str, ...]], value: str) -> None:
        cache = getattr(self, '_stt_correction_cache', None)
        if not isinstance(cache, dict):
            cache = {}
            self._stt_correction_cache = cache
        cache.pop(key, None)
        cache[key] = (time.monotonic(), str(value or ''))
        while len(cache) > 128:
            cache.pop(next(iter(cache)))

    @classmethod
    def _parse_stt_correction(cls, value: Any, original: str) -> str:
        output = cls._clean_model_text(value)
        candidates = [output]
        if '{' in output and '}' in output:
            candidates.append(output[output.find('{'):output.rfind('}') + 1])
        for candidate in candidates:
            try:
                data = json.loads(candidate)
            except (TypeError, ValueError, json.JSONDecodeError):
                continue
            if not isinstance(data, dict):
                continue
            corrected = str(data.get('text') or '').strip()
            if not corrected:
                return original
            maximum = min(4000, max(len(original) * 2 + 40, 120))
            return corrected if len(corrected) <= maximum else original
        return original

    def _subtitle_context(self, room: RoomSession, *, lookback_seconds: float=18.0) -> str:
        source = self._resolved_media_for_room(room)
        if source is None or not source.subtitle_cues:
            return ''
        current = float(room.media_state.get('current_time') or 0.0)
        lower = max(0.0, current - max(2.0, lookback_seconds))
        cues = [cue for cue in source.subtitle_cues if float(cue.get('end') or 0.0) >= lower and float(cue.get('start') or 0.0) <= current + 0.25][-8:]
        lines = []
        for cue in cues:
            text = _single_line(cue.get('text'), 240)
            if text and (not lines or not lines[-1].endswith(text)):
                lines.append(f"[{self._format_media_clock(float(cue.get('start') or 0.0))}] {text}")
        return '\n'.join(lines)[-1200:]

    def _record_current_subtitle(self, room: RoomSession) -> str:
        subtitle = self._subtitle_context(room)
        if not subtitle:
            return ''
        compact = _single_line(subtitle, 600)
        last_subtitle = next((item for item in reversed(room.watch_events) if item.get('kind') == 'subtitle'), None)
        if not last_subtitle or _single_line(last_subtitle.get('text'), 600) != compact:
            room.append_watch_event('subtitle', compact, media_time=float(room.media_state.get('current_time') or 0.0))
        return subtitle

    @staticmethod
    def _split_tts_payload(value: Any) -> tuple[str, str]:
        """Split private-companion voice markup into speech and visible text."""
        raw = str(value or '').strip()
        if not raw:
            return ('', '')
        from companion_v2.conversation.voice_markup import visible_speech
        from companion_v2.conversation.voice_reply import (
            VoiceReplyPolicy,
            _has_chinese_translation,
            detected_speech_language,
            separate_spoken,
            strip_voice_markup,
            voice_wrapper_pairing,
        )

        # Normalize doubled-t typos (e.g. <ttts>) so the shared voice parser handles
        # <pc_tts>, <pc_voice>, <tts>, fullwidth brackets, entities, and translation dedup.
        normalized = re.sub(r'(<|＜|&lt;)(\s*/?\s*)t{3,}s(?=\b|[\s/>＞&])', r'\1\2tts', raw, flags=re.IGNORECASE)
        paired, _ = voice_wrapper_pairing(normalized)
        if not paired:
            cleaned = strip_voice_markup(normalized).strip()
            cleaned = re.sub(r'\s+', ' ', cleaned).strip()
            return (cleaned, cleaned[:4000])

        probe_policy = VoiceReplyPolicy(generation_mode='model_tag', language='ja', foreign_text_mode='translation')
        visible_probe, spans_probe = separate_spoken(normalized, probe_policy)
        spoken = ' '.join(speech.strip() for _, speech in spans_probe if speech.strip())
        speech_lang = detected_speech_language(spoken) or 'ja'
        if speech_lang == 'zh':
            policy = VoiceReplyPolicy(generation_mode='model_tag', language='zh')
            visible, spans = separate_spoken(normalized, policy)
            spoken = ' '.join(speech.strip() for _, speech in spans if speech.strip())
        else:
            policy = VoiceReplyPolicy(generation_mode='model_tag', language=speech_lang, foreign_text_mode='translation')
            visible, spans = (visible_probe, spans_probe) if speech_lang == 'ja' else separate_spoken(normalized, policy)
            spoken = ' '.join(speech.strip() for _, speech in spans if speech.strip())
            # Preserve non-Chinese visible text (e.g. English visible beside Japanese TTS)
            # without prepending raw TTS speech when tags already separate speech and body.
            block_re = re.compile(
                r'(?:<|＜|&lt;)\s*(?:p[\s._-]*c{1,2}[\s._-]*(?:tts|voice)|tts)\b[^>]*?(?:>|＞|&gt;).*?'
                r'(?:<|＜|&lt;)\s*/\s*(?:p[\s._-]*c{1,2}[\s._-]*(?:tts|voice)|tts)\s*(?:>|＞|&gt;)',
                flags=re.IGNORECASE | re.DOTALL,
            )
            outside = strip_voice_markup(block_re.sub('', normalized)).strip()
            if outside and not _has_chinese_translation(outside, speech=spoken):
                visible = outside

        visible = re.sub(r'\s+', ' ', visible).strip()
        if not visible:
            visible = re.sub(r'\s+', ' ', visible_speech(spoken)).strip()
        return (spoken.strip(), visible[:4000])

    async def _push_live_subtitle(self, text: str, *, source: str) -> None:
        try:
            await self._invoke_extension(self._live_native_api(), 'push_subtitle', text, source=source)
        except Exception as exc:
            logger.debug('[TogetherCompanion] 直播字幕联动失败: %s', exc)

    async def _start_live_mouth_sync(self, room: RoomSession, audio_path: Path) -> None:
        try:
            await self._invoke_extension(self._live_native_api(), 'start_mouth_sync', str(audio_path), source=f'together:{room.room_id}')
        except Exception as exc:
            logger.debug('[TogetherCompanion] Live2D 嘴型联动失败: %s', exc)

    async def _stop_live_mouth_sync(self, room: RoomSession) -> None:
        try:
            await self._invoke_extension(self._live_native_api(), 'stop_mouth_sync', source=f'together:{room.room_id}')
        except Exception as exc:
            logger.debug('[TogetherCompanion] 停止 Live2D 嘴型联动失败: %s', exc)

    def _decode_audio_payload(self, payload: dict[str, Any]) -> tuple[bytes, str]:
        encoded = str(payload.get('data') or '')
        if not encoded or len(encoded) > 18 * 1024 * 1024:
            return (b'', '')
        try:
            decoded = base64.b64decode(encoded, validate=True)
        except (binascii.Error, ValueError, TypeError):
            return (b'', '')
        if not decoded or len(decoded) > 12 * 1024 * 1024:
            return (b'', '')
        mime_type = _single_line(payload.get('mime'), 80).lower() or 'audio/webm'
        if not mime_type.startswith('audio/'):
            return (b'', '')
        return (decoded, mime_type)

    def _audio_temp_paths(self, mime_type: str) -> tuple[Path, Path]:
        extension = {'audio/webm': '.webm', 'audio/ogg': '.ogg', 'audio/mp4': '.m4a', 'audio/mpeg': '.mp3', 'audio/wav': '.wav', 'audio/x-wav': '.wav'}.get(mime_type.split(';', 1)[0], '.bin')
        stem = f'utterance_{uuid.uuid4().hex}'
        return (self.temp_dir / f'{stem}{extension}', self.temp_dir / f'{stem}.wav')

    async def _convert_audio_to_wav(self, source_path: Path, wav_path: Path) -> Path:
        if source_path.suffix.lower() == '.wav':
            return source_path
        ffmpeg = self._ffmpeg_path()
        if ffmpeg is None:
            if not getattr(self, '_ffmpeg_missing_warned', False):
                self._ffmpeg_missing_warned = True
                logger.warning('[TogetherCompanion] 未找到 FFmpeg，将把原始音频直接交给 STT Provider，识别可能失败')
            return source_path
        from ...subprocess_kit import run_managed_subprocess_async

        try:
            outcome = await run_managed_subprocess_async(
                str(ffmpeg),
                '-nostdin',
                '-hide_banner',
                '-loglevel',
                'error',
                '-y',
                '-i',
                str(source_path),
                '-ac',
                '1',
                '-ar',
                '16000',
                '-c:a',
                'pcm_s16le',
                str(wav_path),
                timeout=60.0,
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.PIPE,
                host_job_attacher=attach_process_to_host_job,
            )
        except (asyncio.TimeoutError, asyncio.CancelledError):
            raise
        if outcome.returncode != 0 or not wav_path.is_file():
            detail = outcome.stderr.decode('utf-8', errors='replace')[-300:]
            raise RuntimeError(f'音频格式转换失败: {_single_line(detail, 300)}')
        return wav_path
