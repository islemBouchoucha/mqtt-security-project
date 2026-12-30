# MQTT Broker Availability Under Publish-Flooding Attacks

## 1. Objective

This project evaluates the impact of MQTT publish flooding on Mosquitto broker availability and investigates a broker-side rate-limiting mechanism.

The experiment focuses on:
- Legitimate message delivery ratio.
- Average, maximum, and 95th-percentile (P95) latency.
- Broker CPU and memory consumption.
- The effectiveness and limitations of per-client rate limiting.

All experiments are performed in a controlled local Docker environment.

## 2. Architecture

```text
                    MQTT Traffic
                         |
          +--------------+--------------+
          |              |              |
     Legitimate      Flood Clients   (10 clients)
     Publisher           |
          |              |
          +-------+------+
                  |
           Mosquitto Broker
                  |
             Subscriber

     Monitoring:
     Mosquitto -> cAdvisor -> Prometheus -> Grafana
```

### Technologies

| Component | Technology |
|---|---|
| MQTT broker | Eclipse Mosquitto 2.0.18 |
| Traffic generation | Python, Paho MQTT 2.1.0 |
| Mitigation | Custom Mosquitto C plugin |
| Resource monitoring | cAdvisor |
| Metrics collection | Prometheus |
| Visualization | Grafana |
| Environment | Docker Compose |

## 3. Requirements and Installation

Requirements:
- Docker Engine and Docker Compose.
- Python 3.
- GCC and Docker build support for the C plugin.

Create a Python virtual environment:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## 4. Start the Environment

Start the broker and monitoring stack:

```bash
docker compose up -d
```

Services:

| Service | Address |
|---|---|
| MQTT broker | `localhost:1883` |
| Prometheus | `http://localhost:9090` |
| Grafana | `http://localhost:3000` |
| cAdvisor | `http://localhost:8081` |

## 5. Experimental Methodology

The experiment uses one legitimate publisher, one subscriber, and a configurable number of independent flood clients.

### Traffic parameters

| Parameter | Value |
|---|---:|
| Legitimate traffic | 10 messages/s |
| Payload size | 256 bytes |
| MQTT QoS | 0 |
| Attack rate | Configurable |
| Flood clients | Configurable |
| Total duration | 80 seconds |

### Experiment phases

| Phase | Duration |
|---|---:|
| Warmup | 5 seconds |
| Normal traffic | 15 seconds |
| Flood attack | 45 seconds |
| Recovery | 15 seconds |
| **Total** | **80 seconds** |

The experiment records publisher activity, received messages, latency, missing sequences, flood-client statistics, and broker resource measurements.

### Running an experiment

```bash
scripts/run_experiment.sh <aggregate_rate> <clients>
```

Examples:

```bash
# Normal traffic only
scripts/run_experiment.sh 0 0

# 100 messages/s with 5 flood clients
scripts/run_experiment.sh 100 5

# 500 messages/s with 10 flood clients
scripts/run_experiment.sh 500 10

# High-load stress test
scripts/run_experiment.sh 20000 10
```

Each execution generates a unique run directory:

```text
results/<run_id>/
```

It contains CSV and JSON files for subsequent analysis.

## 6. Experiment 1 — Normal Traffic Baseline

The first experiment establishes broker behavior under legitimate traffic without flooding.

Command:

```bash
scripts/run_experiment.sh 0 0
```

Results:

| Metric | Result |
|---|---:|
| Unique messages received | 801 |
| Delivery ratio | 100% |
| Average latency | 0.8912 ms |
| Maximum latency | 3.5506 ms |
| P95 latency | 1.3228 ms |

### Grafana — Normal traffic

![Normal traffic baseline](docs/images/normal-baseline.png)

The baseline provides a reference for comparing latency and resource consumption under increasing traffic loads.

## 7. Experiment 2 — Flood Intensity

The next experiment evaluates the impact of increasing aggregate flood traffic while keeping the number of flood clients fixed at five.

Commands:

```bash
scripts/run_experiment.sh 100 5
scripts/run_experiment.sh 250 5
scripts/run_experiment.sh 500 5
```

### Results

| Aggregate flood rate | Clients | Average latency | P95 latency | Maximum latency | Delivery |
|---:|---:|---:|---:|---:|---:|
| 100 msg/s | 5 | 0.943 ms | 1.551 ms | 1.918 ms | 100% |
| 250 msg/s | 5 | 0.946 ms | 1.566 ms | 2.325 ms | 100% |
| 500 msg/s | 5 | 0.972 ms | 1.516 ms | 2.004 ms | 100% |

At these relatively low attack rates, the broker maintained 100% legitimate message delivery. Latency remained close to the normal baseline.

### Grafana — Flood intensity

![Flood intensity experiment](docs/images/flood-intensity.png)

The experiment demonstrates that increasing the publish rate does not necessarily cause immediate message loss. Latency and resource consumption are also important indicators of service availability.

## 8. Experiment 3 — Flood Client Concurrency

This experiment keeps the aggregate flood rate constant at 500 messages/s while changing the number of flood clients.

Commands:

```bash
scripts/run_experiment.sh 500 1
scripts/run_experiment.sh 500 5
scripts/run_experiment.sh 500 10
```

### Results

| Flood clients | Aggregate rate | Average latency | P95 latency | Maximum latency | Delivery |
|---:|---:|---:|---:|---:|---:|
| 1 | 500 msg/s | 0.755 ms | 1.279 ms | 1.899 ms | 100% |
| 5 | 500 msg/s | 0.942 ms | 1.436 ms | 2.823 ms | 100% |
| 10 | 500 msg/s | 1.104 ms | 1.616 ms | 5.554 ms | 100% |

