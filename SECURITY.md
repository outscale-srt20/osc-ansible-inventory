# Politique de sécurité

## Versions supportées

Le projet est développé sur la branche `main`. Seule cette branche reçoit des correctifs de sécurité.

| Version      | Supportée |
| ------------ | --------- |
| `main`       | oui       |
| anciens tags | non       |

## Signaler une vulnérabilité

**Ne créez pas d'issue publique pour un problème de sécurité.**

Utilisez l'un des canaux privés suivants :

1. [GitHub Security Advisories](https://github.com/outscale-srt20/osc-ansible-inventory/security/advisories/new) (recommandé) — permet la divulgation coordonnée et l'attribution d'un CVE si nécessaire.
2. Email : `security@<domaine du mainteneur>` (à renseigner par le mainteneur — utilisez le formulaire d'advisory en attendant).

Décrivez :

- la version concernée (commit SHA si possible) ;
- les conditions de reproduction ;
- l'impact estimé (lecture de credentials, exécution arbitraire, fuite d'information) ;
- toute mitigation connue.

## Délai de réponse

| Étape                       | Cible            |
| --------------------------- | ---------------- |
| Accusé de réception         | 7 jours ouvrés   |
| Évaluation initiale         | 14 jours ouvrés  |
| Correctif (selon sévérité)  | 30 à 90 jours    |

## Périmètre

Le plugin lit `~/.osc/config.json` et appelle l'API OAPI OUTSCALE en lecture seule (`ReadVms`). Sont notamment dans le périmètre :

- toute fuite des credentials OSC dans les logs, le cache, ou les hostvars Ansible ;
- toute injection (template, shell, YAML) via des champs OAPI contrôlés par un attaquant ayant écrit des tags VM ;
- toute désactivation involontaire de la vérification TLS.

Sont hors périmètre :

- la sécurité du SDK `osc-sdk-python` lui-même (à signaler à OUTSCALE) ;
- la sécurité d'Ansible Core ;
- les vulnérabilités OAPI côté serveur OUTSCALE.

## Supply chain — contrôles en place

Le projet adhère à un modèle de défense en profondeur côté chaîne d'approvisionnement. Chaque contrôle est automatisé en CI ; tout PR qui régresse l'un d'eux échoue à la fusion.

### Pinning et reproductibilité

| Surface                  | Mécanisme                                                                                                                                                          |
| ------------------------ | ------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| GitHub Actions tierces   | Épinglées par **commit SHA** + commentaire de version. Aucune action référencée par tag mutable (`@v4`, `@main`).                                                  |
| Versions des actions     | Maintenues par **Dependabot** (`.github/dependabot.yml`) avec un `cooldown` de 7 jours pour éviter d'embarquer une release fraîchement compromise.                 |
| Dépendances Python (CI)  | Lockfile `requirements-ci.txt` généré par `pip-compile --generate-hashes`. La CI installe avec `pip install --require-hashes` — toute substitution de wheel échoue.|
| Code Python du plugin    | Intégrité du dépôt via signatures de commits Git (recommandé sur `main`).                                                                                          |

### Détection de vulnérabilités

| Outil                                   | Fréquence         | Couverture                                                                            |
| --------------------------------------- | ----------------- | ------------------------------------------------------------------------------------- |
| **OpenSSF Scorecard** (`scorecard.yml`) | Hebdomadaire      | Posture globale du repo : permissions tokens, branch protection, signed releases.     |
| **CodeQL** (`codeql.yml`)               | PR + hebdomadaire | Analyse statique Python (`security-and-quality`).                                     |
| **OSV-Scanner** (`osv-scanner.yml`)     | PR + hebdomadaire | CVE multi-écosystème (Python, GitHub Actions).                                        |
| **TruffleHog** (`trufflehog.yml`)       | PR + hebdomadaire | Détection de secrets (mode différentiel sur PR, scan complet sinon).                  |
| **Dependabot** (alertes)                | Continu           | Notifications GHSA + PRs automatiques.                                                |

### Bill of Materials

Un SBOM **CycloneDX (JSON)** est généré par le workflow `sbom.yml` à chaque push sur `main` et à chaque tag `v*` (artefact rétention 90 jours, dependency-snapshot publié dans la Dependency Graph GitHub).

### Hardening des runners

Tous les workflows utilisent `step-security/harden-runner` en mode `egress-policy: audit` — toute connexion sortante non documentée est journalisée. Les permissions `GITHUB_TOKEN` sont **explicites au niveau du job**, jamais `write-all` ; chaque permission élargie porte un commentaire de justification.

### Vérification locale

Avant tout PR, un contributeur peut reproduire la chaîne complète :

```bash
# Lints
ruff check inventory_plugins/
yamllint .
ansible-lint examples/ playbooks/

# Audit des workflows GitHub Actions
zizmor --persona=auditor .

# Secrets
trufflehog filesystem . --no-update --results=verified,unknown
trufflehog git file://. --no-update --results=verified,unknown

# Vulnérabilités
osv-scanner --recursive --skip-git ./

# CI end-to-end
act -W .github/workflows/ci.yml -j lint
```

### Threat model résumé

| Vecteur                                     | Mitigation principale                                                                     |
| ------------------------------------------- | ----------------------------------------------------------------------------------------- |
| Action GitHub compromise                    | SHA pinning + Dependabot cooldown + Scorecard `Pinned-Dependencies` + OSV-Scanner         |
| Wheel Python rétrofitté                     | `--require-hashes` sur `requirements-ci.txt`                                              |
| Secret commité accidentellement             | TruffleHog filesystem + git, pre-commit côté contributeur                                 |
| Token GITHUB_TOKEN trop large               | Permissions par défaut `contents: read`, élargissement par job uniquement                 |
| Exfiltration via runner CI                  | `harden-runner` egress audit, `persist-credentials: false` partout                        |
| CVE sur dépendance Python                   | OSV-Scanner + Dependabot                                                                  |
| Exécution d'un workflow injecté via PR fork | `pull_request` sans `pull_request_target`, pas de secret exposé aux PRs                   |
