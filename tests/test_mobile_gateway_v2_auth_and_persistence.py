"""Regression tests for Mobile Gateway V2 auth, QR pairing, 30-day refresh, and bulletproof persistence."""

from __future__ import annotations

import json
from pathlib import Path
import tempfile
import time
from types import SimpleNamespace as NS
import unittest
from unittest.mock import patch

from astrbot_host.native_extensions.reality import mobile_gateway_auth_v2 as auth_v2
from astrbot_host.native_extensions.reality import mobile_gateway
from astrbot_host.native_extensions.reality.mobile_gateway import (
    MOBILE_STATE_FILENAME,
    MobileGatewayMixin,
    _MobileRequestState,
    _mobile_request_state,
)


class _MobileV2Harness(MobileGatewayMixin):
    def __init__(
        self,
        data_dir: Path,
        *,
        pairing_token: str = 'v2-pairing-token-123456789012',
        allowed_user_id: str = '200',
        public_base_url: str = '',
        host_ready: bool = True,
        port: int = 6322,
    ):
        self.data_dir = data_dir
        self._cfg = {
            'mobile.enabled': True,
            'mobile.host': '0.0.0.0',
            'mobile.port': port,
            'mobile.public_base_url': public_base_url,
            'mobile.pairing_token': pairing_token,
            'mobile.allowed_user_id': allowed_user_id,
            'mobile.session_ttl_hours': 168,
            'mobile.location_ttl_seconds': 900,
            'mobile.amap_reverse_geocode_enabled': False,
        }
        self._host_ready = host_ready
        self._host_api = NS(
            reality_mobile_context=lambda uid: {
                'schema': 'companion.reality-mobile-context.v1',
                'user_id': uid,
                'subject_ref': f'subject:user:{uid}',
                'context_key': f'ctx-{uid}',
                'snapshot_authorized': True,
            },
            mobile_persona_read=lambda uid: {'bot_name': '小禾'},
        )
        self._mobile_gateway_init()
        self._mobile_server_bound_port = port

    def _cfg_bool(self, key, default=False):
        return bool(self._cfg.get(key, default))

    def _cfg_str(self, key, default=''):
        return str(self._cfg.get(key, default))

    def _cfg_int(self, key, default=0, minimum=None, maximum=None):
        value = int(self._cfg.get(key, default))
        if minimum is not None:
            value = max(minimum, value)
        if maximum is not None:
            value = min(maximum, value)
        return value

    def v2_host_api(self):
        return self._host_api if self._host_ready else None

    def _user(self, uid, create=False):
        return {'user_id': uid, 'bot_name': '小禾'}

    async def call(self, handler, *, token: str = '', payload: dict | None = None):
        headers = {'authorization': f'Bearer {token}'} if token else {}
        state = _MobileRequestState(
            headers=headers,
            host='127.0.0.1:6322',
            remote_addr='127.0.0.1',
            payload=dict(payload or {}),
        )
        ctx = _mobile_request_state.set(state)
        try:
            return await handler()
        finally:
            _mobile_request_state.reset(ctx)


