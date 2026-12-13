"""
VIGILANTE BOT MAYORÍA + MACD by Lorenzo (13/12/2026)
Mira M30, H1, H2, H4 y H8 con los 4 indicadores de siempre (los mismos del radar).
«Última temporalidad cambiada» = la que cambió de estado más recientemente (si empatan, la más corta).
Su MACD = línea MACD (12, 26, 9) frente al cero, en su última vela ya cerrada (estudio 13/12: la mejor).
13/12/2026: la temporalidad se FIJA al entrar y la salida mira SOLO el MACD de esa temporalidad.
  - ABRE LARGO:  TODAS (5 de 5) ALCISTAS y ese MACD positivo.
  - CIERRA LARGO: el MACD de la temporalidad de la entrada negativo.
  - ABRE CORTO:  TODAS BAJISTAS y ese MACD negativo.
  - CIERRA CORTO: el MACD de la temporalidad de la entrada positivo.
  - Si al cerrar ya se cumple lo contrario, da la vuelta en ese mismo momento.
Se revisa al cierre de cada vela de M30. Es el mismo algoritmo que dibuja el gráfico de la app.

No guarda posiciones: en cada ejecución vuelve a simular vela a vela los últimos días y avisa de las
señales nuevas que todavía no se hayan avisado. Solo guarda la hora del último aviso (estado_bot_macd.json).
"""
import sys, json, os, time
import numpy as np, pandas as pd
from vigilante_commodities import estados_serie, descargar, hora, enviar, ema   # importa también fuente_ctrader

NOMBRE = "BOT MAYORÍA + MACD"
MERCADOS = {"ORO": "GC=F", "PLATA": "SI=F", "BITCOIN": "BTC-USD", "PETRÓLEO WTI": "CL=F",
            "PLATINO": "PL=F", "PALADIO": "PA=F", "ETHEREUM": "ETH-USD",
            "EUR/USD": "EURUSD=X", "EUR/GBP": "EURGBP=X", "EUR/JPY": "EURJPY=X",
            "GBP/USD": "GBPUSD=X", "USD/CNH": "USDCNH=X", "EUR/CNH": "EURCNH=X", "USD/CHF": "USDCHF=X",
            "GBP/CHF": "GBPCHF=X", "EUR/CHF": "EURCHF=X", "USD/JPY": "USDJPY=X",
            "EUR/CAD": "EURCAD=X", "EUR/AUD": "EURAUD=X", "GBP/CAD": "GBPCAD=X",
            "GBP/AUD": "GBPAUD=X", "GBP/JPY": "GBPJPY=X"}
FOREX = {m for m in MERCADOS if "/" in m}
TFS = [("M30", 30), ("H1", 60), ("H2", 120), ("H4", 240), ("H8", 480)]
DIAS_SIM = 25                          # días de M30 que se re-simulan en cada ejecución
VENTANA_H = 8                          # se avisan señales de como mucho hace 8 h (por retrasos de GitHub)
ESTADO = os.path.join(os.path.dirname(os.path.abspath(__file__)), "estado_bot_macd.json")

# 13/12/2026: «--materias» = BOT MATERIAS PRIMAS + MACD: la MISMA estrategia, solo en oro, plata, platino,
# paladio, petróleo, bitcoin y ethereum (en la simulación de 16 meses las divisas perdían). Se ejecuta solo cada 4 h.
if "--materias" in sys.argv:
    NOMBRE = "BOT MATERIAS PRIMAS + MACD"
    MERCADOS = {m: t for m, t in MERCADOS.items() if m not in FOREX}
    ESTADO = os.path.join(os.path.dirname(os.path.abspath(__file__)), "estado_bot_materias.json")


