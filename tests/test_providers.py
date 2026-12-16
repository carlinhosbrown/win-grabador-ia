import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from grabador import providers
from grabador.config import Config


class FakeServer:
    """Servidor HTTP local que imita las API de OpenAI y Ollama."""

    def __init__(self, reply=None, status=200):
        self.requests = []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):  # noqa: N802
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                outer.requests.append((self.path, dict(self.headers), body))
                if status != 200:
                    data = {"error": {"message": "clave incorrecta"}}
                elif self.path.endswith("/api/chat"):
                    data = {"message": {"content": " acta ollama "}}
                else:
                    data = reply or {"choices": [{"message": {"content": " acta compatible "}}]}
                raw = json.dumps(data).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def log_message(self, *a):
                pass

        self.httpd = HTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.httpd.server_port}"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def close(self):
        self.httpd.shutdown()


@pytest.fixture
def server():
    s = FakeServer()
    yield s
    s.close()


def test_builtin_ids_unique_and_kinds_known():
    ids = [p.id for p in providers.BUILTIN]
    assert len(ids) == len(set(ids))
    assert {"claude", "openai", "deepseek", "gemini", "ollama", "compatible"} <= set(ids)
    assert all(p.kind in providers.KINDS for p in providers.BUILTIN)
    assert providers.NONE_ID not in ids


def test_deepseek_openai_compatible_call(server):
    cfg = Config(provider="deepseek", base_urls={"deepseek": server.url}, models={"deepseek": "deepseek-flash"})
    llm, max_chars = providers.build_llm(cfg, api_key="sk-prueba")
    assert llm("sistema", "usuario") == "acta compatible"
    path, headers, body = server.requests[0]
    assert path == "/chat/completions"
    assert headers["Authorization"] == "Bearer sk-prueba"
    assert body["model"] == "deepseek-flash"
    assert body["messages"] == [{"role": "system", "content": "sistema"}, {"role": "user", "content": "usuario"}]
    assert max_chars > 0


def test_azure_uses_api_key_header(server):
    cfg = Config(provider="azure", base_urls={"azure": server.url + "/openai/v1"}, models={"azure": "mi-despliegue"})
    providers.build_llm(cfg, api_key="az")[0]("s", "u")
    path, headers, _ = server.requests[0]
    assert path == "/openai/v1/chat/completions"
    assert headers["Api-Key"] == "az" and "Authorization" not in headers


def test_ollama_native(server):
    cfg = Config(provider="ollama", base_urls={"ollama": server.url})
    assert providers.build_llm(cfg)[0]("s", "u") == "acta ollama"
    assert server.requests[0][0] == "/api/chat"


def test_http_error_is_readable():
    s = FakeServer(status=401)
    try:
        cfg = Config(provider="compatible", base_urls={"compatible": s.url + "/v1"}, models={"compatible": "m"})
        with pytest.raises(RuntimeError, match="401.*clave incorrecta"):
            providers.build_llm(cfg, api_key="x")[0]("s", "u")
    finally:
        s.close()


def test_custom_provider_from_config(server):
    cfg = Config(provider="miempresa", custom_providers=[
        {"id": "miempresa", "label": "IA de mi empresa", "kind": "openai", "base_url": server.url + "/v1",
         "model": "modelo-interno", "needs_key": False},
        {"id": "", "kind": "openai"},  # inválido: se ignora
    ])
    assert "IA de mi empresa" in [p.label for p in providers.all_providers(cfg)]
    assert providers.build_llm(cfg)[0]("s", "u") == "acta compatible"
    assert server.requests[0][2]["model"] == "modelo-interno"


def test_missing_url_or_model_is_explained():
    with pytest.raises(RuntimeError, match="modelo"):
        providers.build_llm(Config(provider="compatible"), api_key="")
    with pytest.raises(RuntimeError, match="URL"):
        providers.build_llm(Config(provider="compatible", models={"compatible": "m"}), api_key="")
    with pytest.raises(ValueError):
        providers.build_llm(Config(provider="no-existe"))


def test_env_var_key(monkeypatch):
    p = providers.get_provider("deepseek")
    monkeypatch.setenv("DEEPSEEK_API_KEY", " sk-env ")
    assert providers.get_api_key(p) == "sk-env"
    assert providers.get_provider("claude").keyring_user == "anthropic_api_key"


def test_legacy_config_migrates(tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path))
    Config.path().write_text(json.dumps({"provider": "ollama", "claude_model": "claude-x",
                                         "ollama_model": "llama3", "ollama_url": "http://pc:11434"}), encoding="utf-8")
    cfg = Config.load()
    assert cfg.models == {"claude": "claude-x", "ollama": "llama3"}
    assert providers.resolve(cfg).base_url == "http://pc:11434"
    assert providers.resolve(cfg, "claude").model == "claude-x"