### Grafana — Flood concurrency

![Flood concurrency experiment](docs/images/flood-concurrency.png)

At the same aggregate rate, increasing the number of clients introduces additional connection and scheduling overhead.

Average latency increased by approximately 46% between one and ten clients, while legitimate message delivery remained at 100%.

This represents a measurable latency change, not a complete availability failure.

## 9. Experiment 4 — High-Intensity Flooding

A higher-load stress test was performed using ten flood clients targeting an aggregate rate of 20,000 messages/s.

Command:

```bash
scripts/run_experiment.sh 20000 10
```

### Baseline results

| Metric | Result |
|---|---:|
| Legitimate messages received | 800 / 800 |
| Delivery ratio | 100% |
| Average latency | 10.9314 ms |
| Maximum latency | 288.1677 ms |
| P95 latency | 74.5105 ms |

Despite maintaining 100% delivery, the broker experienced significant latency degradation during the attack.

### Resource measurements

From the experiment's recorded resource samples during the attack phase:

| Resource | Average | Maximum |
|---|---:|---:|
| CPU usage | 11.12% | 14.70% |
| Memory working set | 2.82 MiB | 3.11 MiB |

These values are measurements from the experiment's Prometheus queries and should be distinguished from host-wide resource consumption or other Grafana panels.

The results show that latency degradation can occur without the measured broker CPU or memory reaching saturation.

## 10. Mitigation — Per-Client Token-Bucket Rate Limiting

A custom C plugin was developed for Mosquitto to limit incoming publish requests.

The plugin implements a token bucket for each MQTT client.

### Configuration

```conf
plugin /mosquitto/plugins/rate_limit.so
plugin_opt_rate 100
plugin_opt_burst 100
```

The configuration specifies:
- Refill rate: 100 tokens per second per client.
- Burst capacity: 100 tokens per client.

The plugin evaluates incoming publish operations through Mosquitto's ACL callback interface.

Excessive publish requests are rejected, while subscription and read operations are explicitly allowed.

### Build the plugin

```bash
docker build \
  -f broker/plugins/rate-limit/Dockerfile \
  -t mqtt-broker-rate-limit .
```

### Start the mitigation configuration

```bash
docker compose \
  -f docker-compose.yml \
  -f docker-compose.ratelimit.yml \
  up -d broker
```

Run the same high-intensity experiment:

```bash
scripts/run_experiment.sh 20000 10
```

### Grafana — Rate limiting enabled

![Rate-limit mitigation experiment](docs/images/rate-limit-mitigation.png)

## 11. Baseline vs Mitigation

Both experiments used ten flood clients targeting 20,000 messages/s, with the same legitimate traffic parameters.

| Metric | Baseline | Mitigation |
|---|---:|---:|
| Legitimate messages received | 800 / 800 | 800 / 800 |
| Delivery ratio | 100% | 100% |
| Average latency | 10.9314 ms | 9.8318 ms |
| Maximum latency | 288.1677 ms | 205.1761 ms |
| P95 latency | 74.5105 ms | 73.1175 ms |

### Interpretation

The mitigation preserved legitimate message delivery at 100%.

Compared with the baseline:
- Average latency decreased by approximately 10.1%.
- Maximum latency decreased by approximately 28.8%.
- Overall P95 latency decreased by approximately 1.9%.

However, the attack-window measurements show that P95 latency improvements were not consistent across all windows. The worst observed attack-window P95 remained approximately 147 ms in both experiments.

Therefore, the mitigation provides publish admission control but does not eliminate the latency degradation caused by high-volume flooding.

## 12. Limitations and Future Improvements

The current implementation has several limitations:

- The experiments use QoS 0 and a local Docker network.
- The flood is a controlled synthetic workload, not a complete production threat model.
- The plugin operates at the MQTT broker ACL layer; incoming network traffic still reaches the broker.
- Per-client token-bucket state is maintained in memory.
- Client-state cleanup and distributed rate limiting are not implemented.
- Further testing is needed to evaluate different rate and burst configurations, QoS levels, and larger client populations.

Potential future improvements include:
- Testing network-level rate limiting before traffic reaches the broker.
- Improving client-state lifecycle management.
- Evaluating multiple QoS levels.
- Testing sustained attacks and larger client populations.
- Automating comparison and visualization of experiment results.

## 13. Conclusion

The experiments demonstrate that MQTT publish flooding can degrade broker responsiveness even when legitimate messages continue to be delivered.

The custom token-bucket plugin provides a broker-side mechanism to reject excessive publish requests from individual clients. It preserved legitimate delivery in the tested high-load experiment, but its impact on tail latency was limited and inconsistent.

The results highlight the importance of evaluating MQTT availability using latency and resource measurements, rather than relying exclusively on message delivery success.

## 14. Repository Structure

```text
.
├── broker/
│   ├── config/
│   │   ├── mosquitto.conf
│   │   └── mosquitto-ratelimit.conf
│   └── plugins/
│       └── rate-limit/
│           ├── Dockerfile
│           └── rate_limit.c
├── docs/
│   └── images/
├── monitoring/
│   └── prometheus/
│       └── prometheus.yml
├── scripts/
│   ├── experiment.py
│   └── run_experiment.sh
├── docker-compose.yml
├── docker-compose.ratelimit.yml
├── requirements.txt
└── README.md
```