# Changelog

Toutes les modifications notables sont consignées ici. Le format suit [Keep a Changelog](https://keepachangelog.com/fr/1.1.0/) et le projet adhère à [Semantic Versioning](https://semver.org/lang/fr/).

## [Unreleased]

### Added

- Option `entry_role` : résolution automatique d'`ansible_host` selon le tag `role` (entry point sur PublicIp, autres VMs sur PrivateIps[0]). Évite un `compose:` Jinja conditionnel manuel.
- Exemple `examples/06-entry-role.osc_vm.yml`.
- Documentation de contribution, sécurité et code de conduite.
- Guide de création d'un compte EIM dédié à droits limités + policy JSON `docs/eim-policy-readonly-vms.json`.
- Workflows CI : lint Python (ruff), yamllint, ansible-lint, sanity check du plugin.
- Workflow OpenSSF Scorecard.
- Workflow TruffleHog pour la détection de secrets (push, PR, scan hebdomadaire).
- Workflow OSV-Scanner (CVE multi-écosystème : Python + GitHub Actions).
- Workflow SBOM CycloneDX (push main + tags `v*`).
- Lockfile CI hash-pinné `requirements-ci.txt` (`pip-compile --generate-hashes`) ; CI installe avec `--require-hashes`.
- Configuration `pre-commit` couvrant ruff, yamllint, ansible-lint, TruffleHog, gitleaks, et 13 hooks `pre-commit-hooks` (large files, merge conflicts, private keys, etc.).
- Section "Supply chain — contrôles en place" dans `SECURITY.md` (threat model + outils + procédure de vérification locale).
- Workflow CodeQL pour analyse statique Python.
- Configuration Dependabot (`pip` + `github-actions`).
- Templates issue et pull request.

### Changed

- Licence du projet basculée de GPLv3 à MIT.

## [0.1.0]

### Added

- Plugin d'inventaire `osc_vm` initial : profils OSC, filtres OAPI `FiltersVm`, format TINA, multi-régions.
- Options `exclude_tags` et `exclude_vm_ids` pour écarter les VMs non SSH-able (Talos, Bottlerocket).
- Cinq exemples couvrant la configuration de référence (basique, filtres, keyed_groups, full-featured, exclusions).
- Script `tests/run-tests.sh` pour exécuter les exemples contre un compte OUTSCALE.
