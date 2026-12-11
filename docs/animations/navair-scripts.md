# Demo NAVAIR · guiones de narración y glosario

Guiones en inglés de las tres animaciones generadas de la demo NAVAIR
(`navair-cmv22`, `navair-mh60r`, `navair-mq25`), sincronizados a sus
capítulos, con la traducción de cada frase y un glosario de la jerga de
aviación naval que usan. Los tiempos son el segundo en que entra cada
frase; cada una termina antes del siguiente cambio de pantalla. Los MP4
narrados se generan con `scripts/animation-video.js` más una voz (TTS o
grabada) colocada en esos tiempos.

## Glosario

| Término | Qué es |
|---|---|
| NAVAIR | Naval Air Systems Command: el comando de la US Navy que compra y mantiene las aeronaves y sus sistemas de tierra. Buques y submarinos son de NAVSEA |
| CMV-22B / tiltrotor | Versión Navy del V-22 Osprey: los rotores giran para despegar como helicóptero y volar como avión; lleva carga a los portaaviones |
| MH-60R | Helicóptero Seahawk embarcado, antisubmarino y de vigilancia |
| MQ-25A | Dron de reabastecimiento en vuelo que opera desde el portaaviones |
| Squadron (VRM-30, HSM-71, VUQ-1) | Escuadrón: la unidad operativa que tiene las aeronaves. El prefijo dice el tipo: VRM carga, HSM helicópteros, VUQ drones. En la demo es el atributo `squadron` y el grupo dinámico del rollout |
| BuNo (Bureau Number) | Número de serie único de cada aeronave de la Navy (p. ej. 169804). "Aircraft 804" en el guion son sus últimas cifras. En la demo es la identidad `buno` |
| LRU (line-replaceable unit) | Caja de aviónica que se cambia en la línea de vuelo sin desarmar el avión (radio, computador, pantalla); cada una lleva su firmware. En la demo, cada LRU es un componente del System |
| Mission computer / mission processor / VMC | El computador central de la aeronave. En la demo es el host: corre el cliente Mender y el Orchestrator y actualiza a los demás; se actualiza último |
| FCC (flight control computer) | Computador de control de vuelo |
| CDU (cockpit display unit) | Pantallas de cabina |
| HUMS | Health and usage monitoring system: sensores que registran vibración y horas de cada parte para mantenimiento |
| Datalink | Enlace de datos: el radio digital por el que la aeronave habla con tierra o con otras aeronaves. Se actualiza primero para no perder nunca el enlace de mantenimiento |
| ESM receiver | Receptor de guerra electrónica pasiva: escucha radares ajenos |
| FLIR / EO-IR turret | Torreta con cámara infrarroja y óptica |
| SATCOM | Enlace satelital, para operar más allá del horizonte |
| ARS (aerial refueling store) | El pod con la manguera de reabastecimiento del MQ-25 |
| MIL-STD-1553 / ARINC-429 / Ethernet | Los tres buses de datos típicos de aviónica: 1553 y 429 son estándares militar y civil, viejos y muy confiables; Ethernet es lo nuevo. En la demo es el atributo `bus` de cada componente |
| OFP (operational flight program) | El paquete de software de la aeronave; "release 26.2" es una versión del OFP. En la demo, un OFP = un manifest (`cmv22-v26.2`) |
| BIT (built-in test) | Autodiagnóstico que corre cada LRU al arrancar. "Post-load BIT failed" = tras cargar el firmware la caja no pasó su autodiagnóstico y por eso no se commitea; es la línea `component_failure_reason` del log |
| Mission-ready | La aeronave está en condición de volar una misión: el atributo `mission_status` que reporta el simulador |
| Manifest / Orchestrator / rollback | El manifest declara qué versión debe tener cada componente y en qué orden; el Orchestrator lo aplica; si uno falla, deshace lo ya aplicado y la aeronave queda en el manifest anterior |
| Flight-line / hangar | La línea de vuelo (donde se estacionan) y el hangar: donde la aeronave se conecta a la red de mantenimiento (`network_environment`) |
| Fleet readiness center | Los centros de mantenimiento de la Navy; en el guion son quienes crean el deployment |
| Maintenance record | La bitácora de mantenimiento: el registro de qué se cargó en qué aeronave, cuándo y con qué resultado (el sello del capítulo 5) |

