"""Session-first event simulation.

A viewing session is decided first (who, what, how long) and the individual
events are derived from it, so every sequence is one a real player could emit.
"""
import heapq
import random
import uuid
from bisect import bisect
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from itertools import accumulate
from typing import Iterator, List, Optional

from simulator.streaming.reference_data import Playable, Profile, ReferenceData, Title

PLAYBACK_TOPIC = "playback.events"
SEARCH_TOPIC = "search.events"
RECOMMENDATION_TOPIC = "recommendation.events"
TOPICS = (PLAYBACK_TOPIC, SEARCH_TOPIC, RECOMMENDATION_TOPIC)

SCHEMA_VERSION = 1
QUALITIES = ["SD", "HD", "FULL_HD", "UHD"]
DEVICES = {"TV": 50, "MOBILE": 25, "WEB": 15, "TABLET": 10}
# (share of profiles, relative chance of starting a session)
COHORTS = {"HEAVY": (0.15, 23), "MEDIUM": (0.35, 7), "LIGHT": (0.50, 2)}
ZIPF_EXPONENT = 1.1
# Relative activity per UTC hour: quiet overnight, evening peak.
HOURLY_ACTIVITY = [3, 2, 1, 1, 1, 2, 3, 4, 5, 5, 6, 6, 7, 7, 7, 8, 9, 11, 14, 16, 16, 13, 9, 5]


@dataclass(frozen=True)
class Defects:
    """Rates of deliberately injected problems, used to test the pipeline."""

    late: float = 0.02
    duplicate: float = 0.01
    invalid: float = 0.002
    missing_end: float = 0.03


NO_DEFECTS = Defects(0, 0, 0, 0)


@dataclass(order=True)
class Delivery:
    """An event plus when it reaches Kafka, which can be after it happened."""

    deliver_at: datetime
    sequence: int
    topic: str = field(compare=False)
    key: str = field(compare=False)
    event: dict = field(compare=False)
    defect: Optional[str] = field(compare=False, default=None)


