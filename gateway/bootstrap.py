"""Sobe o LiteLLM Proxy e garante as chaves virtuais declaradas em keys.json.

Roda dentro da imagem do LiteLLM. Sem passo manual: a cada subida do gateway, cada chave
é criada (ou atualizada, se já existir no banco) com o valor, os modelos e os limites
declarados. O healthcheck do serviço só passa depois disso (arquivo READY).
"""
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request

BASE = "http://127.0.0.1:4000"
READY = "/tmp/gateway-ready"
MASTER = os.environ["LITELLM_MASTER_KEY"]


def call(path: str, body: dict | None = None) -> tuple[int, str]:
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(BASE + path, data=data, method="POST" if data else "GET",
                                 headers={"Authorization": f"Bearer {MASTER}",
                                          "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, r.read().decode()
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode()
    except OSError as e:
        return 0, str(e)


def wait_ready(proc: subprocess.Popen) -> None:
    while call("/health/readiness")[0] != 200:
        if proc.poll() is not None:
            sys.exit(proc.returncode)
        time.sleep(1)


def ensure_keys() -> None:
    with open(os.path.join(os.path.dirname(__file__), "keys.json"), encoding="utf-8") as f:
        specs = json.load(f)
    for spec in specs:
        body = {k: v for k, v in spec.items() if k != "key_env"}
        body["key"] = os.environ[spec["key_env"]]
        status, text = call("/key/generate", body)
        if status != 200:  # já existe: atualiza para o que está declarado
            status, text = call("/key/update", body)
        print(f"[bootstrap] chave {spec['key_alias']}: {status}", flush=True)
        if status != 200:
            print(text, flush=True)
            sys.exit(1)


if __name__ == "__main__":
    if os.path.exists(READY):
        os.remove(READY)
    proc = subprocess.Popen(["litellm", "--config", "/gateway/config.yaml", "--port", "4000"])
    wait_ready(proc)
    ensure_keys()
    open(READY, "w").close()
    sys.exit(proc.wait())
