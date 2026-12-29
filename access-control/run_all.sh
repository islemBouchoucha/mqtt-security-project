#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
mkdir -p results

if [ ! -f .env ]; then
  for u in CAPTEUR:capteur VANNE:vanne SUP:superviseur; do
    echo "${u%:*}_USER=${u#*:}"
    echo "${u%:*}_PASS=$(openssl rand -hex 8)"
  done > .env
  echo "INVITE_PASS=$(openssl rand -hex 8)" >> .env
fi
set -a; . ./.env; set +a

own() { sudo chown -R "$(id -u):$(id -g)" mosquitto; }
mq() { docker run --rm -v "$PWD/mosquitto/config:/mosquitto/config" eclipse-mosquitto:2.0.18 mosquitto_passwd "$@"; }
own
rm -f mosquitto/config/passwd
mq -b -c /mosquitto/config/passwd capteur "$CAPTEUR_PASS"
mq -b /mosquitto/config/passwd vanne "$VANNE_PASS"
mq -b /mosquitto/config/passwd superviseur "$SUP_PASS"
mq -b /mosquitto/config/passwd invite "$INVITE_PASS"
docker compose build client

profile() {
  own
  cp "mosquitto/profiles/$1.conf" mosquitto/config/mosquitto.conf
  docker compose up -d --force-recreate broker
  sleep 2
}
attack() { docker compose run --rm client python attack.py | tee "results/$1.log"; }
invite() { docker compose run --rm -e ATT_USER=invite -e ATT_PASS="$INVITE_PASS" client python attack.py | tee "results/$1.log"; }
logs() { docker compose logs broker > "results/$1.log"; }

profile c0; attack 01_attaque; logs 01_broker
profile c1; attack 02_auth_anonyme; invite 02_auth_invite; logs 02_broker
profile c2
docker compose run --rm client python legit.py | tee results/03_legitime.log
attack 03_acl_anonyme; invite 03_acl_invite; logs 03_broker
own
