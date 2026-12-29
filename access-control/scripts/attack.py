import os, time
import paho.mqtt.client as mqtt

TEMP = "usine/capteur/temperature"
CMD = "usine/commande/vanne"

def connect(name, prefix):
    received, status = [], []
    c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=name,
                    protocol=mqtt.MQTTv311, userdata=received)
    user = os.getenv(prefix + "_USER")
    if user:
        c.username_pw_set(user, os.getenv(prefix + "_PASS"))
    c.on_connect = lambda cl, ud, flags, rc, props: status.append(rc)
    c.on_message = lambda cl, ud, m: ud.append((m.topic, m.payload.decode()))
    c.connect("broker", 1883)
    c.loop_start()
    time.sleep(1)
    print(f"{name}: {status[0] if status else 'pas de reponse'}")
    return c if status and not status[0].is_failure else None

def result(test, success):
    print(f"{test}: {'VULNERABLE' if success else 'BLOQUE'}")

capteur = connect("capteur-temp", "CAPTEUR")
vanne = connect("vanne-01", "VANNE")
if not capteur or not vanne:
    raise SystemExit("Erreur: les clients legitimes ne peuvent pas se connecter")
vanne.subscribe(CMD, qos=1)

intrus = connect("intrus", "ATT")
result("[1] Connexion de l'intrus", intrus is not None)

spied = hijacked = False
if intrus:
    intrus.subscribe("#", qos=1)
    time.sleep(1)
    capteur.publish(TEMP, "23.5", qos=1)
    time.sleep(1)
    spied = (TEMP, "23.5") in intrus.user_data_get()
    intrus.publish(CMD, "OUVRIR", qos=1)
    time.sleep(1)
    hijacked = (CMD, "OUVRIR") in vanne.user_data_get()

result("[2] Espionnage avec #", spied)
result("[3] Fausse commande", hijacked)
