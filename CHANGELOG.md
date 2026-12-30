# Changelog

Todos los cambios notables al Mender Fleet Simulator se documentan en este archivo.

El formato sigue [Keep a Changelog 1.1.0](https://keepachangelog.com/es-ES/1.1.0/)
y el proyecto adhiere a [Semantic Versioning 2.0.0](https://semver.org/lang/es/).
La fuente de verdad de la versión es el archivo `VERSION` en la raíz.

## [Unreleased]

### Added

- Animaciones generadas de la demo NAVAIR (#71), una por plataforma:
  `docs/animations/navair-cmv22.yaml` (8 CMV-22B, icono tiltrotor, grupo
  `squadron = VRM-30`, fallo de `CDU-804` con BIT en el bus 1553, 76 s),
  `navair-mh60r.yaml` (10 MH-60R, icono nuevo `helicopter`, grupo
  `HSM-71`, `ESM-604`, 80 s) y `navair-mq25.yaml` (6 MQ-25A, icono nuevo
  `uas`, grupo `VUQ-1`, `ARS-402`, 76 s). `fault_injection` del config de
  la demo con los tres fallos (uno por plataforma). Guiones de narración de
  las tres, con traducción y glosario de la jerga de aviación naval:
  `docs/animations/navair-scripts.md`. Fixes del motor que salieron
  con este perfil: las dos últimas líneas del log del registro se recortan
  para no pisar el sello (`maintenance record` es más largo que
  `mission log`) y la línea de estado de las tarjetas de flota dice
  `N components · baseline on record` (el nombre del host la hacía chocar
  con el icono); LEO y Drone Dominance regenerados.
  Pruebas: `pytest` (242 passed), `black --check src/ tests/`,
  `flake8 src/ tests/`, `node scripts/animation-check.js` sobre los cinco
  HTML (0 solapes, 0 errores), frames de los capítulos 1, 3 y 5 revisados
  a ojo.
  Hallazgos: el generador funciona con un tercer perfil sin tocar
  `scene.py` (atributo de grupo `squadron` resuelto desde `squadrons`, el
  BuNo como id porque es el primer valor de identidad distinto de `mac`).

### Added

- Demo NAVAIR (#71): aeronaves en servicio como Systems del Orchestrator
  y sistemas internos como devices estándar, en un mismo tenant. Perfil
  `naval_aircraft` compartido por `cmv22` (CMV-22B), `mh60r` (MH-60R) y
  `mq25` (MQ-25A): identidad por Bureau Number (`buno`), atributos
  `platform` / `squadron` / `home_station` / `avionics_block` para grupos
  dinámicos, computador de misión como host (se actualiza último), LRUs
  sobre MIL-STD-1553 / ARINC-429 / Ethernet con `bit_status`, y log de
  fallo que nombra el LRU y el bus (`CDU-804: post-load BIT failed on
  MIL-STD-1553 bus`). Perfil `navair_lab`: nodos de laboratorio / bancos
  de integración (`sil-node-x86`, `asset_tag`, `site` / `lab` / `program`
  / `bench_role`). Material: `create-orchestrator-material.sh navair`
  (`cmv22` / `mh60r` / `mq25`, el `datalink-terminal` es común) y
  `create-demo-artifacts.sh navair_lab`. Config
  `config/config.navair-demo.yaml` (8 + 10 + 6 aeronaves, 40 nodos,
  `169804` falla la cockpit display unit con `cmv22-v26.2`), industrias
  deshabilitadas en `config/config.yaml`, runbook `docs/demo-navair.md`.
  Pruebas: `pytest` (240 passed; `tests/test_navair_fleet.py` cubre
  identidades, componentes, inventario, telemetría, razón de fallo, el
  update datalink→MC con rollback del CDU y la coherencia config ↔
  material script), `black --check src/ tests/`, `flake8 src/ tests/`,
  `shellcheck scripts/*.sh`, `VERSIONS="v26.1 v26.2"
  ./scripts/create-orchestrator-material.sh navair <dir>` (6 manifests,
  42 archivos).
  Hallazgos: el `device_type` de inventario de un system tiene que ser el
  `system_type`: la UI filtra las releases compatibles por `device_type`
  y con un nombre de hardware la lista de un CMV-22B salía vacía (el
  hardware va en `host_hardware`). Tres plataformas que comparten un tipo de componente
  (`datalink-terminal`) generan el mismo artifact tres veces; la subida
  responde 409 en la segunda y tercera y el script lo tolera, pero el
  manifest de cada plataforma apunta al mismo `dlt-fw-vN`, que es lo que
  se quiere contar. NAVAIR no lleva buques ni submarinos (NAVSEA): fuera
  de alcance.

### Fixed

- Animaciones generadas: la etiqueta `order N` de la tarjeta del host
  tapaba el estado `updated` al final del capítulo 3; ahora va arriba a
  la derecha, como en las tarjetas de componentes (#69). Se agrega
  `scripts/animation-video.js` (Playwright + ffmpeg) para exportar una
  animación a MP4, documentado en `docs/animation-generator.md`; HTML de
  LEO y Drone Dominance regenerados.
  Pruebas: `pytest` (226 passed), `black --check src/ tests/`,
  `flake8 src/ tests/`, `shellcheck scripts/*.sh`,
  `node scripts/animation-check.js` sobre los dos HTML (0 solapes, 0
  errores) y frame de LEO en t=45 s revisado a ojo;
  `node scripts/animation-video.js docs/animations/leo-constellation.html
  ~/Downloads/leo-constellation.mp4` → 80 s, 1920×1080, 30 fps.
  Hallazgos: el chequeo de 3 frames por capítulo no ve estados que solo
  existen al final de una animación de tarjeta; el frame del video lo
  destapó.

### Changed

- Demo LEO: el OBC (`obc-host`, system component) reporta `os-v1` /
  `os-v2` en vez de `buildroot-os-vN` (#66), que es lo que la UI muestra
  como *Current software* (`rootfs-image.version`); el toolchain queda en
  `os_build` (`buildroot-2026.02`) y `kernel_version` (`6.6.0-buildroot`);
  `device_type` pasa a nombrar el hardware (`obc-leo-bus-v2`, como
  `fpv-10in-ds` en los drones). `initial_version` en `config/config.yaml` y
  `config/config.leo-demo.yaml`, triplete `obc-host:os:50` en
  `create-orchestrator-material.sh`, tests y animación
  `docs/animations/leo-constellation.html` regenerada.
  Pruebas: `pytest` (226 passed), `black --check src/ tests/`,
  `flake8 src/ tests/`, `shellcheck scripts/*.sh`; en el tenant `nt_leo`:
  material re-subido (`VERSIONS="v1 v2" TOKEN=<JWT>
  ./scripts/create-orchestrator-material.sh leo-bus-v2`), 12 satélites
  reportan `rootfs-image.version = os-v1` y manifest `leo-bus-v2-v1`.
  Hallazgos: borrar un manifest por `DELETE /deployments/artifacts/{id}`
  devuelve 204 pero el manifest **sigue listado** en
  `GET /deployments/manifests` (y el POST del nuevo da 409 "software with
  same name already exists"); hay que usar
  `DELETE /deployments/manifests?name=<nombre>` (204);
  `DELETE /manifests/{id}` responde 405. Nota agregada al script.

- `mission_status` de los systems ya no tiene el estado `grounded` (#57):
  tras un rollback el system vuelve a `mission-ready` en el manifest
  anterior, como un device real con Orchestrator; el resultado del update
  (failure + log con el componente) queda en el deployment. Un
  `mission_status: grounded` persistido por versiones anteriores se ignora.
  Runbook, plan, guiones y `CLAUDE.md` alineados.

- Animación ATEC (`demo-atec-animation-v3.html`): al terminar el capítulo o
  la historia se detiene en el último frame en vez de repetir en bucle
  (presentación en vivo) con botón **Next chapter** que sigue al siguiente;
  hélices y ruedas giran solo en `mission-ready` (quietas durante el update
  y en `grounded`) y no se congelan al pausar; tras el rollback el dron
  vuelve a operar en v1 (`mission-ready · rolled back`, payload "kept v1");
  columna CURRENT en la tarjeta del manifest (versión instalada por
  `component_type`, junto a TARGET y ORDER); `?loop` conserva el modo
  kiosco; docs del reproductor con
  `?demo=c1&t=0` para abrir pausada (#56).

### Added

- Generador de animaciones `mender-simulator animate` (#65): produce la
  animación de demo (HTML autocontenido, 5 capítulos: flota → anatomía →
  un manifest → rollout por grupo → registro) a partir de la **misma config
  del simulador** más un YAML corto de escenario (`docs/animations/*.yaml`):
  ids y componentes salen de `IndustryProfile`, el `order` del material
  script, el fallo de `fault_injection` con las mismas líneas de log que
  sube el simulador (incluida `component_failure_reason`). Motor compartido
  (`engine.js`: tema, iconos tiltrotor / satélite / genérico, player) e
  historia genérica (`story.js`) extraídos de las animaciones hechas a
  mano. Primeras animaciones generadas: constelación LEO
  (`docs/animations/leo-constellation.html`) y Drone Dominance Deep Strike
  (`drone-dominance.html`). Comprobación visual con Playwright en
  `scripts/animation-check.js`; guía en `docs/animation-generator.md`.
  Pruebas: `pytest tests/test_animate.py` (15), suite completa (226);
  `node scripts/animation-check.js docs/animations/<x>.html /tmp/shots`
  (0 solapes, 0 errores en las dos). Hallazgos: el grupo dinámico se forma
  con un atributo que el simulador asigna al azar (`hw_revisions`), así que
  el generador lo reparte de forma determinista y fuerza al canary y al
  device del fallo dentro del grupo; los tiempos de los capítulos dependen
  del número de componentes que cambian (LEO 80 s, DD 65 s), y un test
  falla si los HTML commiteados no se regeneran con el código actual.

- Constelación LEO como Systems (#60): perfil `aerospace_system`
  (industria `leo_satellite`, `system_type: leo-bus-v2`, identidad
  `spacecraft_id` `SAT-LEO-001`..) con siete subsistemas y sus buses de
  aviónica: S-Band (uart), EPS / ADCS / propulsión (can), star tracker y
  payload X-Band SDR (spw) y OBC en Buildroot como system component que se
  actualiza **último** (orden radio → EPS → ADCS → … → OBC en
  `create-orchestrator-material.sh leo-bus-v2`). Inventario para flota
  heterogénea (`hw_revision`, `orbit_plane`, `gateway_node`, `os_build`,
  `comms_mode: gateway-proxy`) y atributos non-realtime por subsistema;
  `bandwidth_kbps: 64`. Nuevo hook `IndustryProfile.component_failure_reason`:
  el log del deployment de un fallo nombra el subsistema y el bus
  (`ADCS-004: checksum mismatch on CAN bus`); los demás perfiles no cambian.
  Bloque deshabilitado en `config/config.yaml` y demo lista en
  `config/config.leo-demo.yaml` (12 satélites, `SAT-LEO-004` falla el ADCS).

- Demo Drone Dominance (#59): industrias `dd_deep_strike` / `dd_cqb`
  (Mission Area A Deep Strike / B CQB) sobre el perfil `uas_system`, con
  `id_token_prefix` para poner la mission area en el tail number
  (`A-0417`, `B-0088`); cada dron es un System de autonomy compute +
  flight-controller, esc ×4, gnss-ins, c2-link, video-link,
  target-recognition, battery-mgmt y payload-interface, con `vendor`,
  `lot` y `mission_area` en inventario para grupos por lote. Config
  `config/config.dd-demo.yaml` (12 drones, `A-0421` hace rollback del
  `c2-link` con `alpha-ds-v2.4`). `create-orchestrator-material.sh`:
  perfiles `alpha-ds` / `alpha-cqb` (`dd` genera ambos) y `FIX_SCOPE` para
  que las versiones posteriores a la primera solo toquen los tipos listados
  (manifest `alpha-ds-v2.4` con nav y link en v2.4 y el resto en v2.3: el
  simulador salta los componentes ya en target, como el Orchestrator).
  Runbook `docs/demo-drone-dominance.md` y animación
  `docs/demo-drone-dominance-animation.html` (reproductor de la v3 de ATEC,
  5 capítulos, selector Deep Strike / CQB, dron con silueta de tiltrotor).

- Flota de la demo ATEC como System devices (#55): campo `profile:` para
  que varias industrias compartan un perfil de código; perfiles
  `uas_system` (3 tipos de dron: LIDAR / RADAR / EO-IR, mission computer
  como system component, ESCs, GNSS/INS, datalink, BMS, sistema cinético)
  y `ugv_system` (2 tipos de UGV con kit de autonomía modular:
  compute, stack, drive-by-wire, lidar, radar 4D, EO/IR, comms, mesh, C2,
  lanzador); `site_token_width` y placeholder `{tail}`;
  `simulator.fault_injection` para fallos deterministas por device +
  componente (+ manifest, presupuesto `times`); atributo `mission_status`
  (`mission-ready` / `updating` / `grounded`) con push de inventario al
  iniciar el deployment; `create-orchestrator-material.sh` con perfiles
  `uas-*`/`ugv-*`, target `atec` y `VERSIONS` configurable;
  `config/config.atec-demo.yaml` (26 systems + 2 GCS, guion
  Test-Fix-Test); 25 tests nuevos. Animaciones de la demo en `docs/`
  (`demo-atec-animation-v3.html`: reproductor interactivo estilo video con
  tema y logo oficiales de Mender, variantes de dron y UGV; v1 consola, v2
  esquema) con guion en inglés (`demo-atec-animation-script.md`) y
  español (`demo-atec-animation-guion.md`); `ugv-light` alineado con la
  spec pública del Lancer de Forterra. Runbook `docs/demo-atec.md` (flujo
  validado contra Hosted Mender sin PAT: JWT de `mender-cli`, grupos
  dinámicos, deployments v2 con `filter_id`, reset entre ensayos, gotchas
  de la API) y guion de presentación de 5 minutos que alterna animación y
  UI (`docs/demo-atec-presentacion-5min.md`).

- Plan de nuevas simulaciones Orchestrator para la demo ATEC del 3-dic-2026
  (`docs/demo-atec-plan.md`): flota de 3 tipos de dron (LIDAR / RADAR /
  EO-IR + sistema cinético) y 2 tipos de UGV con kit de autonomía tipo
  Forterra, mapa capacidad → acción de demo, gaps del código actual
  (`profile:` compartido, fault injection determinista, `mission_status`,
  material con versiones configurables) y fases F1-F4 (#54).

### Fixed

- Reintento con backoff ante **HTTP 429** en el envío de inventario (#61):
  `InventoryClient` reintenta el PUT (y el PATCH) hasta 3 veces con
  backoff exponencial corto (0,3 / 0,6 / 1,2 s ±50 % de jitter), honrando
  `Retry-After` si el server lo mandara, antes de devolver `False` y caer
  al PATCH de respaldo; el 429 se loguea en WARNING con el intento, no en
  ERROR. Además la espera entre polls lleva ±10 % de jitter
  (`POLL_JITTER`) para que los devices aceptados juntos no queden en
  lockstep. Pruebas:
  `pytest tests/test_client.py -k "429 or retry_delay"`,
  `pytest tests/test_orchestrator.py -k next_poll_delay`, suite completa
  (209). Hallazgos: en hosted, 12 systems mandando el PUT a la vez
  recibían 11 × 429 (6 → 5 en Drone Dominance); los mismos 12 PUT
  secuenciales sin pausa pasan todos, así que el límite es de
  **concurrencia** por tenant, no de tasa. La respuesta 429 trae body
  vacío y solo `Date`, `Content-Length: 0`, `Connection` y
  `X-Men-Requestid`: sin `Retry-After` ni `RateLimit-*`, por eso el
  backoff es propio.

- Los systems reportan `rootfs-image.version` (#63): la columna **Current
  software** de la UI muestra solo ese atributo (sin fallback a
  `artifact_name`) y el simulador lo eliminaba para el tier System, así que
  en un tenant con solo systems la columna salía vacía. Ahora
  `_inventory_extras` lo reporta con la versión del componente
  `system_component` (el rootfs del host, como un device real: `ac-os-v2.3`
  en los drones, `buildroot-os-v1` en la constelación), tomado de
  `components_data` para que siga a updates y rollbacks; el manifest sigue
  en `artifact_name` y `data-partition.mender-orchestrator-manifest.version`.
  El inventario estático no lo lleva (no conoce los componentes). Pruebas:
  `pytest tests/test_orchestrator.py -k "rootfs_version or updates_components"`,
  `pytest tests/test_dd_fleet.py tests/test_leo_fleet.py`, suite completa.
  Hallazgos: `BaseDevices.tsx` en mender-server define Current software
  como `attributes['rootfs-image.version'] || '-'`; Current artifact (que sí
  mostraba el manifest) es una columna opcional.

- `success_rate` en el tier System se aplica **por deployment**, no por
  componente (#58): antes la probabilidad real de éxito era
  `success_rate ** N` (con 11 componentes, `0.5` daba 0,05 % y `0.9` un
  31 %), así que cualquier valor < 1 convertía la flota en una demo frágil.
  Ahora hay una tirada por deployment, como en los devices estándar, y si
  falla el componente que no commitea se elige al azar entre los pendientes
  (el rollback sigue mostrando de 0 a N-1 componentes restaurados).
  `fault_injection` no cambia. Docs (`README`, `CLAUDE.md`,
  `orchestrator-simulation.md`) alineados.

- CI: job de tests fijado a `ubuntu-22.04` — `ubuntu-latest` (26.04) dejó
  de proveer Python 3.9, rompiendo el gate `test (3.9)` en todos los PRs.

- Robustez post-auditoría del tier System (#50): el reescalado de flota ya
  no reutiliza índices (numera desde el máximo+1) ni depende del orden del
  SELECT (ahora `ORDER BY device_id`); el backfill de componentes usa el
  índice real del `device_id`, no la posición en la lista; un manifest que
  baja pero no parsea reporta FAILURE (antes: SUCCESS con versión
  adelantada); validación rechaza `count > 1` sin `{n}` en `id_format`;
  `simulator_version` se lee de la versión del paquete, no hardcodeada.

### Added

- `CLAUDE.md` actualizado: dos clases de dispositivo (estándar y System),
  CI real (shellcheck/typecheck/audit, cobertura, branch protection), scripts
  de material, gotcha de PRs apilados y patrón de gitignore `*local*`.

- CI/CD endurecido (#36): branch protection en `main` (PR + checks
  requeridos), umbral de cobertura (`fail_under: 55`), cotas superiores en
  `requirements.txt` (un major nuevo de una dependencia no rompe CI sin PR), Dependabot (pip + actions), `pip-audit`
  informativo, shellcheck bloqueante para `scripts/`, smoke del wheel en
  el release y hardening de permisos del token de CI.

- Adopción del estándar de desarrollo CIRO: `VERSION` como fuente de verdad,
  `ROADMAP.md`, workflows de CI (`ci.yml`) y release (`release.yml`), plantillas
  de issues/PR, `CODEOWNERS` y taxonomía de labels (`.github/`) (#7).
- Configuración de herramientas (`pyproject.toml`): `black`, `flake8`, `mypy` y
  cobertura de `pytest`.
- Cobertura de tests de `client/` (auth, deployments, inventory, preauth, base):
  103 tests, 100% del módulo `client` (#14).
- `CLAUDE.md`: punto de entrada para agentes y devs nuevos (setup, comandos,
  convenciones, arquitectura, gotchas) (#23).
- Perfiles `uas_airframe` y `uas_gcs` para el demo de flota UAS: tail numbers
  `UAS-NNNN`, `flight-os`/`gcs-os` en versiones mixtas, atributos de TPM,
  partición A/B, componentes del sistema `uas-mk2`, configuración remota y
  tipo de enlace; incluye guía de screenshots (`docs/demo-uas-screenshots.md`)
  (#28).

- Dispositivos tier **System** (Mender Orchestrator): `tier: system` en la
  config convierte una industria en flota de systems que autentican con
  `tier`, reportan componentes (`mender-orchestrator-manifest.*`) y procesan
  deployments de Manifests con update ordenado por componente, skip de
  componentes en target y rollback coordinado ante fallo. Incluye perfiles
  `system_core` y `grid_site` (monitoreo de líneas de transmisión eléctrica,
  telemetría por componente), columna
  `components_data` con migración, tooling
  (`scripts/create-orchestrator-material.sh` + `mender-orchestrator-manifest-gen`
  vendored) y el diseño verificado en `docs/orchestrator-simulation.md` (#30).
- Documentación alineada con el tier System: sección Orchestrator en
  `README.md`/`README_en.md` (requisitos, config, unidad de deploy,
  updates por componente, material de demo), tablas de perfiles completas
  y gotcha en `CLAUDE.md` (#34).
- Use cases Orchestrator adicionales: `ev_vehicle` (vehículo eléctrico como
  System: VCU + BMS + 2 inversores + ADAS, identidad por VIN) y
  `charging_hub` (hub de carga EV: site controller + 4 charge points +
  gabinete de potencia), con telemetría non-realtime por componente y
  material de demo en el script (#32).

### Changed

- `setup.py` y `__init__.py` leen la versión desde `VERSION` (elimina el drift
  entre `1.2.0` en código y `1.2.2` en el changelog).
- Formato de código normalizado con `black` (line-length 88).

### Fixed

- `config/config.local.yaml` ya no está trackeado y `config/*.local.yaml` se
  agregó a `.gitignore`: es el archivo donde van credenciales reales (tenant
  token, PAT) y estaba commiteado (con placeholder) pese a que `CLAUDE.md` lo
  documenta como gitignoreado (#28).
- **Autenticación por lotes**: todos los dispositivos se autentican en paralelo
  antes de iniciar sus loops, reduciendo el arranque de flotas grandes.
- **Arranque escalonado + timeouts HTTP**: se escalona el inicio de dispositivos
  y se aumentan los timeouts para evitar saturar el servidor con flotas grandes.
- **Paginación en `cleanup-devices.sh`**: maneja flotas grandes sin truncar.
- **Preauth paralelo**: la pre-autorización corre en paralelo y la generación de
  llaves RSA se delega a un thread pool.

## [1.2.2] - 2026-02-24

### Nuevas Funcionalidades

#### SIGUSR1 para Poll Inmediato
- **Funcionalidad**: Enviar `kill -USR1 <pid>` fuerza un ciclo de inventario + verificación de updates
- **Uso**: Útil para testing sin esperar al `poll_interval`
- **Implementación**: Usa `asyncio.Event` para interrumpir el sleep del polling

---

## [1.2.1] - 2026-02-24

### Cambios

#### Inventario sin Telemetría en Tiempo Real
- **Cambio**: Eliminados atributos tipo telemetría (temperatura, voltaje, CPU, etc.)
- **Razón**: Mender NO es un sistema de telemetría en tiempo real
- **Resultado**: Solo atributos de estado del dispositivo que cambian infrecuentemente

#### Logs solo en Fallos
- **Cambio**: No se envían logs en deployments exitosos
- **Razón**: Solo es relevante registrar errores para diagnóstico

---

## [1.2.0] - 2026-02-24

### Correcciones

#### Formato de artifact_name y rootfs-image.version
- **Problema**: "Current software" y "Root filesystem version" se mostraban incorrectamente en Mender UI
- **Solución**: Ambos atributos ahora usan formato `{device_type}-{version}` (ej: `tcu-4g-lte-v1.0.0`)
- El config mantiene `artifact_name: "v1.0.0"` y el código genera el nombre completo

#### success_rate del Config
- **Problema**: El `success_rate` en config.yaml se ignoraba, usaba valores fijos por industria
- **Solución**: Ahora usa el valor del config (`success_rate: 1.0` = 100% éxito)

#### Timestamps RFC3339
- **Problema**: Mender rechazaba logs con error de parsing de timestamp
- **Solución**: Timestamps ahora incluyen `Z` al final (formato RFC3339)

#### Compatibilidad Bash 3.2
- **Problema**: `create-demo-artifacts.sh` fallaba en macOS (bash 3.2)
- **Solución**: Eliminado uso de arrays asociativos (`declare -A`)

### Mejoras

#### Tests para Scripts Bash
- Agregado `tests/test_scripts.py` con 16 tests para los scripts
- Cobertura de `cleanup-devices.sh` y `create-demo-artifacts.sh`

#### Inventario Inmediato Post-Update
- Después de un deployment exitoso, el inventario se envía inmediatamente
- Antes esperaba al siguiente ciclo de polling

---

## [1.1.0] - 2026-02-24

### Mejoras

#### Identity vs Inventory
- **Decisión**: Separar claramente identity (autenticación) de inventory (atributos)
- **Identity** solo contiene: `mac` + identificador único (serial_number, vin, pos_sn)
- **Inventory** contiene: device_type, firmware, y atributos dinámicos
- **Razón**: Sigue las mejores prácticas de Mender

#### Device Types Específicos
- Cambiado de nombres genéricos a específicos sin marcas:
  - `tcu-4g-lte` (Automotive)
  - `bms-controller-hvac` (Smart Buildings)
  - `patient-monitor-icu` (Medical)
  - `plc-gateway-modbus` (Industrial IoT)
  - `pos-terminal-emv` (Retail)

#### Re-autenticación Automática
- **Problema**: Dispositivos descomisionados quedaban en loop de errores 401
- **Solución**: `AuthenticationError` exception que invalida el token
- El dispositivo se re-autentica en el siguiente ciclo de polling

#### Script de Artefactos
- Agregado `scripts/create-demo-artifacts.sh`
- Genera artefactos de prueba por industria
- Versiones: v1.0.0, v1.1.0, v1.2.0, v2.0.0

---

## [1.0.0] - 2024-XX-XX

### Decisiones de Arquitectura

#### 1. Estructura del Proyecto
- **Decisión**: Organización modular con separación clara de responsabilidades
- **Razón**: Facilita testing, mantenimiento y extensibilidad
- **Estructura**:
  - `db/` - Capa de persistencia
  - `client/` - Comunicación con Mender API
  - `simulation/` - Lógica de negocio y perfiles
  - `utils/` - Funciones auxiliares

#### 2. Asyncio vs Threading
- **Decisión**: Usar `asyncio` para concurrencia
- **Razón**: Mejor rendimiento para operaciones I/O-bound (HTTP requests, DB)
- **Beneficio**: Un solo proceso puede manejar cientos de dispositivos

#### 3. SQLite con aiosqlite
- **Decisión**: SQLite para persistencia con wrapper async
- **Razón**:
  - Sin dependencias externas (no requiere servidor de BD)
  - Portable y fácil de respaldar
  - Suficiente para el caso de uso (cientos de dispositivos)
- **Alternativas consideradas**: PostgreSQL (descartado por complejidad)

#### 4. Perfiles de Industria
- **Decisión**: Configuración YAML con perfiles por vertical
- **Razón**: Flexibilidad para agregar nuevas industrias sin cambiar código
- **Implementación**: Clase `IndustryProfile` con generadores específicos

#### 5. Simulación de Bandwidth
- **Decisión**: Tiempo de descarga basado en Content-Length / bandwidth_kbps
- **Razón**: Realismo en la simulación de actualizaciones
- **Fórmula**: `download_time = artifact_size / (bandwidth_kbps * 1024)`

#### 6. Tasa de Éxito Probabilística
- **Decisión**: 80% éxito por defecto, configurable por industria
- **Razón**: Simular escenarios reales con fallos
- **Implementación**: `random.random() < success_rate`

#### 7. Mensajes de Error Realistas
- **Decisión**: Lista de errores típicos en config.yaml
- **Razón**: Logs útiles para testing de alertas y dashboards
- **Ejemplos**: Kernel panic, checksum mismatch, out of memory

### Implementación

#### Módulos Creados

1. **db/models.py**
   - `Device`: Dataclass con serialización JSON
   - `DeploymentStatus`: Seguimiento de actualizaciones

2. **db/database.py**
   - `DatabaseManager`: CRUD async para SQLite
   - Métodos para dispositivos y estados de deployment

3. **client/auth.py**
   - Autenticación con firma RSA
   - Manejo de tokens JWT

4. **client/inventory.py**
   - Actualización de atributos de inventario
   - Formato compatible con Mender API

5. **client/deployments.py**
   - Polling de deployments
   - Actualización de estados
   - Envío de logs

6. **simulation/profiles.py**
   - Generación de identidades por industria
   - Enriquecimiento de inventario
   - Cálculo de tiempos de descarga

7. **simulation/device_simulator.py**
   - Loop principal de cada dispositivo
   - Máquina de estados para actualizaciones
   - Generación de logs realistas

8. **main.py**
   - `FleetOrchestrator`: Coordina todos los dispositivos
   - Manejo de señales (SIGTERM, SIGINT)
   - Inicialización de base de datos

### Tests

- `test_crypto.py`: Generación y verificación de llaves RSA
- `test_config.py`: Carga y validación de configuración
- `test_database.py`: Operaciones CRUD async
- `test_profiles.py`: Generación de identidades e inventario

### Configuración

- **config.yaml**: Configuración principal con:
  - Credenciales del servidor Mender
  - Parámetros del simulador
  - Perfiles de industria
  - Mensajes de error

### Deployment

- **mender-simulator.service**: Unidad systemd con:
  - Hardening de seguridad
  - Restart automático
  - Logging a journal

