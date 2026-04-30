# Copyright (c) 2026 Stéphane Robert
# MIT License (see LICENSE or https://opensource.org/licenses/MIT)

"""
Inventaire dynamique Ansible pour OUTSCALE — basé sur le SDK Python officiel
`osc-sdk-python` et l'API OAPI `ReadVms`.

Inspiré du plugin `amazon.aws.aws_ec2`, adapté à la grammaire OUTSCALE :
- profils OSC (`~/.osc/config.json`)
- filtres OAPI (clés `FiltersVm` officielles)
- format TINA (`tinavW.cXrYpZ`)
- multi-régions (`eu-west-2`, `cloudgouv-eu-west-1`, etc.)
"""

DOCUMENTATION = r"""
name: osc_vm
plugin_type: inventory
short_description: "Inventaire dynamique des VMs OUTSCALE via le SDK Python"
description:
  - "Récupère la liste des VMs depuis l'API OUTSCALE OAPI et les expose comme hôtes Ansible."
  - "Le fichier d'inventaire doit se terminer par .osc_vm.yml ou .osc_vm.yaml pour être détecté."
  - "Authentification via le SDK officiel osc-sdk-python (profil OSC ou variables OUTSCALE_ACCESSKEYID/SECRETKEYID)."
extends_documentation_fragment:
  - constructed
  - inventory_cache
author:
  - "Stéphane Robert"
options:
  plugin:
    description: "Marque la sélection du plugin — toujours osc_vm."
    required: true
    choices: ['osc_vm']
  profiles:
    description: "Liste des profils OSC à interroger (définis dans ~/.osc/config.json). Si vide, profil par défaut."
    type: list
    elements: str
    default: []
  regions:
    description: "Liste des régions OUTSCALE à interroger. Si vide, région du profil OSC. EU only — eu-west-2 et cloudgouv-eu-west-1."
    type: list
    elements: str
    default: []
  filters:
    description: "Dictionnaire de filtres OAPI ReadVms (clés du schéma FiltersVm — VmStateNames, NetIds, SubregionNames, Tags, etc.)."
    type: dict
    default: {}
  exclude_tags:
    description: "Liste de couples Key=Value : toute VM portant un tag matchant est exclue de l'inventaire. Utile pour écarter les VMs non SSH-able (Talos, Bottlerocket, etc.)."
    type: list
    elements: str
    default: []
  exclude_vm_ids:
    description: "Liste d'ID de VMs à exclure explicitement (cas où le tag d'exclusion n'est pas posé)."
    type: list
    elements: str
    default: []
  hostnames:
    description: "Candidats pour inventory_hostname évalués dans l'ordre. Valeurs possibles — VmId, PublicIp, PrivateIps[N], PublicDnsName, tag:Name, tag:Foo=Bar."
    type: list
    elements: raw
    default:
      - PublicIp
      - "PrivateIps[0]"
      - VmId
  entry_role:
    description: >-
      Si défini, le plugin résout automatiquement `ansible_host` selon le tag
      `role` de la VM. Les VMs taguées avec ce rôle ET portant une PublicIp
      reçoivent `ansible_host=PublicIp` (entry points joignables directement).
      Toutes les autres VMs reçoivent `ansible_host=PrivateIps[0]`, à atteindre
      via ProxyJump (à configurer via group_vars/role_*.yml). Évite d'écrire
      un `compose:` Jinja conditionnel manuellement. Si l'option est vide
      (défaut), le plugin ne touche pas à `ansible_host` — l'utilisateur reste
      libre de le définir via `compose:`. Si `compose:` définit aussi
      `ansible_host`, sa valeur écrase celle calculée par `entry_role`.
    type: str
    default: ""
  hostvars_prefix:
    description: "Préfixe ajouté aux noms de hostvars issues de l'API. Évite les collisions Ansible."
    type: str
    default: ""
  hostvars_suffix:
    description: "Suffixe ajouté aux noms de hostvars issues de l'API."
    type: str
    default: ""
  strict_permissions:
    description: "Si true, une erreur 401/403 arrête le plugin. Si false, la région/profil concerné est ignoré."
    type: bool
    default: true
  include_extra_api_data:
    description: "Si true, enrichit les hostvars avec ReadSubregions/ReadNets/ReadSecurityGroups (coûte plus d'appels API)."
    type: bool
    default: false
"""

EXAMPLES = r"""
# Voir le dossier examples/ pour des configurations complètes.
"""

import os
import re
from typing import Any

