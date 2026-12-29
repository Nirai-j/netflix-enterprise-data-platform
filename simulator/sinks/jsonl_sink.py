import json
from pathlib import Path


class JsonlSink:
    """Write one file per topic, for checking events without Kafka."""

    def __init__(self, directory):
        self._directory = Path(directory)
        self._directory.mkdir(parents=True, exist_ok=True)
        self._files = {}

    def send(self, topic, key, event):
        if topic not in self._files:
            self._files[topic] = open(self._directory / f"{topic}.jsonl", "w", encoding="utf-8")
        self._files[topic].write(json.dumps(event, separators=(",", ":")) + "\n")

    def close(self):
        for file in self._files.values():
            file.close()
