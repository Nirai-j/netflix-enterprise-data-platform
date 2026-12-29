"""Load the master-data IDs that events must reference.

Reads the COPY blocks in netflix.sql, the dump Aurora was seeded from, so event
IDs always join to the Project 1 tables. Do not regenerate master data for this:
the batch generators are unseeded and would produce different relationships.
"""
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Dict, List, Optional

NEEDED_TABLES = {
    "account.profile",
    "content.title",
    "content.season",
    "content.episode",
    "subscription.plan",
    "subscription.subscription",
}


@dataclass(frozen=True)
class Playable:
    """Something that can be watched: a movie or a single episode."""

    content_id: str
    season_id: Optional[str]
    episode_id: Optional[str]
    duration_seconds: int


@dataclass(frozen=True)
class Title:
    content_id: str
    name: str
    genre: str
    kids_safe: bool
    playables: List[Playable]  # one for a movie, episodes in order for a series


@dataclass(frozen=True)
class Profile:
    profile_id: str
    account_id: str
    is_kids: bool
    created_at: datetime
    max_quality: str


@dataclass(frozen=True)
class ReferenceData:
    profiles: List[Profile]
    titles: List[Title]


def _read_dump(path) -> Dict[str, List[dict]]:
    tables, name, columns = {}, None, []
    with open(path, encoding="utf-8") as dump:
        for line in dump:
            if name is None:
                if line.startswith("COPY "):
                    header = line[len("COPY "):]
                    table = header.split(" ", 1)[0]
                    if table in NEEDED_TABLES:
                        name = table
                        columns = header[header.index("(") + 1:header.index(")")].split(", ")
                        tables[name] = []
            elif line.startswith("\\."):
                name = None
            else:
                values = line.rstrip("\n").split("\t")
                tables[name].append(
                    {c: None if v == "\\N" else v for c, v in zip(columns, values)}
                )
    missing = NEEDED_TABLES - tables.keys()
    if missing:
        raise ValueError(f"{path} has no data for: {', '.join(sorted(missing))}")
    return tables


def load_reference_data(path="netflix.sql") -> ReferenceData:
    tables = _read_dump(path)

    plan_quality = {p["plan_id"]: p["video_quality"] for p in tables["subscription.plan"]}
    # Only accounts with an active subscription can stream.
    account_quality = {
        s["account_id"]: plan_quality[s["plan_id"]]
        for s in tables["subscription.subscription"]
        if s["status"] == "ACTIVE"
    }
    profiles = [
        Profile(
            profile_id=p["profile_id"],
            account_id=p["account_id"],
            is_kids=p["profile_type"] == "KIDS",
            created_at=datetime.fromisoformat(p["created_date"]).replace(tzinfo=timezone.utc),
            max_quality=account_quality[p["account_id"]],
        )
        for p in tables["account.profile"]
        if p["account_id"] in account_quality
    ]

    seasons = defaultdict(list)
    for season in tables["content.season"]:
        seasons[season["content_id"]].append(season)
    episodes = defaultdict(list)
    for episode in tables["content.episode"]:
        episodes[episode["season_id"]].append(episode)

    titles = []
    for t in tables["content.title"]:
        content_id = t["content_id"]
        if t["content_type"] == "MOVIE":
            playables = [Playable(content_id, None, None, int(t["duration_minutes"]) * 60)]
        else:
            playables = [
                Playable(content_id, s["season_id"], e["episode_id"], int(e["duration_minutes"]) * 60)
                for s in sorted(seasons[content_id], key=lambda s: int(s["season_number"]))
                for e in sorted(episodes[s["season_id"]], key=lambda e: int(e["episode_number"]))
            ]
        if playables:
            titles.append(
                Title(content_id, t["title_name"], t["genre"], t["rating"] in ("G", "PG"), playables)
            )
    return ReferenceData(profiles, titles)
