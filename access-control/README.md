# Sécurité MQTT : contrôle d’accès (Mosquitto)

**Mission : accès non autorisé et abus de topics**

Ce module montre comment un intrus exploite un broker MQTT ouvert, puis comment l’authentification et les ACL (listes de contrôle d’accès) bloquent ces attaques.

## Scénario

Une petite usine avec un capteur de température, une vanne et un superviseur, reliés par un broker MQTT.

| Client | Rôle | Droits (ACL) |
|---|---|---|
| `capteur` | publie la température | écriture sur `usine/capteur/temperature` |
| `vanne` | reçoit les commandes | lecture sur `usine/commande/vanne` |
| `superviseur` | surveille et commande | lecture sur `usine/capteur/#`, écriture sur `usine/commande/vanne` |
| `invite` | compte à faibles droits | lecture sur `usine/public/#` |

## Attaques testées

1. **Connexion non autorisée** : l’intrus se connecte au broker.
2. **Espionnage** : il s’abonne à `#` pour recevoir tous les messages.
3. **Fausse commande** : il publie `OUVRIR` sur `usine/commande/vanne`.

## Configurations comparées

| Profil | Authentification | ACL |
|---|---|---|
| C0 (`c0.conf`) | non (anonyme) | non |
| C1 (`c1.conf`) | mot de passe | non |
| C2 (`c2.conf`) | mot de passe | oui |

## Prérequis

- Linux, avec les droits `sudo`
- Docker 29.1.3 et Docker Compose 2.40.3
- `openssl`
- Port `1883` libre sur la machine

Les conteneurs utilisent Mosquitto 2.0.18, Python 3.12.3 et paho-mqtt 2.1.0 (protocole MQTT 3.1.1).

## Exécution

```bash
git clone -b acces-control https://github.com/islemBouchoucha/mqtt-security-project.git
cd mqtt-security-project/access-control
./run_all.sh
```

Le script :

1. génère des mots de passe aléatoires dans `.env` (fichier non versionné) ;
2. crée le fichier `passwd` du broker ;
3. construit l’image du client ;
4. lance les attaques sur C0, C1 puis C2 ;
5. vérifie sur C2 que les clients légitimes fonctionnent toujours ;
6. enregistre les résultats et les logs dans `results/`.

Pour arrêter le broker :

```bash
docker compose down
```

## Résultats

| Profil | Intrus | Connexion | Espionnage | Fausse commande |
|---|---|---|---|---|
| C0 | sans compte | réussie | réussi | réussie |
| C1 | sans compte | bloquée | bloqué | bloquée |
| C1 | compte `invite` | réussie | réussi | réussie |
| C2 | sans compte | bloquée | bloqué | bloquée |
| C2 | compte `invite` | réussie | bloqué | bloquée |

**Conclusion :** l’authentification vérifie *qui* se connecte, les ACL limitent *ce qu’il peut faire*. Les deux sont nécessaires.

## Preuves dans les logs

| Fichier | Ligne à chercher | Signification |
|---|---|---|
| `results/02_broker.log` | `disconnected, not authorised` | l’intrus sans compte est refusé |
| `results/03_broker.log` | `Denied PUBLISH from intrus` | la fausse commande est rejetée par l’ACL |
| `results/03_legitime.log` | `AUTORISE` | l’usage légitime fonctionne |

## Structure

```
access-control/
├── run_all.sh            # exécute toute l’expérience
├── docker-compose.yml    # broker et client
├── client/Dockerfile
├── mosquitto/
│   ├── profiles/         # c0, c1, c2
│   └── config/           # configuration active et ACL
├── scripts/
│   ├── attack.py         # les 3 attaques
│   └── legit.py          # usage normal
├── results/              # résultats et logs
└── REPORT.md             # analyse
```

## Limites

- Pas de TLS : mots de passe et messages circulent en clair.
- Aucune protection contre la force brute.
- Un compte volé garde tous ses droits.
- En MQTT 3.1.1, le client n’est pas informé qu’une publication est refusée.
- L’abonnement à `#` est accepté, mais les messages non autorisés ne sont pas livrés.
- Mosquitto avertit que le fichier `acl` est lisible par tous ; ses permissions sont à restreindre.

> Ces tests sont destinés uniquement à ce laboratoire local (broker limité à `127.0.0.1`).
