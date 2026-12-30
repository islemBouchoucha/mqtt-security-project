# IoT Security Project – MQTT Security

## Overview

This project investigates security threats affecting MQTT-based IoT communication using Eclipse Mosquitto. It demonstrates practical attacks, evaluates their impact, and implements countermeasures.

The project is divided into three work areas:

## Project Work Areas

| Work area | Objective |
|---|---|
| **Confidentiality – Eavesdropping and TLS** | Demonstrate how MQTT messages can be intercepted over unencrypted connections and evaluate TLS protection. |
| **Access Control – Unauthorized Access and Topic Abuse** | Demonstrate unauthorized publishing and subscribing, then implement authentication and topic-based ACLs. |
| **Availability – Publish Flooding and DoS Countermeasures** | Evaluate the impact of MQTT publish flooding on broker availability and legitimate clients, then investigate rate-limiting countermeasures. |

Each group member focuses on a specific work area and contributes experiments, implementation, measurements, and documentation.

## Technology Stack

| Component | Version |
|---|---|
| Operating system | Ubuntu 24.04 LTS |
| Docker Engine | 29.1.3 |
| Docker Compose | 2.40.3 |
| Python | 3.12.3 |
| Paho MQTT | 2.1.0 |
| Eclipse Mosquitto | 2.0.18 |
| MQTT protocol | 3.1.1 |
| Wireshark | 4.2.2 |

Mosquitto runs inside Docker containers. Python and Paho MQTT are used to develop MQTT clients and automate experiments. Wireshark is used for network traffic analysis.

## Repository Structure

The repository contains the implementations, configurations, scripts, experiments, and documentation for the different work areas.

Each work area has its own tests and deliverables.

## Project Context

**Course:** IoT Security – SLE & ST-IoT  
**Academic year:** 2026  
**Project type:** Practical security analysis and countermeasure evaluation