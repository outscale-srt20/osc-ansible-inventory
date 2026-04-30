#!/usr/bin/env bash
# Test harness pour le plugin osc_vm.
# Exécute chaque exemple et vérifie que la sortie est un JSON valide
# avec au moins une VM (le compte default a 6 VMs Talos en running).
set -euo pipefail

cd "$(dirname "$0")/.."

# Charger les vars d'env (équivalent à direnv).
if [ -f ./.envrc ]; then
  # shellcheck disable=SC1091
  source ./.envrc
fi

EXAMPLES=(
  "examples/01-basic.osc_vm.yml"
  "examples/02-filters.osc_vm.yml"
  "examples/03-keyed-groups.osc_vm.yml"
  "examples/04-full-featured.osc_vm.yml"
)

for inv in "${EXAMPLES[@]}"; do
  echo "=== Test : $inv ==="
  if ! ansible-inventory -i "$inv" --list --output /tmp/osc-inv.json; then
    echo "❌ ÉCHEC : $inv"
    exit 1
  fi

  count=$(python3 -c "
import json, sys
with open('/tmp/osc-inv.json') as f:
    data = json.load(f)
hosts = data.get('_meta', {}).get('hostvars', {})
print(len(hosts))
")
  echo "→ $count hôtes découverts"

  if [ "$count" -lt 1 ]; then
    echo "⚠ Aucune VM remontée par l'inventaire (attendu ≥ 1)"
    exit 1
  fi
  echo
done

echo "✅ Tous les tests passent"