def simular(series):
    """Devuelve (eventos, último estado)."""
    tablas = []
    for nombre, mins in TFS:
        s = series[nombre]
        cierre = (s.index + pd.Timedelta(minutes=mins)).values
        st = estados_serie(s.values)
        # desde cuándo tiene cada vela su estado (cierre de la vela donde empezó)
        desde = np.empty(len(st), dtype=cierre.dtype)
        for k in range(len(st)):
            desde[k] = cierre[k] if k == 0 or st[k] != st[k - 1] else desde[k - 1]
        c = np.asarray(s.values, dtype=float)
        linea = ema(c, 12) - ema(c, 26)
        macd = linea                          # línea MACD (por encima/debajo del cero)
        tablas.append((nombre, cierre, st, desde, macd))

    base, bmins = TFS[0]
    tiempos = series[base].index + pd.Timedelta(minutes=bmins)
    precios = series[base].values
    inicio = tiempos[-1] - pd.Timedelta(days=DIAS_SIM)
    mitad = len(TFS) / 2

    eventos = []; pos = 0; entrada = None; ult = None; kpos = None
    for t, precio in zip(tiempos, precios):
        if t < inicio:
            continue
        t64 = t.to_datetime64()
        est, des, mac = [], [], []
        for nombre, cierre, st, desde, macd in tablas:
            k = np.searchsorted(cierre, t64, side="right") - 1
            if k < 0:
                break
            est.append(int(st[k])); des.append(desde[k]); mac.append(float(macd[k]))
        if len(est) < len(TFS):
            continue
        u = 0
        for i in range(1, len(des)):
            if des[i] > des[u]:
                u = i
        m = mac[u]; tf_u = TFS[u][0]
        nL = sum(1 for e in est if e == 1); nC = sum(1 for e in est if e == -1)
        info = {"est": est, "tf": tf_u, "macd": m, "nL": nL, "nC": nC}
        if pos != 0:
            ms = mac[kpos]
            infs = {**info, "tf": TFS[kpos][0], "macd": ms}
            if pos == 1 and ms < 0:
                eventos.append({"t": t, "tipo": "CIERRA COMPRA", "precio": precio, "entrada": entrada, **infs})
                pos = 0; entrada = None; kpos = None
            elif pos == -1 and ms > 0:
                eventos.append({"t": t, "tipo": "CIERRA VENTA", "precio": precio, "entrada": entrada, **infs})
                pos = 0; entrada = None; kpos = None
        if pos == 0:
            if nL == len(TFS) and m > 0:   # 13/12/2026: TODAS del mismo color
                pos = 1; entrada = (t, precio); kpos = u
                eventos.append({"t": t, "tipo": "COMPRA", "precio": precio, **info})
            elif nC == len(TFS) and m < 0:
                pos = -1; entrada = (t, precio); kpos = u
                eventos.append({"t": t, "tipo": "VENDE", "precio": precio, **info})
        ult = {"t": t, "pos": pos, "entrada": entrada, "precio": precio, **info}
    return eventos, ult


def fmt(p, mercado):
    if mercado in FOREX:
        return f"{p:.3f}" if "JPY" in mercado else f"{p:.5f}"
    return f"{p:.3f}" if mercado == "PLATA" else f"{p:.2f}"


def txt_dif(dif, mercado):
    if mercado in FOREX:
        return f"unos {abs(dif) * (100 if 'JPY' in mercado else 10000):.0f} pips"
    return f"unos {fmt(abs(dif), mercado)} por unidad"


def txt_por(ev):
    """Por qué: cuántas temporalidades van en cada sentido y el MACD de la última cambiada."""
    # sin las palabras alcista/bajista: la app colorea cada línea por esas palabras y por LARGO/CORTO
    return (f"verdes {ev['nL']}/{len(TFS)}, rojas {ev['nC']}/{len(TFS)} · "
            f"MACD de {ev['tf']} {'positivo' if ev['macd'] > 0 else 'negativo'}")


ETIQUETA = {"COMPRA": "ABRE LARGO", "VENDE": "ABRE CORTO",
            "CIERRA COMPRA": "CIERRA LARGO", "CIERRA VENTA": "CIERRA CORTO"}


def mensaje(mercado, ev):
    p = fmt(ev["precio"], mercado)
    if ev["tipo"] == "COMPRA":
        cuerpo = f"🟢 ABRE LARGO en {mercado} ahora (entrar comprando).\nPrecio aproximado: {p}\n{txt_por(ev)}\n(Señal de las {hora(ev['t'])})"
        tag = "green_circle"
    elif ev["tipo"] == "VENDE":
        cuerpo = f"🔴 ABRE CORTO en {mercado} ahora (entrar vendiendo).\nPrecio aproximado: {p}\n{txt_por(ev)}\n(Señal de las {hora(ev['t'])})"
        tag = "red_circle"
    else:
        t0, p0 = ev["entrada"]
        dif = ev["precio"] - p0 if ev["tipo"] == "CIERRA COMPRA" else p0 - ev["precio"]
        que = "LARGO" if ev["tipo"] == "CIERRA COMPRA" else "CORTO"
        cuerpo = (f"🔔 CIERRA el {que} de {mercado} ahora (solo cerrar, no abrir nada).\n"
                  f"Abierto el {hora(t0)} a {fmt(p0, mercado)}\nPrecio aproximado: {p}\n"
                  f"{'Ganas' if dif >= 0 else 'Pierdes'} {txt_dif(dif, mercado)}\n{txt_por(ev)}\n(Señal de las {hora(ev['t'])})")
        tag = "bell"
    return f"VIGILANTE {NOMBRE}: {ETIQUETA[ev['tipo']]} {mercado}", cuerpo, "urgent", tag


