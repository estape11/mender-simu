# Runbook · Demo NAVAIR

Cómo se usa Mender en **sistemas desarrollados internamente** y en
**aeronaves en servicio**, con el mismo tenant y el mismo simulador:

- **Aeronaves como Systems** (Mender Orchestrator): CMV-22B (tiltrotor COD),
  MH-60R (helicóptero) y MQ-25A (UAS embarcado). El computador de misión es
  el host del Orchestrator (rootfs A/B, se actualiza último); los LRUs
  (datalink, radio, FCC, displays, radar, sónar, SATCOM…) se actualizan en
  orden sobre MIL-STD-1553, ARINC-429 y Ethernet. Un release = un manifest
  por plataforma (`cmv22-v26.2`), como un ciclo de OFP.
- **Sistemas internos como devices estándar**: 40 nodos de laboratorio y
  bancos de integración (`sil-node-x86`) con rootfs A/B, agrupados por
  site, laboratorio y programa bajo prueba.

Config lista: `config/config.navair-demo.yaml`. Perfiles de código
`naval_aircraft` (compartido por las tres plataformas vía `profile:`) y
`navair_lab`. El flujo de API es el mismo que el de las demos anteriores
(`docs/demo-drone-dominance.md`, `docs/demo-atec.md` §7 *Gotchas*).

Plataformas, escuadrones, versiones y nombres de LRU son ilustrativos
(nombres genéricos, nada específico de la aviónica real). Fuera de
alcance: buques y submarinos (NAVSEA) y aviónica de cazas.

## 0. Qué muestra

| Momento | En el simulador |
|---|---|
| Flota mixta | 24 Systems (`platform`, `squadron`, `home_station`, `avionics_block`, `artifact_name` = manifest instalado) + 40 nodos de lab (`site`, `lab`, `program`, `bench_role`, `artifact_name` = `sil-node-x86-v1.0.0`) |
| Anatomía de una aeronave | CMV-22B: datalink-terminal (Ethernet) → comm-nav-radio (ARINC-429) → flight-control-computer y cockpit-display-unit (1553) → HUMS (Ethernet) → mission-computer (host, último) |
| Un manifest por plataforma | `cmv22-v26.2` cambia los 6 tipos; `mh60r-v26.2` y `mq25-v26.2` igual. El `datalink-terminal` comparte artifact (`dlt-fw-v26.2`) entre las tres plataformas |
| Rollout por escuadrón | deployment al grupo dinámico `squadron = VRM-30`; BuNo **169804** no commitea la cockpit display unit: `CDU-804: post-load BIT failed on MIL-STD-1553 bus`, rollback de FCC, radio y datalink a v26.1, `mission-ready` en el manifest anterior; redeploy → success |
| Sistemas internos | rootfs `sil-node-x86-v1.1.0` a los nodos de un site (grupo dinámico `site = NAS Patuxent River`) y luego al resto; mismo flujo de deployment que las aeronaves, sin Orchestrator |
| Registro | log por device del deployment con el LRU culpable y las líneas `Rollback:`; grupos dinámicos como evidencia de qué baseline tiene cada site / escuadrón |

## 1. Requisitos y config local

Tenant Enterprise con Orchestrator, `max_system_devices` ≥ 24 y cupo de
devices ≥ 64. Sin PAT: los devices se aceptan por API con el JWT de
`mender-cli` (o en la UI).

```bash
mender-cli login --server https://hosted.mender.io --username <usuario>
TOKEN=$(cat ~/.cache/mender/authtoken)
URL=https://hosted.mender.io
cp config/config.navair-demo.yaml config/config.navair-demo.local.yaml   # gitignoreado
```

Rellenar `server.tenant_token` en el `.local.yaml`. `fault_injection` ya
está: `169804` (CMV-22B) falla el commit de `cockpit-display-unit` con
`cmv22-v26.2`, una vez.

## 2. Material

```bash
# Aeronaves: 3 plataformas x (v26.1 + v26.2) = 6 manifests + artifacts de LRU
VERSIONS="v26.1 v26.2" TOKEN="$TOKEN" \
  ./scripts/create-orchestrator-material.sh navair artifacts/navair
# Nodos de lab: rootfs sil-node-x86-v1.0.0 .. v2.0.0
./scripts/create-demo-artifacts.sh navair_lab artifacts/navair
mender-cli artifacts upload artifacts/navair/sil-node-x86-v1.1.0.mender
```