from ansible.errors import AnsibleError
from ansible.plugins.inventory import BaseInventoryPlugin, Cacheable, Constructable
from ansible.utils.display import Display

try:
    from osc_sdk_python import Gateway

    HAS_OSC_SDK = True
    OSC_SDK_IMPORT_ERROR = None
except ImportError as exc:  # pragma: no cover
    HAS_OSC_SDK = False
    OSC_SDK_IMPORT_ERROR = exc

display = Display()


# Les "metadata" hostvars exposées dérivent du schéma `Vm` de l'OAPI.
# On les garde au plus proche de la spec pour limiter la surprise.
_VM_HOSTVAR_KEYS = (
    "VmId",
    "VmType",
    "State",
    "ImageId",
    "KeypairName",
    "LaunchNumber",
    "Architecture",
    "Hypervisor",
    "RootDeviceName",
    "RootDeviceType",
    "Platform",
    "PrivateDnsName",
    "PublicDnsName",
    "PublicIp",
    "PrivateIp",
    "ReservationId",
    "SubnetId",
    "NetId",
    "Placement",
    "Tags",
    "BlockDeviceMappings",
    "Nics",
    "SecurityGroups",
    "ProductCodes",
    "CreationDate",
    "ClientToken",
    "DeletionProtection",
    "VmInitiatedShutdownBehavior",
    "BootMode",
    "TpmEnabled",
)


