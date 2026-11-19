# BUSCAR VALOR (app BOLSA-LORENCITO): busca cualquier valor (par, acción, índice, materia prima, cripto)
# y guarda sus velas en velas/<SIM>.json para que la app dibuje su gráfico con la línea amarilla.
# Deja el resultado de la búsqueda en busqueda.json (la app lo lee para abrir el gráfico).
# Uso: python buscar.py "texto buscado" ID      (si el texto empieza por "=" se usa tal cual como ticker de Yahoo)
import sys, re, json, time
import pandas as pd, yfinance as yf
from velas import limpia, a_lista, cambios, precio_giro, AGRUPAR, MERCADOS

from catalogo import en_catalogo, divisa, TIPOS, rango, C

def candidatos(q):
    """Devuelve [(ticker, nombre, tipo, bolsa), ...] empezando por el más probable."""
    if q.strip().startswith("=ct:"):
        t = q.strip()[1:].strip()
        return [(t, t[3:], "cTrader", "cTrader")]
    if q.strip().startswith("="):
        t = q.strip()[1:].strip()
        for n, tt, ti, b, _ in C:
            if tt == t: return [(t, n, ti, b)]
        return [(t, "", "", "")]
    d = divisa(q)
    if d: return [d]
    sal = [(t, n, ti, b) for n, t, ti, b, _ in en_catalogo(q)]
    try:
        ys = []
        for x in yf.Search(q, max_results=8, news_count=0).quotes:
            t = x.get("symbol")
            if not t: continue
            ys.append((t, x.get("longname") or x.get("shortname") or t, TIPOS.get(x.get("quoteType", ""), x.get("quoteType", "")),
                       x.get("exchDisp") or x.get("exchange") or ""))
        ys.sort(key=lambda x: rango(x[3], x[0], x[2]))
        sal += [x for x in ys if x[0] not in {s[0] for s in sal}]
    except Exception as ex:
        print("Búsqueda de Yahoo falló:", ex)
    if not sal:
        sal = [(q.strip().upper(), q.strip().upper(), "", "")]
    return sal

def nombre_archivo(ticker):
    # Si es uno de los mercados de los radares, se usa su archivo de siempre
    for sim, t in MERCADOS.items():
        if t == ticker: return sim
    return "B_" + re.sub(r"[^A-Za-z0-9]", "_", ticker).upper()

def simbolo_tv(ticker):
    t = ticker.upper()
    if t.endswith("=X"): return "FX:" + t[:-2] if len(t) == 8 else ""
    if t.endswith("-USD"): return "COINBASE:" + t[:-4] + "USD"
    if t.endswith(".MC"): return "BME:" + t[:-3]
    if t.endswith(".DE"): return "XETR:" + t[:-3]
    if t.endswith(".PA"): return "EURONEXT:" + t[:-3]
    if t.endswith(".L"): return "LSE:" + t[:-2]
    if t.endswith(".MI"): return "MIL:" + t[:-3]
    if t.endswith(".AS"): return "EURONEXT:" + t[:-3]
    ind = {"^IBEX": "BME:IBC", "^GSPC": "SP:SPX", "^NDX": "NASDAQ:NDX", "^DJI": "DJ:DJI", "^GDAXI": "XETR:DAX",
           "^FCHI": "EURONEXT:PX1", "^STOXX50E": "TVC:SX5E", "^FTSE": "TVC:UKX", "^N225": "TVC:NI225", "^VIX": "TVC:VIX",
           "GC=F": "OANDA:XAUUSD", "SI=F": "OANDA:XAGUSD", "CL=F": "TVC:USOIL", "BZ=F": "TVC:UKOIL", "NG=F": "TVC:NATURALGAS",
           "HG=F": "COMEX:HG1!", "PL=F": "OANDA:XPTUSD", "PA=F": "OANDA:XPDUSD"}
    if t in ind: return ind[t]
    if t.startswith("CT:"): return ""
    if "." in t or "^" in t or "=" in t: return ""
    return t   # acciones de EE. UU.: TradingView las encuentra por el ticker

