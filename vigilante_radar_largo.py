import sys, json
import numpy as np, pandas as pd, yfinance as yf, requests
import fuente_ctrader   # precios de cTrader (cuenta demo de Spotware); Yahoo de reserva
# Mismos mercados e indicadores que el RADAR CAMBIO TENDENCIAS, en temporalidades largas (13/12/2026):
#   --tfs H2,H4,H8,D1,W1   -> VIGILANTE RADAR H2-H4-H8-D1-W1
#   --tfs H1,H2,H4,H8,D1,W1 -> VIGILANTE RADAR H1-H2-H4-H8-D1-W1
# Todo sale de H1 (2 años de cTrader): D1 = 24 h y W1 = semanas de lunes a lunes, igual que las velas del gráfico (velas.py)
# Solo se lanza a mano (desde la app BOLSA-LORENZITO): no manda avisos de cambio, solo el estado
from alertas_forex import PARES, COMMODITIES, NOMBRES, TEMA, indicadores, indicadores_serie, estado, cerradas, rangos_recencia, marca, ordena_resumen

MINS = {"H1": 60, "H2": 120, "H4": 240, "H8": 480, "D1": 1440, "W1": 10080}
REGLA = {"H2": "2h", "H4": "4h", "H8": "8h", "D1": "24h", "W1": "W-MON"}
_arg = sys.argv[sys.argv.index("--tfs") + 1] if "--tfs" in sys.argv else "H2,H4,H8,D1,W1"
TFS = [x for x in _arg.split(",") if x in MINS]
ESTADO = "estado_radar_" + "".join(TFS).lower() + ".json"
NOMBRE = "VIGILANTE RADAR " + "-".join(TFS)

def signo(e): return "+" if e == 1 else "-" if e == -1 else "."

def descargar_datos():
    datos = {}
    for par, t in PARES.items():
        try:
            h1 = yf.download(t, period="730d", interval="1h", progress=False, auto_adjust=False)
        except Exception as ex:
            print(f"Error descargando {par}: {ex}"); continue
        ds = {}
        if isinstance(h1.columns, pd.MultiIndex): h1.columns = h1.columns.get_level_values(0)
        if len(h1):
            ds["H1"] = h1.tz_convert("UTC")["Close"].dropna()
            for tf, regla in REGLA.items():
                ds[tf] = ds["H1"].resample(regla, origin="epoch", label="left", closed="left").last().dropna()
        if any(tf not in ds for tf in TFS):
            print(f"Sin datos para {par}, se omite"); continue
        datos[par] = ds

    return datos

