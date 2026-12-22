# Buffalo AirStation : exposer tout ce que le routeur sait (design court)

Date : 2026-12-22. Choix d'Audric : approche A (lecture seule).

## Pourquoi
Audric couvre d'abord les intégrations ; les automatisations viendront plus tard. L'intégration doit
donc mettre à disposition, proprement, toutes les données utiles que le routeur fournit déjà, pour
qu'une automatisation future n'ait pas à revenir dans le code.

## Objectifs
1. **Par appareil** (traceurs existants) : attributs `upload_bps` et `download_bps` (débit, converti en bit/s
   depuis les valeurs du routeur, ex. `0bps`), `connection` (`wifi` / `wired`, champ `WIRELESS`).
2. **Agrégats** : capteurs « Appareils en Wi-Fi » et « Appareils filaires » (appareils `ALIVE`).
3. **Journal** : un événement générique `buffalo_airstation_log_event` (time, type, message) pour
   chaque nouvelle ligne des types `AUTH` (poignée de main WPA2 d'un client) et `WIRELESS`
   (association Wi-Fi). `DHCPS` retiré le 22/12 : 933 lignes en réel, trop bavard. L'événement
   `buffalo_airstation_wan_event` actuel reste inchangé. Même mécanisme de dédoublonnage
   (`select_new_log_entries`), aucune ligne rejouée au démarrage.
4. **Wi-Fi** : attributs `security` (ex. `WPA2-PSK/AES`) et `channel_auto` sur les capteurs Wi-Fi
   2,4 et 5 GHz ; capteur de diagnostic « Réseau Wi-Fi faible » (on si un SSID actif utilise WEP
   ou un réseau ouvert).
5. **IPv6 et v6 Plus** : attributs `prefix`, `dns`, `ce_address` sur l'état IPv6 ;
   `port_ranges` sur « Ports disponibles » ; `operation_mode` sur le firmware (diagnostic).
6. **Ménage** : `via_device` → lien vers le routeur sans paramètre déprécié (HA 2027.8).

## Non-objectifs
- Aucune commande (Wi-Fi, WOL, déconnexion, redémarrage) : à rediscuter si une automatisation le demande.
- Pas de capteur de débit par appareil (52 entités de plus) : les attributs suffisent pour l'instant.
- Pas d'historique complet du journal dans HA.

## Anti-objectifs
- Écrire quoi que ce soit dans le routeur.
- Exposer un SSID, une clé Wi-Fi ou un mot de passe (entités, attributs, diagnostics).
- Allonger le relevé au point de gêner l'usage de l'interface web du routeur.

## Contraintes
- Une seule session par IP sur le routeur ; un relevé dure déjà ~45 s (dont ~28 s pour `GetDeviceControl`).
- Les pages et le journal sont en japonais ; heures du journal sans fuseau.
- Tests sans réseau (fixtures), suite actuelle : 62 tests verts.

## Approches considérées
- **A, retenue** : tout exposer, lecture seule. Couvre le besoin, aucun risque pour le réseau.
- B : A + commandes. Écrit dans le routeur sans documentation ; reporté tant qu'aucun usage n'existe.
- C : minimum (débit par appareil + ménage). Laisse inexploitée une partie des données.

## Laissé au constructeur
- **À vérifier sur le routeur avant l'objectif 4** : quel champ dit qu'un SSID secondaire (`ssid2`,
  déclaré en WEP64) est réellement actif. Si on ne peut pas le savoir, exposer le chiffrement brut
  sans capteur « faible », et le signaler.
- Format exact des débits non nuls (`kbps`, `Mbps`…) : à relever sur un appareil actif, fixture à ajouter.
- Traductions fr, en, ja pour chaque nouvelle entité ; les noms d'attributs ne sont pas traduits
  (convention du dépôt).
- **Décision** : `weak_wifi` ignore SSID2 (repli prévu ci-dessus, car on ne sait pas s'il est diffusé) ;
  seul le SSID principal de chaque radio compte. Le chiffrement SSID2 reste un attribut.
