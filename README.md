# Grabador IA de reuniones

Programa para Windows que graba el sonido de una reunión (Teams, Zoom, Meet o cualquier cosa que suene por el ordenador) junto con tu micrófono, la transcribe y genera un acta con **resumen, temas, decisiones, próximos pasos (indicando si se especificaron o no) y preguntas abiertas**.

**Funciona sin permisos de administrador**: no instala drivers ni cables de audio virtuales. Usa *WASAPI loopback*, una función estándar de Windows que permite a cualquier programa capturar lo que suena por los altavoces o auriculares.

## Uso rápido

1. Descarga `GrabadorIA-windows.zip` (en la pestaña *Actions* del repositorio, artefacto de la última ejecución, o en *Releases*).
2. Descomprímelo en una carpeta tuya, por ejemplo `Documentos\GrabadorIA-app`. No hay instalador.
3. Abre `GrabadorIA.exe`.
4. En **Configuración…** elige el motor de resumen (ver más abajo) y, si usas Claude, pega tu clave de API.
5. Al empezar la reunión pulsa **● Grabar reunión**. Al terminar, **■ Detener y resumir**.
6. El resumen aparece en la ventana. Todo se guarda en `Documentos\GrabadorIA\<fecha_hora>\`:

| Archivo | Contenido |
|---|---|
| `sistema.wav` | Lo que sonó en el ordenador (los demás participantes) |
| `micro.wav` | Tu micrófono |
| `mezcla.wav` | Las dos pistas juntas |
| `transcripcion.txt` | Transcripción con marcas de tiempo y hablante (`Yo` / `Otros`) |
| `resumen.md` | El acta de la reunión |

También puedes resumir una grabación que ya tengas (por ejemplo, la grabación MP4 de Teams) con **Procesar archivo…**.

**Consejos**
- Usa auriculares: si usas altavoces, tu micrófono también capta a los demás y la transcripción sale duplicada. Si no puedes, desactiva *Separar hablantes* en Configuración o elige *(sin micrófono)*.
- Elige como "Sonido del sistema" el dispositivo por el que oyes la reunión (auriculares o altavoces).
- Avisa a los asistentes de que grabas la reunión. Según tu empresa y país puede ser obligatorio pedir consentimiento.

## Cómo funciona y dónde van los datos

```
Teams ──▶ altavoces ──▶ WASAPI loopback ─┐
                                          ├─▶ WAV 16 kHz ─▶ Whisper (LOCAL) ─▶ transcripción ─▶ resumen
Micrófono ───────────────────────────────┘                                                  (Claude u Ollama)
```

- **Grabación**: siempre local.
- **Transcripción**: siempre local, con [faster-whisper](https://github.com/SYSTRAN/faster-whisper). **El audio nunca sale del ordenador.**
- **Resumen**: tú eliges el motor en Configuración.

| Motor | Dónde se procesa | Ventajas | Inconvenientes |
|---|---|---|---|
| `claude` (por defecto) | API de Anthropic (nube) | Mejor calidad, detecta bien tareas y responsables, rápido, admite reuniones muy largas | **Se envía el texto de la transcripción** (no el audio) a Anthropic. Necesita clave de API (de pago) y que la red de la empresa permita `api.anthropic.com` |
| `ollama` | Tu ordenador | Nada sale del equipo | Calidad algo menor; necesita un PC con 16 GB de RAM o más; resumir es más lento |
| `ninguno` | — | Solo transcribe | Sin resumen |

**Sobre los datos de empresa**: antes de usar `claude` con reuniones confidenciales, consulta la política de tu empresa sobre servicios de IA en la nube. Por defecto, Anthropic no usa los datos enviados por la API para entrenar modelos, pero el texto sí sale de la red corporativa. Si hay dudas, usa `ollama` (100 % local).

### Usar Ollama (100 % local, sin admin)
1. Instala Ollama desde <https://ollama.com/download>. El instalador de Windows se instala en tu perfil de usuario (`%LOCALAPPDATA%`) y no pide permisos de administrador. *(Si tu empresa bloquea instaladores, no podrás usar esta opción.)*
2. En una terminal: `ollama pull qwen2.5:7b`
3. En Configuración elige `ollama` y el modelo `qwen2.5:7b`.

## Modelos de transcripción

En Configuración → *Modelo Whisper*. La primera vez se descarga automáticamente desde huggingface.co a `%APPDATA%\GrabadorIA\modelos`.

| Modelo | Descarga | Calidad | Velocidad orientativa en un portátil de oficina |
|---|---|---|---|
| `base` | ~150 MB | Básica | Muy rápida |
| `small` (por defecto) | ~500 MB | Buena para español | Una reunión de 1 h tarda del orden de 10-30 min |
| `medium` | ~1,5 GB | Muy buena | 2-3 veces más lenta que `small` |
| `large-v3-turbo` | ~1,6 GB | Excelente | Similar a `medium` |

Los tiempos son estimaciones: dependen mucho del procesador.

Si la red de la empresa bloquea huggingface.co, descarga el modelo en otra red (por ejemplo, la carpeta del repositorio `Systran/faster-whisper-small` en huggingface.co), cópiala al PC y escribe su ruta completa en *Modelo Whisper*.

## Problemas habituales en un PC corporativo

- **Windows SmartScreen** avisa porque el `.exe` no está firmado: *Más información → Ejecutar de todas formas*.
- **AppLocker / lista blanca de aplicaciones**: si la empresa solo permite ejecutar programas aprobados, el `.exe` no arrancará. Alternativa: si tienes Python instalado (versión de usuario o Microsoft Store), ejecuta desde el código:
  ```powershell
  python -m venv .venv
  .\.venv\Scripts\pip install -r requirements.txt
  .\.venv\Scripts\python -m grabador
  ```
- **Proxy corporativo**: la llamada a Claude respeta las variables `HTTPS_PROXY`/`HTTP_PROXY`.
- **La pista del sistema queda en silencio**: comprueba que el dispositivo elegido en "Sonido del sistema" es por donde realmente suena Teams (Teams puede usar unos auriculares distintos del dispositivo predeterminado de Windows).
- Los errores se guardan en `%APPDATA%\GrabadorIA\grabador.log`.

## Clave de API de Anthropic

Créala en <https://console.anthropic.com/>. Se guarda en el **Administrador de credenciales de Windows** de tu usuario (no en un archivo de texto). También puedes definir la variable de entorno de usuario `ANTHROPIC_API_KEY`.

## Línea de comandos

```powershell
python -m grabador --procesar "C:\ruta\reunion.mp4"
```

## Desarrollo

- Código en `grabador/` (Python 3.11+): `recorder.py` (captura WASAPI), `audio.py` (remuestreo y mezcla), `transcriber.py` (Whisper), `summarizer.py` (prompts y motores), `pipeline.py`, `app.py` (interfaz tkinter).
- Tests: `pip install -r requirements-dev.txt && python -m pytest`.
- Compilar el `.exe` en Windows: `.\build.ps1` (sin admin). GitHub Actions lo compila automáticamente en cada push y PR y lo publica como artefacto; al crear una etiqueta `v*` lo adjunta a una *Release*.