class InventoryModule(BaseInventoryPlugin, Constructable, Cacheable):
    NAME = "osc_vm"

    # ------------------------------------------------------------------
    # Discovery
    # ------------------------------------------------------------------
    def verify_file(self, path: str) -> bool:
        """Le plugin n'accepte que les fichiers se terminant par .osc_vm.yml/yaml."""
        if not super().verify_file(path):
            return False
        return path.endswith((".osc_vm.yml", ".osc_vm.yaml"))

    # ------------------------------------------------------------------
    # Entrée principale
    # ------------------------------------------------------------------
    def parse(self, inventory, loader, path, cache=True):
        if not HAS_OSC_SDK:
            raise AnsibleError(
                "Le SDK Python OUTSCALE n'est pas installé : "
                "`pip install osc-sdk-python` (erreur : %s)" % OSC_SDK_IMPORT_ERROR
            )

        super().parse(inventory, loader, path)
        self._read_config_data(path)

        # Cache (clé propre au plugin pour éviter les collisions).
        cache_key = self.get_cache_key(path)
        user_cache_setting = self.get_option("cache")
        attempt_to_read = user_cache_setting and cache
        cache_needs_update = user_cache_setting and not cache

        if attempt_to_read:
            try:
                results = self._cache[cache_key]
                self._populate(results)
                return
            except KeyError:
                # Pas en cache — on appelle l'API.
                cache_needs_update = True

        results = self._collect_vms()

        # Filtres post-API : exclure les VMs non gérables par Ansible (Talos,
        # Bottlerocket, etc. — pas de SSH, donc inutiles dans un inventaire
        # qui sert à `ansible-playbook`).
        results = self._apply_exclusions(results)

        if cache_needs_update:
            self._cache[cache_key] = results

        self._populate(results)

    def _apply_exclusions(self, vms: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Filtre la liste de VMs selon `exclude_tags` et `exclude_vm_ids`."""
        exclude_tags_raw = self.get_option("exclude_tags") or []
        exclude_vm_ids = set(self.get_option("exclude_vm_ids") or [])

        # Parse "Key=Value" en couples (k, v) ; "Key" seul exclut toute VM
        # portant ce tag quel que soit la valeur.
        exclude_tags: list[tuple] = []
        for spec in exclude_tags_raw:
            if "=" in spec:
                k, v = spec.split("=", 1)
                exclude_tags.append((k, v))
            else:
                exclude_tags.append((spec, None))

        if not exclude_tags and not exclude_vm_ids:
            return vms

        filtered: list[dict[str, Any]] = []
        for vm in vms:
            if vm.get("VmId") in exclude_vm_ids:
                display.vvv("osc_vm: VM %s exclue (exclude_vm_ids)" % vm.get("VmId"))
                continue

            vm_tags = {t.get("Key"): t.get("Value") for t in (vm.get("Tags") or [])}
            excluded = False
            for tag_key, tag_value in exclude_tags:
                if tag_key in vm_tags and (tag_value is None or vm_tags[tag_key] == tag_value):
                    display.vvv(
                        "osc_vm: VM %s exclue (tag %s%s)"
                        % (
                            vm.get("VmId"),
                            tag_key,
                            "=" + tag_value if tag_value else "",
                        )
                    )
                    excluded = True
                    break
            if not excluded:
                filtered.append(vm)

        return filtered

    # ------------------------------------------------------------------
    # Collecte des VMs sur tous les profils x régions
    # ------------------------------------------------------------------
    def _collect_vms(self) -> list[dict[str, Any]]:
        profiles = self.get_option("profiles") or [os.environ.get("OSC_PROFILE", "default")]
        regions_option = self.get_option("regions")
        strict_permissions = self.get_option("strict_permissions")
        filters = self.get_option("filters") or {}

        all_results: list[dict[str, Any]] = []

        for profile in profiles:
            # Si l'utilisateur n'a pas listé de régions, on lit celle du profil
            # OSC dans `~/.osc/config.json` (clé `region_name` ou `region`).
            if regions_option:
                regions_to_query = regions_option
            else:
                profile_region = self._guess_region_from_profile(profile)
                regions_to_query = [profile_region] if profile_region else ["eu-west-2"]

            for region in regions_to_query:
                try:
                    vms = self._read_vms(
                        profile=profile,
                        region=region,
                        filters=filters,
                    )
                except Exception as exc:
                    if strict_permissions:
                        raise AnsibleError(
                            "Erreur ReadVms pour profil=%s region=%s : %s" % (profile, region, exc)
                        ) from exc
                    display.warning("Profil %s / région %s ignoré : %s" % (profile, region, exc))
                    continue

                for vm in vms:
                    vm["_meta_profile"] = profile
                    vm["_meta_region"] = region or self._guess_region_from_profile(profile)
                    all_results.append(vm)

        return all_results

    @staticmethod
    def _read_vms(profile: str, region: str, filters: dict[str, Any]) -> list[dict[str, Any]]:
        """Appel ReadVms via le SDK osc-sdk-python (context manager).

        Le SDK rejette silencieusement les profils contenant `region_name`
        (clé legacy d'oapi-cli, non reconnue côté SDK Python). On lit donc
        manuellement le fichier de config et on passe les clés au format
        attendu par le SDK.
        """
        creds = InventoryModule._load_profile_credentials(profile)
        if region:
            creds["region"] = region

        # Gateway() est un context manager — `with` libère proprement les
        # ressources. Le SDK dispatche tout attribut inconnu en tant qu'action
        # OAPI ; éviter `gw.close()` qui serait interprété comme un appel API.
        with Gateway(**creds) as gw:
            payload: dict[str, Any] = {}
            if filters:
                payload["Filters"] = filters
            response = gw.ReadVms(**payload)
            return list(response.get("Vms", []))

    @staticmethod
    def _load_profile_credentials(profile: str) -> dict[str, Any]:
        """Lit ~/.osc/config.json et normalise les clés vers le format SDK Python.

        - `region_name` → `region`
        - `https: true/false` → `protocol: "https"/"http"`
        - `host` ignoré (le SDK construit l'URL via `region` + service).
        - Les autres champs reconnus (access_key, secret_key, x509_*) passent.
        """
        try:
            import json

            with open(os.path.expanduser("~/.osc/config.json")) as fh:
                config = json.load(fh)
        except Exception as exc:
            raise AnsibleError("Impossible de lire ~/.osc/config.json : %s" % exc) from exc

        section = config.get(profile)
        if section is None:
            raise AnsibleError("Profil '%s' introuvable dans ~/.osc/config.json" % profile)

        # Copie + normalisation.
        creds: dict[str, Any] = {}
        for key in (
            "access_key",
            "secret_key",
            "access_key_v2",
            "secret_key_v2",
            "x509_client_cert",
            "x509_client_cert_b64",
            "x509_client_key",
            "x509_client_key_b64",
            "tls_skip_verify",
            "login",
            "email",
            "password",
        ):
            if key in section:
                creds[key] = section[key]

        # region_name (oapi-cli legacy) → region (format SDK Python).
        if "region_name" in section:
            creds["region"] = section["region_name"]
        elif "region" in section:
            creds["region"] = section["region"]

        # https: true/false → protocol: "https"/"http"
        if "https" in section:
            creds["protocol"] = "https" if section["https"] else "http"
        elif "protocol" in section:
            creds["protocol"] = section["protocol"]
        else:
            creds["protocol"] = "https"

        return creds

    @staticmethod
    def _guess_region_from_profile(profile: str) -> str:
        """Lit la région depuis ~/.osc/config.json (clé `region_name` ou `region`)."""
        try:
            import json

            with open(os.path.expanduser("~/.osc/config.json")) as fh:
                data = json.load(fh)
            section = data.get(profile, {})
            # OSC config supporte les deux noms — on prend celui qui est présent.
            return section.get("region_name") or section.get("region") or ""
        except Exception:
            return ""

    # ------------------------------------------------------------------
    # Population de l'inventaire
    # ------------------------------------------------------------------
    def _populate(self, vms: list[dict[str, Any]]) -> None:
        strict = self.get_option("strict")
        hostnames = self.get_option("hostnames")
        hostvars_prefix = self.get_option("hostvars_prefix") or ""
        hostvars_suffix = self.get_option("hostvars_suffix") or ""
        entry_role = self.get_option("entry_role") or ""

        for vm in vms:
            inventory_hostname = self._resolve_hostname(vm, hostnames)
            if inventory_hostname is None:
                display.warning(
                    "VM %s ignorée — aucune valeur trouvée dans `hostnames`" % vm.get("VmId", "?")
                )
                continue

            self.inventory.add_host(inventory_hostname)

            # Hostvars dérivés du schéma Vm + meta.
            hostvars = self._build_hostvars(vm)

            # Résolution automatique de `ansible_host` si entry_role est défini.
            # Les VMs taguées role=<entry_role> ET portant une PublicIp prennent
            # cette IP publique (entry points). Les autres prennent leur
            # PrivateIps[0] (à atteindre via ProxyJump). Si l'option est vide,
            # on ne touche pas à `ansible_host` — backward-compat.
            if entry_role:
                resolved_host = self._resolve_ansible_host(vm, hostvars, entry_role)
                if resolved_host:
                    hostvars["ansible_host"] = resolved_host

            for raw_key, value in hostvars.items():
                key = "%s%s%s" % (hostvars_prefix, raw_key, hostvars_suffix)
                self.inventory.set_variable(inventory_hostname, key, value)

            # Constructable hooks : compose, keyed_groups, groups.
            # On passe les hostvars avec préfixe/suffixe appliqués pour que
            # l'utilisateur référence les noms qu'il voit dans `--list`.
            templated_hostvars = {
                "%s%s%s" % (hostvars_prefix, k, hostvars_suffix): v for k, v in hostvars.items()
            }

            self._set_composite_vars(
                self.get_option("compose"),
                templated_hostvars,
                inventory_hostname,
                strict=strict,
            )
            self._add_host_to_composed_groups(
                self.get_option("groups"),
                templated_hostvars,
                inventory_hostname,
                strict=strict,
            )
            self._add_host_to_keyed_groups(
                self.get_option("keyed_groups"),
                templated_hostvars,
                inventory_hostname,
                strict=strict,
            )

    @staticmethod
    def _resolve_ansible_host(vm: dict[str, Any], hostvars: dict[str, Any], entry_role: str) -> str:
        """Résout `ansible_host` selon le rôle de la VM.

        Logique :
          - Si la VM porte le tag `role=<entry_role>` ET a une PublicIp →
            ansible_host = PublicIp (entry point joignable directement).
          - Sinon → ansible_host = PrivateIps[0] (à atteindre via ProxyJump).
          - Si pas d'IP privée non plus, fallback sur PublicIp ou chaîne vide.

        Cette méthode n'est appelée que si `entry_role` est non vide. Le cas
        échéant, `compose: ansible_host: ...` reste prioritaire pour les rares
        cas où l'utilisateur veut un override par hôte.
        """
        vm_role = (hostvars.get("vm_tags") or {}).get("role", "")
        public_ip = vm.get("PublicIp", "")

        if vm_role == entry_role and public_ip:
            return public_ip

        private_ips = hostvars.get("private_ips") or []
        if private_ips:
            return private_ips[0]

        # Fallback ultime — VM sans IP privée listée (cas exotique).
        return public_ip

    @staticmethod
    def _resolve_hostname(vm: dict[str, Any], hostnames: list[Any]) -> str:
        """Itère sur les candidats hostnames jusqu'à en trouver un valable."""
        for candidate in hostnames:
            if isinstance(candidate, str):
                value = InventoryModule._extract_hostname_field(vm, candidate)
                if value:
                    return value
        return None

    @staticmethod
    def _extract_hostname_field(vm: dict[str, Any], spec: str) -> str:
        """Résout une spec hostname (ex: VmId, PublicIp, tag:Name, tag:Foo=Bar)."""
        # Tag avec valeur attendue : ne retient la VM que si le tag matche.
        if spec.startswith("tag:") and "=" in spec:
            raw = spec[4:]
            tag_key, expected = raw.split("=", 1)
            for tag in vm.get("Tags", []) or []:
                if tag.get("Key") == tag_key and tag.get("Value") == expected:
                    return tag.get("Value", "")
            return ""

        # Tag simple : retourne la valeur du tag.
        if spec.startswith("tag:"):
            tag_key = spec[4:]
            for tag in vm.get("Tags", []) or []:
                if tag.get("Key") == tag_key:
                    return tag.get("Value", "")
            return ""

        # PrivateIps[N] — index dans la liste des IPs privées.
        m = re.match(r"^PrivateIps\[(\d+)\]$", spec)
        if m:
            idx = int(m.group(1))
            ips = []
            for nic in vm.get("Nics", []) or []:
                for pip in nic.get("PrivateIps", []) or []:
                    if pip.get("PrivateIp"):
                        ips.append(pip["PrivateIp"])
            if not ips and vm.get("PrivateIp"):
                ips = [vm["PrivateIp"]]
            return ips[idx] if idx < len(ips) else ""

        # Champ Vm direct (PublicIp, PrivateDnsName, VmId, etc.).
        return str(vm.get(spec, "") or "")

    @staticmethod
    def _build_hostvars(vm: dict[str, Any]) -> dict[str, Any]:
        """Construit les hostvars exposées en dérivant du schéma Vm."""
        hostvars: dict[str, Any] = {}

        # Champs flat issus du schéma OAPI.
        for key in _VM_HOSTVAR_KEYS:
            if key in vm:
                hostvars[InventoryModule._snake(key)] = vm[key]

        # Tags transformés en dict (plus pratique côté Ansible que la liste OAPI).
        # NB : `tags` est un nom de variable réservé par Ansible — on expose
        # `vm_tags` pour éviter le warning. La structure list-of-dicts originelle
        # reste accessible sous `tags_raw` pour ceux qui en ont besoin.
        tags_dict: dict[str, str] = {}
        for tag in vm.get("Tags", []) or []:
            tags_dict[tag.get("Key", "")] = tag.get("Value", "")
        hostvars["vm_tags"] = tags_dict
        hostvars["tags_raw"] = vm.get("Tags", []) or []
        # Retire le champ `Tags` flat injecté par _VM_HOSTVAR_KEYS (équivalent
        # au tags_raw mais avec le nom réservé "tags" en snake_case).
        hostvars.pop("tags", None)

        # Sous-région et région : dérivés de Placement.
        placement = vm.get("Placement", {}) or {}
        if placement.get("SubregionName"):
            hostvars["subregion"] = placement["SubregionName"]
        if placement.get("Tenancy"):
            hostvars["tenancy"] = placement["Tenancy"]

        # Liste plate des IPs privées (utile pour ansible_host).
        private_ips: list[str] = []
        for nic in vm.get("Nics", []) or []:
            for pip in nic.get("PrivateIps", []) or []:
                if pip.get("PrivateIp"):
                    private_ips.append(pip["PrivateIp"])
        if not private_ips and vm.get("PrivateIp"):
            private_ips = [vm["PrivateIp"]]
        hostvars["private_ips"] = private_ips

        # Liste plate des SG IDs (pour keyed_groups).
        sg_ids: list[str] = []
        for sg in vm.get("SecurityGroups", []) or []:
            if sg.get("SecurityGroupId"):
                sg_ids.append(sg["SecurityGroupId"])
        for nic in vm.get("Nics", []) or []:
            for sg in nic.get("SecurityGroups", []) or []:
                if sg.get("SecurityGroupId") and sg["SecurityGroupId"] not in sg_ids:
                    sg_ids.append(sg["SecurityGroupId"])
        hostvars["security_group_ids"] = sg_ids

        # Métadonnées injectées par _collect_vms.
        if "_meta_profile" in vm:
            hostvars["profile"] = vm["_meta_profile"]
        if "_meta_region" in vm:
            hostvars["region"] = vm["_meta_region"]

        return hostvars

    @staticmethod
    def _snake(name: str) -> str:
        """CamelCase → snake_case (PublicIp → public_ip)."""
        s1 = re.sub(r"(.)([A-Z][a-z]+)", r"\1_\2", name)
        return re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", s1).lower()
