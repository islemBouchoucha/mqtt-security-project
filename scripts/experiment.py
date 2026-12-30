#!/usr/bin/env python3
"""Bounded, local MQTT availability experiment."""

import csv
import json
import math
import os
import statistics
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request
import uuid
from collections import Counter, defaultdict
from datetime import datetime, timezone

import paho.mqtt.client as mqtt

BROKER = "127.0.0.1"
PORT = 1883
PROM = "http://127.0.0.1:9090"

LEGIT_RATE = 10
MESSAGE_SIZE = 256

WARMUP = 5
NORMAL = 15
ATTACK = 45
RECOVERY = 15
WINDOW = 10

MAX_RATE = 20000
MAX_CLIENTS = 10
MAX_DURATION = 60

if len(sys.argv) != 3:
    sys.exit("Usage: python scripts/experiment.py <aggregate_rate> <clients>")

RATE = int(sys.argv[1])
CLIENTS = int(sys.argv[2])

if not 0 <= RATE <= MAX_RATE:
    sys.exit(f"Rate must be between 0 and {MAX_RATE} msg/s")
if RATE == 0:
    if CLIENTS != 0:
        sys.exit("A no-attack baseline requires zero clients")
else:
    if not 1 <= CLIENTS <= MAX_CLIENTS:
        sys.exit(f"Clients must be between 1 and {MAX_CLIENTS}")
    if CLIENTS > RATE:
        sys.exit("Rate must be at least the number of clients")

DURATION = WARMUP + NORMAL + ATTACK + RECOVERY
RUN_ID = datetime.now().strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:6]
OUT = f"results/{RUN_ID}"
os.makedirs(OUT, exist_ok=False)

NORMAL_TOPIC = f"lab/availability/normal/{RUN_ID}"
FLOOD_TOPIC = f"lab/availability/flood/{RUN_ID}"

stop = threading.Event()
lock = threading.Lock()

publisher_records = []
received_records = []
flood_records = []

legit_transmitted = 0
start_mono = None
start_wall_ns = None
phase_boundaries = {}

phase_durations = [
    ("warmup", WARMUP),
    ("normal_only", NORMAL),
    ("attack", ATTACK),
    ("recovery", RECOVERY),
]

def phase_at(timestamp_ns):
    for name, boundary in reversed(list(phase_boundaries.items())):
        if timestamp_ns >= boundary:
            return name
    return "before_start"

def percentile95(values):
    if not values:
        return ""
    values = sorted(values)
    return values[max(0, math.ceil(0.95 * len(values)) - 1)]