def _iso(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


class _WeightedPicker:
    def __init__(self, items, weights):
        self.items = items
        self.cumulative = list(accumulate(weights))

    def pick(self, rng):
        return self.items[bisect(self.cumulative, rng.random() * self.cumulative[-1])]


class EventEngine:
    def __init__(self, reference: ReferenceData, seed: int, run_id: str, defects: Defects = Defects()):
        # Cohorts and popularity depend only on the seed, so they stay stable
        # between runs. Everything else also depends on run_id, so two different
        # runs never reuse an event_id, while repeating a run reproduces it.
        stable = random.Random(seed)
        self.rng = random.Random(f"{seed}|{run_id}")
        self.defects = defects
        self._sequence = 0
        self._busy_until = {}

        cohorts = stable.choices(
            list(COHORTS), [share for share, _ in COHORTS.values()], k=len(reference.profiles)
        )
        self._profiles = _WeightedPicker(reference.profiles, [COHORTS[c][1] for c in cohorts])

        ranked = stable.sample(reference.titles, len(reference.titles))
        weights = [1 / rank ** ZIPF_EXPONENT for rank in range(1, len(ranked) + 1)]
        self._all_titles = _WeightedPicker(ranked, weights)
        kids = [(t, w) for t, w in zip(ranked, weights) if t.kids_safe]
        self._kids_titles = _WeightedPicker([t for t, _ in kids], [w for _, w in kids])

    # -- streams ---------------------------------------------------------

    def backfill(self, start: datetime, end: datetime, sessions: int) -> Iterator[Delivery]:
        """All deliveries for a past window, in the order they reach Kafka."""
        hours = int((end - start).total_seconds() // 3600)
        if hours < 1:
            raise ValueError("The backfill window must be at least one hour")
        starts = [start + timedelta(hours=h) for h in range(hours)]
        weights = [
            HOURLY_ACTIVITY[s.hour] * (1.3 if s.weekday() >= 5 else 1.0) for s in starts
        ]
        chosen = self.rng.choices(starts, weights, k=sessions)
        arrivals = sorted(s + timedelta(seconds=self.rng.uniform(0, 3600)) for s in chosen)
        for delivery in self._deliver(iter(arrivals)):
            if delivery.deliver_at < end:
                yield delivery

    def live(self, start: datetime, sessions_per_minute: float) -> Iterator[Delivery]:
        """An endless stream. The caller waits until each deliver_at."""

        def arrivals():
            moment = start
            while True:
                moment += timedelta(minutes=self.rng.expovariate(sessions_per_minute))
                yield moment

        return self._deliver(arrivals())

    def _deliver(self, arrivals) -> Iterator[Delivery]:
        pending: List[Delivery] = []
        for arrival in arrivals:
            # A visit never delivers anything before it starts, so everything
            # up to the next arrival is final and can be released.
            while pending and pending[0].deliver_at <= arrival:
                yield heapq.heappop(pending)
            for delivery in self._visit(arrival):
                heapq.heappush(pending, delivery)
        while pending:
            yield heapq.heappop(pending)

    # -- one visit: discovery followed by one or more sessions -------------

    def _visit(self, now: datetime) -> List[Delivery]:
        profile = self._available_profile(now)
        if profile is None:
            return []
        rng, out = self.rng, []
        device = rng.choices(list(DEVICES), list(DEVICES.values()))[0]
        title = self._pick_title(profile)

        route = rng.random()
        if route < 0.45:
            now = self._recommendations(out, profile, device, title, now)
        elif route < 0.75:
            now, title = self._search(out, profile, device, title, now)

        if title is not None:
            now = self._watch(out, profile, device, title, now)
        self._busy_until[profile.profile_id] = now
        return out

    def _available_profile(self, now) -> Optional[Profile]:
        for _ in range(20):
            profile = self._profiles.pick(self.rng)
            busy = self._busy_until.get(profile.profile_id)
            if profile.created_at <= now and (busy is None or busy < now):
                return profile
        return None

    def _pick_title(self, profile) -> Title:
        return (self._kids_titles if profile.is_kids else self._all_titles).pick(self.rng)

    def _recommendations(self, out, profile, device, clicked: Title, now) -> datetime:
        rng = self.rng
        request_id = self._id()
        shown = [clicked]
        while len(shown) < 6:
            title = self._pick_title(profile)
            if title not in shown:
                shown.append(title)
        rng.shuffle(shown)
        for rank, title in enumerate(shown, start=1):
            self._emit(out, RECOMMENDATION_TOPIC, profile, "RECOMMENDATION_SHOWN", now, {
                "recommendation_id": request_id, "content_id": title.content_id,
                "rank": rank, "device_type": device,
            })
        now += timedelta(seconds=rng.uniform(2, 40))
        self._emit(out, RECOMMENDATION_TOPIC, profile, "RECOMMENDATION_CLICKED", now, {
            "recommendation_id": request_id, "content_id": clicked.content_id,
            "rank": shown.index(clicked) + 1, "device_type": device,
        })
        return now + timedelta(seconds=rng.uniform(1, 5))

    def _search(self, out, profile, device, title: Title, now):
        rng = self.rng
        search_id = self._id()
        outcome = rng.random()
        found = outcome >= 0.10
        clicked = outcome >= 0.30
        text = title.name.lower() if rng.random() < 0.7 else title.genre.lower().replace("_", " ")
        if not found:
            text = text[::-1]  # a query that matches nothing
        results = rng.randint(1, 40) if found else 0
        self._emit(out, SEARCH_TOPIC, profile, "SEARCH", now, {
            "search_id": search_id, "search_text": text, "results_count": results,
            "content_id": None, "rank": None, "device_type": device,
        })
        now += timedelta(seconds=rng.uniform(2, 30))
        if not clicked:
            return now, None
        self._emit(out, SEARCH_TOPIC, profile, "SEARCH_RESULT_CLICKED", now, {
            "search_id": search_id, "search_text": text, "results_count": results,
            "content_id": title.content_id, "rank": rng.randint(1, min(results, 10)),
            "device_type": device,
        })
        return now + timedelta(seconds=rng.uniform(1, 5)), title

    def _watch(self, out, profile, device, title: Title, now) -> datetime:
        index = self.rng.randrange(len(title.playables))
        while True:
            now, completed = self._session(out, profile, device, title.playables[index], now)
            index += 1
            # Binge: finishing an episode often starts the next one.
            if not completed or index >= len(title.playables) or self.rng.random() > 0.55:
                return now
            now += timedelta(seconds=self.rng.uniform(5, 15))

    def _session(self, out, profile, device, item: Playable, now):
        rng = self.rng
        completed = rng.random() < 0.55
        watch = item.duration_seconds if completed else max(
            20, int(item.duration_seconds * rng.betavariate(1.2, 2.5))
        )
        quality = rng.choice(QUALITIES[: QUALITIES.index(profile.max_quality) + 1][-2:])
        session = {
            "session_id": self._id(), "content_id": item.content_id,
            "season_id": item.season_id, "episode_id": item.episode_id,
            "device_type": device, "quality": quality,
        }

        def emit(event_type, position):
            self._emit(out, PLAYBACK_TOPIC, profile, event_type, now, {
                **session, "position_seconds": position,
                "duration_seconds": item.duration_seconds,
            })

        emit("PLAY", 0)
        position = 0
        pauses = rng.choices([0, 1, 2, 3], [50, 30, 15, 5])[0]
        for point in sorted(rng.sample(range(1, watch), min(pauses, watch - 1))):
            now += timedelta(seconds=point - position)
            position = point
            emit("PAUSE", position)
            now += timedelta(seconds=rng.uniform(5, 600))
            emit("RESUME", position)
        now += timedelta(seconds=watch - position)
        # Some players crash or lose connection and never report an ending.
        if rng.random() < self.defects.missing_end:
            out[-1].defect = out[-1].defect or "MISSING_END"
            return now, False
        emit("COMPLETE" if completed else "STOP", watch)
        return now, completed

    # -- emit, with defect injection ---------------------------------------

    def _id(self) -> str:
        return str(uuid.UUID(int=self.rng.getrandbits(128), version=4))

    def _emit(self, out, topic, profile, event_type, event_ts, fields):
        rng = self.rng
        event = {
            "event_id": self._id(),
            "event_type": event_type,
            "event_ts": _iso(event_ts),
            "schema_version": SCHEMA_VERSION,
            "profile_id": profile.profile_id,
            **fields,
        }
        deliver_at, defect = event_ts + timedelta(milliseconds=rng.uniform(20, 800)), None
        if rng.random() < self.defects.invalid:
            event["event_ts" if rng.random() < 0.5 else "profile_id"] = None
            defect = "INVALID"
        elif rng.random() < self.defects.late:
            deliver_at += timedelta(minutes=rng.uniform(1, 45))
            defect = "LATE"
        self._push(out, deliver_at, topic, profile, event, defect)
        if rng.random() < self.defects.duplicate:
            again = deliver_at + timedelta(seconds=rng.uniform(1, 60))
            self._push(out, again, topic, profile, event, "DUPLICATE")

    def _push(self, out, deliver_at, topic, profile, event, defect):
        self._sequence += 1
        out.append(Delivery(deliver_at, self._sequence, topic, profile.profile_id, event, defect))
