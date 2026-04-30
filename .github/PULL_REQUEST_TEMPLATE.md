<!-- Merci de votre PR ! Remplissez les sections ci-dessous pour faciliter la revue. -->

## Résumé

<!-- Une à trois phrases : pourquoi cette PR existe. -->

## Type de changement

- [ ] Correction de bug
- [ ] Nouvelle fonctionnalité
- [ ] Refactor
- [ ] Documentation
- [ ] CI / tooling
- [ ] Autre :

## Vérifications

- [ ] `ruff check inventory_plugins/` passe.
- [ ] `yamllint .` passe.
- [ ] `ansible-lint examples/ playbooks/` passe.
- [ ] `python -m py_compile inventory_plugins/osc_vm.py` passe.
- [ ] J'ai mis à jour le `CHANGELOG.md` (section *Unreleased*) si pertinent.
- [ ] Je n'ai pas commit de credentials ni de cache (`.osc_vm_cache/`).

## Notes pour la revue

<!-- Points sensibles, choix à arbitrer, dépendances OAPI à valider. -->