def main():
    prueba = "--prueba" in sys.argv
    ahora = pd.Timestamp.now(tz="UTC")
    try:
        estado = json.load(open(ESTADO, encoding="utf-8"))
    except Exception:
        estado = {}

    resumen = []
    for mercado, ticker in MERCADOS.items():
        try:
            series = descargar(ticker, ahora)
        except Exception as ex:
            print(f"Error descargando {mercado}:", ex); series = None
        if series is None:
            print(f"Sin datos para {mercado}"); continue
        eventos, ult = simular(series)

        ultimo = pd.Timestamp(estado[mercado]) if mercado in estado else ahora - pd.Timedelta(hours=1)
        limite = max(ultimo, ahora - pd.Timedelta(hours=VENTANA_H))
        nuevos = [e for e in eventos if e["t"] > limite]
        for ev in nuevos:
            enviar(*mensaje(mercado, ev))
        if nuevos:
            estado[mercado] = nuevos[-1]["t"].isoformat()
        elif mercado not in estado and eventos:
            estado[mercado] = eventos[-1]["t"].isoformat()

        if not ult:
            continue
        por = txt_por(ult)
        if ult["pos"] == 0:
            cie = eventos[-1] if eventos and eventos[-1]["tipo"].startswith("CIERRA") else None
            if cie and ahora - pd.Timestamp(cie["t"]) <= pd.Timedelta(hours=48):
                t0, p0 = cie["entrada"]
                dif = cie["precio"] - p0 if cie["tipo"] == "CIERRA COMPRA" else p0 - cie["precio"]
                que = "LARGO" if cie["tipo"] == "CIERRA COMPRA" else "CORTO"
                linea = (f"{mercado}: 🔔 CIERRA EL {que}. El sistema lo cerró el {hora(cie['t'])} a {fmt(cie['precio'], mercado)} "
                         f"(abierto el {hora(t0)} a {fmt(p0, mercado)}, {'ganas' if dif >= 0 else 'pierdes'} {txt_dif(dif, mercado)}). "
                         f"Si aún lo tienes abierto, ciérralo. Ahora: {por}.")
            else:
                linea = f"{mercado}: No hay nada abierto ({por}). Espera el próximo aviso."
        else:
            t0, p0 = ult["entrada"]
            que = "LARGO" if ult["pos"] == 1 else "CORTO"
            dif = ult["precio"] - p0 if ult["pos"] == 1 else p0 - ult["precio"]
            linea = (f"{mercado}: El sistema está en {que} desde el {hora(t0)} a {fmt(p0, mercado)} "
                     f"(ahora {fmt(ult['precio'], mercado)}, {'ganando' if dif >= 0 else 'perdiendo'} {txt_dif(dif, mercado)}; {por}). "
                     f"Si no entraste, no entres ahora: espera al próximo aviso.")
        resumen.append(linea)

    print("\n".join(resumen))
    mitad = (len(resumen) + 1) // 2
    partes = [p for p in ("\n\n".join(resumen[:mitad]), "\n\n".join(resumen[mitad:])) if p]

    def mandar(titulo, prio, tag):
        n = len(partes)
        for i in range(n, 0, -1):
            enviar(titulo + (f" ({i}/{n})" if n > 1 else ""), partes[i - 1], prio, tag)
            time.sleep(2)

    if prueba:
        mandar(f"VIGILANTE {NOMBRE}: estado actual", "default", "white_check_mark")
    elif "--resumen" in sys.argv:
        mandar(f"VIGILANTE {NOMBRE}: resumen diario", "default", "sunrise")

    json.dump(estado, open(ESTADO, "w", encoding="utf-8"), indent=1)


if __name__ == "__main__":
    main()