def descarga_ct(simbolo):
    """Velas de cTrader (cuenta demo de Spotware) de un símbolo, en el mismo formato que las de Yahoo."""
    import ctrader_api as ct
    from ctrader_velas import a_df
    access, _ = ct.token(renovar=False)
    c, cuenta, _ = ct.conecta(access)
    series = {}
    try:
        sid = ct.simbolos(c, cuenta).get(simbolo)
        if not sid:
            print("cTrader no tiene", simbolo); return None
        ahora = int(time.time() * 1000)
        for mins, per, dias in [(5, "M5", 15), (15, "M15", 30), (30, "M30", 60), (60, "H1", 730)]:
            try:
                d = a_df(ct.velas(c, cuenta, sid, per, ahora - dias * 86400000, ahora))
                if d is not None and len(d): series[mins] = d
            except Exception as ex:
                print(f"cTrader sin {simbolo} {per}: {ex}")
    finally:
        c.cierra()
    return completa(series)

def completa(series):
    """Saca H1 de las velas de 5/15/30 min si hace falta (valores recién salidos a bolsa) y H2/H4/H8 de H1."""
    if 60 not in series or len(series[60]) < 50:
        for m in (30, 15, 5):
            if m in series and len(series[m]):
                h1 = series[m].resample("1h", origin="epoch", label="left", closed="left").agg(
                    {"Open": "first", "High": "max", "Low": "min", "Close": "last"}).dropna()
                if 60 not in series or len(h1) > len(series[60]): series[60] = h1
                break
    if 60 in series:
        for m2, regla in AGRUPAR:
            series[m2] = series[60].resample(regla, origin="epoch", label="left", closed="left").agg(
                {"Open": "first", "High": "max", "Low": "min", "Close": "last"}).dropna()
    # Basta con unas pocas velas: así sale también lo que acaba de empezar a cotizar (p. ej. una salida a bolsa)
    if 60 not in series or len(series[60]) < 2:
        return None
    return series

def descarga(ticker):
    if ticker.startswith("ct:"):
        return descarga_ct(ticker[3:])
    tk = yf.Ticker(ticker)
    series = {}
    for intervalo, periodo, mins in [("5m", "60d", 5), ("15m", "60d", 15), ("30m", "60d", 30), ("1h", "730d", 60)]:
        for intento in range(2):
            try:
                d = tk.history(period=periodo, interval=intervalo, auto_adjust=False)
                if len(d): series[mins] = limpia(d)
                break
            except Exception as ex:
                print(f"Error {ticker} {intervalo}: {ex}"); time.sleep(5)
    return completa(series)

def main():
    q = sys.argv[1] if len(sys.argv) > 1 else ""
    ident = sys.argv[2] if len(sys.argv) > 2 else ""
    ahora = int(time.time())
    res = {"id": ident, "q": q, "hora": ahora, "ok": False}
    cands = candidatos(q) if q.strip() else []
    res["alternativas"] = [{"ticker": t, "nombre": n, "tipo": ti, "bolsa": b} for t, n, ti, b in cands[:8]]
    for t, n, ti, b in cands[:4]:          # si el primero no tiene datos, prueba los siguientes
        series = descarga(t)
        if not series: continue
        sim = nombre_archivo(t)
        sal = {"actualizado": ahora, "tf": {}, "radar": {}, "giro": {}, "ticker": t, "nombre": n or t, "tv": simbolo_tv(t)}
        for mins, d in series.items():
            sal["tf"][str(mins)] = a_lista(d)
        desde = min((v[0][0] for v in sal["tf"].values() if v), default=0)
        for mins, d in series.items():
            try: sal["radar"][str(mins)] = cambios(d, mins, ahora, desde)
            except Exception as ex: print(f"Sin radar {t} {mins}: {ex}")
            try:
                g = precio_giro(d, mins, ahora)
                if g: sal["giro"][str(mins)] = g
            except Exception as ex: print(f"Sin giro {t} {mins}: {ex}")
        with open(f"velas/{sim}.json", "w") as f:
            json.dump(sal, f, separators=(",", ":"))
        res.update({"ok": True, "sim": sim, "ticker": t, "nombre": n or t, "tipo": ti, "bolsa": b, "tv": sal["tv"]})
        print(f"Encontrado: {t} ({n}) -> velas/{sim}.json")
        break
    if not res["ok"]:
        res["error"] = "No he encontrado ese valor o Yahoo no tiene velas de él."
        print(res["error"])
    with open("busqueda.json", "w") as f:
        json.dump(res, f, ensure_ascii=False, separators=(",", ":"))

if __name__ == "__main__":
    main()
