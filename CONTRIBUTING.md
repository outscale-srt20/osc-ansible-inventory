# Contribuer

Merci de l'intérêt porté au projet ! Ce document décrit les conventions pour proposer un changement.

## Cadre

- Code et discussions en français ou en anglais (préférence pour le français côté commentaires Ansible-friendly).
- Le projet vise à rester **un plugin d'inventaire mince** : pas de logique d'orchestration, pas de wrapper d'API au-delà de `ReadVms`.
- Toute évolution doit rester compatible avec `ansible-core ≥ 2.16`.

## Mise en place du dev

```bash
git clone https://github.com/outscale-srt20/osc-ansible-inventory
cd osc-ansible-inventory
python -m venv .venv && source .venv/bin/activate
pip install --require-hashes -r requirements-ci.txt   # ou requirements.txt pour usage simple
pip install pre-commit
pre-commit install --install-hooks
```

`pre-commit install` configure les hooks Git (`pre-commit` + `commit-msg`) ; ils s'exécutent automatiquement à chaque `git commit`. Pour lancer manuellement la batterie complète :

```bash
pre-commit run --all-files
```

Un fichier `~/.osc/config.json` avec un profil valide est nécessaire pour exécuter les tests d'intégration.

## Avant d'ouvrir une PR

1. **Lint** (couvert par pre-commit, mais reproductible à la main) :

   ```bash
   ruff check inventory_plugins/
   yamllint .
   ansible-lint examples/ playbooks/
   ```

2. **Compilation Python** :

   ```bash
   python -m py_compile inventory_plugins/osc_vm.py
   ```

3. **Tests d'intégration** (si vous avez un compte OUTSCALE de dev) :

   ```bash
   bash tests/run-tests.sh
   ```

4. Mettez à jour le `CHANGELOG.md` (section *Unreleased*) si la PR change un comportement utilisateur.
5. Vérifiez que la documentation OAPI cible est référencée pour tout nouveau filtre/hostvar.

## Conventions de commit

Format inspiré de [Conventional Commits](https://www.conventionalcommits.org) :

```text
<type>: <résumé court à l'impératif>

[corps optionnel — pourquoi, pas quoi]
```

Types courants : `feat`, `fix`, `docs`, `refactor`, `test`, `ci`, `chore`.

## Sécurité

Ne soumettez **jamais** de credentials OUTSCALE, d'`access_key`, ni de fichier de cache (`.osc_vm_cache/`). Le `.gitignore` couvre déjà ces cas — vérifiez avec `git status` avant `git add`.

Pour signaler une vulnérabilité, voir [SECURITY.md](SECURITY.md).
