"""Regression tests for worker fault isolation, Windows subprocess tree management,
mini-game/Together deadlock recovery, TTS session pooling, and media hardening.
"""

from __future__ import annotations

import asyncio
import base64
import io
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import time
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock, MagicMock, patch
import wave
import zipfile

from PIL import Image

from tests import astrbot_data_root  # noqa: F401 - isolate AstrBot data path


# ---------------------------------------------------------------------------
# 1. Worker Reaping Fault Isolation
# ---------------------------------------------------------------------------

class WorkerReapingTests(unittest.IsolatedAsyncioTestCase):
    async def test_reap_done_workers_pops_before_inspect_and_isolates_ordinary_errors(self):
        from companion_v2.foundation.worker_reaping import reap_done_workers

        async def ok_coro():
            return "good"

        async def boom_coro():
            raise RuntimeError("boom")

        async def cancel_coro():
            await asyncio.sleep(10)

        t_ok = asyncio.create_task(ok_coro())
        t_boom = asyncio.create_task(boom_coro())
        t_cancel = asyncio.create_task(cancel_coro())
        t_cancel.cancel()
        await asyncio.gather(t_ok, t_boom, t_cancel, return_exceptions=True)

        workers = {"ok": t_ok, "boom": t_boom, "cancel": t_cancel}
        results = {}
        errors = {}
        cancelled = []

        reaped = reap_done_workers(
            workers,
            on_result=lambda k, _w, r: results.__setitem__(k, r),
            on_error=lambda k, _w, e: errors.__setitem__(k, type(e).__name__),
            on_cancelled=lambda k, _w: cancelled.append(k),
            label="unit_test",
        )
        self.assertEqual(workers, {})
        self.assertEqual(results, {"ok": "good"})
        self.assertEqual(errors, {"boom": "RuntimeError"})
        self.assertEqual(cancelled, ["cancel"])
        self.assertEqual(len(reaped), 1)

    async def test_reap_done_workers_propagates_supervisor_fencing_after_popping_slot(self):
        from companion_v2.execution.models import TaskError
        from companion_v2.foundation.worker_reaping import reap_done_workers

        for code in ("supervisor_fenced", "supervisor_generation_conflict"):
            async def fenced(c=code):
                raise TaskError(c, "fenced")

            task = asyncio.create_task(fenced())
            await asyncio.gather(task, return_exceptions=True)
            workers = {"k1": task}
            with self.assertRaises(TaskError) as caught:
                reap_done_workers(workers, label="fencing_test")
            self.assertEqual(caught.exception.code, code)
            self.assertEqual(workers, {}, "slot must be popped even when fencing propagates")

    async def test_proactive_planning_background_journal_and_life_isolate_worker_faults(self):
        from companion_v2.agenda.planning import CalendarPlanning
        from companion_v2.host.background import BackgroundCoordinator
        from companion_v2.host.tick_offload import (
            _reap_and_snapshot_life_routine,
            stage_calendar_planning,
            stage_journal_schedule,
        )
        from companion_v2.proactive.scheduling import ContactSchedule
        from companion_v2.role_work.journal.scheduling import JournalScheduleDriver
        from companion_v2.role_work.life.runtime import RoleLifeRuntime

        async def boom():
            raise RuntimeError("boom")

        # ContactSchedule._reap_completed_workers
        cs = object.__new__(ContactSchedule)
        t1 = asyncio.create_task(boom())
        t2 = asyncio.create_task(boom())
        await asyncio.gather(t1, t2, return_exceptions=True)
        cs._workers = {"w1": t1}
        cs._judges = {"j1": t2}
        cs._reap_completed_workers()
        self.assertEqual(cs._workers, {})
        self.assertEqual(cs._judges, {})

        # CalendarPlanning.advance + stage_calendar_planning
        cp = object.__new__(CalendarPlanning)
        cp.closed = False
        cp.results = {}
        t3 = asyncio.create_task(boom())
        await asyncio.gather(t3, return_exceptions=True)
        cp.workers = {"role:1": t3}
        cp.gateway = NS(router=NS(profiles={}))
        cp.app = NS(state_maintenance=NS(bindings={}))
        cp.advance()
        self.assertEqual(cp.workers, {})
        self.assertEqual(cp.results["role:1"]["state"], "failed")

        t4 = asyncio.create_task(boom())
        await asyncio.gather(t4, return_exceptions=True)
        cp.workers = {"role:2": t4}
        staged_cp = stage_calendar_planning(cp)
        self.assertIsNotNone(staged_cp)
        self.assertEqual(cp.workers, {})
        self.assertEqual(cp.results["role:2"]["state"], "failed")

        # BackgroundCoordinator.advance
        cancelled_unstarted = []
        bg = object.__new__(BackgroundCoordinator)
        bg._closed = False
        bg.tasks = NS(
            check_generation=lambda: NS(failure=None, unwrap=lambda: None),
            limits=NS(background_slots=4),
        )
        bg.delivery = NS(
            cancel_unstarted=lambda tid, reason="": cancelled_unstarted.append((tid, reason)),
            settle=lambda: 0,
            pending=lambda **_kw: (),
        )
        bg.planners = ()
        t5 = asyncio.create_task(boom())
        await asyncio.gather(t5, return_exceptions=True)
        bg._workers = {"task-9": t5}
        bg.advance(planners=False)
        self.assertEqual(bg._workers, {})
        self.assertEqual(cancelled_unstarted, [("task-9", "background_worker_failed")])

        # JournalScheduleDriver.advance + stage_journal_schedule
        js = object.__new__(JournalScheduleDriver)
        js._schedules = {}
        js.results = {}
        js.triggers = NS(tasks=NS(limits=NS(background_slots=2), now=lambda: None))
        t6 = asyncio.create_task(boom())
        await asyncio.gather(t6, return_exceptions=True)
        js._workers = {"sched-1": t6}
        js.advance()
        self.assertEqual(js._workers, {})
        self.assertTrue(js.results["sched-1"].failure)

        t7 = asyncio.create_task(boom())
        await asyncio.gather(t7, return_exceptions=True)
        js._workers = {"sched-2": t7}
        stage_journal_schedule(js)
        self.assertEqual(js._workers, {})
        self.assertTrue(js.results["sched-2"].failure)

        # RoleLifeRuntime.advance + _reap_and_snapshot_life_routine
        lr = object.__new__(RoleLifeRuntime)
        lr.context = object()
        lr._closed = False
        lr.instruction = None
        lr._retired = True
        lr.results = {}
        t8 = asyncio.create_task(boom())
        await asyncio.gather(t8, return_exceptions=True)
        lr._workers = {"wake:1": t8}
        lr.advance()
        self.assertEqual(lr._workers, {})
        self.assertTrue(lr.results["wake:1"].failure)

        t9 = asyncio.create_task(boom())
        await asyncio.gather(t9, return_exceptions=True)
        lr._workers = {"wake:2": t9}
        _reap_and_snapshot_life_routine(lr)
        self.assertEqual(lr._workers, {})
        self.assertTrue(lr.results["wake:2"].failure)


