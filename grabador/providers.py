"""Proveedores de IA para generar el resumen.

Cada proveedor es una entrada de ``BUILTIN`` (o de ``custom_providers`` en config.json) que indica
qué *tipo* de API habla. Hay tres tipos:

- ``openai``: la API "Chat Completions" de OpenAI. La hablan OpenAI, DeepSeek, Gemini, Mistral, Groq,
  OpenRouter, Azure OpenAI, LM Studio y casi cualquier servicio nuevo. Añadir uno es añadir una entrada.
- ``anthropic``: la API Messages de Anthropic (Claude).
- ``ollama``: la API nativa de Ollama (local).

Para un tipo de API totalmente distinto basta con escribir una función ``(ajustes) -> LLMCall`` y
registrarla en ``KINDS``.
"""

from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING, Callable

if TYPE_CHECKING:
    from .config import Config

LLMCall = Callable[[str, str], str]  # (system, user) -> texto

KEYRING_SERVICE = "GrabadorIA"
NONE_ID = "ninguno"


@dataclass(frozen=True)
class Provider:
    id: str
    label: str
    kind: str  # openai | anthropic | ollama
    base_url: str = ""
    model: str = ""
    needs_key: bool = True
    key_env: str = ""  # variable de entorno con la clave
    max_chars: int = 200_000  # tamaño de bloque de transcripción que se envía de una vez
    auth_header: str = "Authorization"  # "api-key" en Azure OpenAI
    local: bool = False  # True: el texto no sale del ordenador
    help: str = ""  # dónde conseguir la clave o cómo configurarlo
    extra: dict = field(default_factory=dict, compare=False, hash=False)

    @property
    def env_var(self) -> str:
        return self.key_env or f"GRABADORIA_{self.id.upper().replace('-', '_')}_API_KEY"

    @property
    def keyring_user(self) -> str:
        # "anthropic_api_key" se mantiene para no perder la clave guardada por versiones anteriores
        return "anthropic_api_key" if self.id == "claude" else f"{self.id}_api_key"


BUILTIN: list[Provider] = [
    Provider("claude", "Claude (Anthropic)", "anthropic", "", "claude-sonnet-5-5",
             key_env="ANTHROPIC_API_KEY", max_chars=300_000, help="Clave en https://console.anthropic.com/"),
    Provider("openai", "OpenAI (GPT)", "openai", "https://api.openai.com/v1", "gpt-6.2-sol",
             key_env="OPENAI_API_KEY", max_chars=300_000, help="Clave en https://platform.openai.com/api-keys"),
    Provider("deepseek", "DeepSeek", "openai", "https://api.deepseek.com", "deepseek-flash",
             key_env="DEEPSEEK_API_KEY", max_chars=150_000, help="Clave en https://platform.deepseek.com/api_keys"),
    Provider("gemini", "Google Gemini", "openai", "https://generativelanguage.googleapis.com/v1beta/openai",
             "gemini-3.8-flash", key_env="GEMINI_API_KEY", max_chars=300_000,
             help="Clave en https://aistudio.google.com/apikey"),
    Provider("mistral", "Mistral AI", "openai", "https://api.mistral.ai/v1", "mistral-large-latest",
             key_env="MISTRAL_API_KEY", max_chars=150_000, help="Clave en https://console.mistral.ai/api-keys"),
    Provider("groq", "Groq", "openai", "https://api.groq.com/openai/v1", "llama-3.3-70b-versatile",
             key_env="GROQ_API_KEY", max_chars=60_000, help="Clave en https://console.groq.com/keys"),
    Provider("openrouter", "OpenRouter (muchos modelos)", "openai", "https://openrouter.ai/api/v1",
             "anthropic/claude-sonnet-5-5", key_env="OPENROUTER_API_KEY", max_chars=150_000,
             help="Clave en https://openrouter.ai/keys. El modelo va como proveedor/modelo."),
    Provider("azure", "Azure OpenAI (empresa)", "openai", "https://TU-RECURSO.openai.azure.com/openai/v1",
             "nombre-de-tu-despliegue", key_env="AZURE_OPENAI_API_KEY", max_chars=150_000, auth_header="api-key",
             help="URL y clave en el portal de Azure (recurso de Azure OpenAI). Modelo = nombre del despliegue."),
    Provider("ollama", "Ollama (local)", "ollama", "http://localhost:11434", "qwen2.5:7b",
             needs_key=False, max_chars=24_000, local=True, help="Nada sale del ordenador. Requiere Ollama instalado."),
    Provider("lmstudio", "LM Studio (local)", "openai", "http://localhost:1234/v1", "",
             needs_key=False, max_chars=24_000, local=True,
             help="Nada sale del ordenador. Activa el servidor local en LM Studio."),
    Provider("compatible", "Otro compatible con OpenAI", "openai", "", "",
             needs_key=False, max_chars=100_000,
             help="Cualquier servicio con API compatible con OpenAI: pon su URL base (acaba en /v1), modelo y clave."),
]