## CMV-22B (`navair-cmv22`, 76 s)

Capítulos: flota 0–12, anatomía 12–22, canary 22–47, rollout 47–66 (fallo a
los 53.8 s, redeploy a los 57 s), registro 66–76. Grupo `squadron = VRM-30`,
falla `CDU-804` (pantallas de cabina, bus 1553).

| Entra | Inglés (narración) | Qué dice |
|---|---|---|
| 0.8 s | Eight CMV-22 tiltrotors in two squadrons. Each one is a system device: a mission computer running Mender, plus five LRUs on three buses, managed as one. | Ocho CMV-22 en dos escuadrones. Cada uno es un System: un computador de misión con Mender más cinco cajas de aviónica (LRU) en tres buses, gestionadas como una sola unidad. |
| 12.3 s | Up close: only the mission computer talks to the server. A manifest tells the Orchestrator each LRU's target version, and the order to load them. | De cerca: solo el computador de misión habla con el servidor. El manifest le dice al Orchestrator qué versión debe tener cada LRU y en qué orden cargarlas. |
| 22.5 s | OFP release 26.2 touches all six. We load it on one aircraft first. The Orchestrator compares each LRU with its target and updates them in order: the datalink first, so we never lose the maintenance link; then the radio, the flight control computer, the displays, the HUMS; and the mission computer last. | El release 26.2 del OFP cambia los seis. Lo cargamos primero en una sola aeronave. El Orchestrator compara cada LRU con su objetivo y las actualiza en orden: el enlace de datos primero, para no perder nunca el enlace de mantenimiento; luego la radio, el control de vuelo, las pantallas, el HUMS; y el computador de misión al final. Lo que ya está en la versión objetivo se salta. |
| 43.0 s | The aircraft is consistent on 26.2: mission-ready. | La aeronave quedó coherente en 26.2: lista para misión. |
| 47.3 s | Now the rollout, one squadron at a time: five aircraft of VRM-30; the rest untouched. | Ahora el despliegue, de a un escuadrón: cinco aeronaves de VRM-30; el resto no se toca. |
| 54.2 s | Aircraft 804 fails the built-in test on its cockpit displays. FCC, radio and datalink roll back to 26.1. | La 804 no pasa el autodiagnóstico (BIT) de las pantallas de cabina. Control de vuelo, radio y enlace vuelven a 26.1. |
| 63.7 s | We redeploy, and the squadron converges. | Volvemos a desplegar y el escuadrón converge. |
| 66.8 s | The maintenance record: who loaded what, when, with the result per aircraft and the log of the failed commit. One aircraft, one manifest. | La bitácora de mantenimiento: quién cargó qué, cuándo, con el resultado por aeronave y el log del commit fallido. Una aeronave, un manifest. |

## MH-60R (`navair-mh60r`, 80 s)

Capítulos: flota 0–12, anatomía 12–22, canary 22–50, rollout 50–70 (fallo a
los 56.8 s, redeploy a los 60 s), registro 70–80. Grupo `squadron = HSM-71`,
falla `ESM-604` (receptor ESM, bus 1553).

