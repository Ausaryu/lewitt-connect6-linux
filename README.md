# CONNECT 6 Control Center pour Linux

Port Linux **non officiel** du logiciel *LEWITT CONTROL CENTER* pour l'interface audio
**LEWITT CONNECT 6** : mixeur DSP interne, effets, routage, presets, et sorties/entrées audio
nommées sous PipeWire, comme sous Windows et macOS.

> **English summary** — Unofficial Linux replacement for LEWITT Control Center, for the LEWITT
> CONNECT 6 USB audio interface. It controls the on-board DSP mixer (Mix A/B faders, mutes),
> preamp gain, 48 V, high-pass filter, phase, compressor, expander, 4-band EQ, ducker,
> maximizer, output routing, presets (compatible with the official `.main.preset` files) and
> exposes the interface as named PipeWire devices (Out 1/2…7/8, Mix A/B, Loopback 1–3…).
> GTK 4 GUI + command-line tool, no extra dependency besides PyGObject. The USB protocol was
> reverse-engineered for interoperability. Not affiliated with LEWITT GmbH.

![Fenêtre principale](docs/control-center.png)

<p align="center">
  <img src="docs/equalizer.png" width="58%" alt="Égaliseur 4 bandes">
  <img src="docs/dynamics.png" width="33%" alt="Compresseur, expandeur, ducker">
</p>

## Pourquoi

La CONNECT 6 est *class compliant* : le son fonctionne sous Linux sans pilote. Mais tout ce qui
se règle dans *Control Center* (gain, 48 V, mixeur interne Mix A/B, effets, routage des sorties,
loopbacks) n'était pas accessible, et la carte n'apparaissait que comme un bloc de 8 sorties et
18 entrées anonymes. Ce projet comble les deux manques.

## Fonctionnalités

| Fonction de Control Center | État |
|---|---|
| Gain préampli, 48 V, passe-haut, inversion de phase (Input 1/2) | ✅ |
| Mixeur Mix A / Mix B : faders, mutes, liaison A↔B (8 voies) | ✅ |
| Compresseur, expandeur, EQ 4 bandes avec courbe (Input 1/2) | ✅ |
| Ducker (6 voies stéréo) et sources de déclenchement | ✅ |
| Maximizer Mix A / Mix B | ✅ |
| Sorties : source, volume, mute (Speakers, Headphone 1/2, Mobile out, Loopback 1–3) | ✅ |
| Source USB 1/2, bouton master de la carte, luminosité LED, mono mix, Input 1/2 stéréo | ✅ |
| Vu-mètres, suivi en direct du gros bouton et des potards de la carte | ✅ |
| Presets `.main.preset` (compatibles avec Control Center) | ✅ |
| Sorties/entrées audio nommées (PipeWire) + reconnexion au rebranchement | ✅ |
| Autosetup (réglage automatique gain/bruit) | ❌ pas encore décodé |
| Mise à jour du firmware | ❌ volontairement exclue (risque de bricker la carte) |
| Fréquence d'échantillonnage / buffer | gérés par PipeWire/ALSA |

L'interface reprend la disposition de Control Center (deux rangées : *Hardware inputs*,
*Software channels*, *Master mixes*, *Loopback*, *Outputs*), avec une ligne d'aide en bas de
fenêtre. Tout est dessiné en vectoriel : aucune image ni logo LEWITT n'est utilisé.

## Installation

### Dépendances

* Python ≥ 3.10, GTK 4 et libadwaita (PyGObject) ;
* PipeWire avec `pactl` (pipewire-pulse) et `jq` pour la partie audio.

```sh
# Debian / Ubuntu
sudo apt install python3-gi gir1.2-gtk-4.0 gir1.2-adw-1 pipewire-pulse jq
# Fedora
sudo dnf install python3-gobject gtk4 libadwaita pipewire-pulseaudio jq
# Arch
sudo pacman -S python-gobject gtk4 libadwaita pipewire-pulse jq
```

Aucune bibliothèque USB n'est nécessaire : le programme parle directement à `usbfs`.

