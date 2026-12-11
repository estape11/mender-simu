# Generador de animaciones

`mender-simulator animate` produce una animación de demo (HTML autocontenido,
1920×1080, se abre con doble clic) a partir de **la misma config que corre el
simulador** más un YAML corto de escenario. La flota, los ids, los
componentes, las versiones, el orden de actualización y el fallo inyectado
salen del config y del material script; el escenario solo aporta la
narrativa (títulos, icono, qué atributo forma el grupo dinámico, textos).

```bash
mender-simulator animate \
  -c config/config.leo-demo.yaml \
  -s docs/animations/leo-constellation.yaml \
  -o docs/animations/leo-constellation.html
# python -m mender_simulator.animate ... hace lo mismo
# -o escena.json vuelca la escena (los datos que recibe la historia) en vez del HTML
```

Animaciones generadas y sus escenarios, en `docs/animations/`:

| Escenario | Config | Historia |
|---|---|---|
| `leo-constellation.yaml` | `config/config.leo-demo.yaml` | 12 satélites, grupo `hw_revision = rev-b`, `SAT-LEO-004` falla el ADCS en el bus CAN, rollback, redeploy |
| `drone-dominance.yaml` | `config/config.dd-demo.yaml` | lote Deep Strike, fix parcial v2.4 (solo `gnss-ins` y `c2-link`), `A-0421` no commitea el C2 link |
| `navair-cmv22.yaml` | `config/config.navair-demo.yaml` | 8 CMV-22B, grupo `squadron = VRM-30`, BuNo `169804` falla la cockpit display unit (BIT en el bus 1553), rollback, redeploy |
| `navair-mh60r.yaml` | `config/config.navair-demo.yaml` | 10 MH-60R (icono `helicopter`), grupo `squadron = HSM-71`, `168604` falla el ESM receiver |
| `navair-mq25.yaml` | `config/config.navair-demo.yaml` | 6 MQ-25A (icono `uas`), grupo `squadron = VUQ-1`, `170402` falla el aerial refueling store controller |

La animación hecha a mano de Drone Dominance
(`docs/demo-drone-dominance-animation.html`) cuenta la historia del programa
(lotes, vendors, el Gauntlet); la generada es la vista de flota del mismo
config y sirve para comprobar el generador con un segundo perfil.

Guiones narrados de las animaciones NAVAIR, con glosario:
`docs/animations/navair-scripts.md`.

## Los cinco capítulos

Todas las animaciones generadas siguen la misma estructura; los tiempos se
calculan a partir del número de componentes que cambian y del tamaño del
grupo (`scene["timeline"]` y `scene["chapters"]`):

1. **The fleet** — las tarjetas de los devices entran y se aceptan; cada una
   muestra el id real del simulador, los atributos de agrupación y el
   manifest instalado.
2. **Anatomy of a system** — el canary: host (`system_component`) +
   componentes con su bus y su `order`; tarjeta del manifest instalado.
3. **One system, one manifest** — llega el release; los componentes que
   cambian se actualizan en el orden del material script, los demás quedan
   como *already at target*; `mission_status` pasa por `updating` y vuelve a
   `mission-ready`.
4. **Rollout by group** — grupo dinámico por un atributo de inventario; el
   device de `fault_injection` falla en su componente, se ve el rollback de
   los anteriores y el redeploy posterior; los que no están en el grupo
   quedan *not in scope*.
5. **The record** — tarjeta del deployment con el resultado y el log del
   Orchestrator del device que falló, con las mismas líneas que sube el
   simulador (incluida la de `component_failure_reason`, p. ej.
   `ADCS-004: checksum mismatch on CAN bus`).

Player: `?demo=c1..c5|all`, `?t=<s>` (frame congelado), `?loop`, `?capture`
(oculta la barra y expone `window.renderAt(t)`); teclas Space, ← → (5 s),
↑ ↓ (capítulos), 1–5, 0, f.

## Escenario (YAML)

```yaml
title: "..."                     # cabecera
subtitle: "..."
brand_sub: "LEO constellation · Orchestrator"
industry: leo_satellite          # clave en config.industries (opcional si solo hay un system habilitado)
icon: satellite                  # tiltrotor | satellite | helicopter | uas | generic
device_label: satellite          # sustantivo en los textos
device_label_plural: satellites
canary: SAT-LEO-001              # device del capítulo 3 (default: el primero)
release:
  from: v1                       # sufijo de versión que cambia: adcs-rtos-v1 -> adcs-rtos-v2
  to: v2
  changed: all                   # o lista de component_type (fix parcial, como FIX_SCOPE)
group:                           # grupo dinámico del rollout
  attribute: hw_revision         # atributo de inventario; valores de `hw_revisions` del config
  value: rev-b                   #   (o constante si está en `inventory`, p. ej. vendor: alpha)
  label: "hw_revision = rev-b"
card_attributes: [hw_revision, orbit_plane]   # línea de atributos de cada tarjeta
fault:                           # default: simulator.fault_injection[0] del config
  device: SAT-LEO-004
  component_type: adcs-controller
host_lines: [...]                # 3 líneas del host; component_subs: {tipo: "subtítulo"}
facts: [...]                     # panel izquierdo del capítulo 1 (máx. 4)
record: { stamp: "mission log", created: "...", artifact: "..." }
chapter_labels: { c1: "1 · ...", ... }
captions:                        # sobrescribe los textos de un capítulo: lista de [desde, hasta, texto]
  c3: [[22, 26, "..."], ...]
```

El simulador asigna los atributos de agrupación al azar (`hw_revisions`,
`orbit_planes`); el generador los reparte de forma determinista y **fuerza al
canary y al device del fallo dentro del grupo**, para que la historia se
cuente igual que en el tenant.

## Arquitectura

- `src/mender_simulator/animate/scene.py` — `build_scene(config, scenario,
  material_script)`: usa `IndustryProfile` real para ids y componentes,
  `parse_material_orders` para el `order` de cada tipo
  (`create-orchestrator-material.sh`), y `component_failure_reason` para el
  log. `render_html(scene)` rellena `template.html`.
- `engine.js` — tema Mender, helpers SVG, stage, iconos (tiltrotor, satélite,
  helicóptero, UAS embarcado, genérico), widgets, schedule
  y player (extraído de las animaciones hechas a mano).
- `story.js` — `buildStory(SCENE)`: los cinco capítulos genéricos.
- `cli.py` — `mender-simulator animate` (`main.py` delega cuando el primer
  argumento es `animate`).

## Comprobación visual

`scripts/animation-check.js` (Playwright, no es dependencia del proyecto)
renderiza tres frames por capítulo, guarda screenshots y falla si hay
errores JS o textos que se solapan o salen del lienzo:

```bash
npm i playwright   # una vez (si queda en otro directorio: NODE_PATH=<dir>/node_modules)
node scripts/animation-check.js docs/animations/leo-constellation.html /tmp/leo-shots
```

## Exportar a MP4

`scripts/animation-video.js` renderiza la animación frame a frame
(`?capture` + `window.renderAt(t)`) y la codifica con ffmpeg (H.264,
1920×1080, 30 fps por defecto; ~3 min por 80 s de animación):

```bash
node scripts/animation-video.js docs/animations/leo-constellation.html ~/Downloads/leo-constellation.mp4
```

`tests/test_animate.py` cubre la escena (ids, orden, release parcial, log del
fallo, grupo, timeline) y comprueba que los HTML commiteados estén
regenerados con el código actual.
