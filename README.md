# Inventaire dynamique Ansible pour OUTSCALE

[![CI](https://github.com/outscale-srt20/osc-ansible-inventory/actions/workflows/ci.yml/badge.svg)](https://github.com/outscale-srt20/osc-ansible-inventory/actions/workflows/ci.yml)
[![OpenSSF Scorecard](https://api.scorecard.dev/projects/github.com/outscale-srt20/osc-ansible-inventory/badge)](https://scorecard.dev/viewer/?uri=github.com/outscale-srt20/osc-ansible-inventory)
[![CodeQL](https://github.com/outscale-srt20/osc-ansible-inventory/actions/workflows/codeql.yml/badge.svg)](https://github.com/outscale-srt20/osc-ansible-inventory/actions/workflows/codeql.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

Plugin d'inventaire dynamique Ansible pour [OUTSCALE](https://outscale.com), basé sur le SDK Python officiel [`osc-sdk-python`](https://github.com/outscale/osc-sdk-python) et l'API OAPI `ReadVms`.

Inspiré du plugin `amazon.aws.aws_ec2`, adapté à la grammaire OUTSCALE :

- profils OSC (`~/.osc/config.json`) ;
- filtres OAPI alignés sur le schéma `FiltersVm` (56 filtres officiels) ;
- format TINA natif (`tinavW.cXrYpZ`) ;
- multi-régions (`eu-west-2`, `cloudgouv-eu-west-1`) et multi-profils.

## Pré-requis

- Python 3.10+.
- `ansible-core` ≥ 2.16 (testé sur 2.20.1).
- `osc-sdk-python` ≥ 0.40.0 (`pip install osc-sdk-python`).
- Un fichier `~/.osc/config.json` avec au moins un profil contenant `access_key`, `secret_key`, et soit `region` soit `region_name`.

Si vous utilisez Ansible via `pipx`, injecter le SDK dans le venv d'Ansible :

```bash
pipx inject ansible osc-sdk-python
```

## Compte EIM dédié à droits limités (recommandé)

Le plugin n'a besoin que de **lire** les VMs ; n'utilisez pas vos clés racine. Créez un compte EIM dédié avec une policy minimale.

### Policy

Le fichier [docs/eim-policy-readonly-vms.json](docs/eim-policy-readonly-vms.json) contient une policy en deux blocs :

- `AnsibleInventoryReadOnly` : strictement nécessaire — `ReadVms`, `ReadTags`, `ReadSubregions`.
- `OptionalEnrichment` : à activer seulement si `include_extra_api_data: true` ou si vous filtrez par Net/SG/keypair (`ReadNets`, `ReadSecurityGroups`, `ReadKeypairs`, `ReadImages`).

### Création via `osc-cli`

> Toutes les commandes utilisent un profil **administrateur** (capable de créer
> des users EIM) via `--profile admin`. **Important** : `osc-cli api Create*`
> exécute immédiatement la requête (pas de mode dry-run). Vérifiez deux fois
> les arguments avant d'envoyer.

```bash
# 1. Créer l'utilisateur EIM dédié.
osc-cli --profile admin api CreateUser \
  --UserName ansible-inventory \
  --Path /automation/

# 2. Créer la policy (le fichier est dans ce dépôt).
osc-cli --profile admin api CreatePolicy \
  --PolicyName AnsibleInventoryReadOnly \
  --Path /automation/ \
  --Description "Lecture des VMs pour l'inventaire dynamique Ansible" \
  --Document "$(cat docs/eim-policy-readonly-vms.json)"

# 3. Récupérer l'ORN de la policy depuis la sortie précédente, puis :
osc-cli --profile admin api LinkPolicy \
  --PolicyOrn orn:ows:idauth::<ACCOUNT_ID>:policy/automation/AnsibleInventoryReadOnly \
  --UserName ansible-inventory

# 4. Émettre une access key dédiée à l'utilisateur EIM (et non au principal courant).
osc-cli --profile admin api CreateAccessKey --UserName ansible-inventory
# → conservez AccessKeyId + SecretKey dans ~/.osc/config.json sous un nom de
#   profil dédié (ex: "inventory-readonly").
```

> ⚠️ **Ne jamais lancer `CreateAccessKey` sans `--UserName`** : la clé est alors
> créée pour le principal courant (votre compte racine), ce qui est l'inverse
> de l'objectif.

### Création via Cockpit

1. **EIM > Users > Create user** : nom `ansible-inventory`, path `/automation/`.
2. **EIM > Policies > Create policy** : importer le contenu de `docs/eim-policy-readonly-vms.json`.
3. Lier la policy à l'utilisateur (onglet **Permissions** de l'utilisateur).
4. Sur l'utilisateur, **Security credentials > Create access key**.

### Profil OSC associé

```jsonc
// ~/.osc/config.json
{
  "inventory-readonly": {
    "access_key": "AKID...",
    "secret_key": "...",
    "region": "eu-west-2",
    "https": true
  }
}
```

Référencer ce profil dans l'inventaire :

```yaml
plugin: osc_vm
profiles:
  - inventory-readonly
```

### Vérifier les permissions

En cas de policy trop stricte, le plugin remonte une erreur explicite (`Erreur ReadVms pour profil=… region=… : 403 …`). Pour tester sans Ansible :

```bash
osc-cli --profile inventory-readonly api ReadVms
```

Une réponse 200 avec la liste des VMs valide la policy ; un 401/403 signale qu'il faut élargir le bloc `AnsibleInventoryReadOnly`.

## Démarrage rapide

```bash
git clone git@github.com:outscale-srt20/osc-ansible-inventory.git
cd osc-ansible-inventory
direnv allow                            # charge OSC_PROFILE et le path du plugin

ansible-inventory -i examples/01-basic.osc_vm.yml --list
ansible-inventory -i examples/04-full-featured.osc_vm.yml --graph
```

## Configuration de référence

### Fichier d'inventaire — anatomie

Le fichier doit se terminer par `.osc_vm.yml` ou `.osc_vm.yaml`.

```yaml
plugin: osc_vm                  # marqueur de plugin
profiles: [default]             # profils OSC à interroger
regions: [eu-west-2]            # régions (sinon, lue depuis le profil)
filters:                        # filtres OAPI ReadVms (schéma FiltersVm)
  VmStateNames: [running]
hostnames:                      # priorité de résolution inventory_hostname
  - "tag:Name"
  - PublicIp
  - VmId
hostvars_prefix: osc_           # évite les collisions avec les vars Ansible
keyed_groups:                   # groupes dynamiques (constructable)
  - prefix: state
    key: osc_state
groups:                         # groupes conditionnels (constructable)
  prod: "osc_vm_tags.env | default('') == 'prod'"
compose:                        # variables calculées
  ansible_host: "osc_private_ips[0] | default(osc_public_ip)"
```

### Filtres OAPI supportés

Tout filtre du schéma `FiltersVm` de la spec OAPI passe :

| Filtre             | Usage                                  |
| ------------------ | -------------------------------------- |
| `VmStateNames`     | `["running", "stopped"]`               |
| `VmIds`            | Liste d'IDs (`["i-12345678"]`)         |
| `Tags`             | Couples clé=valeur (`["env=prod"]`)    |
| `TagKeys`          | Présence d'une clé de tag (`["env"]`)  |
| `TagValues`        | Présence d'une valeur (`["prod"]`)     |
| `NetIds`           | Filtrer par Net (`["vpc-12345678"]`)   |
| `SubregionNames`   | `["eu-west-2a", "eu-west-2b"]`         |
| `SecurityGroupIds` | `["sg-12345678"]`                      |
| `VmTypes`          | `["tinav5.c2r4p2"]`                    |
| `ImageIds`         | OMI source (`["ami-12345678"]`)        |
| `KeypairNames`     | `["bastion-key"]`                      |

(Plus de 50 filtres au total — voir la spec OAPI `FiltersVm` pour la liste exhaustive.)

### Hostvars exposés

Pour chaque VM, le plugin expose un ensemble cohérent de hostvars (avec préfixe `osc_` si configuré) :

| Variable                | Source OAPI                                                      |
| ----------------------- | ---------------------------------------------------------------- |
| `vm_id`                 | `VmId`                                                           |
| `vm_type`               | `VmType` (format TINA `tinavW.cXrYpZ`)                           |
| `state`                 | `State`                                                          |
| `image_id`              | `ImageId`                                                        |
| `keypair_name`          | `KeypairName`                                                    |
| `subregion`             | `Placement.SubregionName`                                        |
| `tenancy`               | `Placement.Tenancy`                                              |
| `subnet_id`             | `SubnetId`                                                       |
| `net_id`                | `NetId`                                                          |
| `public_ip`             | `PublicIp`                                                       |
| `private_ip`            | `PrivateIp`                                                      |
| `private_ips`           | Liste flat des IPs privées (multi-NIC)                           |
| `nics`                  | Liste OAPI complète des NICs                                     |
| `block_device_mappings` | Liste OAPI complète                                              |
| `security_group_ids`    | Liste flat des SG IDs                                            |
| `vm_tags`               | Tags transformés en dict (`{"Name": "bastion", "env": "prod"}`)  |
| `tags_raw`              | Liste OAPI brute des tags                                        |
| Champs flat OAPI        | `creation_date`, `architecture`, `boot_mode`, `hypervisor`, etc. |
| `profile`, `region`     | Métadonnées de provenance                                        |

### Résolution automatique d'`ansible_host` (option `entry_role`)

Schéma typique : un **bastion** est joignable depuis Internet, les autres VMs sont privées et passent par ProxyJump. L'option `entry_role` automatise la résolution d'`ansible_host` selon le tag `role` de chaque VM, ce qui évite d'écrire un `compose:` Jinja conditionnel.

```yaml
plugin: osc_vm
entry_role: bastion         # le rôle "bastion" sert de point d'entrée
hostvars_prefix: "osc_"
```

Logique :

| Tag `role` de la VM    | Présence d'une PublicIp | `ansible_host` résolu       |
| ---------------------- | ----------------------- | --------------------------- |
| `role=<entry_role>`    | oui                     | `PublicIp` (entry point)    |
| `role=<entry_role>`    | non                     | `PrivateIps[0]`             |
| autre / vide           | n'importe               | `PrivateIps[0]`             |
| pas d'IP du tout       | —                       | chaîne vide                 |

Si `compose:` définit aussi `ansible_host`, il **gagne** (l'utilisateur garde la main pour des cas particuliers). Si `entry_role` est vide (défaut), le plugin ne touche pas à `ansible_host` — la compatibilité ascendante est préservée.

Exemple complet : [examples/06-entry-role.osc_vm.yml](examples/06-entry-role.osc_vm.yml).

### Hostnames — priorité de résolution

Le champ `hostnames` accepte des spécifications dans l'ordre de priorité :

| Spécification    | Effet                                                                |
| ---------------- | -------------------------------------------------------------------- |
| `VmId`           | Identifiant interne (`i-da44d982`)                                   |
| `PublicIp`       | IP publique (vide si non attachée)                                   |
| `PublicDnsName`  | Nom DNS public                                                       |
| `PrivateDnsName` | Nom DNS privé interne au Net                                         |
| `PrivateIps[N]`  | IP privée à l'index N (utile en multi-NIC)                           |
| `tag:Name`       | Valeur du tag `Name`                                                 |
| `tag:Foo=Bar`    | Valeur du tag `Foo` **uniquement si** elle vaut `Bar` (filtre + nom) |

## Tests

Le script `tests/run-tests.sh` exécute les 4 exemples contre le profil OSC actif et vérifie qu'au moins un hôte est remonté pour chacun.

```bash
bash tests/run-tests.sh
```

Sortie attendue (sur le compte de référence du lab) :

```text
=== Test : examples/01-basic.osc_vm.yml ===
→ 6 hôtes découverts

=== Test : examples/02-filters.osc_vm.yml ===
→ 4 hôtes découverts

=== Test : examples/03-keyed-groups.osc_vm.yml ===
→ 6 hôtes découverts

=== Test : examples/04-full-featured.osc_vm.yml ===
→ 6 hôtes découverts

✅ Tous les tests passent
```

## Limitations connues

- Le SDK `osc-sdk-python` 0.40.0 rejette silencieusement les profils utilisant la clé legacy `region_name` (héritée d'`oapi-cli`). Le plugin contourne en lisant manuellement `~/.osc/config.json` et en remappant `region_name` → `region`.
- Le SDK lève `TypeError: can only concatenate str (not "NoneType") to str` si la région ou les credentials ne sont pas résolus — le plugin enveloppe ce cas avec un message Ansible explicite.
- La réponse `ReadVms` n'est pas paginée pour le moment dans le plugin ; OUTSCALE renvoie l'ensemble des VMs en une réponse unique pour les comptes habituels.

## Structure du dépôt

```text
.
├── inventory_plugins/osc_vm.py             # plugin Ansible
├── examples/*.osc_vm.yml                   # configurations de référence
├── playbooks/                              # playbook de validation
├── tests/run-tests.sh                      # harness d'intégration
├── docs/eim-policy-readonly-vms.json       # policy EIM minimale
├── ansible.cfg                             # path du plugin + cache
├── .envrc                                  # OSC_PROFILE + ANSIBLE_INVENTORY_PLUGINS (direnv)
└── .github/                                # workflows CI, sécurité, templates
    └── workflows/
        ├── ci.yml                          # lint Python + ansible-lint + sanity
        ├── codeql.yml                      # analyse statique CodeQL Python
        ├── scorecard.yml                   # OpenSSF Scorecard
        └── trufflehog.yml                  # détection de secrets
```

## Contribuer

Les contributions sont bienvenues — voir [CONTRIBUTING.md](CONTRIBUTING.md) pour le détail (lint, tests, conventions de commit). Le projet adhère au [Contributor Covenant v2.1](CODE_OF_CONDUCT.md).

## Sécurité

Pour signaler une vulnérabilité, **n'ouvrez pas d'issue publique**. Suivez la procédure décrite dans [SECURITY.md](SECURITY.md) (GitHub Security Advisory privé ou contact direct des mainteneurs).

## Licence

MIT — voir le fichier [LICENSE](LICENSE).