### Installer

```sh
git clone https://github.com/Ausaryu/lewitt-connect6-linux.git
cd lewitt-connect6-linux
./install.sh
```

`install.sh` :

1. installe une règle udev pour accéder à la carte sans root (demande `sudo`, seulement si
   la règle a changé) ;
2. crée les commandes `connect6-control-center`, `connect6-ctl`, `connect6-audio` dans
   `~/.local/bin` et une entrée dans le menu des applications ;
3. installe et active deux services systemd utilisateur pour la partie audio (voir plus bas).

Il peut être relancé sans risque : les fichiers remplacés sont sauvegardés dans
`~/.config/connect6-linux/backup-<date>/`, et l'audio n'est redémarré que si sa configuration
a changé. Les commandes pointent vers le dossier cloné : ne le déplacez pas sans relancer
`./install.sh`.

Pour la partie audio, la carte doit être en profil **Pro Audio** (`connect6-audio pro-audio`
ou dans les réglages son).

### Désinstaller

```sh
./uninstall.sh
```

Les presets et la configuration PipeWire générée sont conservés.

## Utilisation

```sh
connect6-control-center
```

ou *CONNECT 6 Control (Linux)* dans le menu. Une seule application à la fois peut piloter la
carte : fermez l'interface graphique avant d'utiliser `connect6-ctl`.

* **Presets** : copiez vos fichiers `*.main.preset` de Control Center dans
  `~/.config/connect6-linux/presets/`, ils apparaissent dans le menu *PRESET*.
* **Molette / glisser** sur les potards et faders, **double-clic** pour revenir à la valeur
  par défaut.
* Les boutons **A** / **B** sous chaque voie coupent la voie dans le Mix A / Mix B (rouge = coupé).
* La relecture de la carte s'arrête quand la fenêtre est réduite, et rien ne tourne quand
  l'application est fermée.

### Ligne de commande

```sh
connect6-ctl info                              # n° de série, firmware
connect6-ctl list                              # paramètres connus et plages officielles
connect6-ctl get Main.Input1.Volume
connect6-ctl set Main.Input1.PhantomPower true
connect6-ctl set Main.Speakers.Volume -20
connect6-ctl levels                            # vu-mètres en direct
connect6-ctl preset-load "Mon preset.main.preset"
connect6-ctl preset-save sauvegarde.main.preset
connect6-ctl dump --raw                        # structures brutes (debug)
CONNECT6_FAKE=1 connect6-control-center        # carte simulée, sans matériel
```

`connect6-ctl set` refuse les valeurs hors des plages officielles (`--force` pour passer outre).

## Audio : sorties et entrées nommées (PipeWire)

En profil Pro Audio, Linux ne voit qu'une sortie 8 canaux et une entrée 18 canaux. Le projet
les découpe en périphériques nommés, comme le pilote Windows :

| Sorties | Entrées |
|---|---|
| Out 1/2, Out 3/4, Out 5/6, Out 7/8 | Mic/Line/Instr 1, 2 et 1/2, Aux in, Mobile in, Loopback 1–3, Mix A, Mix B |

* `connect6-audio generate` écrit `~/.config/pipewire/connect6.conf` pour la carte branchée
  (nom ALSA retrouvé via PipeWire ou udev, aucun numéro de série en dur) ;
* `connect6-loopbacks.service` lance cette configuration et la régénère à chaque démarrage ;
* `connect6-watch.service` attend les événements PipeWire (aucune consommation au repos) et,
  au rebranchement, relance les périphériques puis remet Out 1/2 et Mic/Line/Instr 1 par défaut ;
* `connect6-audio status` liste les périphériques présents ; l'application affiche aussi
  « PipeWire 14/14 » en bas, et le nom Linux d'une voie au survol de son titre.

Ces services fonctionnent indépendamment de l'interface graphique.

## Compatibilité