El `datalink-terminal` aparece una sola vez en el tenant (`dlt-fw-v26.1`
/ `v26.2`); la segunda y tercera subida responden 409, que el script
tolera. Para reemplazar un manifest ya subido: `DELETE
$URL/api/management/v1/deployments/manifests?name=<nombre>` (borrarlo por
`/artifacts/{id}` lo deja listado).

## 3. Flota y grupos

```bash
python -m mender_simulator -c config/config.navair-demo.local.yaml
```

Aceptar los 64 pendientes (UI → Devices → Pending, o por API:
`GET /api/management/v2/devauth/devices?status=pending` y `PUT
.../devices/{id}/auth/{aid}/status {"status":"accepted"}`). Identidades:
`buno` (169801–808 CMV-22B, 168601–610 MH-60R, 170401–406 MQ-25A) y
`asset_tag` (NAWCAD-00001–00040).

Grupos dinámicos (`POST /api/management/v2/inventory/filters`):

| Grupo | Término |
|---|---|
| `cmv-22b` / `mh-60r` / `mq-25a` | `system_type $eq <plataforma>` |
| `sqn-vrm-30` | `squadron $eq VRM-30` (el escuadrón del rollout; 169804 tiene que estar: ver *Gotchas*) |
| `lab-pax-river` | `site $eq NAS Patuxent River` |
| `lab-program-cmv22` | `program $eq CMV-22B` |

## 4. Guion

1. **Flota** (Devices): filtrar por `platform`, `squadron`, `site`. Las
   aeronaves muestran `mission-ready`, el manifest instalado en *Current
   software* no: ahí va el rootfs del computador de misión (`mc-os-v26.1`).
2. **Anatomía** (Device → Components): LRUs con `bus`, `bit_status`,
   `serial_number`; el `mission-computer` marcado como system component.
3. **Release** (Releases): `cmv22-v26.2` con sus 6 `component_types` y el
   `order`.
4. **Rollout por escuadrón**: deployment `cmv22-v26.2` al grupo `sqn-vrm-30`.
   Todos success menos 169804 (failure): log con `CDU-804: post-load BIT
   failed on MIL-STD-1553 bus` y las líneas `Rollback:` de FCC, radio y
   datalink. El device sigue `mission-ready` en `cmv22-v26.1`.
5. **Redeploy** a 169804 → success; luego el resto de la plataforma.
6. **Sistemas internos**: deployment `sil-node-x86-v1.1.0` al grupo
   `lab-pax-river`; después `lab-program-cmv22`. Mismo flujo, sin manifests.
7. **Registro**: Deployments → cada deployment con su resultado por device.

Guiones de narración de las tres animaciones (inglés, con traducción y
glosario de la jerga): `docs/animations/navair-scripts.md`.

## 5. Gotchas

- **`device_type` de los systems = `system_type`** (`cmv-22b`, `mh-60r`,
  `mq-25a`). La UI filtra las releases compatibles por el `device_type`
  de inventario de los devices del grupo; los manifests son compatibles
  con el system type, así que con un `device_type` "de hardware" la lista
  de releases de un CMV-22B sale vacía. El nombre del hardware va en
  `host_hardware`.
- `squadron`, `home_station`, `avionics_block`, `site`, `lab` y `program`
  se asignan **al azar** al crear la flota. Antes de la demo, comprobar en
  qué escuadrón cayó 169804 y usar ese grupo para el rollout (o cambiar
  `fault_injection.device_id` a un BuNo del grupo elegido y reiniciar).
- `fault_injection.device_id` acepta el BuNo (`169804`) porque es un valor
  de identidad; `times: 1` se resetea al reiniciar el simulador.
- Los systems van por **PUT** de inventario; 24 a la vez pueden dar 429
  (el cliente reintenta con backoff, #61).
- Las aeronaves y los nodos de lab comparten tenant pero no artifacts: los
  rootfs `sil-node-x86-*` solo son compatibles con `sil-node-x86`, y los
  manifests exigen `system_types_compatible`.
