# MQTT : contrôle d'accès (Mosquitto)

## Prérequis
Linux, Docker 29.1.3, Docker Compose 2.40.3, openssl, sudo.
Images : Mosquitto 2.0.18, Python 3.12.3, paho-mqtt 2.1.0. Protocole MQTT 3.1.1.
Wireshark utilisé : 4.6.4 (4.2.2 demandé).

## Exécution
    ./run_all.sh

## Contenu
- mosquitto/profiles : c0 (anonyme), c1 (mots de passe), c2 (mots de passe + ACL)
- mosquitto/config/acl : droits par topic
- scripts : attack.py (attaques), legit.py (usage légitime)
- results : résultats et logs du broker
- REPORT.md : analyse