def _from_dict(d: dict) -> Provider:
    """Proveedor definido por el usuario en config.json (clave ``custom_providers``)."""
    pid = str(d.get("id", "")).strip().lower()
    if not pid:
        raise ValueError("cada proveedor personalizado necesita un 'id'")
    kind = str(d.get("kind", "openai"))
    if kind not in KINDS:
        raise ValueError(f"tipo de API desconocido en '{pid}': {kind} (usa {', '.join(KINDS)})")
    return Provider(
        id=pid,
        label=str(d.get("label") or pid),
        kind=kind,
        base_url=str(d.get("base_url", "")),
        model=str(d.get("model", "")),
        needs_key=bool(d.get("needs_key", True)),
        key_env=str(d.get("key_env", "")),
        max_chars=int(d.get("max_chars", 100_000)),
        auth_header=str(d.get("auth_header", "Authorization")),
        local=bool(d.get("local", False)),
        help=str(d.get("help", "Proveedor definido en config.json")),
    )


def all_providers(cfg: "Config | None" = None) -> list[Provider]:
    """Proveedores incluidos más los definidos por el usuario (un id de usuario sustituye al incluido)."""
    result = {p.id: p for p in BUILTIN}
    for d in getattr(cfg, "custom_providers", None) or []:
        try:
            p = _from_dict(d)
        except (ValueError, TypeError) as exc:
            print(f"Proveedor personalizado ignorado: {exc}")
            continue
        result[p.id] = p
    return list(result.values())


def get_provider(provider_id: str, cfg: "Config | None" = None) -> Provider:
    for p in all_providers(cfg):
        if p.id == provider_id:
            return p
    raise ValueError(f"Proveedor de IA desconocido: {provider_id!r}")


# ---------------------------------------------------------------- claves de API

def get_api_key(provider: Provider) -> str:
    """Clave: variable de entorno o Administrador de credenciales de Windows (por usuario)."""
    key = os.environ.get(provider.env_var, "").strip()
    if key:
        return key
    try:
        import keyring

        return (keyring.get_password(KEYRING_SERVICE, provider.keyring_user) or "").strip()
    except Exception:  # noqa: BLE001
        return ""


def set_api_key(provider: Provider, key: str) -> None:
    import keyring

    if key.strip():
        keyring.set_password(KEYRING_SERVICE, provider.keyring_user, key.strip())
    else:
        try:
            keyring.delete_password(KEYRING_SERVICE, provider.keyring_user)
        except Exception:  # noqa: BLE001
            pass


# ---------------------------------------------------------------- ajustes efectivos

def resolve(cfg: "Config", provider_id: str | None = None) -> Provider:
    """Proveedor con el modelo y la URL que el usuario haya cambiado en Configuración."""
    p = get_provider(provider_id or cfg.provider, cfg)
    return replace(
        p,
        model=(cfg.models or {}).get(p.id, "").strip() or p.model,
        base_url=(cfg.base_urls or {}).get(p.id, "").strip() or p.base_url,
    )


def build_llm(cfg: "Config", provider_id: str | None = None, api_key: str | None = None) -> tuple[LLMCall | None, int]:
    """Devuelve (función de llamada, tamaño máximo de bloque) o (None, 0) si el resumen está desactivado."""
    pid = provider_id or cfg.provider
    if pid == NONE_ID:
        return None, 0
    p = resolve(cfg, pid)
    key = get_api_key(p) if api_key is None else api_key.strip()
    if p.needs_key and not key:
        raise RuntimeError(f"Falta la clave de API de {p.label}. Añádela en Configuración.")
    if not p.model:
        raise RuntimeError(f"Falta el modelo de {p.label}. Escríbelo en Configuración.")
    if p.kind != "anthropic" and not p.base_url:
        raise RuntimeError(f"Falta la URL de {p.label}. Escríbela en Configuración.")
    return KINDS[p.kind](p, key), p.max_chars