def main():
    ahora = pd.Timestamp.now(tz="UTC")
    madrid = ahora.tz_convert("Europe/Madrid")
    if madrid.weekday() >= 5 and "--prueba" not in sys.argv:
        print("Fin de semana (hora de Madrid): no se vigila."); return
    T = ahora.floor("1h")                   # último cierre de H1
    P = T - pd.Timedelta(hours=1)           # situación en la revisión anterior
    datos = descargar_datos()

    def desde_cuando(par, combo, hasta):
        # Busca la vela M30 desde la que el signo de todas las temporalidades es el mismo que ahora
        estados = {}
        for tf in TFS:
            s = datos[par][tf]
            st = pd.Series(indicadores_serie(s.values), index=s.index + pd.Timedelta(minutes=MINS[tf]))
            estados[tf] = st[st.index <= hasta]
        cierres = estados[TFS[0]].index
        if len(cierres) == 0: return None
        gs = np.ones(len(cierres), dtype=bool); vals = {}
        for tf in TFS:
            st = estados[tf]
            pos = st.index.searchsorted(cierres, side="right") - 1
            vals[tf] = np.where(pos >= 0, st.values[np.clip(pos, 0, None)], 0)
            gs &= (vals[tf] == combo[tf])
        if not gs[-1]: return None
        malos = np.where(~gs)[0]
        rangos = rangos_recencia(vals, combo, TFS)
        if len(malos) == 0: return ("antes", cierres[0], rangos)
        i = malos[-1]
        return ("", cierres[i + 1], rangos)

    try:
        with open(ESTADO) as f: guardado = json.load(f)
    except Exception:
        guardado = {}
    nuevo = dict(guardado)
    avisos = []; resumen = []
    for par in PARES:
        if par not in datos: continue
        ind_now = {tf: indicadores(cerradas(datos[par][tf], MINS[tf], T).values) for tf in TFS}
        ind_prev = {tf: indicadores(cerradas(datos[par][tf], MINS[tf], P).values) for tf in TFS}
        e_now = {tf: estado(v) for tf, v in ind_now.items()}
        e_prev = {tf: estado(v) for tf, v in ind_prev.items()}
        g = lambda e: 1 if all(x == 1 for x in e.values()) else -1 if all(x == -1 for x in e.values()) else 0
        g_now, g_prev = g(e_now), g(e_prev)
        if par in guardado: g_prev = guardado[par]
        nuevo[par] = g_now
        texto = ""; cambiadas = {}
        try:
            d = desde_cuando(par, e_now, T)
            if d:
                cambiadas = d[2]
                texto = (" antes" if d[0] else "") + f" {d[1].tz_convert('Europe/Madrid'):%d/%m %H:%M}"
        except Exception as ex:
            print(f"No se pudo calcular desde cuándo para {par}: {ex}")
        resumen.append(f"{par}: " + " ".join(marca(f"{tf}{signo(e_now[tf])}", cambiadas.get(tf, 0)) for tf in TFS)
                       + (" ALCISTA" if g_now == 1 else " BAJISTA" if g_now == -1 else "") + texto)
        if g_now != g_prev:
            if g_prev != 0:
                fallos = []
                for tf in TFS:
                    v = ind_now[tf]
                    malos = [NOMBRES[i] for i in range(4) if not (v[i] > 0 if g_prev == 1 else v[i] < 0)]
                    if malos: fallos.append(f"{tf}: {', '.join(malos)}")
                avisos.append(("FIN " + ("ALCISTA " if g_prev == 1 else "BAJISTA ") + par,
                               f"⚠️ {par} deja de estar {'ALCISTA' if g_prev == 1 else 'BAJISTA'}. Falla: " + " | ".join(fallos)))
            if g_now != 0:
                avisos.append((("ALCISTA " if g_now == 1 else "BAJISTA ") + par,
                               f"{'🟢' if g_now == 1 else '🔴'} {par} {'ALCISTA' if g_now == 1 else 'BAJISTA'}: los 4 indicadores "
                               f"{'positivos' if g_now == 1 else 'negativos'} en las {len(TFS)} temporalidades ({', '.join(TFS)})"))

    ordena_resumen(resumen)
    print(f"Vela evaluada: {T:%d/%m %H:%M} UTC")
    print("\n".join(resumen))
    if "--avisos" not in sys.argv: avisos = []
    for titulo, msg in avisos:
        print("AVISO:", titulo, "-", msg)
        requests.post(f"https://ntfy.sh/{TEMA}", data=msg.encode("utf-8"),
                      headers={"Title": f"{NOMBRE}: {titulo}".encode("utf-8"), "Priority": "high", "Tags": "chart_with_upwards_trend"}, timeout=15)
    if "--prueba" in sys.argv:
        requests.post(f"https://ntfy.sh/{TEMA}", data=("Prueba OK. Estado actual:\n" + "\n".join(resumen)).encode("utf-8"),
                      headers={"Title": f"{NOMBRE}: funcionando".encode("utf-8"), "Priority": "default"}, timeout=15)
    if not avisos: print("Sin cambios: no se envía aviso.")
    with open(ESTADO, "w") as f: json.dump(nuevo, f, indent=1, ensure_ascii=False)

if __name__ == "__main__":
    main()
