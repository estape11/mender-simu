# Runbook · Demo Drone Dominance

Flota de drones consumibles (FPV-class) del Drone Dominance Program
gestionada como Systems con Mender Orchestrator: 12 drones de dos mission
areas, un vendor, baseline conocida por lote y un fix del vendor que solo
toca dos de los nueve tipos de componente. Animación con la historia
completa: `docs/demo-drone-dominance-animation.html` (abrir con doble
clic; `?mission=cqb`, `?demo=c3`, teclas `1`-`5`, `f`, `espacio`).
Config lista: `config/config.dd-demo.yaml`. El flujo de API es el mismo
que el de la demo ATEC (`docs/demo-atec.md`, en especial §7 *Gotchas*).

## 0. Qué muestra

| Capítulo de la animación | En el simulador |
|---|---|
| 1 · A program at scale: lotes con baseline conocida | 12 Systems con `vendor`, `lot`, `mission_area` y `artifact_name` = manifest instalado (`alpha-ds-v2.3` / `alpha-cqb-v2.3`) |
| 2 · Anatomy of a consumable drone | autonomy compute (host del Orchestrator) + flight-controller, esc ×4, gnss-ins, c2-link, video-link, target-recognition, battery-mgmt, payload-interface |
| 3 · Gauntlet finding → fix in 48 h | `alpha-ds-v2.4` cambia solo `gnss-ins` y `c2-link`; el resto queda en v2.3 y el Orchestrator lo salta (`already at …, skipping`) |
| 4 · Rollout by lot | deployment al grupo dinámico; `A-0421` no commitea el `c2-link`, rollback coordinado a v2.3, `mission-ready` en el manifest anterior |
| 5 · Audit & supply chain | log por device del deployment con el componente culpable y las líneas `Rollback:` |

Vendors, lotes y versiones son ilustrativos. Los nombres de manifest llevan
el vendor (`alpha-ds`) porque cada vendor entrega su firmware; el
`system_type` lleva la mission area (`dd-deep-strike`, `dd-cqb`) para los
grupos dinámicos.

## 1. Requisitos y config local

Tenant Enterprise con Orchestrator y cupo de system devices libre
(`max_system_devices` ≥ 12 + los ya aceptados). Sin PAT: los devices se
aceptan en la UI y todo lo demás va con el JWT de `mender-cli`.

```bash
mender-cli login --server https://hosted.mender.io --username <usuario>
TOKEN=$(cat ~/.cache/mender/authtoken)
URL=https://hosted.mender.io
cp config/config.dd-demo.yaml config/config.dd-demo.local.yaml   # gitignoreado
```

Rellenar `server.tenant_token` en el `.local.yaml`. `fault_injection` ya
está: `A-0421` falla el commit de `c2-link` con `alpha-ds-v2.4`, una vez.

## 2. Material: baseline v2.3 y fix v2.4

```bash
VERSIONS="v2.3 v2.4" FIX_SCOPE="gnss-ins c2-link" \
  ./scripts/create-orchestrator-material.sh dd artifacts/dd
# -> 4 manifests (alpha-ds / alpha-cqb × v2.3 / v2.4) + 11 artifacts de
#    componentes: 9 en v2.3 y solo nav-fw-v2.4 y link-fw-v2.4
VERSIONS="v2.3 v2.4" FIX_SCOPE="gnss-ins c2-link" TOKEN="$TOKEN" \
  ./scripts/create-orchestrator-material.sh dd artifacts/dd            # sube
```

`FIX_SCOPE` hace que las versiones posteriores a la primera solo toquen
los tipos listados; en el manifest `alpha-ds-v2.4` los otros siete
`component_types` siguen apuntando a `*-v2.3`. Verificar en la UI:
Releases → `alpha-ds-v2.4` muestra `nav-fw-v2.4`, `link-fw-v2.4` y el
resto en v2.3.

## 3. Flota y grupos

```bash
venv/bin/python -m mender_simulator -c config/config.dd-demo.local.yaml &
grep -c "Created device" dd-demo_$(date +%F).log     # 12
```

UI → Devices → **Pending** → seleccionar todo → *Accept*. En el siguiente
poll cada dron aparece con el tab **System** poblado (12 componentes).

Grupos dinámicos: uno por mission area (`system_type`) y, como en la
animación, uno por vendor + mission area:

```bash
for g in dd-deep-strike dd-cqb; do
  curl -s -D - -o /dev/null -X POST "$URL/api/management/v2/inventory/filters" \
    -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
    -d "{\"name\":\"$g\",\"terms\":[{\"scope\":\"inventory\",\"attribute\":\"system_type\",\"type\":\"\$eq\",\"value\":\"$g\"}]}" \
    | grep -i '^location'      # .../filters/<filter_id>
done
curl -s -D - -o /dev/null -X POST "$URL/api/management/v2/inventory/filters" \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"name":"alpha-A","terms":[{"scope":"inventory","attribute":"vendor","type":"$eq","value":"alpha"},{"scope":"inventory","attribute":"mission_area","type":"$eq","value":"A"}]}' \
  | grep -i '^location'
```

## 4. Guion: range test → rollout por lote → redeploy

```bash
D417=$(curl -s -X POST "$URL/api/management/v2/inventory/filters/search" \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"filters":[{"scope":"identity","attribute":"tail_number","type":"$eq","value":"A-0417"}]}' \
  | python3 -c 'import sys,json; print(json.load(sys.stdin)[0]["id"])')

# Range test: el fix a un solo dron (API v1 + lista de devices)
curl -s -D - -o /dev/null -X POST "$URL/api/management/v1/deployments/deployments" \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d "{\"name\":\"alpha-ds-v2.4 → A-0417 (range test)\",\"artifact_name\":\"alpha-ds-v2.4\",\"devices\":[\"$D417\"]}" | grep -i '^location'

# Rollout por lote: al grupo dinámico (API v2 + filter_id)
curl -s -D - -o /dev/null -X POST "$URL/api/management/v2/deployments/deployments" \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"name":"alpha-ds-v2.4 → alpha-A (lot 07)","artifact_name":"alpha-ds-v2.4","filter_id":"<FILTER_ID>"}' | grep -i '^location'

# Redeploy al dron que hizo rollback (presupuesto de fallo gastado)
```

Resultado esperado:

| Deployment | Por device | Después |
|---|---|---|
| `alpha-ds-v2.4` → `A-0417` | `success` | tab System: `NAV-0417` en `nav-fw-v2.4`, `RL-0417` en `link-fw-v2.4`, los otros 10 en v2.3; log con siete líneas `already at …, skipping` |
| `alpha-ds-v2.4` → grupo | 4 `success` · `A-0417` `already-installed` · `A-0421` `failure` | `A-0421`: `artifact_name: alpha-ds-v2.3`, `mission_status: mission-ready`, log `component RL-0421 (c2-link) did not commit link-fw-v2.4` + `Rollback: component NAV-0421 restored to nav-fw-v2.3` |
| `alpha-ds-v2.4` → `A-0421` | `success` | los 6 de Mission Area A en v2.4 |

Los 6 drones CQB no reciben nada. `kill -USR1 <pid>` fuerza un poll
inmediato; los deployments a grupo dinámico quedan `inprogress` (mirar
estados por device, ver `docs/demo-atec.md` §7).

## 5. Reset

Deployment `alpha-ds-v2.3` al grupo (vuelve los componentes a v2.3) y
reiniciar el simulador (rearma `times`). Reset completo: decomisionar los
12 devices, borrar `dd-demo.db` y volver a §3.