| Entra | Inglés (narración) | Qué dice |
|---|---|---|
| 0.8 s | Ten MH-60 Romeo helicopters in three squadrons. Each one is a system device: a mission processor running Mender, plus six LRUs, managed as one. | Diez helicópteros MH-60 Romeo en tres escuadrones. Cada uno es un System: un procesador de misión con Mender más seis LRU, gestionados como una sola unidad. |
| 12.3 s | Up close: only the mission processor talks to the server. A manifest tells the Orchestrator each LRU's target version, and the order to load them. | De cerca: solo el procesador de misión habla con el servidor. El manifest le dice al Orchestrator qué versión debe tener cada LRU y en qué orden cargarlas. |
| 22.5 s | OFP release 26.2 touches all seven. We load it on one aircraft first. The Orchestrator updates the LRUs in order: the datalink first, so we never lose the maintenance link; then the radar, the acoustic processor, the ESM receiver, the FLIR turret, the displays; and the mission processor last. Anything already at target is skipped. | El release 26.2 del OFP cambia los siete. Lo cargamos primero en una aeronave. El Orchestrator actualiza las LRU en orden: el enlace de datos primero, para no perder el enlace de mantenimiento; luego el radar, el procesador acústico, el receptor ESM, la torreta FLIR, las pantallas; y el procesador de misión al final. Lo que ya está en objetivo se salta. |
| 45.6 s | The aircraft is consistent on 26.2: mission-ready. | La aeronave quedó coherente en 26.2: lista para misión. |
| 50.3 s | Now the rollout, one squadron at a time: five aircraft of HSM-71; the rest untouched. | Ahora el despliegue, de a un escuadrón: cinco aeronaves de HSM-71; el resto no se toca. |
| 57.2 s | Aircraft 604 fails the built-in test on its ESM receiver. Acoustic, radar and datalink roll back. | La 604 no pasa el autodiagnóstico del receptor ESM. Acústico, radar y enlace vuelven atrás. |
| 66.4 s | We redeploy, and the squadron converges. | Volvemos a desplegar y el escuadrón converge. |
| 70.4 s | The maintenance record: who loaded what, when, with the result per aircraft and the log of the failed commit. One helicopter, one manifest. | La bitácora de mantenimiento: quién cargó qué, cuándo, con el resultado por aeronave y el log del commit fallido. Un helicóptero, un manifest. |

## MQ-25A (`navair-mq25`, 76 s)

Capítulos: flota 0–12, anatomía 12–22, canary 22–47, rollout 47–66 (fallo a
los 54.4 s, redeploy a los 57 s), registro 66–76. Grupo `squadron = VUQ-1`,
falla `ARS-402` (pod de reabastecimiento, bus 1553).

| Entra | Inglés (narración) | Qué dice |
|---|---|---|
| 0.8 s | Six MQ-25 unmanned tankers in two squadrons. Each one is a system device: a vehicle management computer running Mender, plus five LRUs, managed as one. | Seis cisternas no tripuladas MQ-25 en dos escuadrones. Cada una es un System: un computador de gestión del vehículo con Mender más cinco LRU, gestionados como una sola unidad. |
| 12.3 s | Up close: only the vehicle computer talks to the server. A manifest tells the Orchestrator each LRU's target version, and the order to load them. | De cerca: solo el computador del vehículo habla con el servidor. El manifest le dice al Orchestrator qué versión debe tener cada LRU y en qué orden cargarlas. |
| 22.5 s | OFP release 26.2 touches all six. We load it on one aircraft first. The Orchestrator updates the LRUs in order: both datalinks first, so we never lose the link; then flight control, navigation, the refueling store; and the vehicle computer last. | El release 26.2 del OFP cambia los seis. Lo cargamos primero en una aeronave. El Orchestrator actualiza las LRU en orden: los dos enlaces primero, para no perder nunca el enlace; luego control de vuelo, navegación, el pod de reabastecimiento; y el computador del vehículo al final. |
| 43.0 s | The aircraft is consistent on 26.2: mission-ready. | La aeronave quedó coherente en 26.2: lista para misión. |
| 47.3 s | Now the rollout, one squadron at a time: four aircraft of VUQ-1; the rest untouched. | Ahora el despliegue, de a un escuadrón: cuatro aeronaves de VUQ-1; el resto no se toca. |
| 54.8 s | Aircraft 402 fails the built-in test on the refueling store. Nav, flight control and both datalinks roll back. | La 402 no pasa el autodiagnóstico del pod de reabastecimiento. Navegación, control de vuelo y los dos enlaces vuelven atrás. |
| 63.8 s | We redeploy, and the squadron converges. | Volvemos a desplegar y el escuadrón converge. |
| 66.8 s | The maintenance record: who loaded what, when, with the result per aircraft and the log of the failed commit. One tanker, one manifest. | La bitácora de mantenimiento: quién cargó qué, cuándo, con el resultado por aeronave y el log del commit fallido. Una cisterna, un manifest. |
