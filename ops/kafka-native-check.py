"""Exercise Booking's actual Kafka publisher/consumer with a local broker and synthetic inbox."""

import json
import os
import subprocess
import sys
import time
from pathlib import Path

from confluent_kafka import Consumer, Producer, TopicPartition

from native import ROOT, environment

sys.path.insert(0, str(ROOT / "tests"))
from test_stack import book, dates, db, expect, token  # noqa: E402


def eventually(check, seconds=35):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        result = check()
        if result:
            return result
        time.sleep(0.5)
    raise AssertionError("Timed out waiting for event progress")


def start(role, topic, broker):
    folder = ROOT.parent / "rental-booking"
    env = {**environment("booking", True), "KAFKA_BOOTSTRAP": broker, "KAFKA_TOPIC": topic}
    env["WORKER_METRICS_PORT"] = "19101" if role == "publisher" else "19102"
    return subprocess.Popen([sys.executable, "-m", "app.worker", role], cwd=folder, env=env)


def query(sql, value):
    with db("booking") as connection:
        return connection.execute(sql, (value,)).fetchone()


def delivered(event_id):
    return query("SELECT state,updated_at FROM delivery WHERE event_id=%s", event_id)


def check():
    broker = os.getenv("KAFKA_BOOTSTRAP", "127.0.0.1:19092")
    topic = os.getenv("KAFKA_TOPIC", "motokh.booking.v1")
    producer = Producer({"bootstrap.servers": broker})
    # Start the relay while the email consumer is stopped.
    publisher = start("publisher", topic, broker)
    worker = None
    monitor = None
    try:
        item = expect(book(token("renter"), dates()), 201)
        booking_id = item["id"]
        event = eventually(lambda: query("""
            SELECT payload FROM outbox WHERE payload->>'booking_id'=%s
            AND type='booking.confirmed' AND published_at IS NOT NULL
        """, booking_id))[0]
        assert delivered(event["id"]) is None
        worker = start("consumer", topic, broker)

        def mail_delivered():
            row = delivered(event["id"])
            return row if row and row[0] == "sent" else None

        sent = eventually(mail_delivered)
        observed = []
        producer.produce(topic, key=booking_id, value=json.dumps(event),
                         on_delivery=lambda error, message: observed.append((error, message)))
        assert not producer.flush(10) and observed and observed[0][0] is None
        report = observed[0][1]
        monitor = Consumer({"bootstrap.servers": broker, "group.id": "motokh-notifications-v1"})
        partition = TopicPartition(topic, report.partition())

        def replay_committed():
            return monitor.committed([partition], timeout=3)[0].offset > report.offset()

        eventually(replay_committed)
        assert delivered(event["id"]) == sent
        message_id = f"<{event['id']}@motokh.invalid>".encode()
        inbox = ROOT / "evidence" / "mail"
        assert sum(message_id in file.read_bytes() for file in inbox.glob("*.eml")) == 1
        print("Kafka outage recovery and replay verified with a single SMTP message")
    finally:
        if monitor:
            monitor.close()
        for process in (worker, publisher):
            if process:
                process.terminate()
                process.wait(timeout=10)


if __name__ == "__main__":
    check()
