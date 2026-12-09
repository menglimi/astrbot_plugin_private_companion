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

        # POST /auth/revoke revokes Phone A and scrubs persisted file when no devices remain.
        rev_body, rev_st = await gw.call(gw.mobile_auth_revoke, token=s_a, payload={'device_id': 'dev_phone_a'})
        self.assertEqual((rev_st, rev_body['ok'], rev_body['data']['revoked']), (200, True, True))
        self.assertFalse((self.data_dir / MOBILE_STATE_FILENAME).exists())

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

        # 1. Create two valid writes so .bak holds a valid backup snapshot.
        gw1 = _MobileV2Harness(self.data_dir, public_base_url='http://100.64.0.10:6322')
        p1, _ = await gw1.call(
            gw1.mobile_pair,
            token=gw1._cfg['mobile.pairing_token'],
            payload={'user_id': '200', 'device_name': 'Bak Phone 1', 'device_id': 'dev_bak_1'},
        )
        s1 = p1['data']['session_token']
        # Second save populates .bak from the first valid primary file.
        gw1._mobile_save_persisted_state()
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

    async def test_refresh_retry_nonce_single_use_grace_and_zero_plaintext(self):
        gw = _MobileV2Harness(self.data_dir, public_base_url='http://100.64.0.10:6322')
        pair_body, _ = await gw.call(
            gw.mobile_pair,
            token=gw._cfg['mobile.pairing_token'],
            payload={'user_id': '200', 'device_name': 'Retry Phone', 'device_id': 'dev_retry_1'},
        )
        # /pair also returns role_name symmetrically with /auth/qr-redeem.
        self.assertEqual(pair_body['data']['role_name'], '小禾')
        r1 = pair_body['data']['refresh_token']
        nonce = 'retry-nonce-uuid-0001'

        # 1. First refresh with retry_nonce rotates r1 -> (s2, r2).
        ref1_body, ref1_st = await gw.call(
            gw.mobile_auth_refresh,
            payload={'refresh_token': r1, 'device_id': 'dev_retry_1', 'retry_nonce': nonce},
        )
        self.assertEqual((ref1_st, ref1_body['ok']), (200, True))
        s2 = ref1_body['data']['session_token']
        r2 = ref1_body['data']['refresh_token']

        # Zero plaintext invariant: neither s2 nor r2 nor r1 is ever stored in grace memory or disk.
        grace_dump = json.dumps(gw._mobile_refresh_retry_grace, ensure_ascii=False)
        self.assertNotIn(s2, grace_dump)
        self.assertNotIn(r2, grace_dump)
        self.assertNotIn(r1, grace_dump)
        self.assertNotIn(nonce, grace_dump)
        raw_disk = (self.data_dir / MOBILE_STATE_FILENAME).read_text(encoding='utf-8')
        self.assertNotIn(s2, raw_disk)
        self.assertNotIn(r2, raw_disk)

        # 2. Single-use failover retry within <= 15s with matching retry_nonce + device_id succeeds!
        retry_body, retry_st = await gw.call(
            gw.mobile_auth_refresh,
            payload={'refresh_token': r1, 'device_id': 'dev_retry_1', 'retry_nonce': nonce},
        )
        self.assertEqual((retry_st, retry_body['ok'], retry_body['data'].get('grace_retry')), (200, True, True))
        s3 = retry_body['data']['session_token']
        r3 = retry_body['data']['refresh_token']
        self.assertNotEqual(s3, s2)
        self.assertNotEqual(r3, r2)
        # Re-issued session works and grace entry is destroyed immediately.
        self.assertEqual(gw._mobile_refresh_retry_grace, {})
        _, s3_ok = await gw.call(gw.mobile_companion_presence, token=s3)
        self.assertEqual(s3_ok, 200)

        # 3. Second replay with SAME r1 + SAME retry_nonce triggers RFC 6819 401 and revokes device!
        second_body, second_st = await gw.call(
            gw.mobile_auth_refresh,
            payload={'refresh_token': r1, 'device_id': 'dev_retry_1', 'retry_nonce': nonce},
        )
        self.assertEqual((second_st, second_body['code']), (401, 'refresh_token_reused'))
        _, s3_after = await gw.call(gw.mobile_companion_presence, token=s3)
        self.assertEqual(s3_after, 401)
        _, r3_after = await gw.call(gw.mobile_auth_refresh, payload={'refresh_token': r3, 'device_id': 'dev_retry_1'})
        self.assertEqual(r3_after, 401)

    async def test_refresh_retry_grace_rejects_wrong_nonce_empty_device_or_expired_window(self):
        gw = _MobileV2Harness(self.data_dir, public_base_url='http://100.64.0.10:6322')
        # Case A: wrong retry_nonce -> 401 refresh_token_reused + revoke.
        p1, _ = await gw.call(
            gw.mobile_pair,
            token=gw._cfg['mobile.pairing_token'],
            payload={'user_id': '200', 'device_name': 'Phone W', 'device_id': 'dev_wrong_nonce'},
        )
        r1 = p1['data']['refresh_token']
        ref1, st1 = await gw.call(
            gw.mobile_auth_refresh,
            payload={'refresh_token': r1, 'device_id': 'dev_wrong_nonce', 'retry_nonce': 'nonce-valid-12345'},
        )
        self.assertEqual(st1, 200)
        bad_body, bad_st = await gw.call(
            gw.mobile_auth_refresh,
            payload={'refresh_token': r1, 'device_id': 'dev_wrong_nonce', 'retry_nonce': 'nonce-other-99999'},
        )
        self.assertEqual((bad_st, bad_body['code']), (401, 'refresh_token_reused'))
        _, revoked_st = await gw.call(gw.mobile_companion_presence, token=ref1['data']['session_token'])
        self.assertEqual(revoked_st, 401)

        # Case B: expired (> 15s) -> 401 refresh_token_reused + revoke.
        p2, _ = await gw.call(
            gw.mobile_pair,
            token=gw._cfg['mobile.pairing_token'],
            payload={'user_id': '200', 'device_name': 'Phone E', 'device_id': 'dev_expired_grace'},
        )
        r2_init = p2['data']['refresh_token']
        ref2, st2 = await gw.call(
            gw.mobile_auth_refresh,
            payload={'refresh_token': r2_init, 'device_id': 'dev_expired_grace', 'retry_nonce': 'nonce-expire-12345'},
        )
        self.assertEqual(st2, 200)
        r2_hash = gw._mobile_token_key(r2_init)
        gw._mobile_refresh_retry_grace[r2_hash]['expires_at'] = time.time() - 1.0
        exp_body, exp_st = await gw.call(
            gw.mobile_auth_refresh,
            payload={'refresh_token': r2_init, 'device_id': 'dev_expired_grace', 'retry_nonce': 'nonce-expire-12345'},
        )
        self.assertEqual((exp_st, exp_body['code']), (401, 'refresh_token_reused'))
        _, revoked_st2 = await gw.call(gw.mobile_companion_presence, token=ref2['data']['session_token'])
        self.assertEqual(revoked_st2, 401)

    async def test_presence_reads_real_v2_state_without_current_mood_and_graceful_no_map(self):
        from datetime import datetime, timedelta, timezone as dt_tz
        gw = _MobileV2Harness(self.data_dir, public_base_url='http://100.64.0.10:6322')
        now_utc = datetime.now(dt_tz.utc)

        class _FakeRoleState:
            # Deliberately has NO current_mood() method!
            def settings(self, context):
                return ({'timezone': 'Asia/Tokyo', 'weather_location': '东京'}, 'tok')

            def read(self, context, at=None, injection=False):
                return {
                    'revision': 7,
                    'values': {
                        'mood': {'description': '惬意专注', 'axes': {'valence': 0.6, 'arousal': 0.1}},
                        'location': '钢琴房',
                        'room_category': '',
                        'busy': '练琴中',
                    },
                    'sleep_execution': {'timezone': 'Asia/Tokyo'},
                }

        class _FakeCalendar:
            def occurrences(self, context, start=None, end=None):
                return {
                    'items': [{
                        'id': 'occ-1',
                        'state': 'accepted',
                        'title': '练习肖邦练习曲',
                        'start': (now_utc - timedelta(minutes=15)).isoformat(),
                        'end': (now_utc + timedelta(minutes=45)).isoformat(),
                    }]
                }

        class _FakeWeatherPort:
            def cached_weather(self, city=''):
                return {'condition': 'clear', 'label': '晴朗', 'icon': 'clear', 'temperature_c': 21.5, 'weather_code': 0}

        fake_app = NS(
            role_state=_FakeRoleState(),
            calendar=_FakeCalendar(),
            weather_port=_FakeWeatherPort(),
        )
        gw._host_api.mobile_target_context = lambda uid: (NS(), fake_app, NS(key=f'ctx-{uid}'))

        p1, _ = await gw.call(
            gw.mobile_pair,
            token=gw._cfg['mobile.pairing_token'],
            payload={'user_id': '200', 'device_name': 'Presence Phone', 'device_id': 'dev_pres_1'},
        )
        body, st = await gw.call(gw.mobile_companion_presence, token=p1['data']['session_token'])
        self.assertEqual((st, body['ok']), (200, True))
        data = body['data']
        self.assertEqual(data['mood'], 'calm_warm')
        self.assertEqual(data['mood_label'], '惬意专注')
        self.assertEqual(data['timezone'], 'Asia/Tokyo')
        self.assertEqual(data['local_city'], '东京')
        self.assertEqual(data['activity'], '练习肖邦练习曲')
        self.assertEqual(data['place_name'], '钢琴房')
        self.assertEqual(data['map_available'], False)
        self.assertEqual(data['room'], '')  # Non-null empty string for old Android clients
        self.assertIsInstance(data['weather'], dict)
        self.assertEqual(data['weather']['temperature_c'], 21.5)
        self.assertEqual(data['weather']['weather_code'], 0)

        # When world globe provider exists, map_available=True + coordinates + distance_km populated.
        gw._host_api.collect_world_globe = lambda user_id='': {
            'available': True,
            'world_mode': 'real',
            'world_name': '东京圈',
            'place_name': '自由之丘咖啡馆',
            'room': '二楼靠窗位',
            'city': '东京',
            'coordinates': {'lat': 35.6074, 'lng': 139.6686},
            'short_quote': '刚点了一杯热拿铁。',
        }
        gw._mobile_locations['200'] = {
            'latitude': 35.6580,
            'longitude': 139.7016,
            'received_at': time.time(),
            'amap': {'city': '东京'},
        }
        body2, st2 = await gw.call(gw.mobile_companion_presence, token=p1['data']['session_token'])
        self.assertEqual((st2, body2['ok']), (200, True))
        d2 = body2['data']
        self.assertEqual(d2['map_available'], True)
        self.assertEqual(d2['room'], '二楼靠窗位')
        self.assertEqual(d2['world_name'], '东京圈')
        self.assertEqual(d2['companion_coords'], {'lat': 35.6074, 'lng': 139.6686})
        self.assertIsNotNone(d2['distance_km'])
        self.assertGreater(d2['distance_km'], 4.0)

    async def test_ws_broadcast_trailing_edge_throttle_and_moment_idempotency_chat_delivery(self):
        import asyncio as _asyncio
        gw = _MobileV2Harness(self.data_dir, public_base_url='http://100.64.0.10:6322')
        self.assertGreaterEqual(gw._mobile_ws_throttle_seconds, 1.5)
        self.assertLessEqual(gw._mobile_ws_throttle_seconds, 3.0)
        # Speed up throttle for unit test determinism while preserving trailing-edge semantics.
        gw._mobile_ws_throttle_seconds = 0.08

        sent_frames: list[dict] = []

        class _FakeWs:
            closed = False

            async def send_str(self, raw: str):
                sent_frames.append(json.loads(raw))

        ws = _FakeWs()
        gw._mobile_event_ws_clients['200'] = {ws}

        # Burst of 5 events within throttle window -> 1 immediate + 1 coalesced trailing with seq=5!
        for seq in range(1, 6):
            gw._mobile_broadcast_event('200', 'location_enriched', {'seq': seq})
        await _asyncio.sleep(0.02)
        self.assertEqual(len(sent_frames), 1)
        self.assertEqual(sent_frames[0]['data']['seq'], 1)
        await _asyncio.sleep(0.12)
        self.assertEqual(len(sent_frames), 2)
        self.assertEqual(sent_frames[1]['type'], 'location_enriched')
        self.assertEqual(sent_frames[1]['data']['seq'], 5)

        # POST /moment with pin_to_map=False -> stable moment_id/received_at, real chat delivery, idempotency dedup!
        recorded_chat: list[dict] = []

        async def _fake_record(user_id, text, **kwargs):
            recorded_chat.append({'user_id': user_id, 'text': text, **kwargs})
            return {'recorded': True, 'source_id': 'src-moment-1'}

        gw._host_api.record_reality_touch_output = _fake_record
        p1, _ = await gw.call(
            gw.mobile_pair,
            token=gw._cfg['mobile.pairing_token'],
            payload={'user_id': '200', 'device_name': 'Moment Phone', 'device_id': 'dev_mom_1'},
        )
        tok = p1['data']['session_token']

        m1_body, m1_st = await gw.call(
            gw.mobile_moment,
            token=tok,
            payload={
                'kind': 'photo',
                'caption': '地铁口的热美式',
                'pin_to_map': False,
                'idempotency_key': 'idem-moment-001',
            },
        )
        self.assertEqual((m1_st, m1_body['ok']), (200, True))
        m1 = m1_body['data']
        self.assertTrue(m1['moment_id'].startswith('mom_'))
        self.assertGreater(m1['received_at'], 0)
        self.assertEqual(m1['pinned'], False)
        self.assertEqual(m1['delivered_to_chat'], True)
        self.assertEqual(m1['deduplicated'], False)
        self.assertEqual(len(recorded_chat), 1)

        # Retry with same idempotency_key -> deduplicated=True, same moment_id, NO duplicate chat delivery!
        m2_body, m2_st = await gw.call(
            gw.mobile_moment,
            token=tok,
            payload={
                'kind': 'photo',
                'caption': '地铁口的热美式',
                'pin_to_map': False,
                'idempotency_key': 'idem-moment-001',
            },
        )
        self.assertEqual((m2_st, m2_body['ok']), (200, True))
        self.assertEqual(m2_body['data']['moment_id'], m1['moment_id'])
        self.assertEqual(m2_body['data']['deduplicated'], True)
        self.assertEqual(len(recorded_chat), 1)

        # POST /moment with photo_id or media_id only (no caption/media_base64) must be accepted;
        # completely empty payload still returns 400 moment_content_required.
        m3_body, m3_st = await gw.call(
            gw.mobile_moment,
            token=tok,
            payload={'kind': 'photo', 'photo_id': 'photo_only_001', 'pin_to_map': False},
        )
        self.assertEqual((m3_st, m3_body['ok']), (200, True))
        self.assertEqual(m3_body['data']['delivered_to_chat'], True)
        m4_body, m4_st = await gw.call(
            gw.mobile_moment,
            token=tok,
            payload={'kind': 'photo', 'media_id': 'media_only_002', 'pin_to_map': False},
        )
        self.assertEqual((m4_st, m4_body['ok']), (200, True))
        m_empty_body, m_empty_st = await gw.call(
            gw.mobile_moment,
            token=tok,
            payload={'kind': 'photo', 'pin_to_map': False},
        )
        self.assertEqual((m_empty_st, m_empty_body['ok'], m_empty_body.get('code')), (400, False, 'moment_content_required'))

        # POST /location/heartbeat refreshes session last_seen_at, persists state, and broadcasts location_enriched!
        loc_body, loc_st = await gw.call(
            gw.mobile_location,
            token=tok,
            payload={'latitude': 31.2304, 'longitude': 121.4737, 'captured_at': time.time()},
        )
        self.assertEqual((loc_st, loc_body['ok']), (200, True))
        await _asyncio.sleep(0.12)
        sent_before_hb = len(sent_frames)
        hb_body, hb_st = await gw.call(gw.mobile_location_heartbeat, token=tok)
        self.assertEqual((hb_st, hb_body['ok']), (200, True))
        await _asyncio.sleep(0.12)
        self.assertGreater(len(sent_frames), sent_before_hb)
        self.assertTrue(sent_frames[-1]['data'].get('heartbeat'))
        await gw._mobile_v2_stop_cleanup()

    async def test_presence_unpacks_cep_world_globe_envelope_and_extension_bus_paths(self):
        gw = _MobileV2Harness(self.data_dir, public_base_url='http://100.64.0.10:6322')

        # 1. Private _extension_bus + ui_cards.active_world_entries() detection
        fake_bus = NS(
            ui_cards=NS(active_world_entries=lambda: [NS(card_id='map_companion')]),
        )
        gw._host_api._extension_bus = fake_bus
        self.assertIs(gw._mobile_resolve_extension_bus(), fake_bus)
        self.assertTrue(gw._mobile_has_map_extension())

        # 2. Public api.list_world_providers() detection even without bus attribute
        delattr(gw._host_api, '_extension_bus')
        self.assertFalse(gw._mobile_has_map_extension())
        gw._host_api.list_world_providers = lambda: [{'provider_id': 'map_companion', 'active': True}]
        self.assertTrue(gw._mobile_has_map_extension())

        # 3. Disconnected CEP globe envelope does NOT fabricate map_available or coords
        delattr(gw._host_api, 'list_world_providers')
        gw._host_api.collect_world_globe = lambda *, scope='private', role_id='': {
            'schema': 'companion.globe-telemetry.v1',
            'connected': False,
            'provider': None,
            'telemetry': None,
        }
        p1, _ = await gw.call(
            gw.mobile_pair,
            token=gw._cfg['mobile.pairing_token'],
            payload={'user_id': '200', 'device_name': 'Globe Phone', 'device_id': 'dev_globe_1'},
        )
        tok = p1['data']['session_token']
        body_off, st_off = await gw.call(gw.mobile_companion_presence, token=tok)
        self.assertEqual((st_off, body_off['ok']), (200, True))
        self.assertFalse(body_off['data']['map_available'])
        self.assertIsNone(body_off['data']['companion_coords'])

        # 4. Connected CEP globe envelope with nested telemetry.primary (lat/lon, region, label, sub_label)
        #    also preserves explicit timezone_policy (follow_user) over primary['tz']!
        async def _collect_connected(*, scope='private', role_id=''):
            return {
                'schema': 'companion.globe-telemetry.v1',
                'connected': True,
                'provider': {
                    'id': 'map_companion',
                    'provider_id': 'map_companion',
                    'title': '陪伴地图',
                    'display_name': '陪伴地图',
                },
                'telemetry': {
                    'provider_id': 'astrbot_plugin_map_companion',
                    'primary': {
                        'label': '维也纳公寓',
                        'sub_label': '卧室',
                        'region': '维也纳',
                        'space_category': 'indoor',
                        'lat': 48.2108,
                        'lon': 16.3635,
                        'tz': 'Europe/Vienna',
                        'weather': '晴间多云 1°C',
                        'status_label': '起床洗漱与冬日早餐',
                    },
                },
            }

        gw._host_api.get_timezone_policy = lambda: {'effective_role_timezone': 'Asia/Shanghai'}
        gw._host_api.collect_world_globe = _collect_connected
        gw._mobile_locations['200'] = {
            'latitude': 48.2082,
            'longitude': 16.3738,
            'received_at': time.time(),
            'amap': {'city': '维也纳'},
        }
        body_on, st_on = await gw.call(gw.mobile_companion_presence, token=tok)
        self.assertEqual((st_on, body_on['ok']), (200, True))
        d = body_on['data']
        self.assertTrue(d['map_available'])
        self.assertEqual(d['companion_coords'], {'lat': 48.2108, 'lng': 16.3635})
        self.assertEqual(d['local_city'], '维也纳')
        self.assertEqual(d['place_name'], '维也纳公寓')
        self.assertEqual(d['room'], '卧室')
        self.assertEqual(d['world_mode'], 'indoor')
        self.assertEqual(d['world_name'], '陪伴地图')
        self.assertEqual(d['activity'], '起床洗漱与冬日早餐')
        self.assertEqual(d['timezone'], 'Asia/Shanghai')
        self.assertIsNotNone(d['distance_km'])
        self.assertLess(d['distance_km'], 2.0)
        await gw._mobile_v2_stop_cleanup()


if __name__ == '__main__':
    unittest.main()
