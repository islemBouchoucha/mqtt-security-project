# Accès non autorisé et abus de topics

## Attaque
Sur un broker ouvert, un intrus se connecte sans identifiant, s'abonne à `#`
et publie une fausse commande vers la vanne.

## Résultats
| Configuration | Intrus | Connexion | Espionnage | Fausse commande |
|---|---|---|---|---|
| C0 anonyme | sans compte | réussie | réussi | réussie |
| C1 mots de passe | sans compte | bloquée | bloqué | bloquée |
| C1 mots de passe | compte invite | réussie | réussi | réussie |
| C2 ACL | sans compte | bloquée | bloqué | bloquée |
| C2 ACL | compte invite | réussie | bloqué | bloquée |

Les clients légitimes fonctionnent toujours avec C2.

## Contre-mesures
L'authentification vérifie l'identité. Les ACL appliquent le moindre privilège.

## Limites
- Sans TLS, mots de passe et messages circulent en clair.
- Aucune protection contre la force brute.
- En MQTT 3.1.1, une publication refusée reçoit quand même un PUBACK : le client
  ne sait pas qu'elle est rejetée (voir « Denied PUBLISH » dans les logs).
- L'abonnement à `#` est accepté, mais les messages non autorisés ne sont pas livrés.
- Un compte volé garde tous ses droits.
- Mosquitto 2.0.18 avertit sur le propriétaire du fichier passwd.
