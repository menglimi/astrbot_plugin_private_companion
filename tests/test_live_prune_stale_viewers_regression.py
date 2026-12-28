"""Regression: prune_stale_viewers also prunes per-platform viewer buckets.

Twitch writes viewer_activity / viewer_observations under
live_stream_companion.platforms.twitch (see activity_methods._v2_live_state_store),
but the 30-day TTL prune used to walk only the top-level live_stream_companion
dict, leaving stale twitch viewer records forever.
"""

from pathlib import Path
from tempfile import TemporaryDirectory
import time
import unittest
from types import SimpleNamespace as NS

from astrbot_host.native_extensions.live.state import (
    DEFAULT_VIEWER_TTL_DAYS,
    LiveStateStore,
)


def _new_store(tmp):
    runtime = NS(controller=None, data_dir=tmp)
    return LiveStateStore(runtime)


class PruneStaleViewersRegressionTests(unittest.TestCase):
    def setUp(self):
        self.temporary = TemporaryDirectory(prefix="w4-live-prune-")
        self.addCleanup(self.temporary.cleanup)
        self.store = _new_store(Path(self.temporary.name))
        self.now = time.time()
        self.stale_ts = self.now - (DEFAULT_VIEWER_TTL_DAYS + 10) * 86400
        self.fresh_ts = self.now - 2 * 86400

    def test_platform_twitch_viewer_activity_pruned_and_fresh_kept(self):
        twitch = self.store.data["live_stream_companion"].setdefault("platforms", {}).setdefault("twitch", {})
        twitch["viewer_activity"] = {
            "twitch:stale": {"viewer_key": "twitch:stale", "last_seen": self.stale_ts},
            "twitch:fresh": {"viewer_key": "twitch:fresh", "last_seen": self.fresh_ts},
        }
        removed = self.store.prune_stale_viewers(now_ts=self.now)
        self.assertEqual(removed, 1)
        self.assertEqual(sorted(twitch["viewer_activity"]), ["twitch:fresh"])

    def test_platform_twitch_viewer_observations_pruned_and_fresh_kept(self):
        twitch = self.store.data["live_stream_companion"].setdefault("platforms", {}).setdefault("twitch", {})
        twitch["viewer_observations"] = {
            "twitch:stale": {"username": "stale", "count": 3, "last_seen": self.stale_ts},
            "twitch:fresh": {"username": "fresh", "count": 2, "last_seen": self.fresh_ts},
            # Records without a numeric timestamp stay untouched (unknown shape).
            "twitch:untimed": {"username": "untimed", "count": 1},
        }
        removed = self.store.prune_stale_viewers(now_ts=self.now)
        self.assertEqual(removed, 1)
        self.assertEqual(sorted(twitch["viewer_observations"]), ["twitch:fresh", "twitch:untimed"])

    def test_any_platform_bucket_is_pruned_not_only_twitch(self):
        platforms = self.store.data["live_stream_companion"].setdefault("platforms", {})
        platforms["bili"] = {
            "viewer_activity": {"bili:stale": {"last_seen": self.stale_ts}, "bili:fresh": {"last_seen": self.fresh_ts}},
        }
        platforms["custom_platform"] = {
            "viewer_observations": {"custom:stale": {"updated_at": self.stale_ts}},
        }
        # Unknown structures under platforms must be preserved verbatim.
        platforms["other"] = {"unrelated": {"last_seen": self.stale_ts}}
        removed = self.store.prune_stale_viewers(now_ts=self.now)
        self.assertEqual(removed, 2)
        self.assertEqual(sorted(platforms["bili"]["viewer_activity"]), ["bili:fresh"])
        self.assertEqual(platforms["custom_platform"]["viewer_observations"], {})
        self.assertEqual(platforms["other"]["unrelated"]["last_seen"], self.stale_ts)

    def test_top_level_viewer_cleanup_not_regressed(self):
        nested = self.store.data["live_stream_companion"]
        nested["viewer_observations"] = {
            "old_viewer": {"name": "old", "last_seen": self.stale_ts},
            "fresh_viewer": {"name": "fresh", "last_seen": self.fresh_ts},
        }
        nested["viewer_activity"] = {
            "bili:stale": {"last_seen": self.stale_ts},
            "bili:fresh": {"last_seen": self.fresh_ts},
        }
        removed = self.store.prune_stale_viewers(now_ts=self.now)
        self.assertEqual(removed, 2)
        self.assertEqual(sorted(nested["viewer_observations"]), ["fresh_viewer"])
        self.assertEqual(sorted(nested["viewer_activity"]), ["bili:fresh"])

    def test_counts_and_prunes_top_level_and_platform_together(self):
        nested = self.store.data["live_stream_companion"]
        nested["viewer_activity"] = {"bili:stale": {"last_seen": self.stale_ts}}
        twitch = nested.setdefault("platforms", {}).setdefault("twitch", {})
        twitch["viewer_activity"] = {"twitch:stale": {"last_seen": self.stale_ts}}
        twitch["viewer_observations"] = {"twitch:stale": {"last_seen": self.stale_ts}}
        removed = self.store.prune_stale_viewers(now_ts=self.now)
        self.assertEqual(removed, 3)
        self.assertEqual(nested["viewer_activity"], {})
        self.assertEqual(twitch["viewer_activity"], {})
        self.assertEqual(twitch["viewer_observations"], {})

    def test_save_persists_platform_prune(self):
        nested = self.store.data["live_stream_companion"]
        twitch = nested.setdefault("platforms", {}).setdefault("twitch", {})
        twitch["viewer_activity"] = {
            "twitch:stale": {"last_seen": self.stale_ts},
            "twitch:fresh": {"last_seen": self.fresh_ts},
        }
        twitch["viewer_observations"] = {"twitch:stale": {"last_seen": self.stale_ts}}
        self.store.save(force=True)
        saved = LiveStateStore(NS(controller=None, data_dir=self.store.runtime.data_dir)).data
        saved_twitch = saved["live_stream_companion"]["platforms"]["twitch"]
        self.assertEqual(sorted(saved_twitch["viewer_activity"]), ["twitch:fresh"])
        self.assertEqual(saved_twitch["viewer_observations"], {})


if __name__ == "__main__":
    unittest.main()
