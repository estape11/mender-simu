# Simulación de los add-ons de Mender (Configure, Monitor, Troubleshoot)

> Plan y diseño para que los devices simulados también hablen con los tres
> add-ons de Hosted Mender. Cada add-on entra en su propio PR: Configure
> (#74, §2), Monitor (#75, §3) y Troubleshoot / mender-connect (#68, §4).
> Los tres están implementados y verificados contra hosted.mender.io. Todo lo marcado como *verificado* se probó contra
> hosted.mender.io (tenant enterprise con los tres add-ons habilitados) el
> 16-dic-2026.

## 1. Configuración común

```yaml
simulator:
  addons:
    configure:
      enabled: true
      industries: [automotive, leo_satellite]   # opcional; sin filtro = todas
    monitor:
      enabled: false
    troubleshoot:
      enabled: false
```

- Los tres add-ons están **apagados por defecto**: una flota existente no
  cambia de comportamiento al actualizar el simulador.
- `industries` restringe el add-on a esas industrias (deben existir en el
  config; se valida al cargar). Sin la clave aplica a todas las habilitadas.
- Las claves extra de cada bloque quedan en `AddonConfig.options` para los
  parámetros propios de cada add-on (Monitor y Troubleshoot las usan).
- El tenant tiene que tener el add-on contratado: con el add-on apagado en el
  tenant las APIs de device responden 403/404 y el simulador lo loguea como
  error sin afectar al resto del ciclo (inventario y deployments siguen).

## 2. Configure (verificado)

### 2.1 Protocolo real

- **Reporte**: el device manda su configuración con
  `PUT /api/devices/v1/deviceconfig/configuration` (JSON plano
  `{clave: "valor"}`, valores string; 204). En un device real lo hace el
  script de inventario de `mender-configure-module`, que vuelve a reportar
  solo cuando cambia el checksum de (JWT + config). El simulador hace lo
  mismo: reporta una vez por JWT (tras cada autenticación) y de nuevo tras
  aplicar una configuración.
- **Deployment de configuración**: desde la UI (pestaña *Configuration* del
  device) o por API (`PUT /api/management/v1/deviceconfig/configurations/device/{id}`
  y `POST .../deploy`) el server crea un deployment dirigido a ese único
  device. Llega por el `deployments/next` normal, sin marca de tipo; la
  única pista es la URI del artifact, generada bajo
  `/api/devices/v1/deployments/download/configuration/{deployment}/{device_type}/{device_id}?x-men-expire=…&x-men-signature=…`.
- **El artifact** lo genera `deployments` al vuelo: tipo `mender-configure`,
  sin compresión, con la configuración en `headers/0000/meta-data`,
  provides `data-partition.mender-configure.version = <artifact_name>` y
  clears `data-partition.mender-configure.*`. El nombre es
  `configuration-<deployment_id>`.
- El update module real (`mender-configure`) guarda el JSON en
  `/var/lib/mender-configure/device-config.json`, corre los scripts de
  `apply-device-config.d` (exit 20 = éxito con reboot) y soporta rollback
  restaurando el JSON anterior. `NeedsArtifactReboot` es `No` salvo ese
  exit 20.

### 2.2 Qué hace el simulador

| Paso | Device estándar | System (Orchestrator) |
|---|---|---|
| Al autenticar | Reporta la configuración inicial del perfil (§2.3) | Igual |
| Inventario | `update_modules` incluye `mender-configure` | `UPDATE_MODULES` + `mender-configure` |
| `deployments/next` | Declara `data-partition.mender-configure.version` si ya instaló una | Igual |
| Deployment de configuración | downloading (baja el artifact y lee `type-info` + `meta-data`) → installing → success / failure | Igual: se detecta por la URI antes de tratarlo como manifest |
| Success | Aplica la config, la reporta, `artifact_name` pasa a `configuration-<id>` y se agrega `data-partition.mender-configure.version` (como el cliente real; `rootfs-image.version` no cambia) | Aplica y reporta; `artifact_name` sigue siendo el manifest instalado (lo usa el flujo de manifests), solo se agrega `data-partition.mender-configure.version` |
| Failure (`success_rate`, descarga fallida o artifact que no es `mender-configure`) | La config no cambia (rollback), status `failure` con log del script de apply | Igual |

La configuración vive en `devices.config_data` (SQLite, migración aditiva
igual que `components_data`), así sobrevive reinicios del simulador.

### 2.3 Configuración inicial por perfil

Claves comunes (`log_level`, `telemetry_interval` = `poll_interval`,
`ntp_server`, `timezone`) más dos o tres propias del vocabulario de cada
perfil (`ota_window` y `can_bitrate` en automotive, `downlink_rate_kbps`
en `aerospace_system`, `datalink_mode` en `naval_aircraft`, …; la tabla
completa está en `simulation/configure.py`). Un bloque `configuration:`
en la industria pisa esos defaults:

```yaml
industries:
  automotive:
    configuration:
      log_level: debug
      ota_window: "01:00-03:00"
```

### 2.4 Cómo probarlo

```bash
# config local (gitignoreada) con addons.configure.enabled: true
python -m mender_simulator -c config/config.addons.local.yaml

# reporte: la pestaña Configuration del device muestra "reported"
curl -s -H "Authorization: Bearer $JWT" \
  https://hosted.mender.io/api/management/v1/deviceconfig/configurations/device/$DEV | jq

# deployment de configuración por API
curl -s -X PUT -H "Authorization: Bearer $JWT" -H 'Content-Type: application/json' \
  https://hosted.mender.io/api/management/v1/deviceconfig/configurations/device/$DEV \
  -d '{"log_level":"debug","ota_window":"03:00-05:00"}'
curl -s -X POST -H "Authorization: Bearer $JWT" -H 'Content-Type: application/json' \
  https://hosted.mender.io/api/management/v1/deviceconfig/configurations/device/$DEV/deploy \
  -d '{"retries":0}'
```

Verificado el 16-dic-2026 con 2 devices `automotive` y 1 `system_core`
(`poll_interval` 20 s): el reporte inicial aparece en el primer poll tras
aceptar el device; el deployment se resuelve en un ciclo (`finished`,
`success: 1`, `type: configuration`), `reported` queda igual a `configured`
y el inventario muestra `data-partition.mender-configure.version` y
`update_modules` con `mender-configure`.

### 2.5 Hallazgos

- Hosted **sí sirve deployments de configuración a devices tier `system`**
  (el bloqueo "solo manifests" aplica a los artifacts de software). El
  artifact se genera con el `device_type` que el system declara en
  `deployments/next`, es decir el `system_type`.
- `deployments/next` no distingue un deployment de configuración de uno de
  software; el simulador lo detecta por `/download/configuration/` en la
  URI y lo confirma con el `type-info` del header (`mender-configure`). Un
  artifact de otro tipo con esa URI se reporta como `failure`.
- Las claves se reportan como string aunque la UI permita escribir números:
  la API de device declara `additionalProperties: string`.

## 3. Monitor (verificado)

### 3.1 Protocolo real

- El daemon `mender-monitor` corre *checks* de tres subsistemas:
  `service` (una unidad systemd debe estar activa), `log` (un patrón en un
  archivo o stream de log, con expiración) y `dbus` (una señal D-Bus).
- Publica la lista de checks con `POST /api/devices/v1/devicemonitor/config`
  (`[{name, type, status}]`, 1–128 entradas, 204) y manda alertas con
  `POST .../alert` (`[{name, level, subject: {name, type, status,
  details?}, timestamp}]`). `level` es `CRITICAL` u `OK` (también existen
  `WARNING` e `INFO`); `details` admite `description`, `log_pattern`,
  `log_file_path` y las líneas de contexto `lines_before` /
  `line_matching` / `lines_after` (`{line_number, data}`), que la UI
  muestra como "view log".
- Management: `GET /api/management/v1/devicemonitor/devices/{id}/alerts`,
  `/alerts/latest` (lo que la pestaña *Monitoring* muestra arriba) y
  `/config` (los checks).

### 3.2 Qué hace el simulador

```yaml
simulator:
  addons:
    monitor:
      enabled: true
      industries: [automotive]      # opcional
      incident_rate: 0.01           # prob. por poll y check de un incidente (default 0)
      recovery_polls: 3             # polls en CRITICAL antes del OK (default 3)
      incidents:                    # inyección determinista para demos
        - device_id: 1HGBH4V0000000000   # id interno o valor de identidad
          check: can-bus
          after_polls: 2            # dispara en ese poll tras arrancar
          recovery_polls: 4         # opcional
          times: 1                  # presupuesto, se resetea al reiniciar
```

- Checks por perfil (`simulation/monitor.py`): dos comunes
  (`mender-connect` service y `mender-auth-dbus` dbus) más un service y un
  log del vocabulario de cada vertical (`telematics-agent` + `can-bus` en
  automotive, `obc-flight-sw` + `adcs` en `aerospace_system`,
  `mission-computer` + `hums` en `naval_aircraft`, …). Se publican una vez
  por JWT (tras cada autenticación), como la configuración de Configure.
- `MonitorEngine` (puro, sin I/O): en cada poll cierra los incidentes que
  vencieron (alerta `OK`), dispara los programados y, con
  `incident_rate`, abre incidentes al azar en los checks tranquilos (los
  `dbus` nunca; un check recién recuperado no reincide en el mismo poll).
  Las alertas de log traen tres líneas antes, la que matchea y dos
  después, con números de línea que avanzan entre incidentes.
- Los incidentes no se persisten: al reiniciar el simulador el presupuesto
  de `incidents` se resetea (igual que `fault_injection`).

### 3.3 Cómo probarlo

```bash
python -m mender_simulator -c config/config.addons.local.yaml   # monitor.enabled: true
curl -s -H "Authorization: Bearer $JWT" \
  https://hosted.mender.io/api/management/v1/devicemonitor/devices/$DEV/alerts | jq
curl -s -H "Authorization: Bearer $JWT" \
  https://hosted.mender.io/api/management/v1/devicemonitor/devices/$DEV/config | jq
```

Verificado el 16-dic-2026 con 2 `automotive` + 1 `system_core` y dos
incidentes programados: las alertas `CRITICAL` (log `can-bus` con líneas
de contexto, service `gateway-agent`) y sus `OK` aparecen en `/alerts`
con `subject`, `details` y timestamps correctos, y en la pestaña
*Monitoring* del device.

### 3.4 Hallazgos

- **Hosted guarda los checks (`/devicemonitor/config`) por tenant, no por
  device**: cada `POST /config` pisa el de cualquier otro device del
  tenant (último que publica gana; probado con tres devices publicando
  con 1 s de separación: solo el último conserva sus checks, los otros
  dos devuelven `[]` en `GET /devices/{id}/config`). Las alertas sí se
  guardan por device. Efecto en demos: la lista de checks de la pestaña
  *Monitoring* solo se ve en el último device que publicó; las alertas y
  el estado se ven en todos. Reportar como bug del backend
  (`devicemonitor.SetConfiguration`); el simulador no puede evitarlo.
- `POST /devicemonitor/config` tiene rate limit por device (~2 por
  minuto → 429); el cliente lo reporta como error y la publicación se
  reintenta en el siguiente poll (sigue pendiente hasta que entra).
- Un 429 no borra la config guardada; tampoco la borran las alertas, el
  `PUT` de deviceconfig, el inventario ni una re-autenticación.

## 4. Troubleshoot / mender-connect (verificado)

### 4.1 Protocolo real

- El device abre un websocket a `/api/devices/v1/deviceconnect/connect`
  con el JWT del device y el subprotocolo `protomsg/msgpack`; el backend
  lo marca `connected` (`GET /api/management/v1/deviceconnect/devices/{id}`),
  que es lo que habilita la pestaña *Troubleshoot*. El backend manda pings
  websocket cada 30 s y espera el pong en 60 s (aiohttp los contesta solo).
- Cada frame es un `ProtoMsg` msgpack: `{hdr: {proto, typ, sid, props},
  body}`. `proto`: shell (1), file transfer (2 / v2 = 0x102), port forward
  (3 / 0x103), mender client (4), control (0xFFFF). El backend asigna el
  `sid` de cada sesión y agrega `user_id` a los props; descarta los frames
  del device con un `sid` que no conoce.
- **Shell**: `new` (props `terminal_width` / `terminal_height`) →
  respuesta `new` con `status: 1` y body `Shell started`, luego la salida
  de la pty como mensajes `shell` (bytes crudos; el device hace eco de lo
  tecleado). `resize`, `stop` (el backend lo manda al cerrar la UI o
  mender-cli; el device responde `stop`). Healthcheck: el device manda
  `ping` con `status: 3` y `timeout` cada 60 s y espera `pong`.
- **Control**: `open {versions:[1]}` → `accept {version:1, protocols:[…]}`
  (el backend lo hace antes de cada transferencia de archivos y elige
  file transfer v2 si el device lo lista), `ping` / `pong`, `close`,
  `error`.
- **File transfer v2** (el backend es el cliente, desde los endpoints
  `GET .../download?path=` y `PUT .../upload` de management): `stat` →
  `file_info` (`path, size, uid, gid, mode, modtime`); `get_file` →
  `file_chunk` con `offset` y un chunk vacío al final, sin acks;
  `put_file` + `file_chunk`s + chunk vacío → **un único** `ack` al final
  (un `ack` antes lo cierra como completo).
- **Mender client**: `check-update` y `send-inventory` (botones de la UI)
  → respuesta con `status: 1`. **Port forward**: el simulador responde
  `error`.

### 4.2 Qué hace el simulador

```yaml
simulator:
  addons:
    troubleshoot:
      enabled: true
      industries: [automotive]   # opcional
      max_devices: 25            # websockets abiertos como máximo (default 25)
      max_shells: 1              # sesiones de shell simultáneas por device
      file_transfer: true        # publicar file transfer v2 en el accept
      reconnect_max_s: 300       # tope del backoff de reconexión
```

- `client/deviceconnect.py`: websocket + codec. **Los props enteros se
  codifican como `int 64` de ancho fijo** (ver §4.4).
- `simulation/connect_session.py`: loop de conexión con backoff
  exponencial (1 s → `reconnect_max_s`, se resetea tras 60 s conectado) y
  los handlers de cada protocolo; `handle()` devuelve las respuestas, así
  se testea con un websocket falso.
- `simulation/shell.py`: **shell falsa**, un intérprete fijo que hace eco
  de las teclas, maneja Enter / Backspace / Ctrl-C / Ctrl-D / Ctrl-L y
  responde `help`, `ls`, `cat`, `grep`, `cd`, `uname`, `uptime`, `df`,
  `free`, `ip a`, `ps`, `systemctl status`, `journalctl -u`,
  `mender-update show-artifact | show-provides | check-update |
  send-inventory` (los dos últimos disparan un poll real) y
  `mender-orchestrator show` (componentes del System). Nunca ejecuta nada
  en el host.
- `simulation/vfs.py`: filesystem virtual por device generado del
  inventario (`/etc/mender/mender.conf` con el tenant token **redactado**,
  `/etc/os-release`, `/var/lib/mender/device_type`, `artifact_info`,
  `/proc/*`, `/var/log/mender-updated.log`, `device-config.json` si
  Configure está activo, los checks de Monitor, los componentes del
  System). Los uploads quedan en memoria mientras corre el simulador.
- `FleetOrchestrator` aplica `max_devices`: los primeros N devices
  elegibles abren el websocket, el resto no (para no abrir cientos de
  conexiones por defecto).

### 4.3 Cómo probarlo

```bash
python -m mender_simulator -c config/config.addons.local.yaml   # troubleshoot.enabled: true
curl -s -H "Authorization: Bearer $JWT" \
  https://hosted.mender.io/api/management/v1/deviceconnect/devices/$DEV | jq .status
mender-cli terminal $DEV                      # o UI → device → Troubleshoot
curl -s -H "Authorization: Bearer $JWT" \
  "https://hosted.mender.io/api/management/v1/deviceconnect/devices/$DEV/download?path=/etc/mender/mender.conf"
curl -s -X PUT -H "Authorization: Bearer $JWT" -F path=/data/x.txt -F mode=420 -F file=@x.txt \
  https://hosted.mender.io/api/management/v1/deviceconnect/devices/$DEV/upload
```

Verificado el 16-dic-2026 con 2 `automotive` + 1 `system_core`: los tres
`connected` un segundo después de autenticar; sesión de terminal por el
websocket de management (`new` → `Shell started` + banner, `uname -a`,
`mender-update show-artifact`, `cat /etc/mender/mender.conf`, comando
inexistente, `stop`); download 200 con headers `x-men-file-*`, upload 201
y relectura del archivo subido, path inexistente → 400 con el error del
device.

### 4.4 Hallazgos

- **Los ints de `props` tienen que ir como `int 64` (0xd3)**: el backend
  hace `props["offset"].(int64)` y mender-cli `props["status"].(int64)`.
  El encoder de Go (vmihailenco/msgpack) nunca compacta los int64, pero
  msgpack-python empaqueta `0` como fixint, que Go decodifica como `int8`
  y la aserción falla: el download devolvía 500 ("unexpected file offset")
  aunque el `stat` funcionaba (sus campos van a un struct tipado).
- Con file transfer v2 el `ack` al `put_file` del protocolo v1 rompe el
  upload: el backend toma el primer `ack` como fin de la transferencia.
- El `new` que manda mender-cli no trae `sid`; el backend lo agrega
  siempre, así que el device puede confiar en `msg.sid` (y generar uno
  solo por robustez).
- Robustez: cualquier excepción al manejar un frame (comando mal escrito,
  body que no es un map, upload a través de un archivo) se contesta con
  un error del protocolo y el websocket sigue abierto; si cayera el loop,
  se perderían todas las sesiones de shell del device hasta la reconexión.
  Los uploads tienen tope de 32 MiB (viven en memoria).
- Un websocket por device: con `poll_interval` cortos y cientos de
  devices conviene `max_devices` o `industries` para no abrir cientos de
  conexiones en el tenant.
