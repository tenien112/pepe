# Envío fiable a ntfy desde GitHub Actions.
# A veces el servidor de GitHub intenta conectar por IPv6 y falla con "Network is unreachable",
# y el vigilante se quedaba colgado minutos y acababa en error (la app BOLSA se quedaba esperando).
# Basta con importar este módulo: fuerza IPv4 y reintenta rápido los envíos a ntfy.sh, sin romper el vigilante.
import socket, time
import requests
import urllib3.util.connection as _uc

_uc.allowed_gai_family = lambda: socket.AF_INET   # solo IPv4

_post_original = requests.post

def _post(url, *args, **kw):
    if not str(url).startswith("https://ntfy.sh/"):
        return _post_original(url, *args, **kw)
    kw["timeout"] = (5, 15)   # 5 s para conectar, 15 s para responder
    ultimo = None
    for intento in range(5):
        try:
            r = _post_original(url, *args, **kw)
            if r.status_code < 500 and r.status_code != 429:
                return r
            ultimo = f"HTTP {r.status_code}"
        except requests.RequestException as ex:
            ultimo = ex
        time.sleep(2 + intento * 2)
    print("ntfy no respondió tras 5 intentos:", ultimo)
    raise RuntimeError(f"ntfy no disponible: {ultimo}")

requests.post = _post
