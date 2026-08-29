# DictaWave

*[English](README.md) · **Español***

**macOS lleva más de una década con dictado integrado en todo el sistema: pulsas dos
veces una tecla en cualquier sitio y hablas. Linux nunca tuvo el equivalente. Así que
lo construí.**

DictaWave es esa función que faltaba: dictado por voz para Linux con doble pulsación,
en todo el sistema, impulsado por un modelo Whisper local (acelerado por GPU cuando hay
una tarjeta NVIDIA). Pulsa dos veces la tecla que elijas en *cualquier* aplicación,
habla, y el texto transcrito se escribe justo donde está el cursor. No hace falta pasar
por la nube: el audio se procesa entero en tu equipo y se descarta inmediatamente
después de transcribirlo.

![Licencia: MIT](https://img.shields.io/badge/license-MIT-blue)
![Python 3.12](https://img.shields.io/badge/python-3.12-blue)
![Plataforma: Linux X11](https://img.shields.io/badge/platform-Linux%20(X11)-lightgrey)

## Cómo funciona

```
doble pulsación (evdev) → captura de audio (16kHz mono) → segmentación por VAD
   → Whisper local (CUDA) → inyección de texto con xdotool en el cursor
```

Un pitido corto marca el inicio y el final del dictado, así que siempre sabes cuándo
está escuchando: ninguna ventana que mirar, ningún cursor que vigilar. Solo pulsas dos
veces, hablas, y el texto aterriza en el campo que tenga el foco. El dictado termina
con una segunda doble pulsación o tras 3,5 s de silencio.

(Si tienes GTK4 instalado, hay además un HUD flotante opcional con una barra de volumen
en vivo — ver [Requisitos](#requisitos) — pero es totalmente opcional: el demonio
funciona igual sin él.)

El demonio permanece inactivo con un coste de GPU casi nulo: el modelo Whisper no se
carga en la memoria de la GPU hasta tu primera doble pulsación, y se descarga de nuevo
(liberando VRAM) tras 2 minutos de inactividad — configurable con `idle_unload_seconds`
en [la configuración](#configuración) (`0` lo mantiene residente una vez cargado). Cada
dictado posterior a una descarga tiene un retardo puntual mientras el modelo se vuelve
a cargar.

## Requisitos

| Componente | Lo proporciona | Notas |
|---|---|---|
| Python 3.12 | el sistema | |
| openai-whisper + PyTorch (CUDA) | ya instalado | `pip show openai-whisper` |
| `xdotool`, `xclip`, `notify-send` | `sudo apt install xdotool xclip libnotify-bin` | |
| `pyatspi` | el sistema (`python3-pyatspi`) | detección de campos de contraseña |
| typelib de GTK 4 | `sudo apt install gir1.2-gtk-4.0 libgtk-4-dev` | opcional; sin él el HUD se desactiva sin romper nada |
| `sounddevice`, `evdev`, `webrtcvad`, `tomli-w` | los instala `install.sh` (pip) | |
| pertenencia al grupo `input` | `sudo usermod -aG input $USER` | necesario para capturar teclas globalmente |

Plataforma objetivo: escritorio Linux sobre **X11**. Wayland queda fuera del alcance de
esta versión (la captura de teclas por evdev es compatible con Wayland, pero la
inyección de texto usa xdotool).

## Instalación

```bash
sudo apt install xdotool xclip libnotify-bin gir1.2-gtk-4.0 libgtk-4-dev
./install.sh                 # interactivo: pulsa tu tecla de activación cuando te lo pida
# Cierra sesión y vuelve a entrar si te acaban de añadir al grupo 'input'.
```

De forma no interactiva:

```bash
./install.sh --key KEY_RIGHTCTRL --model turbo
```

La primera ejecución descarga el modelo Whisper `turbo` (~1,5 GB) en `~/.cache/whisper`.

## Uso

El demonio arranca automáticamente en cada inicio de sesión (también tras reiniciar)
mediante un servicio de usuario de systemd, así que siempre está esperando tu doble
pulsación.

```bash
systemctl --user status dictawave      # comprobar que está funcionando
journalctl --user -t dictawave -f      # registros en vivo
```

Pulsa dos veces tu tecla de activación, habla, y vuelve a pulsar dos veces (o haz una
pausa) para terminar.

Se admite puntuación dictada: di «coma», «punto», «punto y coma», «dos puntos»,
«interrogación», «exclamación», «abrir paréntesis», «cerrar paréntesis», «guion»,
«nueva línea», «salto de línea» o «nuevo párrafo». (Las palabras clave dependen del
idioma configurado en `language`; en inglés son «comma», «period», «question mark»,
«new line», etc.)

Si no hay ningún campo de texto con el foco, la transcripción se copia al portapapeles
con una notificación. El dictado está bloqueado deliberadamente en los campos de
contraseña.

## Detectar / cambiar la tecla de activación

```bash
python3 scripts/detect_key.py          # muestra el nombre evdev y el código de la tecla pulsada
python3 scripts/detect_key.py --write   # la detecta y la guarda en la configuración
dictawave --reconfigure                  # lo mismo, y luego ofrece reiniciar el demonio
```

O edita directamente `~/.config/dictawave/config.toml` y ejecuta
`systemctl --user restart dictawave`.

## Configuración

`~/.config/dictawave/config.toml` — consulta
[contracts/config-schema.md](specs/001-double-tap-dictation/contracts/config-schema.md)
para el esquema completo y las reglas de validación.

### Usar un Whisper remoto en lugar del local

Configura `[cloud_fallback]` apuntando a cualquier servidor que implemente
`POST /v1/audio/transcriptions` (la API de OpenAI, o un whisper.cpp / faster-whisper
autoalojado):

```toml
[cloud_fallback]
enabled = true
endpoint = "https://api.openai.com/v1/audio/transcriptions"
api_key = "sk-..."
model = "whisper-1"
```

Se usa automáticamente siempre que el modelo local no consigue cargarse o transcribir,
lo que también cubre equipos sin GPU o sin `openai-whisper` instalado; en la práctica,
eso convierte al endpoint remoto en el único backend en esos casos.

Los endpoints deben usar TLS: la configuración rechaza HTTP en texto plano durante la
validación.

## Desinstalación

```bash
./install.sh --uninstall    # la configuración se conserva en ~/.config/dictawave/
```

## Desarrollo

```bash
pip install --user --break-system-packages pytest ruff
python3 -m pytest tests/ -q
ruff check dictawave/
```

## Resolución de problemas

- **La doble pulsación no hace nada**: confirma que perteneces al grupo `input`
  (`groups | grep input`) y que cerraste sesión y volviste a entrar tras la instalación.
  Revisa `journalctl --user -t dictawave`.
- **No aparece el HUD**: instala `gir1.2-gtk-4.0`. El demonio funciona bien sin él.
- **No aparece texto pero los registros muestran la transcripción**: asegúrate de que
  `xdotool` está instalado y de que estás en una sesión X11 (`echo $XDG_SESSION_TYPE`).
- **La sesión termina en `vad_timeout` sin transcribir nada**: el VAD solo oyó silencio.
  Comprueba que la fuente de entrada por defecto es tu micrófono real y que no está
  silenciada ni con el volumen de captura a cero (`wpctl status`).
- **Avisos de AT-SPI**: algunas aplicaciones (Electron, terminales) no exponen árbol de
  accesibilidad; el dictado sigue funcionando, pero en ellas no puede ejecutarse la
  detección de campos de contraseña.
