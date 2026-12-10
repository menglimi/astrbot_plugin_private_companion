"""Focused regression tests for detached room eviction after the game split."""

from __future__ import annotations

from types import SimpleNamespace
import unittest

from astrbot_host.native_extensions.together.rooms_methods import TogetherRoomsMethods


class _FakeTogetherHost(TogetherRoomsMethods):
    DEFAULT_MAX_ROOMS_PER_USER = 1

    def __init__(self, *, max_per_user=1):
        self.max_rooms_per_user = max_per_user
        self.rooms = {}
        self.detached_rooms = {}
        self.closed_ids = []

    def _active_unique_rooms(self):
        seen = {}
        for room in self.rooms.values():
            seen[room.room_id] = room
        for room in self.detached_rooms.values():
            seen[room.room_id] = room
        return list(seen.values())

    async def close_room(self, room):
        self.closed_ids.append(room.room_id)
        self.rooms.pop(room.room_id, None)
        for token, attached in list(self.detached_rooms.items()):
            if attached is room:
                self.detached_rooms.pop(token, None)


class DetachedRoomQuotaTests(unittest.IsolatedAsyncioTestCase):
    @staticmethod
    def detached_room(room_id, mode, *, created_at, guest_socket=None):
        owner_resume = room_id + "-owner"
        guest_resume = room_id + "-guest"
        room = SimpleNamespace(
            room_id=room_id,
            mode=mode,
            user_id="u1",
            resume_token=owner_resume,
            created_at=created_at,
            members={
                "u1": SimpleNamespace(resume_token=owner_resume, websocket=None),
                "guest": SimpleNamespace(resume_token=guest_resume, websocket=guest_socket),
            },
        )
        return room, owner_resume, guest_resume

    async def test_closes_oldest_fully_detached_multi_member_room_at_user_quota(self):
        host = _FakeTogetherHost(max_per_user=2)
        old_room, old_owner_resume, old_guest_resume = self.detached_room(
            "room-old-11111", "call", created_at=100.0
        )
        newer_room, new_owner_resume, new_guest_resume = self.detached_room(
            "room-new-22222", "watch", created_at=200.0
        )
        host.detached_rooms = {
            old_owner_resume: old_room,
            old_guest_resume: old_room,
            new_owner_resume: newer_room,
            new_guest_resume: newer_room,
        }

        await host._evict_detached_room_if_at_quota("u1")

        self.assertEqual(host.closed_ids, [old_room.room_id])
        self.assertNotIn(old_owner_resume, host.detached_rooms)
        self.assertNotIn(old_guest_resume, host.detached_rooms)
        self.assertIn(new_owner_resume, host.detached_rooms)
        self.assertIn(new_guest_resume, host.detached_rooms)

    async def test_does_not_evict_room_with_connected_guest_when_owner_is_detached(self):
        host = _FakeTogetherHost(max_per_user=1)
        guest_socket = SimpleNamespace(closed=False)
        room, owner_resume, guest_resume = self.detached_room(
            "room-shared-33333", "call", created_at=100.0, guest_socket=guest_socket
        )
        host.detached_rooms = {owner_resume: room}

        await host._evict_detached_room_if_at_quota("u1")

        self.assertEqual(host.closed_ids, [])
        self.assertIs(host.detached_rooms[owner_resume], room)
        self.assertEqual(room.members["guest"].websocket, guest_socket)

    async def test_keeps_connected_room_when_no_member_is_detached(self):
        host = _FakeTogetherHost(max_per_user=1)
        guest_socket = SimpleNamespace(closed=False)
        room, _owner_resume, _guest_resume = self.detached_room(
            "room-live-44444", "watch", created_at=100.0, guest_socket=guest_socket
        )
        host.rooms[room.room_id] = room

        await host._evict_detached_room_if_at_quota("u1")

        self.assertEqual(host.closed_ids, [])
        self.assertIn(room.room_id, host.rooms)


