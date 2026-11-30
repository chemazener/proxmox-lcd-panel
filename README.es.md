# proxmox-lcd-panel

[English](README.md) | **Español**

Un **panel de Proxmox en directo en una pantalla LCD USB de 3,5"** (Turing Smart Screen, Rev A, 320×480).
Muestra cada VM y contenedor LXC *en marcha* con sus métricas en tiempo real, directamente en la
pantallita que tienes junto al servidor: sin navegador y sin táctil, solo un vistazo.

<p align="center"><img src="docs/screenshot.jpg" alt="El panel LCD de Proxmox funcionando" width="360"></p>

Es un único script que se añade al excelente proyecto
[**turing-smart-screen-python**](https://github.com/mathoudebine/turing-smart-screen-python):
reutiliza su driver de pantalla (`library/`) y sustituye los temas incluidos por un panel de Proxmox
propio, dibujado por completo con PIL.

## Qué muestra

Una rejilla de 2×4 tarjetas (con paginación automática si hay más de 8 máquinas), una por cada máquina en marcha:

- **CPU %**: de `pvesh .../status/current` (normalizada entre núcleos).
- **MEM %**: uso real dentro de la máquina. En las VMs usa `ballooninfo` (`total_mem − free_mem`) cuando
  el agente lo informa, para evitar el falso 100 % que da el objetivo del *balloon*.
- **RED %**: caudal a partir de la diferencia de `netin + netout` entre refrescos, escalado a un puente de 1 Gbps.
- **GPU (SM) %**: carga de la GPU NVIDIA por máquina. Se obtiene de `nvidia-smi pmon` y cada proceso se
  asocia a su VM/CT por su cgroup (`/lxc/<id>` o `/<vmid>.scope`). Marca 0 si la GPU está cedida a una
  VM (VFIO) o la máquina no la usa.

Los contenedores (CT) y las máquinas virtuales (VM) tienen colores distintos, y la cabecera y el pie
muestran el resumen del host y los indicadores de página. Refresca cada ~2 s.

## Variante de gráficas de GPU (`gpu_panel.py`)

Un segundo panel que convierte la misma pantalla en **gráficas de la GPU en directo** en lugar de la
rejilla de máquinas. Para la GPU NVIDIA dibuja **uso %, VRAM % y temperatura** en una ventana deslizante
de ~5 minutos (más el consumo actual en vatios), con una línea al pie sobre el estado de la iGPU Intel
(detectado con `lspci`: pone *«en VM (passthrough)»* cuando la iGPU está en `vfio-pci`). Se usa igual que
el script principal: basta con apuntar el `ExecStart` del servicio a `gpu_panel.py`. Refresca cada ~1 s.

<p align="center"><img src="docs/gpu-graphs.jpg" alt="La pantalla con las gráficas de la RTX 3080: uso, VRAM y temperatura" width="300"></p>

## Variante «Estadísticas en vivo» (`broker_panel.py`)

El panel más nuevo copia en la pantallita las tarjetas de **«Estadísticas en vivo»** del dashboard web
de un broker de GPU: 12 tarjetas animadas en una rejilla de 3×4, cada una con el mismo dibujo que en la web.

<p align="center"><img src="docs/broker-live.jpg" alt="La pantalla con las tarjetas en vivo: VRAM, uso de GPU, temperatura, potencia, servicios, procesos, CPU, RAM, uptime y cola" width="300">
&nbsp;<img src="docs/broker-live-screen.png" alt="Imagen exacta que se envía a la pantalla" width="240"></p>

| Tarjeta | Dibujo |
|---|---|
| VRAM usada · VRAM libre · VRAM reservada · RAM | depósito de líquido con ola (pasa a ámbar o rojo al llenarse) |
| Uso GPU · CPU | ecualizador de 5 barras, más alto y rápido con la carga |
| Temperatura | llama que crece, cambia de color y parpadea más rápido con el calor |
| Potencia | rayo que late más rápido con los vatios |
| Servicios activos · procesos GPU · cola GPU | anillo de puntos encendidos |
| Uptime del broker | pulso (verde si va bien, rojo si se cae) |

Los datos salen de una única dirección HTTP (`BROKER_STATE_URL`), que se lee cada 2 s en un hilo aparte
para que la animación no se pare nunca. Si deja de responder durante 20 s, el panel avisa de
*«sin conexión»*. JSON esperado (solo se usan estos campos):

```json
{
  "broker_ok": true, "uptime_s": 45858,
  "gpu": {"used": 9865, "free": 31, "total": 10240, "util": 100, "temp": 73, "power": 327, "power_limit": 366},
  "sys": {"cpu_pct": 75.7, "ncpu": 6, "mem_used_mb": 1492, "mem_total_mb": 20480, "load1": 10.74},
  "services": [{"name": "ollama", "loaded": true, "busy": false, "tokens": 0, "reserved_mb": 6000}],
  "procs": [{"pid": 1234, "mem_mb": 6100}],
  "queue": []
}
```

Cada imagen se dibuja al doble de tamaño con una capa de resplandor suave y se reduce (Lanczos) para que
los bordes salgan finos: ~60 ms por imagen, alrededor del 30 % de un núcleo a 1 imagen por segundo.
Para verla sin pantalla: `python broker_panel.py --preview salida.png [state.json]`.

<sub>Combina muy bien con el [esp32-proxmox-panel](https://github.com/chemazener/esp32-proxmox-panel):
lleva la ocupación por máquina al panel táctil y deja la pantalla USB para la GPU.</sub>

## Interacción

El panel es de solo lectura, pero puedes **girar la rueda del ratón del host** para cambiar de página
(con `evdev`, admite conectar y desconectar el ratón en caliente); la paginación automática se pausa
unos segundos después.

## Hardware

- Una **Turing Smart Screen de 3,5"** (también vendida como XuanFang o «USB system monitor» genérico),
  Rev A, 320×480, conectada por USB (aparece como `/dev/ttyACM0`). **No es táctil.**
- Un host Proxmox VE (el script llama a `pvesh` en local). La GPU NVIDIA es opcional (para la métrica de GPU).

## Instalación

```bash
# 1) Descarga el proyecto base (trae el driver USB de la pantalla)
git clone https://github.com/mathoudebine/turing-smart-screen-python.git
cd turing-smart-screen-python
python3 -m venv venv && ./venv/bin/pip install -r requirements.txt Pillow evdev

# 2) Copia este script y arráncalo
cp /ruta/a/proxmox_panel.py .
sudo ./venv/bin/python proxmox_panel.py
```

Para tenerlo como servicio usa `lcd-panel-proxmox.service.example` (cambia las rutas y elige el script
en `ExecStart`).

### Reconexión fiable (desenchufar y volver a enchufar)

Tres trampas aprendidas por las malas, resueltas en la unidad de ejemplo:

- Cuando desaparece el puerto USB, la librería de la pantalla sale con **código 0**, así que
  `Restart=on-failure` nunca vuelve a levantar el panel. Usa `Restart=always`.
- Si le hablas a la pantalla mientras su firmware aún está arrancando tras enchufarla, pierde bytes, se
  desfasa y muestra **basura para siempre** (la flash está bien: nunca se escribe en ella). Espera unos
  segundos antes de arrancar (`ExecStartPre=/bin/sleep 4`, `RestartSec=10`). En el registro se nota
  porque sale `HW sub-revision: TURING_3_5` en lugar de `USBMONITOR_3_5`. Para recuperarla sin
  desenchufar: para el servicio, `echo 0 > /sys/bus/usb/devices/<puerto>/authorized`, espera, escribe
  `1` y vuelve a arrancarlo.
- Apunta `LCD_PORT` a `/dev/serial/by-id/...` en lugar de `/dev/ttyACM0`, para que otro dispositivo
  USB serie (por ejemplo, un ESP32) no le quite el nombre.

## Configuración (variables de entorno)

| Variable | Por defecto | Para qué |
|---|---|---|
| `LCD_PORT` | `/dev/ttyACM0` | puerto serie de la pantalla |
| `LCD_BRIGHTNESS` | `80` | 0–100 |
| `LCD_PERIOD_S` | `2.0` | periodo de refresco (segundos) |
| `PVE_NODE` | `pve` | nombre del nodo Proxmox |
| `MONITOR_STATE_FILE` | `/run/monitor-idle.state` | fichero de reposo para el apagado automático (ver abajo) |
| `BROKER_STATE_URL` | `http://127.0.0.1:8099/api/state` | `broker_panel.py`: dirección JSON con las estadísticas en vivo |
| `BROKER_POLL_S` | `2.0` | `broker_panel.py`: cada cuánto se lee esa dirección |
| `BROKER_STALE_S` | `20` | `broker_panel.py`: segundos sin datos antes de mostrar «sin conexión» |
| `FONT_DIR` | `/usr/share/fonts/truetype/dejavu` | `broker_panel.py`: fuentes DejaVu (`apt install fonts-dejavu-core`) |

## Apagado automático cuando el host está inactivo

Opcional. `gpu_panel.py` y `broker_panel.py` pueden apagar la pantalla a la vez que el monitor del host.
Si el fichero `MONITOR_STATE_FILE` contiene `1`, el panel llama a `ScreenOff()` y deja de dibujar; cuando
vuelve a `0`, llama a `ScreenOn()` y sigue.

Ese fichero lo escribe el pequeño ayudante **`monitor-idle.py`** incluido aquí
(`monitor-idle.service.example`): vigila la actividad de teclado y ratón en el host y escribe `0`
(activo) o `1` (inactivo tras `MONITOR_IDLE_S` segundos), y además apaga el framebuffer del propio host.
Detecta la actividad incluso cuando el teclado o el ratón están **cedidos a una VM**, observando el
dispositivo a nivel de tráfico USB con `usbmon` (pon en `MONITOR_HID_USB` el id de `lsusb` de tu receptor
y carga el módulo `usbmon`). El mismo ayudante controla el
[esp32-proxmox-panel](https://github.com/chemazener/esp32-proxmox-panel), así que las dos pantallas se duermen a la vez.

```bash
sudo cp monitor-idle.py /usr/local/bin/monitor-idle.py
sudo cp monitor-idle.service.example /etc/systemd/system/monitor-idle.service   # edita antes las variables
sudo apt install python3-evdev && echo usbmon | sudo tee /etc/modules-load.d/usbmon.conf
sudo systemctl enable --now monitor-idle.service
```

## Créditos y licencia

Construido sobre [turing-smart-screen-python](https://github.com/mathoudebine/turing-smart-screen-python),
de Matthieu Houdebine y colaboradores (GPL-3.0). Este script solo depende de la carpeta `library/` de ese
proyecto y se ofrece con el mismo espíritu: consulta ese repositorio para la licencia del driver de pantalla.

---
Por [@chemazener](https://github.com/chemazener).
