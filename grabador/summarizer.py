"""Generación del resumen y de los próximos pasos a partir de la transcripción."""

from __future__ import annotations

import json
import urllib.request
from typing import Callable

LLMCall = Callable[[str, str], str]  # (system, user) -> texto

SYSTEM_PROMPT = """Eres un asistente que redacta actas de reuniones de trabajo de forma fiel y concisa.
Trabajas solo con lo que aparece en la transcripción: no inventes datos, nombres, fechas ni compromisos.
La transcripción es automática y puede tener errores; interpreta con sentido común, pero si algo es dudoso, indícalo.
Las etiquetas de hablante indican quién grabó la reunión ("{me}") y el resto de participantes ("{others}");
si en la conversación se mencionan nombres propios, úsalos para identificar a los responsables."""

SUMMARY_TEMPLATE = """Redacta en {language} el acta de la siguiente reunión, en Markdown, con exactamente estas secciones:

## Resumen
Entre 3 y 8 frases con el objetivo de la reunión y las conclusiones principales.

## Temas tratados
Lista de viñetas con los temas y lo más relevante de cada uno.

## Decisiones tomadas
Lista de viñetas. Si no se tomó ninguna decisión clara, escribe: "No se tomaron decisiones explícitas."

## Próximos pasos
Indica primero, en una línea, si en la reunión se especificaron próximos pasos: "Sí se especificaron próximos pasos." o "No se especificaron próximos pasos explícitos."
Si los hay, añade una tabla con columnas: | Tarea | Responsable | Fecha límite |
Usa "Sin asignar" o "Sin fecha" cuando no se mencionen. Incluye solo compromisos que realmente se dijeron.
Si no se especificaron, puedes añadir debajo, separados y marcados como "Sugerencias (no acordadas)", hasta 3 pasos razonables.

## Preguntas abiertas
Temas pendientes o dudas sin resolver. Si no hay, escribe "Ninguna."

Transcripción:
<transcripcion>
{transcript}
</transcripcion>"""

CHUNK_TEMPLATE = """Esta es la parte {i} de {n} de la transcripción de una reunión.
Extrae en {language}, en viñetas breves: temas tratados, decisiones, tareas o compromisos
(con responsable y fecha si se mencionan) y preguntas abiertas. No inventes nada.

<transcripcion>
{transcript}
</transcripcion>"""

FINAL_FROM_NOTES = """Las siguientes notas se han extraído, por partes y en orden, de la transcripción de una reunión larga.
Úsalas como si fueran la transcripción.

{notes}"""


def split_transcript(text: str, max_chars: int) -> list[str]:
    """Divide la transcripción por líneas en bloques de como máximo ``max_chars``."""
    chunks: list[str] = []
    current: list[str] = []
    size = 0
    for line in text.splitlines():
        while len(line) > max_chars:  # línea gigante: se corta a la fuerza
            if current:
                chunks.append("\n".join(current))
                current, size = [], 0
            chunks.append(line[:max_chars])
            line = line[max_chars:]
        if size + len(line) + 1 > max_chars and current:
            chunks.append("\n".join(current))
            current, size = [], 0
        current.append(line)
        size += len(line) + 1
    if current:
        chunks.append("\n".join(current))
    return chunks


def summarize(
    transcript: str,
    llm: LLMCall,
    language: str = "español",
    me: str = "Yo",
    others: str = "Otros",
    max_chars: int = 300_000,
    progress: Callable[[str], None] | None = None,
) -> str:
    system = SYSTEM_PROMPT.format(me=me, others=others)
    if not transcript.strip():
        return "## Resumen\nNo se detectó habla en la grabación.\n"
    chunks = split_transcript(transcript, max_chars)
    if len(chunks) == 1:
        if progress:
            progress("Generando resumen…")
        return llm(system, SUMMARY_TEMPLATE.format(language=language, transcript=transcript))
    notes = []
    for i, chunk in enumerate(chunks, 1):
        if progress:
            progress(f"Resumiendo parte {i} de {len(chunks)}…")
        notes.append(f"### Parte {i}\n" + llm(system, CHUNK_TEMPLATE.format(i=i, n=len(chunks), language=language, transcript=chunk)))
    if progress:
        progress("Generando resumen final…")
    combined = FINAL_FROM_NOTES.format(notes="\n\n".join(notes))
    return llm(system, SUMMARY_TEMPLATE.format(language=language, transcript=combined))


def claude_llm(api_key: str, model: str) -> LLMCall:
    import anthropic

    client = anthropic.Anthropic(api_key=api_key, max_retries=3)

    def call(system: str, user: str) -> str:
        response = client.messages.create(
            model=model,
            max_tokens=8000,
            system=system,
            messages=[{"role": "user", "content": user}],
        )
        return "".join(block.text for block in response.content if block.type == "text").strip()

    return call


def ollama_llm(url: str, model: str, num_ctx: int = 16384) -> LLMCall:
    endpoint = url.rstrip("/") + "/api/chat"

    def call(system: str, user: str) -> str:
        body = json.dumps(
            {
                "model": model,
                "stream": False,
                "options": {"num_ctx": num_ctx, "temperature": 0.2},
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            }
        ).encode("utf-8")
        req = urllib.request.Request(endpoint, data=body, headers={"Content-Type": "application/json"})
        # Ollama es local: se ignora el proxy corporativo
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(req, timeout=1800) as resp:
            return json.loads(resp.read().decode("utf-8"))["message"]["content"].strip()

    return call
