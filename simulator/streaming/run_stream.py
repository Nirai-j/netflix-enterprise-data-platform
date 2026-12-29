"""Send simulated viewing events to Kafka or to local files.

    python -m simulator.streaming.run_stream backfill --sink file
    python -m simulator.streaming.run_stream backfill --days 7 --sessions 5000
    python -m simulator.streaming.run_stream live --sessions-per-minute 20
"""
import argparse
import json
import time
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

from simulator.sinks.jsonl_sink import JsonlSink
from simulator.sinks.kafka_sink import KafkaSink
from simulator.streaming.event_engine import NO_DEFECTS, Defects, EventEngine
from simulator.streaming.reference_data import load_reference_data

OUTPUT = Path("simulator/output/streaming")


def _positive(kind):
    def parse(text):
        value = kind(text)
        if value <= 0:
            raise argparse.ArgumentTypeError("must be greater than 0")
        return value
    return parse


def parse_args(argv=None):
    shared = argparse.ArgumentParser(add_help=False)
    shared.add_argument("--sink", choices=["kafka", "file"], default="kafka")
    shared.add_argument("--bootstrap-servers", default="localhost:9092")
    shared.add_argument("--seed", type=int, default=42)
    shared.add_argument("--no-defects", action="store_true", help="send only clean events")

    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    modes = parser.add_subparsers(dest="mode", required=True)
    backfill = modes.add_parser("backfill", parents=[shared], help="send past events as fast as possible")
    backfill.add_argument("--days", type=_positive(int), default=7)
    backfill.add_argument("--sessions", type=_positive(int), default=5000)
    backfill.add_argument(
        "--end", type=lambda d: datetime.strptime(d, "%Y-%m-%d").replace(tzinfo=timezone.utc),
        help="last day, exclusive, UTC (YYYY-MM-DD). Default: today",
    )
    live = modes.add_parser("live", parents=[shared], help="send events in real time until stopped")
    live.add_argument("--sessions-per-minute", type=_positive(float), default=20)
    live.add_argument("--minutes", type=_positive(float), help="stop after this long")
    return parser.parse_args(argv)


def run(args):
    now = datetime.now(timezone.utc)
    if args.mode == "backfill":
        end = args.end or now.replace(hour=0, minute=0, second=0, microsecond=0)
        start = end - timedelta(days=args.days)
        run_id = f"backfill_{start:%Y%m%d}_{end:%Y%m%d}_{args.sessions}"
    else:
        run_id = f"live_{now:%Y%m%dT%H%M%S%f}"

    engine = EventEngine(
        load_reference_data(), args.seed, run_id, NO_DEFECTS if args.no_defects else Defects()
    )
    if args.mode == "backfill":
        deliveries = engine.backfill(start, end, args.sessions)
    else:
        deliveries = engine.live(now, args.sessions_per_minute)
    stop_at = now + timedelta(minutes=args.minutes) if getattr(args, "minutes", None) else None

    directory = OUTPUT / run_id
    directory.mkdir(parents=True, exist_ok=True)
    sink = JsonlSink(directory) if args.sink == "file" else KafkaSink(args.bootstrap_servers)
    counts = Counter()
    # The manifest records every injected defect, so quality checks can later be
    # scored on what they caught.
    manifest_path = directory / "defects.jsonl"
    with open(manifest_path, "w", encoding="utf-8") as manifest:
        try:
            for delivery in deliveries:
                if args.mode == "live":
                    if stop_at and delivery.deliver_at >= stop_at:
                        break
                    wait = (delivery.deliver_at - datetime.now(timezone.utc)).total_seconds()
                    if wait > 0:
                        time.sleep(wait)
                sink.send(delivery.topic, delivery.key, delivery.event)
                counts[delivery.topic] += 1
                if delivery.defect:
                    counts[f"defect {delivery.defect}"] += 1
                    manifest.write(json.dumps({
                        "event_id": delivery.event["event_id"],
                        "topic": delivery.topic,
                        "defect": delivery.defect,
                    }) + "\n")
        except KeyboardInterrupt:
            print("Stopping")
        finally:
            sink.close()
    for name, count in sorted(counts.items()):
        print(f"{name}: {count}")
    print(f"Defect manifest: {manifest_path}")
    return counts


if __name__ == "__main__":
    run(parse_args())
