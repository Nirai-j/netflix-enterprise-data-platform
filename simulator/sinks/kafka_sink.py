import json


class KafkaSink:
    """Publish events as JSON, keyed by profile_id so each viewer stays ordered."""

    def __init__(self, bootstrap_servers):
        from confluent_kafka import Producer

        self._failed = 0
        self._last_error = None
        self._producer = Producer({
            "bootstrap.servers": bootstrap_servers,
            "client.id": "netflix-simulator",
            "enable.idempotence": True,
            "compression.type": "gzip",
            "linger.ms": 50,
        })

    def _on_delivery(self, error, _message):
        if error is not None:
            self._failed += 1
            self._last_error = error

    def send(self, topic, key, event):
        payload = json.dumps(event, separators=(",", ":")).encode()
        while True:
            try:
                self._producer.produce(topic, payload, key=key.encode(), on_delivery=self._on_delivery)
                break
            except BufferError:  # local queue is full: let it drain
                self._producer.poll(1)
        self._producer.poll(0)

    def close(self):
        undelivered = self._producer.flush(30)
        if undelivered or self._failed:
            raise RuntimeError(
                f"{undelivered + self._failed} events were not delivered "
                f"(last error: {self._last_error})"
            )