def write_csv(path, header, rows):
    with open(path, "w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(header)
        writer.writerows(rows)

def wait_until(target):
    while not stop.is_set():
        remaining = target - time.monotonic()
        if remaining <= 0:
            return True
        stop.wait(min(remaining, 0.05))
    return False

def broker_id():
    return subprocess.check_output(
        ["docker", "inspect", "-f", "{{.Id}}", "mqtt-broker"],
        text=True
    ).strip()

def prom_query(query):
    try:
        url = PROM + "/api/v1/query?" + urllib.parse.urlencode(
            {"query": query}
        )
        with urllib.request.urlopen(url, timeout=2) as response:
            data = json.load(response)

        results = data["data"]["result"]
        if not results:
            return ""

        return float(results[0]["value"][1])
    except Exception:
        return ""

def resource_sampler(container_id):
    cpu_q = (
        'sum(rate(container_cpu_usage_seconds_total'
        f'{{id=~".*{container_id}.*",cpu="total"}}[10s])) * 100'
    )
    mem_q = (
        'container_memory_working_set_bytes'
        f'{{id=~".*{container_id}.*"}} / 1024 / 1024'
    )
    rx_q = (
        'sum(rate(container_network_receive_bytes_total'
        f'{{id=~".*{container_id}.*"}}[10s]))'
    )
    tx_q = (
        'sum(rate(container_network_transmit_bytes_total'
        f'{{id=~".*{container_id}.*"}}[10s]))'
    )

    rows = []

    while not stop.is_set():
        ts = time.time_ns()
        elapsed = time.monotonic() - start_mono if start_mono else 0

        rows.append([
            ts,
            f"{elapsed:.3f}",
            phase_at(ts),
            prom_query(cpu_q),
            prom_query(mem_q),
            prom_query(rx_q),
            prom_query(tx_q),
        ])

        stop.wait(1)

    write_csv(
        f"{OUT}/resources.csv",
        [
            "timestamp_ns", "elapsed_s", "phase",
            "cpu_pct", "memory_mib",
            "network_rx_bytes_s", "network_tx_bytes_s"
        ],
        rows
    )

def make_client(client_id):
    client = mqtt.Client(
        callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
        client_id=client_id,
        protocol=mqtt.MQTTv311,
    )
    return client

def wait_connected(client):
    deadline = time.monotonic() + 10
    while not client.is_connected():
        if time.monotonic() > deadline:
            raise TimeoutError(f"Connection timeout: {client._client_id}")
        time.sleep(0.02)

def main():
    global start_mono, start_wall_ns, legit_transmitted

    bid = broker_id()

    print(f"Run ID: {RUN_ID}")
    print(f"Broker ID: {bid[:12]}")
    print(f"Attack: {CLIENTS} clients, {RATE} aggregate msg/s")
    print(f"Legitimate: {LEGIT_RATE} msg/s")
    print(f"Duration: {DURATION}s")
    print(f"Results: {OUT}")

    with open(f"{OUT}/metadata.json", "w") as f:
        json.dump({
            "run_id": RUN_ID,
            "broker_id": bid,
            "aggregate_attack_rate": RATE,
            "flood_clients": CLIENTS,
            "legitimate_rate": LEGIT_RATE,
            "payload_bytes": MESSAGE_SIZE,
            "qos": 0,
            "warmup_s": WARMUP,
            "normal_s": NORMAL,
            "attack_s": ATTACK,
            "recovery_s": RECOVERY,
            "window_s": WINDOW,
        }, f, indent=2)

    # Subscriber
    subscriber = make_client(f"normal-sub-{RUN_ID}")
    subscribed = threading.Event()

    def on_connect(client, userdata, flags, reason_code, properties):
        if reason_code == 0:
            client.subscribe(NORMAL_TOPIC, qos=0)

    def on_subscribe(client, userdata, mid, reason_codes, properties):
        subscribed.set()

    def on_message(client, userdata, msg):
        received_ns = time.time_ns()
        try:
            parts = msg.payload.split(b",", 2)
            rid = parts[0].decode()
            seq = int(parts[1])
            sent_ns = int(parts[2].split(b"x", 1)[0])
            if rid != RUN_ID:
                return
            record = [
                seq, sent_ns, received_ns,
                (received_ns - sent_ns) / 1_000_000
            ]
            with lock:
                received_records.append(record)
        except (ValueError, IndexError, UnicodeDecodeError):
            pass

    subscriber.on_connect = on_connect
    subscriber.on_subscribe = on_subscribe
    subscriber.on_message = on_message
    subscriber.connect(BROKER, PORT, 60)
    subscriber.loop_start()
    wait_connected(subscriber)

    if not subscribed.wait(10):
        raise RuntimeError("Subscriber did not receive SUBACK")

    # Legitimate publisher
    publisher = make_client(f"normal-pub-{RUN_ID}")
    publisher.loop_start()
    publisher.connect(BROKER, PORT, 60)
    wait_connected(publisher)

    def on_legit_publish(client, userdata, mid, reason_code, properties):
        global legit_transmitted
        with lock:
            legit_transmitted += 1

    publisher.on_publish = on_legit_publish

    # Independent flood clients
    rates = []
    if CLIENTS:
        base, remainder = divmod(RATE, CLIENTS)
        rates = [
            base + (1 if i < remainder else 0)
            for i in range(CLIENTS)
        ]

    flood_clients = []
    flood_counters = []

    for i in range(CLIENTS):
        client = make_client(f"flood-{RUN_ID}-{i}")
        counter = {
            "index": i,
            "target_rate": rates[i],
            "attempted": 0,
            "accepted": 0,
            "transmitted": 0,
            "errors": 0,
        }

        def make_callback(c):
            def callback(client, userdata, mid, reason_code, properties):
                with lock:
                    c["transmitted"] += 1
            return callback

        client.on_publish = make_callback(counter)
        client.loop_start()
        client.connect(BROKER, PORT, 60)
        wait_connected(client)

        flood_clients.append(client)
        flood_counters.append(counter)

    print(f"Connected: subscriber + legitimate publisher + {CLIENTS} flood clients")

    # All connections are ready before the experiment clock starts.
    start_mono = time.monotonic() + 3
    start_wall_ns = time.time_ns() + 3_000_000_000

    for i, (name, duration) in enumerate(phase_durations):
        phase_boundaries[name] = start_wall_ns + sum(
            d for _, d in phase_durations[:i]
        ) * 1_000_000_000

    # Start resource sampling before the first phase.
    sampler = threading.Thread(
        target=resource_sampler, args=(bid,), daemon=True
    )
    sampler.start()

    phase_rows = []
    publisher_thread_done = threading.Event()
    flood_threads = []

    def legitimate_worker():
        interval = 1.0 / LEGIT_RATE
        total = 0

        while not stop.is_set():
            target = start_mono + total * interval

            if not wait_until(target):
                break

            now_ns = time.time_ns()
            payload = f"{RUN_ID},{total},{now_ns}".encode()
            payload = payload.ljust(MESSAGE_SIZE, b"x")

            info = publisher.publish(NORMAL_TOPIC, payload, qos=0)

            with lock:
                publisher_records.append([
                    total, now_ns, int(info.rc == mqtt.MQTT_ERR_SUCCESS)
                ])

            total += 1

            if time.monotonic() >= start_mono + DURATION:
                break

        publisher_thread_done.set()

    def flood_worker(client, counter):
        interval = 1.0 / counter["target_rate"]
        attack_start = start_mono + WARMUP + NORMAL
        attack_end = attack_start + ATTACK

        if not wait_until(attack_start):
            return

        local_seq = 0
        next_publish = attack_start

        while not stop.is_set() and time.monotonic() < attack_end:
            payload = (
                f"flood,{RUN_ID},{counter['index']},{local_seq}"
            ).encode().ljust(MESSAGE_SIZE, b"x")

            info = client.publish(FLOOD_TOPIC, payload, qos=0)

            with lock:
                counter["attempted"] += 1
                if info.rc == mqtt.MQTT_ERR_SUCCESS:
                    counter["accepted"] += 1
                else:
                    counter["errors"] += 1

            local_seq += 1
            next_publish += interval

            remaining = next_publish - time.monotonic()
            if remaining > 0:
                stop.wait(remaining)

    legit_thread = threading.Thread(target=legitimate_worker)
    legit_thread.start()

    for client, counter in zip(flood_clients, flood_counters):
        thread = threading.Thread(
            target=flood_worker, args=(client, counter)
        )
        thread.start()
        flood_threads.append(thread)

    # Record planned phase boundaries using the common clock.
    names = []
    offset = 0
    for name, duration in phase_durations:
        names.append([
            name,
            start_wall_ns + offset * 1_000_000_000,
            start_wall_ns + (offset + duration) * 1_000_000_000,
            duration,
        ])
        offset += duration

    write_csv(
        f"{OUT}/phases.csv",
        ["phase", "start_ns", "end_ns", "duration_s"],
        names
    )

    print("Experiment running...")
    try:
        wait_until(start_mono + DURATION)
    except KeyboardInterrupt:
        print("Interrupted: stopping experiment")
        stop.set()

    stop.set()
    legit_thread.join(timeout=5)

    for thread in flood_threads:
        thread.join(timeout=5)

    # Allow callbacks already queued by Paho to complete.
    time.sleep(1)

    for client in flood_clients:
        client.disconnect()
    for client in flood_clients:
        client.loop_stop()

    publisher.disconnect()
    publisher.loop_stop()

    # Stop subscriber after publisher and flood traffic have stopped.
    subscriber.disconnect()
    subscriber.loop_stop()

    sampler.join(timeout=5)

    with lock:
        sent = list(publisher_records)
        received = list(received_records)
        transmitted = legit_transmitted

    write_csv(
        f"{OUT}/publisher.csv",
        ["seq", "sent_ns", "accepted"],
        sent
    )

    write_csv(
        f"{OUT}/received.csv",
        ["seq", "sent_ns", "received_ns", "latency_ms"],
        received
    )

    write_csv(
        f"{OUT}/flood_clients.csv",
        ["client", "target_rate", "attempted", "accepted",
         "transmitted", "errors"],
        [
            [
                c["index"], c["target_rate"], c["attempted"],
                c["accepted"], c["transmitted"], c["errors"]
            ]
            for c in flood_counters
        ]
    )

    # Analyze only accepted legitimate publisher submissions.
    accepted = {
        row[0]: row[1] for row in sent if row[2] == 1
    }
    received_counts = Counter(r[0] for r in received)
    unique_received = set(received_counts)
    duplicates = sum(received_counts.values()) - len(unique_received)

    missing = sorted(set(accepted) - unique_received)

    write_csv(
        f"{OUT}/missing_sequences.csv",
        ["missing_seq"],
        [[seq] for seq in missing]
    )

    phase_for_seq = {
        seq: phase_at(ts) for seq, ts in accepted.items()
    }

    phase_names = [name for name, _ in phase_durations]
    summary_rows = []

    def calculate(scope, sequences):
        sequences = set(sequences)
        observed = sequences & unique_received
        relevant = [
            r for r in received if r[0] in sequences
        ]
        latencies = [
            r[3] for r in relevant
            if r[0] in observed
        ]
        dup = sum(
            max(0, received_counts[s] - 1)
            for s in sequences
        )
        count = len(sequences)

        return [
            scope,
            count,
            len(observed),
            dup,
            count - len(observed),
            f"{100 * len(observed) / count:.2f}" if count else "",
            f"{statistics.mean(latencies):.4f}" if latencies else "",
            f"{max(latencies):.4f}" if latencies else "",
            f"{percentile95(latencies):.4f}" if latencies else "",
        ]

    for phase in phase_names:
        seqs = [
            seq for seq in accepted
            if phase_for_seq.get(seq) == phase
        ]
        summary_rows.append(calculate(phase, seqs))

    summary_rows.insert(
        0,
        calculate("overall", accepted.keys())
    )

    write_csv(
        f"{OUT}/summary.csv",
        [
            "scope", "publisher_accepted", "unique_received",
            "duplicates", "missing", "delivery_pct",
            "average_latency_ms", "maximum_latency_ms", "p95_latency_ms"
        ],
        summary_rows
    )

    # Persistent comparison table: one overall row per experiment.
    comparison_path = "results/summary_all.csv"
    comparison_header = [
        "run_id", "attack_rate", "flood_clients",
        "scope", "publisher_accepted", "unique_received",
        "duplicates", "missing", "delivery_pct",
        "average_latency_ms", "maximum_latency_ms", "p95_latency_ms"
    ]

    new_file = not os.path.exists(comparison_path)

    with open(comparison_path, "a", newline="") as f:
        writer = csv.writer(f)
        if new_file:
            writer.writerow(comparison_header)
        writer.writerow([
            RUN_ID, RATE, CLIENTS, *summary_rows[0]
        ])

    # Ten-second windows, grouped by the publisher's send time.
    window_rows = []
    total_windows = math.ceil(DURATION / WINDOW)

    for index in range(total_windows):
        begin = start_wall_ns + index * WINDOW * 1_000_000_000
        end = min(
            start_wall_ns + (index + 1) * WINDOW * 1_000_000_000,
            start_wall_ns + DURATION * 1_000_000_000
        )

        seqs = [
            seq for seq, ts in accepted.items()
            if begin <= ts < end
        ]
        observed = set(seqs) & unique_received
        latencies = [
            r[3] for r in received
            if r[0] in observed
        ]
        dup = sum(max(0, received_counts[s] - 1) for s in seqs)

        window_rows.append([
            index,
            f"{index * WINDOW}-{min((index + 1) * WINDOW, DURATION)}",
            phase_at(begin),
            len(seqs),
            len(observed),
            dup,
            len(seqs) - len(observed),
            f"{100 * len(observed) / len(seqs):.2f}" if seqs else "",
            f"{statistics.mean(latencies):.4f}" if latencies else "",
            f"{percentile95(latencies):.4f}" if latencies else "",
        ])

    write_csv(
        f"{OUT}/windows.csv",
        [
            "window", "elapsed_range_s", "phase",
            "publisher_accepted", "unique_received", "duplicates",
            "missing", "delivery_pct", "average_latency_ms",
            "p95_latency_ms"
        ],
        window_rows
    )

    print("\n========== EXPERIMENT SUMMARY ==========")
    print(f"Run: {RUN_ID}")
    print(f"Legitimate publish calls accepted: {len(accepted)}")
    print(f"Legitimate on_publish callbacks: {transmitted}")
    print(f"Unique messages received: {len(unique_received)}")
    print(f"Duplicates: {duplicates}")
    print(f"Missing: {len(missing)}")
    print(f"Delivery: {summary_rows[0][5]}%")
    print(f"Average latency: {summary_rows[0][6]} ms")
    print(f"Maximum latency: {summary_rows[0][7]} ms")
    print(f"P95 latency: {summary_rows[0][8]} ms")
    print(f"Results directory: {OUT}")
    print("========================================")

if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("Experiment interrupted.")
        sys.exit(130)