# ---------------------------------------------------------------- tipos de API

def _is_local(url: str) -> bool:
    host = (urllib.parse.urlparse(url).hostname or "").lower()
    return host in ("localhost", "127.0.0.1", "::1") or host.endswith(".local")


def _post_json(url: str, body: dict, headers: dict, timeout: int = 900, retries: int = 3) -> dict:
    data = json.dumps(body).encode("utf-8")
    # Servicios locales: sin proxy. Resto: proxy del sistema/variables HTTPS_PROXY (comportamiento de urllib)
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({})) if _is_local(url) else urllib.request.build_opener()
    for attempt in range(retries + 1):
        req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json", **headers})
        try:
            with opener.open(req, timeout=timeout) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", "replace")
            try:
                err = json.loads(detail)
                err = err[0] if isinstance(err, list) and err else err
                e = err.get("error", err) if isinstance(err, dict) else err
                detail = e.get("message", detail) if isinstance(e, dict) else str(e)
            except ValueError:
                pass
            if exc.code in (408, 409, 429) or exc.code >= 500:
                if attempt < retries:
                    time.sleep(2 ** attempt * 2)
                    continue
            raise RuntimeError(f"Error {exc.code} de {urllib.parse.urlparse(url).hostname}: {detail[:500]}") from exc
        except urllib.error.URLError as exc:
            if attempt < retries:
                time.sleep(2 ** attempt * 2)
                continue
            raise RuntimeError(f"No se pudo conectar con {url}: {exc.reason}") from exc
    raise RuntimeError("Sin respuesta")  # pragma: no cover


def openai_compatible(p: Provider, key: str) -> LLMCall:
    url = p.base_url.rstrip("/")
    if not url.endswith("/chat/completions"):
        url += "/chat/completions"
    headers = {}
    if key:
        headers[p.auth_header] = key if p.auth_header.lower() == "api-key" else f"Bearer {key}"
    if p.id == "openrouter":
        headers["X-Title"] = "GrabadorIA"

    def call(system: str, user: str) -> str:
        body = {"model": p.model, "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}
        data = _post_json(url, body, headers)
        try:
            content = data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise RuntimeError(f"Respuesta inesperada de {p.label}: {str(data)[:300]}") from exc
        if isinstance(content, list):  # algunos servicios devuelven partes
            content = "".join(part.get("text", "") for part in content if isinstance(part, dict))
        return (content or "").strip()

    return call


def anthropic_messages(p: Provider, key: str) -> LLMCall:
    import anthropic

    kwargs = {"api_key": key, "max_retries": 3}
    if p.base_url:
        kwargs["base_url"] = p.base_url
    client = anthropic.Anthropic(**kwargs)

    def call(system: str, user: str) -> str:
        response = client.messages.create(
            model=p.model,
            max_tokens=8000,
            system=system,
            messages=[{"role": "user", "content": user}],
        )
        return "".join(block.text for block in response.content if block.type == "text").strip()

    return call


def ollama_native(p: Provider, key: str = "") -> LLMCall:
    endpoint = p.base_url.rstrip("/") + "/api/chat"
    num_ctx = int(p.extra.get("num_ctx", 16384))
    headers = {"Authorization": f"Bearer {key}"} if key else {}

    def call(system: str, user: str) -> str:
        body = {
            "model": p.model,
            "stream": False,
            "options": {"num_ctx": num_ctx, "temperature": 0.2},
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        }
        return _post_json(endpoint, body, headers, timeout=1800, retries=1)["message"]["content"].strip()

    return call


KINDS: dict[str, Callable[[Provider, str], LLMCall]] = {
    "openai": openai_compatible,
    "anthropic": anthropic_messages,
    "ollama": ollama_native,
}


def check_connection(cfg: "Config", provider_id: str, api_key: str | None = None) -> str:
    """Hace una llamada mínima para comprobar clave, URL y modelo. Devuelve la respuesta del modelo."""
    llm, _ = build_llm(cfg, provider_id, api_key)
    if llm is None:
        return "Resumen desactivado."
    return llm("Responde con una sola palabra.", "Di 'OK'.")[:200]