class MobileGatewayV2AuthAndPersistenceTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix='companion-mobile-v2-')
        self.addCleanup(self._tmp.cleanup)
        self.data_dir = Path(self._tmp.name)

    async def test_amap_enrichment_survives_restart_before_next_location_report(self):
        gateway = _MobileV2Harness(self.data_dir)
        gateway._cfg.update({
            'mobile.amap_reverse_geocode_enabled': True,
            'mobile.amap_api_key': 'synthetic-amap-key',
        })
        pair, status = await gateway.call(
            gateway.mobile_pair,
            token=gateway._cfg['mobile.pairing_token'],
            payload={'user_id': '200', 'device_name': 'TestPhone'},
        )
        self.assertEqual(status, 200)
        token = pair['data']['session_token']
        geocode = {'city': '杭州市', 'district': '西湖区', 'area_label': '杭州市·西湖区'}
        with patch.object(mobile_gateway, 'reverse_geocode', return_value=geocode):
            _, status = await gateway.call(
                gateway.mobile_location,
                token=token,
                payload={'latitude': 30.25, 'longitude': 120.15},
            )
            self.assertEqual(status, 200)
            await gateway._mobile_location_notify_tasks['200']

        restarted = _MobileV2Harness(self.data_dir)
        self.assertEqual(restarted._mobile_load_persisted_state(), (1, 1))
        self.assertEqual(restarted._mobile_location_snapshot('200')['place']['amap'], geocode)

    async def test_health_exposes_v2_api_version_and_capabilities(self):
        gw = _MobileV2Harness(self.data_dir)
        body, status = await gw.call(gw.mobile_health)
        self.assertEqual((status, body['ok']), (200, True))
        data = body['data']
        self.assertEqual(data['api_version'], '2.0')
        features = data['features']
        self.assertTrue(features['qr_pairing'])
        self.assertTrue(features['refresh_token'])
        self.assertTrue(features['device_management'])
        self.assertTrue(features['presence'])

    async def test_qr_issue_status_single_use_redeem_and_replay_rejection(self):
        gw = _MobileV2Harness(self.data_dir, public_base_url='http://100.64.0.10:6322')

        # Loopback and dashboard port 6185 are strictly rejected.
        with self.assertRaises(ValueError):
            gw._mobile_issue_qr_code(base_url='http://127.0.0.1:6322')
        with self.assertRaises(ValueError):
            gw._mobile_issue_qr_code(base_url='http://100.64.0.10:6185')

        # Issue via HTTP handler (pairing token required).
        err_body, err_status = await gw.call(gw.mobile_auth_qr_code, token='wrong-token')
        self.assertEqual((err_status, err_body['ok']), (401, False))

        issue_body, issue_status = await gw.call(
            gw.mobile_auth_qr_code,
            token=gw._cfg['mobile.pairing_token'],
            payload={'base_url': 'http://100.64.0.10:6322', 'ttl_seconds': 120},
        )
        self.assertEqual((issue_status, issue_body['ok']), (200, True))
        issued = issue_body['data']
        self.assertTrue(issued['uri'].startswith('companion://pair?'))
        self.assertEqual(issued['qr_uri'], issued['uri'])
        self.assertEqual(issued['qr_code'], issued['code'])
        self.assertEqual(issued['base_url'], 'http://100.64.0.10:6322')
        self.assertEqual(issued['expires_in'], 120)

        # Status is pending before claim.
        st1, st1_code = await gw.call(
            gw.mobile_auth_qr_status,
            token=gw._cfg['mobile.pairing_token'],
            payload={'qr_id': issued['qr_id']},
        )
        self.assertEqual((st1_code, st1['data']['state']), (200, 'pending'))

        # Redeem atomically mints session_token + 30-day refresh_token + device_id.
        redeem_body, redeem_status = await gw.call(
            gw.mobile_auth_qr_redeem,
            payload={'code': issued['code'], 'device_name': 'Pixel 9 Pro'},
        )
        self.assertEqual((redeem_status, redeem_body['ok']), (200, True))
        creds = redeem_body['data']
        self.assertEqual(creds['api_version'], '2.0')
        self.assertTrue(creds['session_token'])
        self.assertTrue(creds['refresh_token'])
        self.assertTrue(creds['device_id'])
        self.assertGreater(creds['refresh_expires_at'] - time.time(), 29 * 86400)

        # Status is now claimed with matching device_id.
        st2, st2_code = await gw.call(
            gw.mobile_auth_qr_status,
            token=gw._cfg['mobile.pairing_token'],
            payload={'qr_id': issued['qr_id']},
        )
        self.assertEqual((st2_code, st2['data']['state'], st2['data']['device_id']), (200, 'claimed', creds['device_id']))

        # Replay attack with same QR code is rejected with 401 qr_code_used.
        replay_body, replay_status = await gw.call(
            gw.mobile_auth_qr_redeem,
            payload={'code': issued['code'], 'device_name': 'Attacker'},
        )
        self.assertEqual((replay_status, replay_body['code']), (401, 'qr_code_used'))

        # Raw session/refresh tokens NEVER appear on disk.
        raw_disk = (self.data_dir / MOBILE_STATE_FILENAME).read_text(encoding='utf-8')
        self.assertNotIn(creds['session_token'], raw_disk)
        self.assertNotIn(creds['refresh_token'], raw_disk)
        self.assertIn(gw._mobile_token_key(creds['refresh_token']), raw_disk)

    async def test_qr_expired_code_rejected(self):
        gw = _MobileV2Harness(self.data_dir, public_base_url='http://100.64.0.10:6322')
        issued = gw._mobile_issue_qr_code(base_url='http://100.64.0.10:6322')
        code_hash = gw._mobile_token_key(issued['code'])
        gw._mobile_qr_codes[code_hash]['expires_at'] = time.time() - 5

        st_body, st_code = await gw.call(
            gw.mobile_auth_qr_status,
            token=gw._cfg['mobile.pairing_token'],
            payload={'qr_id': issued['qr_id']},
        )
        self.assertEqual((st_code, st_body['data']['state']), (200, 'expired'))

        body, status = await gw.call(gw.mobile_auth_qr_redeem, payload={'code': issued['code']})
        self.assertEqual((status, body['code']), (401, 'qr_code_expired'))

    async def test_refresh_token_sliding_rotation_and_rfc6819_reuse_revokes_device(self):
        gw = _MobileV2Harness(self.data_dir, public_base_url='http://100.64.0.10:6322')
        pair_body, pair_status = await gw.call(
            gw.mobile_pair,
            token=gw._cfg['mobile.pairing_token'],
            payload={'user_id': '200', 'device_name': 'Mi 15'},
        )
        self.assertEqual((pair_status, pair_body['ok']), (200, True))
        s1 = pair_body['data']['session_token']
        r1 = pair_body['data']['refresh_token']
        dev_id = pair_body['data']['device_id']

        # Sliding refresh mints brand-new session_token + rotated refresh_token.
        ref_body, ref_status = await gw.call(
            gw.mobile_auth_refresh,
            payload={'refresh_token': r1, 'device_id': dev_id, 'device_name': 'Mi 15'},
        )
        self.assertEqual((ref_status, ref_body['ok']), (200, True))
        s2 = ref_body['data']['session_token']
        r2 = ref_body['data']['refresh_token']
        self.assertNotEqual(s2, s1)
        self.assertNotEqual(r2, r1)

        # New session works; old session invalidated.
        _, ok_st = await gw.call(gw.mobile_companion_presence, token=s2)
        self.assertEqual(ok_st, 200)
        _, old_st = await gw.call(gw.mobile_companion_presence, token=s1)
        self.assertEqual(old_st, 401)

        # RFC 6819 Reuse Detection: replaying rotated r1 triggers 401 refresh_token_reused
        # AND immediately revokes s2 and r2 for that device!
        reuse_body, reuse_status = await gw.call(
            gw.mobile_auth_refresh,
            payload={'refresh_token': r1, 'device_id': dev_id},
        )
        self.assertEqual((reuse_status, reuse_body['code']), (401, 'refresh_token_reused'))

        _, s2_after = await gw.call(gw.mobile_companion_presence, token=s2)
        self.assertEqual(s2_after, 401)
        _, r2_after = await gw.call(gw.mobile_auth_refresh, payload={'refresh_token': r2, 'device_id': dev_id})
        self.assertEqual(r2_after, 401)

    async def test_devices_list_revoke_delete_and_presence(self):
        gw = _MobileV2Harness(self.data_dir, public_base_url='http://100.64.0.10:6322')
        p1, _ = await gw.call(
            gw.mobile_pair,
            token=gw._cfg['mobile.pairing_token'],
            payload={'user_id': '200', 'device_name': 'Phone A', 'device_id': 'dev_phone_a'},
        )
        p2, _ = await gw.call(
            gw.mobile_pair,
            token=gw._cfg['mobile.pairing_token'],
            payload={'user_id': '200', 'device_name': 'Phone B', 'device_id': 'dev_phone_b'},
        )
        s_a = p1['data']['session_token']
        s_b = p2['data']['session_token']
        r_b = p2['data']['refresh_token']

        # Presence requires auth and returns structured presence snapshot.
        _, unauth_p = await gw.call(gw.mobile_companion_presence)
        self.assertEqual(unauth_p, 401)
        pres_body, pres_st = await gw.call(gw.mobile_companion_presence, token=s_a)
        self.assertEqual((pres_st, pres_body['ok']), (200, True))

        # Devices list shows both devices with has_refresh_token=True.
        dev_body, dev_st = await gw.call(gw.mobile_auth_devices, token=s_a)
        self.assertEqual((dev_st, dev_body['ok']), (200, True))
        ids = {d['device_id'] for d in dev_body['data']['devices']}
        self.assertEqual(ids, {'dev_phone_a', 'dev_phone_b'})
        self.assertTrue(all(d['has_refresh_token'] for d in dev_body['data']['devices']))

        # DELETE /auth/devices/{device_id} revokes Phone B (session + refresh token) while Phone A stays alive.
        del_body, del_st = await gw.call(lambda: gw.mobile_auth_delete_device('dev_phone_b'), token=s_a)
        self.assertEqual((del_st, del_body['ok'], del_body['data']['revoked']), (200, True, True))
        _, b_sess = await gw.call(gw.mobile_companion_presence, token=s_b)
        self.assertEqual(b_sess, 401)
        _, b_ref = await gw.call(gw.mobile_auth_refresh, payload={'refresh_token': r_b, 'device_id': 'dev_phone_b'})
        self.assertEqual(b_ref, 401)
        _, a_still_ok = await gw.call(gw.mobile_companion_presence, token=s_a)
        self.assertEqual(a_still_ok, 200)

        state_file = self.data_dir / MOBILE_STATE_FILENAME
        state_file.write_text('{truncated', encoding='utf-8')
        recovered = _MobileV2Harness(self.data_dir)
        self.assertEqual(recovered._mobile_load_persisted_state(), (1, 0))
        _, a_recovered = await recovered.call(recovered.mobile_companion_presence, token=s_a)
        self.assertEqual(a_recovered, 200)
        _, b_revoked = await recovered.call(recovered.mobile_companion_presence, token=s_b)
        self.assertEqual(b_revoked, 401)
        _, b_refresh_revoked = await recovered.call(
            recovered.mobile_auth_refresh, payload={'refresh_token': r_b, 'device_id': 'dev_phone_b'},
        )
        self.assertEqual(b_refresh_revoked, 401)

        # POST /auth/revoke revokes Phone A and scrubs persisted file when no devices remain.
        rev_body, rev_st = await recovered.call(
            recovered.mobile_auth_revoke, token=s_a, payload={'device_id': 'dev_phone_a'},
        )
        self.assertEqual((rev_st, rev_body['ok'], rev_body['data']['revoked']), (200, True, True))
        self.assertFalse(state_file.exists())
        self.assertFalse(state_file.with_name(f'{state_file.name}.bak').exists())

    async def test_revoking_last_device_fences_locked_primary_with_newer_backup(self):
        gw = _MobileV2Harness(self.data_dir)
        paired, _ = await gw.call(
            gw.mobile_pair, token=gw._cfg['mobile.pairing_token'],
            payload={'device_name': 'Locked state test', 'device_id': 'dev_locked_state'},
        )
        session = paired['data']['session_token']
        refresh = paired['data']['refresh_token']
        state_file = self.data_dir / MOBILE_STATE_FILENAME
        before = state_file.read_bytes()
        write_state = gw._mobile_write_state_file

        def replace_unlocked_file(path, encoded):
            if path == state_file:
                raise PermissionError('simulated sharing violation')
            write_state(path, encoded)

        with patch.object(gw, '_mobile_write_state_file', side_effect=replace_unlocked_file):
            result, status = await gw.call(
                gw.mobile_auth_revoke, token=session, payload={'device_id': 'dev_locked_state'},
            )
        self.assertEqual((status, result['data']['revoked']), (200, True))
        self.assertEqual(state_file.read_bytes(), before)

        restarted = _MobileV2Harness(self.data_dir)
        self.assertEqual(restarted._mobile_load_persisted_state(), (0, 0))
        self.assertEqual((await restarted.call(restarted.mobile_companion_presence, token=session))[1], 401)
        self.assertEqual((await restarted.call(restarted.mobile_auth_refresh, payload={
            'refresh_token': refresh, 'device_id': 'dev_locked_state',
        }))[1], 401)

    async def test_refresh_token_survives_restart_even_when_short_session_expired(self):
        gw1 = _MobileV2Harness(self.data_dir, public_base_url='http://100.64.0.10:6322')
        pair_body, _ = await gw1.call(
            gw1.mobile_pair,
            token=gw1._cfg['mobile.pairing_token'],
            payload={'user_id': '200', 'device_name': 'Restart Phone', 'device_id': 'dev_restart_1'},
        )
        s1 = pair_body['data']['session_token']
        r1 = pair_body['data']['refresh_token']
        # Simulate short session expiring while process was offline, while 30d refresh token stays valid.
        gw1._mobile_sessions[gw1._mobile_token_key(s1)]['expires_at'] = time.time() - 10
        gw1._mobile_save_persisted_state()

        gw2 = _MobileV2Harness(self.data_dir, public_base_url='http://100.64.0.10:6322')
        restored_sessions, _ = gw2._mobile_load_persisted_state()
        self.assertEqual(restored_sessions, 0)
        self.assertEqual(len(gw2._mobile_refresh_tokens), 1)

        # Phone seamlessly refreshes after restart without re-pairing!
        ref_body, ref_st = await gw2.call(
            gw2.mobile_auth_refresh,
            payload={'refresh_token': r1, 'device_id': 'dev_restart_1'},
        )
        self.assertEqual((ref_st, ref_body['ok']), (200, True))
        _, alive_st = await gw2.call(gw2.mobile_companion_presence, token=ref_body['data']['session_token'])
        self.assertEqual(alive_st, 200)

    async def test_boot_race_pending_host_validation_preserves_and_promotes_pairing(self):
        gw1 = _MobileV2Harness(self.data_dir, public_base_url='http://100.64.0.10:6322', host_ready=True)
        pair_body, _ = await gw1.call(
            gw1.mobile_pair,
            token=gw1._cfg['mobile.pairing_token'],
            payload={'user_id': '200', 'device_name': 'BootRace Phone', 'device_id': 'dev_boot_1'},
        )
        s1 = pair_body['data']['session_token']
        r1 = pair_body['data']['refresh_token']

        # Restart when V2 host is NOT ready yet (v2_host_api() returns None).
        gw2 = _MobileV2Harness(self.data_dir, public_base_url='http://100.64.0.10:6322', host_ready=False)
        restored_sessions, _ = gw2._mobile_load_persisted_state()
        self.assertEqual(restored_sessions, 1)
        self.assertEqual(len(gw2._mobile_refresh_tokens), 1)
        self.assertTrue(gw2._mobile_sessions[gw2._mobile_token_key(s1)].get('pending_host_validation'))

        # Once V2 host finishes booting, first authenticated request promotes the session automatically!
        gw2._host_ready = True
        pres_body, pres_st = await gw2.call(gw2.mobile_companion_presence, token=s1)
        self.assertEqual((pres_st, pres_body['ok']), (200, True))
        self.assertFalse(gw2._mobile_sessions[gw2._mobile_token_key(s1)].get('pending_host_validation'))
        # Refresh token also remains valid!
        ref_body, ref_st = await gw2.call(gw2.mobile_auth_refresh, payload={'refresh_token': r1, 'device_id': 'dev_boot_1'})
        self.assertEqual((ref_st, ref_body['ok']), (200, True))

    async def test_bak_fallback_on_corrupt_primary_and_never_unlink_corrupt_or_future_schema(self):
        state_file = self.data_dir / MOBILE_STATE_FILENAME
        bak_file = state_file.with_name(f'{state_file.name}.bak')

        # 1. A successful pairing persists a recoverable copy.
        gw1 = _MobileV2Harness(self.data_dir, public_base_url='http://100.64.0.10:6322')
        p1, _ = await gw1.call(
            gw1.mobile_pair,
            token=gw1._cfg['mobile.pairing_token'],
            payload={'user_id': '200', 'device_name': 'Bak Phone 1', 'device_id': 'dev_bak_1'},
        )
        s1 = p1['data']['session_token']
        self.assertTrue(bak_file.is_file())

        # Corrupt the primary file; fresh instance falls back to .bak and recovers s1!
        state_file.write_text('{corrupt-json-truncated', encoding='utf-8')
        gw2 = _MobileV2Harness(self.data_dir, public_base_url='http://100.64.0.10:6322')
        restored_sessions, _ = gw2._mobile_load_persisted_state()
        self.assertEqual(restored_sessions, 1)
        _, ok_st = await gw2.call(gw2.mobile_companion_presence, token=s1)
        self.assertEqual(ok_st, 200)

        # 2. Corrupt primary with NO .bak -> NEVER unlinked or overwritten even on _stop_mobile_server().
        bak_file.unlink(missing_ok=True)
        corrupt_bytes = b'{completely-corrupted-state-payload'
        state_file.write_bytes(corrupt_bytes)
        gw3 = _MobileV2Harness(self.data_dir)
        self.assertEqual(gw3._mobile_load_persisted_state(), (0, 0))
        self.assertTrue(gw3._mobile_state_disk_protected)
        await gw3._stop_mobile_server()
        self.assertTrue(state_file.is_file())
        self.assertEqual(state_file.read_bytes(), corrupt_bytes)

        # 3. Higher schema version (version: 99) -> NEVER unlinked or overwritten on load/save/stop!
        future_payload = json.dumps({'version': 99, 'pairing_hash': gw3._mobile_pairing_scope_hash(), 'sessions': {'x': {}}}).encode('utf-8')
        state_file.write_bytes(future_payload)
        gw4 = _MobileV2Harness(self.data_dir)
        self.assertEqual(gw4._mobile_load_persisted_state(), (0, 0))
        self.assertTrue(gw4._mobile_state_disk_protected)
        gw4._mobile_save_persisted_state()
        await gw4._stop_mobile_server()
        self.assertTrue(state_file.is_file())
        self.assertEqual(state_file.read_bytes(), future_payload)

    async def test_boot_empty_pairing_token_and_empty_routine_shutdown_never_delete_disk_state(self):
        state_file = self.data_dir / MOBILE_STATE_FILENAME
        gw1 = _MobileV2Harness(self.data_dir, public_base_url='http://100.64.0.10:6322')
        await gw1.call(
            gw1.mobile_pair,
            token=gw1._cfg['mobile.pairing_token'],
            payload={'user_id': '200', 'device_name': 'Safe Phone', 'device_id': 'dev_safe_1'},
        )
        saved_bytes = state_file.read_bytes()

        # Fresh instance with temporarily empty pairing_token during boot race NEVER deletes state_file.
        gw_boot_empty = _MobileV2Harness(self.data_dir, pairing_token='')
        self.assertEqual(gw_boot_empty._mobile_load_persisted_state(), (0, 0))
        gw_boot_empty._mobile_save_persisted_state()
        await gw_boot_empty._stop_mobile_server()
        self.assertTrue(state_file.is_file())
        self.assertEqual(state_file.read_bytes(), saved_bytes)

        # Fresh instance with SAME pairing_token stopping BEFORE load (empty memory) NEVER deletes state_file.
        gw_empty_stop = _MobileV2Harness(self.data_dir)
        await gw_empty_stop._stop_mobile_server()
        self.assertTrue(state_file.is_file())
        self.assertEqual(state_file.read_bytes(), saved_bytes)

    async def test_token_rotation_hook_invalidates_sessions_refresh_and_active_qr(self):
        gw = _MobileV2Harness(self.data_dir, public_base_url='http://100.64.0.10:6322')
        p1, _ = await gw.call(
            gw.mobile_pair,
            token=gw._cfg['mobile.pairing_token'],
            payload={'user_id': '200', 'device_name': 'Rotate Phone', 'device_id': 'dev_rot_1'},
        )
        qr = gw._mobile_issue_qr_code(base_url='http://100.64.0.10:6322')
        self.assertTrue((self.data_dir / MOBILE_STATE_FILENAME).is_file())

        gw._mobile_revoke_all_on_token_rotation()
        self.assertFalse((self.data_dir / MOBILE_STATE_FILENAME).exists())
        _, s_st = await gw.call(gw.mobile_companion_presence, token=p1['data']['session_token'])
        self.assertEqual(s_st, 401)
        _, r_st = await gw.call(gw.mobile_auth_refresh, payload={'refresh_token': p1['data']['refresh_token'], 'device_id': 'dev_rot_1'})
        self.assertEqual(r_st, 401)
        _, q_st = await gw.call(gw.mobile_auth_qr_redeem, payload={'code': qr['code']})
        self.assertEqual(q_st, 401)

    def test_tailscale_and_lan_suggestion_priority_and_exclusions(self):
        fake_ips = ['127.0.0.1', '169.254.12.3', '192.168.1.42', '100.64.12.34']
        info = auth_v2.build_mobile_gateway_suggestions(
            gateway_port=6322,
            gateway_bind_host='0.0.0.0',
            public_base_url='',
            local_ipv4s=fake_ips,
            default_route_ips={'192.168.1.42'},
        )
        urls = [item['url'] for item in info['suggested_urls']]
        self.assertEqual(urls[0], 'http://100.64.12.34:6322')
        self.assertIn('http://192.168.1.42:6322', urls)
        self.assertFalse(any('127.0.0.1' in u or '169.254.' in u for u in urls))
        self.assertEqual(info['default_url'], 'http://100.64.12.34:6322')

        # Configured public_base_url pointing to 6185 is ignored as unsafe default.
        info_6185 = auth_v2.build_mobile_gateway_suggestions(
            gateway_port=6322,
            gateway_bind_host='0.0.0.0',
            public_base_url='http://100.64.12.34:6185',
            local_ipv4s=fake_ips,
            default_route_ips={'192.168.1.42'},
        )
        self.assertEqual(info_6185['default_url'], 'http://100.64.12.34:6322')


if __name__ == '__main__':
    unittest.main()
