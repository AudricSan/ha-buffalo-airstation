# Buffalo AirStation : tout exposer — plan de mise en œuvre

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal :** exposer dans HA, en lecture seule, les données que le routeur fournit déjà : débits par appareil, Wi-Fi ou filaire, journal, sécurité Wi-Fi, IPv6 ; corriger `via_device`.

**Architecture :** les parseurs (`parsers.py`, sans import HA) lisent les nouveaux champs ; les entités (`sensor.py`, `binary_sensor.py`, `device_tracker.py`) les affichent ; le coordinateur émet les événements du journal. Aucune nouvelle requête au routeur.

**Tech Stack :** Python 3.14, intégration HA personnalisée, pytest avec fixtures (pas de réseau).

**Spec :** `docs/superpowers/specs/2026-12-22-tout-exposer-design.md`

## Global Constraints
- Lecture seule : aucune requête autre que celles d'`api.py` aujourd'hui (`READ_CATEGORIES` inchangé).
- Jamais de SSID, clé Wi-Fi ou mot de passe dans une entité, un attribut, un événement ou les diagnostics.
- Traductions `strings.json`, `translations/en.json`, `fr.json`, `ja.json` pour chaque nouvelle entité (`test_translations.py` vérifie la parité).
- Version `0.2.0` dans `manifest.json` (et l'assertion de `test_manifest`), entrée dans `CHANGELOG.md`.
- Commandes : `python -m pytest -q` depuis la racine du dépôt. Aucun commit sans demande d'Audric : les étapes « Commit » se limitent à `git add` (indexation).

## Review Focus
1. Entrée appareil sans clé `UP`/`DOWN` (1 sur 27 en réel) : attributs `None`, pas d'exception.
2. Débit au format inattendu (`""`, `"-"`, `"1.5 Mbps"`, `"800Kbps"`) : `parse_rate` rend `None` ou la bonne valeur en bit/s, jamais d'exception.
3. Valeurs JSON réelles typées (`True`, `0`, `-2`) et non des chaînes comme dans les fixtures : `WIRELESS: True` doit donner `connection == "wifi"`.
4. Premier relevé après démarrage : aucun `buffalo_airstation_log_event` (909 lignes existantes ne doivent pas être rejouées).
5. SSID2 configuré en WEP64 : `weak_wifi` est `on` ; sans SSID2 (fixture actuelle) : `off`.

---

### Task 1 : débits et type de connexion par appareil

**Files :** Modify `custom_components/buffalo_airstation/parsers.py` (`DeviceEntry`, `_device_from_dict`) ; Test `tests/test_parsers.py`, fixture `tests/fixtures/device_control_real.json` (créée, format réel avec booléens et entiers JSON, MAC et noms fictifs, dans cet ordre : 1. `WIRELESS: true`, `ALIVE: true`, `UP`/`DOWN` `"0bps"` ; 2. `WIRELESS: false`, `ALIVE: false`, `DOWN: "1.5Mbps"` ; 3. `WIRELESS: true`, `ALIVE: true`, sans `UP` ni `DOWN`).

**Interfaces — Produces :**
- `parse_rate(text: str | None) -> int | None` : bit/s ; unités `bps`, `Kbps`, `Mbps`, `Gbps` (insensible à la casse, espace toléré, multiples de 1000).
- `DeviceEntry` gagne `upload_bps: int | None = None`, `download_bps: int | None = None`, `connection: str | None = None` (`"wifi"`, `"wired"` ou `None`). Le champ `wireless` existant est conservé.

- [ ] **Step 1 : tests qui échouent**
```python
@pytest.mark.parametrize(("text", "expected"), [
    ("0bps", 0), ("800Kbps", 800_000), ("1.5Mbps", 1_500_000), ("1.5 mbps", 1_500_000),
    ("2Gbps", 2_000_000_000), ("", None), ("-", None), (None, None),
])
def test_parse_rate(text, expected): assert parsers.parse_rate(text) == expected

def test_device_rates_and_connection(fixture_text):
    devices, _ = parsers.parse_device_control(fixture_text("device_control_real.json"))
    assert [d.connection for d in devices] == ["wifi", "wired", "wifi"]
    assert devices[1].download_bps == 1_500_000
    assert devices[2].upload_bps is None and devices[2].download_bps is None
```
- [ ] **Step 2 :** `python -m pytest tests/test_parsers.py -q` → FAIL (`parse_rate` absent).
- [ ] **Step 3 :** implémenter ; `connection` vient de `flat["wireless"]` via `_TRUE` (`"true"`, `"1"` → `wifi`, sinon `wired`).
- [ ] **Step 4 :** `python -m pytest -q` → tout PASS.
- [ ] **Step 5 :** `git add` des fichiers touchés.

### Task 2 : sécurité Wi-Fi et canal automatique

**Files :** Modify `parsers.py` (`WlanInfo`, `parse_wlan_system_info`) ; Test `tests/test_parsers.py`, fixture `tests/fixtures/wlan_system_info_ssid2.json` (copie de l'actuelle + `auth1`, `encryp1`, `ssid2`, `auth2_open_chk: 1`, `encryp2: "WEP64"` et les équivalents `_5g`).

**Interfaces — Produces :** `WlanInfo` gagne
`security_2g: str | None`, `security_5g: str | None` (ex. `"WPA2-PSK/AES"`, depuis `auth1`/`encryp1`),
`ssid2_security_2g: str | None`, `ssid2_security_5g: str | None` (`"WEP64"`, ou `None` si `ssid2` vide),
`channel_auto_2g: bool | None`, `channel_auto_5g: bool | None` (`ch_auto` ≠ 0),
et la propriété `weak: bool` : vrai si une sécurité renseignée contient `WEP`, `NONE` ou est vide pour un SSID configuré. Le nom du SSID n'est jamais stocké.

- [ ] **Step 1 : tests qui échouent** — fixture actuelle : `security_2g is None`, `weak is False`, `channel_auto_2g is True` ; fixture SSID2 : `security_2g == "WPA2-PSK/AES"`, `ssid2_security_2g == "WEP64"`, `weak is True` ; `"ssid" not in repr(info).lower().replace("ssid2_security", "")`.
- [ ] **Step 2 :** pytest → FAIL.
- [ ] **Step 3 :** implémenter.
- [ ] **Step 4 :** `python -m pytest -q` → PASS.
- [ ] **Step 5 :** `git add`.

### Task 3 : entités et attributs

**Files :** Modify `sensor.py`, `binary_sensor.py`, `device_tracker.py`, `strings.json`, `translations/*.json` ; Test `tests/test_translations.py` (parité), nouveau `tests/test_entities.py` pour les fonctions `value_fn`/`attrs_fn` appelées sur un `BuffaloData` construit depuis les fixtures (pas d'instance HA).

**Interfaces — Consumes :** Tasks 1 et 2.
- Capteurs `wifi_devices` et `wired_devices` (`MEASUREMENT`) : appareils `alive` par `connection`.
- `ipv6_status` : attributs `prefix`, `dns` (liste dns1, dns2 non vides), `ce_address`.
- `available_ports` : attribut `port_ranges`. `firmware` : attribut `operation_mode`.
- Binaires `wifi_2g`/`wifi_5g` : attributs en plus `security`, `ssid2_security`, `channel_auto`.
- Nouveau binaire `weak_wifi` : `BinarySensorDeviceClass.PROBLEM`, `EntityCategory.DIAGNOSTIC`, valeur `d.wlan.weak` (`None` sans `wlan`).
- Traceurs : `extra_state_attributes` → `upload_bps`, `download_bps`, `connection`.
- Libellés fr : « Appareils en Wi-Fi », « Appareils filaires », « Réseau Wi-Fi faible » ; ja : 「Wi-Fi接続機器」「有線接続機器」「脆弱なWi-Fi」 ; en : "Wi-Fi devices", "Wired devices", "Weak Wi-Fi".

- [ ] **Step 1 : tests qui échouent** — `wifi_devices == 2` et `wired_devices == 0` sur `device_control_real.json` (2 Wi-Fi vivants, 1 filaire non vivant dans la fixture) ; `weak_wifi` vaut `True` avec la fixture SSID2 ; attributs du traceur présents ; parité des traductions.
- [ ] **Step 2 :** pytest → FAIL.
- [ ] **Step 3 :** implémenter.
- [ ] **Step 4 :** `python -m pytest -q` → PASS.
- [ ] **Step 5 :** `git add`.

### Task 4 : événements du journal

**Files :** Modify `const.py` (`EVENT_LOG = f"{DOMAIN}_log_event"`, `LOG_EVENT_TYPES = frozenset({"AUTH", "WIRELESS"})`, `DHCPS` retiré : trop bavard), `parsers.py` (`is_log_event(entry: LogEntry) -> bool`), `coordinator.py` (`_fire_wan_events` émet aussi `EVENT_LOG` avec les mêmes champs `entry_id`, `time`, `type`, `message`) ; README (section événements).

- [ ] **Step 1 : tests qui échouent** — `is_log_event` vrai pour `AUTH`, `wireless`, `DHCPS`, faux pour `NTP`, `SYSTEM` ; avec `select_new_log_entries`, premier appel → aucune ligne (Review Focus 4).
- [ ] **Step 2 :** pytest → FAIL. **Step 3 :** implémenter. **Step 4 :** pytest → PASS. **Step 5 :** `git add`.

### Task 5 : `via_device` et version

**Files :** Modify `device_tracker.py`, `manifest.json` (`0.2.0`), `tests/test_translations.py` (`0.2.0`), `CHANGELOG.md`, README (entités, attributs, limite SSID2).

- [ ] **Step 1 :** dans le conteneur HA (2026.12.3), lire `homeassistant/helpers/device_registry.py` et `entity_platform.py` pour la forme recommandée (`via_device_id` ou autre) ; l'appliquer en résolvant l'id de l'appareil routeur par `dr.async_get(hass).async_get_device(identifiers={(DOMAIN, router_id)})`.
- [ ] **Step 2 :** `python -m pytest -q` → PASS.
- [ ] **Step 3 :** `git add`.

### Task 6 : déploiement et vérification dans HA (après accord d'Audric)

- [ ] Copie de sauvegarde `/config/buffalo_airstation-avant-0.2.0.bak.tar`, copie du dossier, empreintes SHA-256 identiques, `__pycache__` supprimé.
- [ ] `check_config` valide, redémarrage, entrée `loaded`.
- [ ] Vérifier : `wifi_devices` + `wired_devices` = `connected_devices` ; attributs des traceurs (activer un traceur de test) ; `weak_wifi` ; aucun avertissement `via_device` dans le journal ; un événement `log_event` reçu dans l'outil d'écoute des événements après une connexion Wi-Fi.
