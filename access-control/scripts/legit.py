import os, time
import paho.mqtt.client as mqtt

def connect(name, prefix):
    received = []
    c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=name,
                    protocol=mqtt.MQTTv311, userdata=received)
    c.username_pw_set(os.environ[prefix + "_USER"], os.environ[prefix + "_PASS"])
    c.on_message = lambda cl, ud, m: ud.append(m.topic)
    c.connect("broker", 1883)
    c.loop_start()
    time.sleep(1)
    return c

capteur = connect("capteur-temp", "CAPTEUR")
vanne = connect("vanne-01", "VANNE")
sup = connect("superviseur", "SUP")
sup.subscribe("usine/capteur/#", qos=1)
vanne.subscribe("usine/commande/vanne", qos=1)
time.sleep(1)
capteur.publish("usine/capteur/temperature", "23.5", qos=1)
sup.publish("usine/commande/vanne", "FERMER", qos=1)
time.sleep(1)
for label, client in [("Superviseur lit la temperature", sup), ("Vanne recoit la commande", vanne)]:
    print(f"{label}: {'AUTORISE' if client.user_data_get() else 'ECHEC'}")
