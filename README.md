# Grabador IA de reuniones

Programa para Windows que graba el sonido de una reunión (Teams, Zoom, Meet o cualquier cosa que suene por el ordenador) junto con tu micrófono, la transcribe y genera un acta con **resumen, temas, decisiones, próximos pasos (indicando si se especificaron o no) y preguntas abiertas**.

**Funciona sin permisos de administrador**: no instala drivers ni cables de audio virtuales. Usa *WASAPI loopback*, una función estándar de Windows que permite a cualquier programa capturar lo que suena por los altavoces o auriculares.

## Uso rápido

1. Descarga `GrabadorIA-windows.zip` (en la pestaña *Actions* del repositorio, artefacto de la última ejecución, o en *Releases*).
2. Descomprímelo en una carpeta tuya, por ejemplo `Documentos\GrabadorIA-app`. No hay instalador.
3. Abre `GrabadorIA.exe`.
4. En **Configuración…** elige el proveedor de IA para el resumen (Claude, OpenAI, DeepSeek, Gemini, Ollama… ver más abajo), pega su clave de API y pulsa **Probar conexión**.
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
Micrófono ───────────────────────────────┘                                                  (proveedor de IA)
```

- **Grabación**: siempre local.
- **Transcripción**: siempre local, con [faster-whisper](https://github.com/SYSTRAN/faster-whisper). **El audio nunca sale del ordenador.**
- **Resumen**: tú eliges el proveedor de IA en Configuración. Cada proveedor guarda su propia clave, modelo y URL, así que puedes cambiar de uno a otro sin volver a escribirlos.

| Proveedor | Dónde se procesa | Clave | Modelo por defecto |
|---|---|---|---|
| Claude (Anthropic) *(por defecto)* | Nube | <https://console.anthropic.com/> | `claude-sonnet-5-5` |
| OpenAI (GPT) | Nube | <https://platform.openai.com/api-keys> | `gpt-6.2-sol` |
| DeepSeek | Nube | <https://platform.deepseek.com/api_keys> | `deepseek-flash` |
| Google Gemini | Nube | <https://aistudio.google.com/apikey> | `gemini-3.8-flash` |
| Mistral AI | Nube | <https://console.mistral.ai/api-keys> | `mistral-large-latest` |
| Groq | Nube | <https://console.groq.com/keys> | `llama-3.3-70b-versatile` |
| OpenRouter (cientos de modelos con una sola clave) | Nube | <https://openrouter.ai/keys> | `anthropic/claude-sonnet-5-5` |
| Azure OpenAI (cuenta de empresa) | Nube de tu empresa en Azure | Portal de Azure | el nombre de tu despliegue |
| Ollama | **Tu ordenador** | — | `qwen2.5:7b` |
| LM Studio | **Tu ordenador** | — | el que tengas cargado |
| Otro compatible con OpenAI | Donde indique su URL | La del servicio | el que indiques |
| Ninguno (solo transcribir) | — | — | — |

Los nombres de modelo cambian a menudo: puedes escribir cualquier otro en el campo *Modelo* (consulta la lista de modelos de cada proveedor).

**Sobre los datos de empresa**: con cualquier proveedor en la nube **se envía el texto de la transcripción** (no el audio) a ese proveedor, y la red de la empresa debe permitir su dominio. Antes de usarlo con reuniones confidenciales, consulta la política de tu empresa sobre servicios de IA. Si tu empresa ya tiene Azure OpenAI, suele ser la opción aprobada. Si hay dudas, usa Ollama o LM Studio (100 % local).

### Añadir otro proveedor

Casi todos los servicios de IA actuales ofrecen una API **compatible con OpenAI**. Para usar uno que no esté en la lista:

- **Rápido**: elige *Otro compatible con OpenAI* y escribe su URL base (normalmente acaba en `/v1`), el modelo y la clave.
- **Con nombre propio** (para tener varios a la vez): añade una entrada a `custom_providers` en `%APPDATA%\GrabadorIA\config.json` y reinicia el programa:

  ```json
  "custom_providers": [
    {
      "id": "miproveedor",
      "label": "Mi proveedor de IA",
      "kind": "openai",
      "base_url": "https://api.ejemplo.com/v1",
      "model": "nombre-del-modelo",
      "max_chars": 150000
    }
  ]
  ```

  `kind` puede ser `openai` (API compatible con OpenAI), `anthropic` (API de Claude, también la ofrecen otros, p. ej. `https://api.deepseek.com/anthropic`) u `ollama`. Campos opcionales: `needs_key` (por defecto `true`), `key_env` (variable de entorno con la clave), `auth_header` (`api-key` para servicios tipo Azure), `local` y `help`. La clave se escribe después en Configuración como en los demás.
- **En el código**: los proveedores están en `grabador/providers.py`. Un servicio compatible con OpenAI es una línea en `BUILTIN`; un tipo de API distinto es una función registrada en `KINDS`.

### Usar Ollama (100 % local, sin admin)
1. Instala Ollama desde <https://ollama.com/download>. El instalador de Windows se instala en tu perfil de usuario (`%LOCALAPPDATA%`) y no pide permisos de administrador. *(Si tu empresa bloquea instaladores, no podrás usar esta opción.)*
2. En una terminal: `ollama pull qwen2.5:7b`
3. En Configuración elige *Ollama (local)* y el modelo `qwen2.5:7b`.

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
- **Proxy corporativo**: las llamadas a los proveedores en la nube usan el proxy configurado en Windows o las variables `HTTPS_PROXY`/`HTTP_PROXY`. Ollama y LM Studio (locales) no pasan por el proxy.
- **Error 401/403 al probar la conexión**: clave incorrecta o sin saldo. **No se pudo conectar**: la red de la empresa bloquea ese dominio o la URL está mal.
- **La pista del sistema queda en silencio**: comprueba que el dispositivo elegido en "Sonido del sistema" es por donde realmente suena Teams (Teams puede usar unos auriculares distintos del dispositivo predeterminado de Windows).
- Los errores se guardan en `%APPDATA%\GrabadorIA\grabador.log`.

## Claves de API

Cada clave se guarda en el **Administrador de credenciales de Windows** de tu usuario (no en un archivo de texto). También puedes definirla como variable de entorno de usuario: `ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, `DEEPSEEK_API_KEY`, `GEMINI_API_KEY`, `MISTRAL_API_KEY`, `GROQ_API_KEY`, `OPENROUTER_API_KEY`, `AZURE_OPENAI_API_KEY` (para el resto, `GRABADORIA_<ID>_API_KEY`). Si existe la variable de entorno, tiene prioridad.

## Línea de comandos

```powershell
python -m grabador --procesar "C:\ruta\reunion.mp4"
```

## Desarrollo

- Código en `grabador/` (Python 3.11+): `recorder.py` (captura WASAPI), `audio.py` (remuestreo y mezcla), `transcriber.py` (Whisper), `summarizer.py` (prompts), `providers.py` (proveedores de IA), `pipeline.py`, `app.py` (interfaz tkinter).
- Tests: `pip install -r requirements-dev.txt && python -m pytest`.
- Compilar el `.exe` en Windows: `.\build.ps1` (sin admin). GitHub Actions lo compila automáticamente en cada push y PR y lo publica como artefacto; al crear una etiqueta `v*` lo adjunta a una *Release*.
