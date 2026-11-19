# Lista de símbolos de cTrader (cuenta demo de Spotware) para BUSCAR VALOR de la app BOLSA-LORENZITO.
# Guarda ctrader_simbolos.json: [[nombre, descripción], ...]. lista.py busca en ella sin conectarse a cTrader.
import json
import ctrader_api as ct

def main():
    access, _ = ct.token(renovar=False)
    c, cuenta, _ = ct.conecta(access)
    try:
        r = c.pide(ct.SYMBOLS, {"ctidTraderAccountId": cuenta["ctidTraderAccountId"]}, ct.SYMBOLS_R)
    finally:
        c.cierra()
    sal = sorted({(s.get("symbolName") or "", s.get("description") or "") for s in r.get("symbol", [])
                  if s.get("enabled", True) and s.get("symbolName")})
    with open("ctrader_simbolos.json", "w") as f:
        json.dump([list(x) for x in sal], f, ensure_ascii=False, separators=(",", ":"))
    print(len(sal), "símbolos de cTrader guardados")

if __name__ == "__main__":
    main()
