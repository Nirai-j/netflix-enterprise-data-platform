import itertools
import unittest
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

from simulator.streaming.event_engine import (
    NO_DEFECTS, PLAYBACK_TOPIC, RECOMMENDATION_TOPIC, SEARCH_TOPIC, Defects, EventEngine,
)
from simulator.streaming.reference_data import load_reference_data

END = datetime(2026, 12, 1, tzinfo=timezone.utc)
START = END - timedelta(days=7)
REFERENCE = load_reference_data(Path(__file__).parent.parent / "netflix.sql")


def backfill(defects=NO_DEFECTS, run_id="test", sessions=3000):
    return list(EventEngine(REFERENCE, 42, run_id, defects).backfill(START, END, sessions))


class CleanStream(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.deliveries = backfill()
        cls.events = [d.event for d in cls.deliveries]
        cls.playback = [d.event for d in cls.deliveries if d.topic == PLAYBACK_TOPIC]
        cls.sessions = defaultdict(list)
        for event in cls.playback:
            cls.sessions[event["session_id"]].append(event)

    def test_event_ids_are_unique_across_topics(self):
        self.assertEqual({d.topic for d in self.deliveries}, {PLAYBACK_TOPIC, SEARCH_TOPIC, RECOMMENDATION_TOPIC})
        self.assertEqual(len({e["event_id"] for e in self.events}), len(self.events))

    def test_ids_exist_in_master_data(self):
        profiles = {p.profile_id: p for p in REFERENCE.profiles}
        titles = {t.content_id: t for t in REFERENCE.titles}
        playables = {(p.content_id, p.season_id, p.episode_id) for t in REFERENCE.titles for p in t.playables}
        for e in self.events:
            profile = profiles[e["profile_id"]]
            self.assertGreaterEqual(e["event_ts"], profile.created_at.isoformat()[:10])
            if e["content_id"]:
                self.assertTrue(titles[e["content_id"]].kids_safe or not profile.is_kids)
        for e in self.playback:
            self.assertIn((e["content_id"], e["season_id"], e["episode_id"]), playables)

    def test_sessions_follow_a_legal_sequence(self):
        allowed = {
            "PLAY": {"PAUSE", "STOP", "COMPLETE"}, "PAUSE": {"RESUME"},
            "RESUME": {"PAUSE", "STOP", "COMPLETE"}, "STOP": set(), "COMPLETE": set(),
        }
        ended = 0
        for events in self.sessions.values():
            events.sort(key=lambda e: (e["event_ts"], e["position_seconds"]))
            types = [e["event_type"] for e in events]
            self.assertEqual(types[0], "PLAY")
            for a, b in zip(types, types[1:]):
                self.assertIn(b, allowed[a])
            positions = [e["position_seconds"] for e in events]
            self.assertEqual(positions, sorted(positions))
            self.assertLessEqual(positions[-1], events[0]["duration_seconds"])
            ended += types[-1] in ("STOP", "COMPLETE")
        # Only sessions cut off by the end of the window may lack an ending.
        self.assertGreater(ended / len(self.sessions), 0.98)

    def test_profile_never_has_overlapping_sessions(self):
        spans = defaultdict(list)
        for events in self.sessions.values():
            times = [e["event_ts"] for e in events]
            spans[events[0]["profile_id"]].append((min(times), max(times)))
        for items in spans.values():
            items.sort()
            for (_, end), (start, _) in zip(items, items[1:]):
                self.assertLess(end, start)

    def test_popularity_is_skewed(self):
        plays = Counter(e["content_id"] for e in self.playback if e["event_type"] == "PLAY")
        top = sum(n for _, n in plays.most_common(len(REFERENCE.titles) // 10))
        self.assertGreater(top / sum(plays.values()), 0.5)

    def test_delivered_in_order_inside_window(self):
        times = [d.deliver_at for d in self.deliveries]
        self.assertEqual(times, sorted(times))
        self.assertTrue(START <= times[0] and times[-1] < END)


class Repeatability(unittest.TestCase):
    def test_same_run_repeats_and_other_runs_share_no_ids(self):
        first, second, other = backfill(sessions=200), backfill(sessions=200), backfill(run_id="other", sessions=200)
        self.assertEqual([d.event for d in first], [d.event for d in second])
        self.assertFalse({d.event["event_id"] for d in first} & {d.event["event_id"] for d in other})


class DefectInjection(unittest.TestCase):
    def test_defects_are_labelled(self):
        deliveries = backfill(Defects(late=0.05, duplicate=0.05, invalid=0.02, missing_end=0.2))
        labels = Counter(d.defect for d in deliveries)
        for label in ("LATE", "DUPLICATE", "INVALID", "MISSING_END"):
            self.assertGreater(labels[label], 0, label)
        seen = Counter(d.event["event_id"] for d in deliveries)
        repeated = {i for i, n in seen.items() if n > 1}
        labelled = {d.event["event_id"] for d in deliveries if d.defect == "DUPLICATE"}
        self.assertTrue(repeated and repeated <= labelled)
        for d in deliveries:
            if d.event["event_ts"] is None or d.event["profile_id"] is None:
                self.assertIn(d.defect, ("INVALID", "DUPLICATE"))
            self.assertIsNotNone(d.key)


class LiveStream(unittest.TestCase):
    def test_live_starts_now_and_stays_ordered(self):
        engine = EventEngine(REFERENCE, 42, "live", NO_DEFECTS)
        items = list(itertools.islice(engine.live(END, 20), 2000))
        times = [d.deliver_at for d in items]
        self.assertEqual(times, sorted(times))
        self.assertGreaterEqual(times[0], END)


if __name__ == "__main__":
    unittest.main()