# ---------------------------------------------------------------------------
# 2. Subprocess Kit, Pikafish, Video Loader, Live/Together Subprocess & Cleanup
# ---------------------------------------------------------------------------

class SubprocessKitAndMediaWorkerTests(unittest.IsolatedAsyncioTestCase):
    async def test_grandchild_process_tree_killed_and_temp_dir_cleaned_without_winerror32(self):
        from companion_v2.foundation.subprocess_kit import (
            SafeTemporaryDirectory,
            run_managed_subprocess_async,
        )

        gc_pid = None
        with SafeTemporaryDirectory(prefix="b4-tree-test-") as tmp:
            locked = Path(tmp) / "locked.mp4"
            pidfile = Path(tmp) / "grandchild.pid"
            gc_script = Path(tmp) / "gc.py"
            child_script = Path(tmp) / "child.py"
            gc_script.write_text(
                f"import time\n"
                f"f = open({str(locked)!r}, 'wb')\n"
                f"f.write(b'0' * 4096)\n"
                f"f.flush()\n"
                f"time.sleep(60)\n",
                encoding="utf-8",
            )
            child_script.write_text(
                f"import subprocess, sys, time\n"
                f"p = subprocess.Popen([sys.executable, {str(gc_script)!r}])\n"
                f"open({str(pidfile)!r}, 'w').write(str(p.pid))\n"
                f"time.sleep(60)\n",
                encoding="utf-8",
            )
            with self.assertRaises(asyncio.TimeoutError):
                await run_managed_subprocess_async(
                    sys.executable,
                    str(child_script),
                    timeout=0.9,
                )
            if pidfile.is_file():
                gc_pid = int(pidfile.read_text(encoding="utf-8").strip())
            tmp_path = Path(tmp)

        self.assertFalse(tmp_path.exists(), "temp directory must be cleanly removed after tree kill")
        self.assertIsNotNone(gc_pid)
        if os.name == "nt":
            check = subprocess.run(
                ["tasklist", "/FI", f"PID eq {gc_pid}"],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertNotIn(str(gc_pid), check.stdout)

    def test_atomic_replace_win_safe_retries_transient_permission_error(self):
        from companion_v2.foundation.subprocess_kit import atomic_replace_win_safe

        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "src.tmp"
            dst = Path(tmp) / "dst.bin"
            src.write_bytes(b"hello")
            dst.write_bytes(b"old")
            real_replace = os.replace
            attempts = {"n": 0}

            def flaky_replace(a, b):
                attempts["n"] += 1
                if attempts["n"] < 3:
                    raise PermissionError(13, "locked")
                return real_replace(a, b)

            with patch("companion_v2.foundation.subprocess_kit.os.replace", side_effect=flaky_replace):
                atomic_replace_win_safe(src, dst, retries=5, delays=(0.001, 0.001))
            self.assertEqual(attempts["n"], 3)
            self.assertEqual(dst.read_bytes(), b"hello")

    async def test_pikafish_cancel_does_not_poison_next_room_with_stale_bestmove(self):
        from companion_v2.games.pikafish import PikafishService

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            engine_dir = root / "pikafish"
            engine_dir.mkdir()
            (engine_dir / "pikafish.nnue").write_bytes(b"nnue")
            script = engine_dir / "pikafish"
            script.write_text(
                "#!/usr/bin/env python3\n"
                "import sys, threading, time\n"
                "stop_evt = threading.Event()\n"
                "current_pos = ''\n"
                "def search(pos_tag):\n"
                "    stop_evt.clear()\n"
                "    stop_evt.wait(0.35)\n"
                "    move = 'b0c2' if 'h2e2' not in pos_tag else 'h9g7'\n"
                "    print(f'info depth 3 multipv 1 pv {move}', flush=True)\n"
                "    print(f'bestmove {move}', flush=True)\n"
                "for raw in sys.stdin:\n"
                "    cmd = raw.strip()\n"
                "    if cmd == 'uci':\n"
                "        print('id name FakePikafish', flush=True)\n"
                "        print('uciok', flush=True)\n"
                "    elif cmd == 'isready':\n"
                "        print('readyok', flush=True)\n"
                "    elif cmd.startswith('position '):\n"
                "        current_pos = cmd\n"
                "    elif cmd.startswith('go '):\n"
                "        threading.Thread(target=search, args=(current_pos,), daemon=True).start()\n"
                "    elif cmd == 'stop':\n"
                "        stop_evt.set()\n"
                "    elif cmd == 'quit':\n"
                "        break\n",
                encoding="utf-8",
            )
            svc = PikafishService(data_dir=root, configured_path=str(script))
            try:
                await svc.ensure_ready()
                self.assertEqual(svc._lines.maxsize, 4096)
                task1 = asyncio.create_task(svc.choose_move([], "hard"))
                await asyncio.sleep(0.05)
                task1.cancel()
                with self.assertRaises(asyncio.CancelledError):
                    await task1
                # Immediately query a DIFFERENT board position: must NEVER get 'b0c2'.
                move2 = await svc.choose_move(["h2e2"], "hard")
                self.assertEqual(move2, "h9g7")
            finally:
                await svc.close()

    async def test_tunnel_cancel_cleans_up_cloudflared_process(self):
        from astrbot_host.native_extensions.game.tunnel import QuickTunnel as GameTunnel
        from astrbot_host.native_extensions.together.tunnel import CloudflareQuickTunnel as TogetherTunnel

        for tunnel_cls in (TogetherTunnel, GameTunnel):
            with tempfile.TemporaryDirectory() as tmp:
                fake_bin = Path(tmp) / ("cloudflared.exe" if os.name == "nt" else "cloudflared")
                fake_bin.write_text("placeholder", encoding="utf-8")
                entered = asyncio.Event()

                class HangingProc:
                    returncode = None
                    pid = None
                    killed = False

                    class _Stdout:
                        async def readline(self):
                            entered.set()
                            await asyncio.sleep(30)
                            return b""

                    stdout = _Stdout()

                    def terminate(self):
                        pass

                    def kill(self):
                        self.killed = True
                        self.returncode = -9

                    async def wait(self):
                        if self.returncode is None:
                            await asyncio.sleep(10)
                        return self.returncode

                proc = HangingProc()
                managed = NS(process=proc, job=None)
                tunnel = tunnel_cls(local_url="http://127.0.0.1:6321")
                with patch.object(tunnel, "binary_path", return_value=fake_bin), \
                        patch("astrbot_host.subprocess_kit.spawn_managed_subprocess_async", AsyncMock(return_value=managed)), \
                        patch("astrbot_host.native_extensions.together.tunnel.spawn_managed_subprocess_async", AsyncMock(return_value=managed)):
                    task = asyncio.create_task(tunnel.start(timeout=10.0))
                    await asyncio.wait_for(entered.wait(), timeout=2.0)
                    task.cancel()
                    with self.assertRaises(asyncio.CancelledError):
                        await task
                self.assertTrue(proc.killed)
                self.assertIsNone(tunnel._process)

    def test_live_audio_playback_timeout_terminates_hung_subprocess(self):
        from astrbot_host.native_extensions.live.speech_methods import LiveSpeechMethods

        class _LiveDummy(LiveSpeechMethods):
            config = {}

        dummy = _LiveDummy()
        with patch(
            "astrbot_host.subprocess_kit.resolve_media_binary",
            return_value="fake-ffplay",
        ), patch(
            "astrbot_host.subprocess_kit.run_managed_subprocess_sync",
            side_effect=subprocess.TimeoutExpired(["fake-ffplay"], 120.0),
        ) as mock_run:
            self.assertFalse(dummy._play_bili_live_tts_audio_with_ffplay("sample.wav"))
            self.assertEqual(mock_run.call_args.kwargs["timeout"], 120.0)

    async def test_together_tts_cleans_up_managed_temp_files_across_20_rounds(self):
        from astrbot_host.native_extensions.together.activity_methods import TogetherActivityMethods
        from companion_v2.together.models import RoomSession

        with tempfile.TemporaryDirectory() as tmp:
            temp_dir = Path(tmp)

            class _DummyTogether(TogetherActivityMethods):
                def __init__(self):
                    self.temp_dir = temp_dir
                    self.data_dir = temp_dir
                    self.tts_timeout_seconds = 30

                def _spoken_text(self, text):
                    return str(text or "").strip()

                def _split_tts_payload(self, text):
                    return (str(text or ""), str(text or ""))

                def _companion_voice_policy(self, _room):
                    return {}

                def _effective_room_tts_language(self, _room, **_kw):
                    return "zh"

                async def _prepare_call_spoken_text(self, _room, text, **_kw):
                    return text

                def _room_voice_config(self, *_a, **_kw):
                    return {}

                def _companion_tts_browser_language(self, *_a):
                    return "zh-CN"

                def _room_tts_provider(self, *_a, **_kw):
                    return self._provider

                def _provider_label(self, *_a):
                    return "fake"

                async def _start_live_mouth_sync(self, *_a, **_kw):
                    return None

                async def send_room_payload(self, *_a, **_kw):
                    return True

            dummy = _DummyTogether()

            class _FakeProvider:
                def __init__(self):
                    self.n = 0

                async def get_audio(self, _text):
                    self.n += 1
                    p = temp_dir / f"tts_out_{self.n}.wav"
                    p.write_bytes(b"RIFF\x24\x00\x00\x00WAVEfmt ")
                    return str(p)

            dummy._provider = _FakeProvider()
            room = RoomSession(
                room_id="r1",
                ticket_token="t1",
                mode="call",
                user_id="u1",
                websocket=NS(closed=False),
            )
            room.call_tts_enabled = True
            for idx in range(20):
                await dummy._synthesize_and_send(room, f"第 {idx} 句测试", display_text=f"第 {idx} 句测试")
            leftover = list(temp_dir.glob("tts_out_*.wav"))
            self.assertEqual(leftover, [])


# ---------------------------------------------------------------------------
# 3. Mini-game Deadlocks & Together Streaming TTS Deadlock
# ---------------------------------------------------------------------------

class GameAndStreamTtsDeadlockTests(unittest.IsolatedAsyncioTestCase):
    @staticmethod
    def _make_room(room_id: str, game_type: str, *, status: str = "active", game=None, player_token: str = "p1"):
        from companion_v2.games.models import GameRoom, Visitor
        room = GameRoom(
            room_id=room_id,
            access_token=f"tok-{room_id}",
            source="private",
            session_id=f"sess-{room_id}",
            platform="test",
            group_id="",
            creator_qq="10001",
            creator_name="Tester",
            admin_room=False,
            game_type=game_type,
            difficulty="normal",
            status=status,
            player_token=player_token,
            game=game,
        )
        if player_token:
            room.visitors[player_token] = Visitor(number=1, token=player_token, qq="10001", display_name="Tester")
        return room

    async def test_draw_guess_and_turtle_soup_cancel_resets_processing_flag(self):
        from astrbot_host.native_extensions.game.activity_methods import GameActivityMethods
        from companion_v2.games.draw_guess import DrawGuessGame, DrawWord
        from companion_v2.games.room_manager import RoomManager
        from companion_v2.games.turtle_soup import SoupPuzzle, TurtleSoupGame

        manager = RoomManager(max_private_rooms=1, max_group_rooms=1)

        class _Host(GameActivityMethods):
            def __init__(self):
                self.manager = manager

            def _validated_drawing_image(self, url):
                return url

            async def _guess_drawing(self, *_a, **_kw):
                await asyncio.sleep(10)
                return "cat"

            async def _call_room_model(self, *_a, **_kw):
                await asyncio.sleep(10)
                return "{}"

        host = _Host()
        # Draw & guess cancellation
        dg_game = DrawGuessGame(target=DrawWord("猫"), max_guesses=5, duration_seconds=120)
        dg_game.strokes = [{"color": "#000000", "width": 4, "points": [[0.1, 0.1], [0.5, 0.5]]}]
        dg_room = self._make_room("dg1", "draw_guess", game=dg_game, player_token="p1")
        manager.rooms["dg1"] = dg_room
        t = asyncio.create_task(host.submit_draw_guess(dg_room, visitor_token="p1", image_data_url="data:image/png;base64,AA=="))
        await asyncio.sleep(0.02)
        self.assertTrue(dg_game.processing)
        t.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await t
        self.assertFalse(dg_game.processing)

        # Turtle soup question cancellation
        puzzle = SoupPuzzle(
            title="t", surface="s", solution="sol",
            key_facts=("f1",), acceptable_variants=(), hints=("h1",),
            content_level="normal", theme="th", trick="tr",
        )
        ts_game = TurtleSoupGame(mode="bot_host", difficulty="normal", max_hints=3, content_level="normal")
        ts_game.set_puzzle(puzzle)
        ts_room = self._make_room("ts1", "turtle_soup", game=ts_game, player_token="p2")
        manager.rooms["ts1"] = ts_room
        t2 = asyncio.create_task(host.submit_turtle_soup_question(ts_room, "是人吗？", source="web", visitor_token="p2"))
        await asyncio.sleep(0.02)
        self.assertTrue(ts_game.processing)
        t2.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await t2
        self.assertFalse(ts_game.processing)

    async def test_turtle_soup_preparing_timeout_and_error_recovery_and_rematch_recovery(self):
        from astrbot_host.native_extensions.game.activity_methods import GameActivityMethods
        from companion_v2.execution.models import TaskError
        from companion_v2.games.room_manager import RoomManager
        from companion_v2.games.turtle_soup import TurtleSoupGame

        manager = RoomManager(max_private_rooms=1, max_group_rooms=1)

        # 1) 90s hard timeout in sweep_expired for preparing rooms
        ts_game = TurtleSoupGame(mode="bot_host", difficulty="normal", max_hints=3, content_level="normal")
        self.assertEqual(ts_game.phase, "preparing")
        room = self._make_room("prep1", "turtle_soup", game=ts_game, player_token="p1")
        room.last_activity_at = 1000.0
        manager.rooms["prep1"] = room
        self.assertEqual(await manager.sweep_expired(now=1050.0), [])
        self.assertEqual(await manager.sweep_expired(now=1091.0), ["prep1"])
        self.assertNotIn("prep1", manager.rooms)

        # 2) _prepare_turtle_soup recovers from TaskError (not just RuntimeError/ValueError)
        class _Host(GameActivityMethods):
            def __init__(self):
                self.manager = manager

            async def _persona_prompt(self, _room):
                raise TaskError("model_unavailable", "boom")

            async def _call_room_model(self, *_a, **_kw):
                raise TaskError("model_unavailable", "boom")

            async def _generate_persona_text(self, *_a, **_kw):
                raise RuntimeError("llm exploded")

        host = _Host()
        ts_game2 = TurtleSoupGame(mode="bot_host", difficulty="normal", max_hints=3, content_level="normal")
        room2 = self._make_room("prep2", "turtle_soup", game=ts_game2, player_token="p2")
        manager.rooms["prep2"] = room2
        await host._prepare_turtle_soup(room2, ts_game2)
        self.assertNotEqual(ts_game2.phase, "preparing")
        self.assertIsNotNone(ts_game2.puzzle)

        # 3) _decide_rematch recovers cleanly from LLM error instead of sticking in rematch_pending
        room3 = self._make_room("rm1", "tictactoe", status="rematch_pending", player_token="p3")
        manager.rooms["rm1"] = room3
        await host._decide_rematch(room3)
        self.assertNotEqual(room3.status, "rematch_pending")

    async def test_bot_turn_optimistic_lock_does_not_block_resign(self):
        from companion_v2.games.gomoku import BLACK, GomokuGame
        from companion_v2.games.room_manager import RoomManager

        manager = RoomManager()
        game = GomokuGame(human_color=BLACK, difficulty="normal")
        game.place(7, 7, BLACK)
        room = self._make_room("g1", "gomoku", game=game, player_token="p1")
        manager.rooms["g1"] = room

        started = asyncio.Event()
        loop = asyncio.get_running_loop()

        def slow_choose(self_game, **_kw):
            loop.call_soon_threadsafe(started.set)
            time.sleep(0.4)
            return (7, 8)

        with patch.object(GomokuGame, "choose_bot_move", slow_choose):
            bot_task = asyncio.create_task(manager._bot_turn(room))
            await asyncio.wait_for(started.wait(), timeout=2.0)
            t0 = time.perf_counter()
            async with room.lock:
                room.status = "finished"
                game.winner = BLACK
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            self.assertLess(elapsed_ms, 50.0, f"room.lock blocked for {elapsed_ms:.1f}ms during AI move")
            await bot_task
            # Stale bot move must have been discarded after resign.
            self.assertEqual(len(game.history), 1)

    async def test_stream_tts_emit_exception_unblocks_30_sentences_and_reaps_workers(self):
        from astrbot_host.native_extensions.together.stream_tts import (
            StreamingTtsPipeline,
            SynthesizedSentence,
        )

        async def synth(sentence: str, seq: int) -> SynthesizedSentence:
            await asyncio.sleep(0.002)
            return SynthesizedSentence(seq=seq, sentence=sentence, audio_bytes=b"wav")

        async def flaky_emit(seq: int, _chunk: SynthesizedSentence, _is_final: bool, _action: str) -> bool:
            if seq == 1:
                raise ConnectionResetError("ws dropped")
            return True

        pipeline = StreamingTtsPipeline(
            synthesize_fn=synth,
            emit_fn=flaky_emit,
            max_workers=2,
            max_queue_size=4,
            min_spoken_units=2,
        )
        t0 = time.perf_counter()
        for idx in range(30):
            await pipeline.feed_delta(f"这是第{idx}句测试内容。")
            await asyncio.sleep(0)
        try:
            await asyncio.wait_for(pipeline.finish(), timeout=1.0)
        except ConnectionResetError:
            pass
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        self.assertLess(elapsed_ms, 500.0)
        self.assertTrue(pipeline.cancelled)
        self.assertTrue(all(task.done() for task in pipeline._worker_tasks))
        if pipeline._emitter_task is not None:
            self.assertTrue(pipeline._emitter_task.done())


# ---------------------------------------------------------------------------
# 4. TTS Session Pool, Breeze Probe, Media Streaming & Video Cache
# ---------------------------------------------------------------------------

class TtsBreezeMediaCacheTests(unittest.IsolatedAsyncioTestCase):
    async def test_tts_10_concurrent_overrides_zero_session_closed_and_mimo_fallback(self):
        from astrbot_host.voice import NativeVoiceReply, _provider_with_overrides

        class _FakeClient:
            def __init__(self):
                self.closed = False

            async def close(self):
                self.closed = True

        class _FakeProvider:
            def __init__(self, config, settings):
                self.provider_config = dict(config)
                self.provider_settings = dict(settings)
                self.client = _FakeClient()

            async def get_audio(self, text):
                await asyncio.sleep(0.03)
                if self.client is None or self.client.closed:
                    raise RuntimeError("Session is closed")
                p = Path(tempfile.gettempdir()) / f"b4_tts_{os.getpid()}_{id(self)}.wav"
                buf = io.BytesIO()
                with wave.open(buf, "wb") as w:
                    w.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
                    w.writeframes(b"\x00\x00" * 160)
                p.write_bytes(buf.getvalue())
                return str(p)

        proto = _FakeProvider({"type": "fishaudio_tts_api", "model": "s2-pro", "fishaudio-tts-character": "old"}, {})
        # Verify FishAudio reference_id clears stale character
        cloned_ref = _provider_with_overrides(proto, voice="0123456789abcdef0123456789abcdef")
        self.assertEqual(cloned_ref.provider_config["fishaudio-tts-reference-id"], "0123456789abcdef0123456789abcdef")
        self.assertEqual(cloned_ref.provider_config["fishaudio-tts-character"], "")

        context = NS(
            get_provider_by_id=lambda _id: proto,
            get_all_tts_providers=lambda: [proto],
        )
        task = NS(scope=NS(kind=NS(value="private"), platform="test", session_id="u1"))
        reply = NativeVoiceReply(context)

        with patch("astrbot_host.voice.get_astrbot_temp_path", return_value=tempfile.gettempdir()):
            results = await asyncio.gather(*[
                reply.render(task, f"第{i}句", provider_id="p1", voice_override=f"voice_{i}")
                for i in range(10)
            ])
        self.assertEqual(sum(1 for r in results if r and r.get("type") == "record"), 10)

        # Transient primary error -> MiMo fallback
        class _BrokenPrimary:
            provider_config = {"type": "other_tts", "model": "m1"}
            provider_settings = {}

            async def get_audio(self, _text):
                raise asyncio.TimeoutError("primary timeout")

        class _WorkingMimo:
            async def get_audio(self, _text):
                p = Path(tempfile.gettempdir()) / f"b4_mimo_{os.getpid()}.wav"
                buf = io.BytesIO()
                with wave.open(buf, "wb") as w:
                    w.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
                    w.writeframes(b"\x00\x00" * 160)
                p.write_bytes(buf.getvalue())
                return str(p)

        ctx2 = NS(get_provider_by_id=lambda _id: _BrokenPrimary(), get_all_tts_providers=lambda: [])
        with patch("astrbot_host.voice._configured_tts_provider", return_value=_BrokenPrimary()), \
                patch("astrbot_host.voice._find_mimo_voice_clone", return_value=_WorkingMimo()), \
                patch("astrbot_host.voice.get_astrbot_temp_path", return_value=tempfile.gettempdir()):
            fallback_res = await NativeVoiceReply(ctx2).render(task, "你好", provider_id="p1")
        self.assertIsNotNone(fallback_res)
        self.assertEqual(fallback_res["type"], "record")

    async def test_breeze_transient_probe_error_does_not_lock_mlx_and_clones_share_probe(self):
        from astrbot.core.provider.register import provider_cls_map
        from astrbot_host import breeze_provider as bp
        from astrbot_host.breeze_audio import BREEZE_PROVIDER_TYPE
        from astrbot_host.voice import _provider_with_overrides

        bp._LOCAL_PROBE_CACHE.pop("http://127.0.0.1:8000/v1", None)
        bp.ensure_breeze_provider()
        provider_cls = provider_cls_map[BREEZE_PROVIDER_TYPE].cls_type

        class _FlakyProbeSession:
            def __init__(self):
                self.calls = 0
                self.closed = False

            def get(self, url, **_kw):
                self.calls += 1
                if self.calls == 1:
                    raise asyncio.TimeoutError("startup race")

                class _Resp:
                    status = 200

                    class content:
                        @staticmethod
                        async def iter_chunked(_n):
                            yield b'{"frame_rate": 12.5, "model_digest": "ok"}'

                    async def __aenter__(self):
                        return self

                    async def __aexit__(self, *a):
                        return False

                return _Resp()

        provider = provider_cls({"type": BREEZE_PROVIDER_TYPE, "api_base": "http://127.0.0.1:8000/v1", "api_key": ""}, {})
        session = _FlakyProbeSession()
        provider.client = session
        # First call times out -> falls back to MLX for this turn, does NOT permanently lock!
        self.assertEqual(await provider._probe_local(), bp.LOCAL_IMPL_MLX)
        self.assertIsNone(provider._local_impl)
        # Second call succeeds -> discovers official!
        self.assertEqual(await provider._probe_local(), bp.LOCAL_IMPL_OFFICIAL)
        self.assertEqual(session.calls, 2)
        # Cloned provider with per-turn instructions shares session & probe cache (0 extra GET /model!)
        clone = _provider_with_overrides(provider, instructions="轻一点说话。")
        self.assertIs(clone._shared_client_owner, provider)
        self.assertEqual(await clone._probe_local(), bp.LOCAL_IMPL_OFFICIAL)
        self.assertEqual(session.calls, 2)
        # Closed session triggers recreation check
        class _FreshSession:
            closed = False

            async def close(self):
                self.closed = True

        session.closed = True
        with patch("aiohttp.ClientSession", return_value=_FreshSession()):
            new_sess = await provider._session()
            self.assertIsNot(new_sess, session)

    async def test_media_adaptive_timeout_streaming_and_video_cache_cleanup(self):
        from astrbot_host.media import _attachment_timeout, fetch_attachment_to_file
        from astrbot_host.video.cache import CachedCompressedVideo, CompressCache

        t_small = _attachment_timeout(1024 * 1024)
        t_large = _attachment_timeout(80 * 1024 * 1024)
        self.assertGreaterEqual(t_small.total, 20)
        self.assertGreaterEqual(t_large.total, 120)

        # Streaming to file with local trusted file
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "big.bin"
            dst = Path(tmp) / "out.bin"
            src.write_bytes(b"A" * (128 * 1024))
            from astrbot_host.media import trusted_endpoint
            with trusted_endpoint(None, local_files=True):
                n = await fetch_attachment_to_file(str(src), dst, maximum_bytes=256 * 1024)
            self.assertEqual(n, 128 * 1024)
            self.assertEqual(dst.stat().st_size, 128 * 1024)

        # Video cache: retry WinError 32 + prune stale .tmp-cv-* and orphan .meta.json
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cache = CompressCache(root, max_bytes=10 * 1024 * 1024)
            stale_tmp = root / ".tmp-cv-stale"
            stale_tmp.write_bytes(b"junk")
            old = time.time() - 1200
            os.utime(stale_tmp, (old, old))
            orphan_meta = root / "deadbeef.meta.json"
            orphan_meta.write_text("{}", encoding="utf-8")

            item = CachedCompressedVideo(
                content=b"ftypmp42" + b"0" * 64,
                mime_type="video/mp4",
                compressed=True,
                truncated=False,
                duration_s=1.0,
                original_duration_s=1.0,
                original_bytes=72,
            )
            cache.put("k1", item)
            self.assertFalse(stale_tmp.exists())
            self.assertFalse(orphan_meta.exists())
            self.assertIsNotNone(cache.get("k1"))


# ---------------------------------------------------------------------------
# 5. P2 Hardening Tests (Outfit, Upscale, ComfyUI, ImageOps, NAI, Decoder, Fish, Together, EPUB)
# ---------------------------------------------------------------------------

class P2MediaAndTogetherTests(unittest.IsolatedAsyncioTestCase):
    def test_outfit_events_compresses_over_5mib_image(self):
        from companion_v2.conversation.media.models import MAX_IMAGE_BYTES
        from companion_v2.proactive.outfit_events import OutfitContactEvents

        # Build a valid PNG whose raw bytes exceed 5 MiB by appending an unreferenced PNG tEXt chunk or high-noise image
        img = Image.frombytes("RGB", (1800, 1200), os.urandom(1800 * 1200 * 3))
        buf = io.BytesIO()
        img.save(buf, format="PNG", compress_level=0)
        raw = buf.getvalue()
        self.assertGreater(len(raw), MAX_IMAGE_BYTES)

        content, mime, w, h, digest = OutfitContactEvents._fit_outfit_image_budget({
            "content": raw,
            "mime_type": "image/png",
            "width": 1800,
            "height": 1200,
            "content_hash": "a" * 64,
        })
        self.assertLessEqual(len(content), MAX_IMAGE_BYTES)
        self.assertIn(mime, {"image/webp", "image/jpeg"})
        self.assertEqual(len(digest), 64)

    def test_local_upscale_png_over_budget_falls_back_to_webp_or_jpeg(self):
        from astrbot_host.native_extensions.image_native import local_upscale as up

        img = Image.frombytes("RGB", (512, 512), os.urandom(512 * 512 * 3))
        png_buf = io.BytesIO()
        img.save(png_buf, format="PNG")
        png_len = len(png_buf.getvalue())
        # Force budget slightly below raw PNG so WebP/JPEG fallback engages
        encoded = up._encode_within_budget(img, has_alpha=False, max_bytes=png_len // 2)
        self.assertLessEqual(len(encoded), png_len // 2)

    def test_comfyui_task_cap_and_dns_ssrf_blocking(self):
        from astrbot_host.native_extensions.image_native.comfyui_service import (
            COMFYUI_MAX_TRACKED_TASKS,
            ComfyUIService,
            validate_comfyui_redirect_dns,
        )

        with tempfile.TemporaryDirectory() as tmp:
            svc = ComfyUIService({"base_url": "https://api.example.com"}, Path(tmp))
            for i in range(COMFYUI_MAX_TRACKED_TASKS + 35):
                svc._remember_task(f"task-{i}", "9")
            self.assertLessEqual(len(svc._tasks), COMFYUI_MAX_TRACKED_TASKS)

        # Mock DNS resolving attacker domain to AWS metadata or loopback IP
        for bad_ip in ("169.254.169.254", "127.0.0.1", "10.0.0.5"):
            with patch(
                "socket.getaddrinfo",
                return_value=[(2, 1, 6, "", (bad_ip, 443))],
            ):
                with self.assertRaises(ValueError):
                    validate_comfyui_redirect_dns(
                        "https://evil-rebind.example/img.png",
                        "https://api.example.com",
                    )

    def test_image_operations_wal_sql_sum_and_unique_part_files(self):
        from astrbot_host.native_extensions.image_native.image_operations import ImageOperationStore

        with tempfile.TemporaryDirectory() as tmp:
            store = ImageOperationStore(Path(tmp), "gen-1")
            conn = sqlite3.connect(store.path)
            try:
                mode = conn.execute("PRAGMA journal_mode").fetchone()[0].lower()
            finally:
                conn.close()
            self.assertEqual(mode, "wal")

            access = {"owner_key": "u1", "persona_key": "p1", "manage_all": False}
            job, created = store.begin(
                access, "k1", {"op": "generate"}, {"prompt": "hi"}, {},
                generation="gen-1", daily_limit=10, retention_days=7, max_bytes=10 * 1024 * 1024,
            )
            self.assertTrue(created)
            buf = io.BytesIO()
            Image.new("RGB", (32, 32), "blue").save(buf, format="PNG")
            raw = buf.getvalue()
            meta = store.save_part(job["id"], 0, raw, max_bytes=10 * 1024 * 1024)
            self.assertEqual(meta["size_bytes"], len(raw))
            with store.db() as db:
                self.assertEqual(store._total_parts_bytes(db), len(raw))
            # No leftover .part* files
            self.assertEqual(list(store.assets.glob("*.part*")), [])

    def test_video_decoder_accepts_sar_4_3_and_2px_clap_tolerance(self):
        from astrbot_host.video.decoder import _decoded_dimensions_compatible

        movie = NS(width=640, height=480, frame_count=30)
        self.assertTrue(_decoded_dimensions_compatible((640, 480), movie))
        self.assertTrue(_decoded_dimensions_compatible((480, 640), movie))  # rotated
        self.assertTrue(_decoded_dimensions_compatible((640, 482), movie))  # 2px alignment
        self.assertTrue(_decoded_dimensions_compatible((854, 480), movie))  # SAR 4:3 DAR
        self.assertFalse(_decoded_dimensions_compatible((4097, 480), movie))  # exceeds side cap
        self.assertFalse(_decoded_dimensions_compatible((3200, 2400), movie))  # wild mismatch on both axes

    async def test_fish_audio_s3_pro_pools_client_and_retries_503(self):
        import httpx
        from astrbot_host.fish_audio import close_s3_pro_client, synthesize_s3_pro

        created_clients = 0
        calls = 0
        statuses = [503, 200, 200, 200, 200, 200]

        def handle(request):
            nonlocal calls
            status = statuses[calls]
            calls += 1
            return httpx.Response(status, headers={"content-type": "audio/wav"}, content=b"RIFFwavdata")

        real_cls = httpx.AsyncClient

        def factory(**kwargs):
            nonlocal created_clients
            created_clients += 1
            return real_cls(transport=httpx.MockTransport(handle), **kwargs)

        class _Req:
            def model_dump(self, **_kw):
                return {"reference_id": "abc"}

        provider = NS(
            api_base="https://api.fish.audio/v1",
            proxy="",
            timeout=10,
            headers={"authorization": "Bearer k"},
            _generate_request=AsyncMock(return_value=_Req()),
        )
        with patch("httpx.AsyncClient", side_effect=factory), \
                patch("astrbot_host.fish_audio.asyncio.sleep", new_callable=AsyncMock):
            try:
                for _ in range(5):
                    audio = await synthesize_s3_pro(
                        provider, "hello", model="s3-pro", language="zh", max_bytes=1024 * 1024
                    )
                    self.assertEqual(audio, b"RIFFwavdata")
            finally:
                await close_s3_pro_client(provider)

        self.assertEqual(created_clients, 1, "S3 Pro must reuse one pooled httpx.AsyncClient")
        self.assertEqual(calls, 6, "503 must retry once and succeed, plus 4 more calls")

    async def test_together_media_ssrf_room_quotas_detach_cancel_and_epub_hardening(self):
        from astrbot_host.native_extensions.together.common import RoomIdentityError
        from astrbot_host.native_extensions.together.rooms_methods import TogetherRoomsMethods
        from astrbot_host.native_extensions.together.server import (
            validate_together_media_dns,
            validate_together_media_url,
        )
        from companion_v2.together.models import RoomTicket
        from companion_v2.together.novel_library import NovelLibrary

        # 1) Together media SSRF hop checks
        with self.assertRaises(ValueError):
            validate_together_media_url("http://127.0.0.1/secret")
        with self.assertRaises(ValueError):
            validate_together_media_url("http://169.254.169.254/latest/meta-data/")
        with patch("socket.getaddrinfo", return_value=[(2, 1, 6, "", ("10.0.0.1", 443))]):
            with self.assertRaises(ValueError):
                validate_together_media_dns("https://rebind.example/video.mp4")

        # 2) Together room quotas + repeated detach cancels previous close task
        class _DummyRooms(TogetherRoomsMethods):
            def __init__(self):
                self.rooms = {}
                self.detached_rooms = {}
                self.room_resume_grace_seconds = 30
                self.max_rooms_per_user = 2
                self.max_total_rooms = 3
                self.call_tts_language = "follow"

            def _normalize_call_tts_language(self, v):
                return v

            async def _prime_astrbot_room_history(self, _r):
                return None

            async def _notify_shared_activity_started(self, _r):
                return None

            async def _stop_live_mouth_sync(self, _r):
                return None

            async def close_room(self, room):
                self.rooms.pop(room.room_id, None)

        mgr = _DummyRooms()
        now_ts = time.time()
        r1 = await mgr.open_room(RoomTicket(token="t1", mode="call", user_id="u1", created_at=now_ts, expires_at=now_ts + 60), NS(closed=False))
        r2 = await mgr.open_room(RoomTicket(token="t2", mode="call", user_id="u1", created_at=now_ts, expires_at=now_ts + 60), NS(closed=False))
        with self.assertRaises(RoomIdentityError):
            await mgr.open_room(RoomTicket(token="t3", mode="call", user_id="u1", created_at=now_ts, expires_at=now_ts + 60), NS(closed=False))
        # Repeated detach cancels prior close task
        await mgr.detach_room(r1)
        first_task = r1.detach_close_task
        r1.members["u1"].websocket = NS(closed=False)
        await mgr.detach_room(r1)
        second_task = r1.detach_close_task
        await asyncio.sleep(0)
        self.assertTrue(first_task.cancelled())
        self.assertIsNot(first_task, second_task)
        second_task.cancel()
        await asyncio.gather(second_task, return_exceptions=True)

        # 3) EPUB Chinese percent-encoded href, malformed OPF XML -> ValueError, and ZIP bomb cap
        with tempfile.TemporaryDirectory() as tmp:
            lib = NovelLibrary(Path(tmp))

            # 3a: Chinese percent-encoded href
            buf_ok = io.BytesIO()
            with zipfile.ZipFile(buf_ok, "w") as zf:
                zf.writestr(
                    "META-INF/container.xml",
                    '<?xml version="1.0"?><container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">'
                    '<rootfiles><rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/></rootfiles></container>',
                )
                zf.writestr(
                    "OEBPS/content.opf",
                    '<?xml version="1.0"?><package><metadata><title>测试书</title></metadata>'
                    '<manifest><item id="c1" href="%E7%AC%AC%E4%B8%80%E7%AB%A0.xhtml" media-type="application/xhtml+xml"/></manifest>'
                    '<spine><itemref idref="c1"/></spine></package>',
                )
                zf.writestr(
                    "OEBPS/第一章.xhtml",
                    '<html><head><title>第一章 初遇</title></head><body><h1>第一章 初遇</h1><p>正文内容在这里。</p></body></html>',
                )
            imported = lib.import_bytes("book.epub", buf_ok.getvalue())
            self.assertEqual(imported["title"], "测试书")
            self.assertEqual(imported["chapter_count"], 1)

            # 3b: Malformed OPF XML raises ValueError (400), not ET.ParseError (500)
            buf_bad = io.BytesIO()
            with zipfile.ZipFile(buf_bad, "w") as zf:
                zf.writestr(
                    "META-INF/container.xml",
                    '<?xml version="1.0"?><container><rootfiles><rootfile full-path="OEBPS/content.opf"/></rootfiles></container>',
                )
                zf.writestr("OEBPS/content.opf", "<package><broken")
            with self.assertRaises(ValueError):
                lib.import_bytes("bad.epub", buf_bad.getvalue())

            # 3c: Real decompressed byte budget stops ZIP bomb
            buf_bomb = io.BytesIO()
            with zipfile.ZipFile(buf_bomb, "w", compression=zipfile.ZIP_DEFLATED) as zf:
                zf.writestr(
                    "META-INF/container.xml",
                    '<?xml version="1.0"?><container><rootfiles><rootfile full-path="OEBPS/content.opf"/></rootfiles></container>',
                )
                zf.writestr(
                    "OEBPS/content.opf",
                    '<?xml version="1.0"?><package><metadata><title>Bomb</title></metadata>'
                    '<manifest><item id="c1" href="c1.xhtml" media-type="application/xhtml+xml"/></manifest>'
                    '<spine><itemref idref="c1"/></spine></package>',
                )
                zf.writestr("OEBPS/c1.xhtml", "<p>" + ("A" * (2 * 1024 * 1024)) + "</p>")
            with patch("companion_v2.together.novel_library.MAX_EPUB_DECOMPRESSED_BYTES", 512 * 1024):
                with self.assertRaises(ValueError):
                    lib.import_bytes("bomb.epub", buf_bomb.getvalue())

    async def test_off_loop_cpu_and_lru_and_tunnel_cancel_cleanup(self):
        from collections import OrderedDict
        from astrbot_host.native_extensions.together.deepseek_asr import DeepSeekASRProvider
        from astrbot_host.native_extensions.together.media_methods import TogetherMediaMethods
        from astrbot_host.native_extensions.together import tunnel as together_tunnel
        from astrbot_host.native_extensions.game import tunnel as game_tunnel

        # 1) DeepSeek ASR WAV validation offloaded via asyncio.to_thread
        with tempfile.TemporaryDirectory() as tmp_wav:
            wav_path = Path(tmp_wav) / "voice.wav"
            buf = io.BytesIO()
            with wave.open(buf, "wb") as w:
                w.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
                w.writeframes(b"\x01\x00" * 1600)
            wav_path.write_bytes(buf.getvalue())

            to_thread_calls = 0
            real_to_thread = asyncio.to_thread

            async def counting_to_thread(fn, *a, **kw):
                nonlocal to_thread_calls
                to_thread_calls += 1
                return await real_to_thread(fn, *a, **kw)

            class _FakeResp:
                status_code = 200

                @staticmethod
                def json():
                    return {"text": "你好世界"}

            class _FakeHttpxClient:
                def __init__(self, **_kw):
                    pass

                async def __aenter__(self):
                    return self

                async def __aexit__(self, *a):
                    return False

                async def post(self, *_a, **_kw):
                    return _FakeResp()

            asr = DeepSeekASRProvider(api_key="test-token-placeholder")
            with patch("astrbot_host.native_extensions.together.deepseek_asr.asyncio.to_thread", side_effect=counting_to_thread), \
                    patch("httpx.AsyncClient", _FakeHttpxClient):
                text = await asr.get_text(str(wav_path))
            self.assertGreaterEqual(to_thread_calls, 1)
            self.assertEqual(text, "你好世界")

        # 2) Bounded LRU eviction for _native_novel_libraries
        with tempfile.TemporaryDirectory() as tmp:
            class _DummyMedia(TogetherMediaMethods):
                MAX_NATIVE_NOVEL_LIBRARIES = 3

                def __init__(self):
                    self.data_dir = Path(tmp)
                    self.novel_max_upload_mb = 16
                    self._native_novel_libraries = OrderedDict()

            media = _DummyMedia()
            for idx in range(5):
                media._novel_library_for(NS(native_v2=NS(scope_key=f"s{idx}")))
            self.assertEqual(len(media._native_novel_libraries), 3)
            self.assertNotIn("s0", media._native_novel_libraries)
            self.assertNotIn("s1", media._native_novel_libraries)

        # 3) Tunnel cancel terminates spawned cloudflared process tree
        for mod, factory in (
            (together_tunnel, lambda: together_tunnel.CloudflareQuickTunnel(local_url="http://127.0.0.1:18999")),
            (game_tunnel, lambda: game_tunnel.QuickTunnel("http://127.0.0.1:18999", allow_download=False)),
        ):
            killed = []

            class _StuckStdout:
                async def readline(self):
                    await asyncio.sleep(10)
                    return b""

            class _FakeProc:
                pid = 424242
                returncode = None
                stdout = _StuckStdout()

            async def fake_spawn(*_a, **_kw):
                return NS(process=_FakeProc(), job=None)

            async def fake_terminate(proc, **_kw):
                killed.append(proc.pid)

            tun = factory()
            with patch.object(tun, "binary_path", return_value=Path("cloudflared")), \
                    patch("astrbot_host.subprocess_kit.spawn_managed_subprocess_async", side_effect=fake_spawn), \
                    patch("astrbot_host.subprocess_kit.terminate_process_tree_async", side_effect=fake_terminate), \
                    patch.object(together_tunnel, "spawn_managed_subprocess_async", side_effect=fake_spawn), \
                    patch.object(together_tunnel, "terminate_process_tree_async", side_effect=fake_terminate):
                task = asyncio.create_task(tun.start())
                await asyncio.sleep(0.04)
                task.cancel()
                with self.assertRaises(asyncio.CancelledError):
                    await task
            self.assertEqual(killed, [424242], f"{type(tun).__name__} did not terminate cloudflared on cancel")


class UpstreamFusionIntegrationTests(unittest.IsolatedAsyncioTestCase):
    async def test_subprocess_kit_attaches_host_job_first_and_nests_per_task_job(self):
        from companion_v2.foundation import subprocess_kit as sk
        from companion_v2.runtime.windows_job_object import (
            _build_win32_structures,
            get_host_job_object,
        )

        # Verify subprocess_kit reuses #1132 Win32 ABI structures on Windows instead of redefining them.
        if os.name == "nt":
            import ctypes

            basic_cls, io_cls, ext_cls = _build_win32_structures()
            self.assertEqual(
                ctypes.sizeof(sk._JOBOBJECT_EXTENDED_LIMIT_INFORMATION),
                ctypes.sizeof(ext_cls),
            )
            self.assertEqual(
                ctypes.sizeof(sk._JOBOBJECT_BASIC_LIMIT_INFORMATION),
                ctypes.sizeof(basic_cls),
            )
            self.assertEqual(ctypes.sizeof(sk._IO_COUNTERS), ctypes.sizeof(io_cls))

        attach_calls = []

        def recording_attacher(proc):
            attach_calls.append(getattr(proc, "pid", None))
            return sk.attach_process_to_host_job(proc)

        outcome = await sk.run_managed_subprocess_async(
            sys.executable,
            "-c",
            "print('nested-ok')",
            timeout=10.0,
            host_job_attacher=recording_attacher,
        )
        self.assertEqual(outcome.returncode, 0)
        self.assertIn(b"nested-ok", outcome.stdout)
        if os.name == "nt":
            self.assertEqual(len(attach_calls), 1)
            self.assertTrue(isinstance(attach_calls[0], int) and attach_calls[0] > 0)
            self.assertTrue(get_host_job_object().active)

    async def test_voice_transient_error_mimo_fallback_preserves_mimo_config_and_fish_cues(self):
        from astrbot_host.voice import MimoVoiceConfig, NativeVoiceReply

        spoken_seen = []

        class _FailingFishS1:
            provider_config = {"type": "fishaudio_tts_api", "model": "s1"}
            provider_settings = {}

            async def get_audio(self, text):
                spoken_seen.append(text)
                raise RuntimeError("transient fish outage")

        mimo_calls = []
        with tempfile.TemporaryDirectory() as tmp:
            wav_path = Path(tmp) / "mimo.wav"
            with wave.open(str(wav_path), "wb") as wf:
                wf.setnchannels(1)
                wf.setsampwidth(2)
                wf.setframerate(8000)
                wf.writeframes(b"\x00\x00" * 80)

            class _FakeMimo:
                async def get_audio(self, _text):
                    return str(wav_path)

            def fake_find_mimo(context, scope, *, tool_name=None, voice_name=None, style_prompt=None):
                mimo_calls.append((tool_name, voice_name, style_prompt))
                return _FakeMimo()

            ctx = NS(get_provider_by_id=lambda _id: _FailingFishS1(), get_all_tts_providers=lambda: [])
            reply = NativeVoiceReply(
                ctx,
                mimo_config=MimoVoiceConfig(
                    tool_name="custom_mimo_tool",
                    voice_name="default_voice",
                    style_prompt="gentle",
                ),
            )
            task = NS(scope=NS(kind=NS(value="private"), platform="test", session_id="u-fuse"))
            with patch("astrbot_host.voice._configured_tts_provider", return_value=_FailingFishS1()), \
                    patch("astrbot_host.voice._find_mimo_voice_clone", side_effect=fake_find_mimo), \
                    patch("astrbot_host.voice.get_astrbot_temp_path", return_value=tmp):
                res = await reply.render(
                    task,
                    "[laugh] 你好呀",
                    provider_id="fish1",
                    mimo_voice_name="override_voice",
                    mimo_style_prompt="cheerful",
                )

        self.assertIsNotNone(res)
        self.assertEqual(res["type"], "record")
        # #1145 FishAudio S1 cue normalization ran on primary path before transient failure.
        self.assertEqual(spoken_seen, ["(laughing) 你好呀"])
        # #1145 MiMo settings forwarded intact when P18 transient fallback triggers.
        self.assertEqual(mimo_calls, [("custom_mimo_tool", "override_voice", "cheerful")])

    async def test_game_activity_retains_90s_timeout_with_deadlock_guards(self):
        from astrbot_host.native_extensions.game.activity_methods import (
            GAME_LLM_TIMEOUT_SECONDS,
            GameActivityMethods,
        )
        from companion_v2.games.room_manager import RoomManager

        self.assertEqual(GAME_LLM_TIMEOUT_SECONDS, 90)
        seen_timeouts = []

        class _Host(GameActivityMethods):
            def __init__(self, mgr):
                self.manager = mgr

            async def _persona_prompt(self, _room):
                return ""

            async def _call_room_model(self, _room, *, system_prompt, prompt, timeout=0):
                seen_timeouts.append(timeout)
                await asyncio.sleep(5)
                return ""

        from companion_v2.games.turtle_soup import TurtleSoupGame

        mgr = RoomManager()
        room = await mgr.create_room(
            source="private",
            session_id="u-ts-timeout",
            platform="test",
            group_id="",
            creator_qq="10001",
            creator_name="tester",
            admin_room=False,
            game_type="turtle_soup",
            difficulty="normal",
            turtle_soup_mode="bot_host",
        )
        ts_game = TurtleSoupGame(mode="bot_host", difficulty="normal", max_hints=3, content_level="normal")
        room.status = "active"
        room.game = ts_game
        host = _Host(mgr)
        task = asyncio.create_task(host._prepare_turtle_soup(room, ts_game))
        await asyncio.sleep(0.05)
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        self.assertEqual(seen_timeouts, [90])
        self.assertNotEqual(ts_game.phase, "preparing")


if __name__ == "__main__":
    unittest.main()