Testé sur une CONNECT 6 (`29c2:0005`, `bcdDevice 22.70`, protocole de Control Center 5.2.x / API v1)
sous Ubuntu 26.04 avec PipeWire. Les autres modèles LEWITT (CONNECT 2…) utilisent un autre protocole et
ne sont pas pris en charge.

Retours bienvenus dans les *issues* : modèle, version du firmware (`connect6-ctl info`),
distribution, et ce qui marche ou non.

## Fonctionnement

### Protocole USB

La carte expose une interface vendeur *CONNECT 6 CONTROLS*. Les réglages passent par des requêtes
de classe UAC2 `MEM` (bRequest `0x03`) sur l'entité `0x33` :

* lecture `bmRequestType=0xA1`, écriture `0x21` ;
* `wValue = (1 << 8) | id_message`, `wIndex = 0x33 << 8 | interface`, `wLength = taille`.

| id | message | taille | accès |
|---|---|---|---|
| 0x00 | settings | 128 | R/W |
| 0x01 | status | 64 | R |
| 0x02 | mixer | 128 | R/W |
| 0x0a | version | 128 | R |
| 0x0c | dsp_event | 64 | W |
| 0x0d | dsp_tweaking | 256 | R/W |
| 0x11 | levels | 192 | R |

Les valeurs en dB sont en virgule fixe 8.8 (`int16 / 256`). Le firmware ne reçoit que des
structures complètes : comme le logiciel officiel, on lit, modifie puis réécrit la structure.
Le détail des champs est dans [`connect6/layout.py`](connect6/layout.py).

### Plages des réglages

Reprises du logiciel officiel :

| Bloc | Réglage | Plage |
|---|---|---|
| Entrée | Gain | -6 … 72 dB |
| Mixeur | Fader entrées micro / voies stéréo | -60 … 0 dB / -60 … +12 dB |
| Compresseur | Threshold · Ratio · Attack · Release · Makeup | -60 … -1 dB · 1 … 20:1 · 1 … 300 ms · 50 … 1000 ms · 0 … 20 dB |
| Expandeur | Threshold · Ratio · Attack · Release · Range | -60 … -1 dB · 1 … 3:1 · 1 … 200 ms · 1 … 1000 ms · 0 … 60 dB |
| Ducker | Threshold · Gain reduction · Attack · Release | -60 … -1 dB · 1 … 30 dB · 1 … 1000 ms · 10 … 8000 ms |
| Égaliseur | Fréquence · Gain de bande · Q · Gain de sortie | 20 … 20000 Hz · -20 … +20 dB · 0,1 … 10 · -20 … +20 dB |
| Mix bus | Maximizer | 0 … 10 |

### Organisation du code

| Fichier | Rôle |
|---|---|
| `connect6/protocol.py` | accès USB (ioctl usbfs), messages, structures, carte simulée |
| `connect6/layout.py` | position des champs dans chaque structure |
| `connect6/device.py` | paramètres nommés comme dans les presets officiels, plages, presets, maximizer |
| `connect6/app.py` | interface GTK 4 / libadwaita |
| `connect6/widgets.py` | potards, faders, vu-mètres, courbe d'EQ (dessin GSK) |
| `connect6/audio.py` | génération de la config PipeWire, état des périphériques nommés |
| `connect6/cli.py` | `connect6-ctl` |
| `audio/` | services systemd utilisateur et script de reconnexion |
| `udev/` | règle d'accès USB |

## Avertissement

Projet indépendant, **non affilié à LEWITT GmbH ni soutenu par elle**. « LEWITT », « CONNECT 6 »
et « Control Center » sont des marques de leurs propriétaires, citées uniquement pour indiquer
le matériel pris en charge. Le protocole a été retrouvé par rétro-ingénierie à des seules fins
d'interopérabilité (directive 2009/24/CE, art. 6). Aucun code, image ou fichier de LEWITT n'est
distribué ici.

Le logiciel est fourni sans garantie : il écrit dans la mémoire de réglages de la carte (jamais
dans son firmware). En cas de souci, débranchez et rebranchez la carte, puis rechargez un preset.

## Licence

[GPL-3.0](LICENSE)
