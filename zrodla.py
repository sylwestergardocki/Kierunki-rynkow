"""Pobieranie notowań: Yahoo Finance, FRED, NBP, Stooq i pliki CSV z dysku."""
import csv
import datetime as dt
import io
import os
import re

UA = {"User-Agent": "Mozilla/5.0 (KierunkiRynkow)"}


class BladZrodla(Exception):
    pass


def _requests():
    try:
        import requests
        return requests
    except ImportError:
        raise BladZrodla("brak biblioteki requests (uruchom program przez uruchom.bat / uruchom.command)")


def parsuj_csv(txt):
    """Rozpoznaje kolumnę daty i zamknięcia w CSV (Stooq, Yahoo, FRED, NBP, EBC, Excel)."""
    lines = [l for l in txt.lstrip("\ufeff").splitlines() if l.strip()]
    if len(lines) < 3:
        raise BladZrodla("plik ma za mało wierszy")
    hd = lines[0]
    dl = "\t" if "\t" in hd else (";" if hd.count(";") > hd.count(",") else ",")
    H = [h.strip().strip('"').lower() for h in hd.split(dl)]
    di = next((i for i, h in enumerate(H) if re.search(r"data|date|time|dzie", h)), 0)
    ci = next((i for i, h in enumerate(H) if i != di and "adj" in h), None)
    if ci is None:
        ci = next((i for i, h in enumerate(H) if i != di and re.search(r"zamkn|close|kurs|value|price|cena|mid|rate|warto", h)), len(H) - 1)
    out = {}
    for line in lines[1:]:
        c = line.split(dl)
        if len(c) <= max(di, ci):
            continue
        d = _data(c[di])
        q = _liczba(c[ci])
        if d and q is not None:
            out[d] = q
    return sorted(out.items())


def _data(s):
    s = s.strip().strip('"')
    m = re.match(r"^(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})", s) or re.match(r"^(\d{4})(\d{2})(\d{2})$", s)
    if m:
        y, mo, d = m.groups()
    else:
        m = re.match(r"^(\d{1,2})[.\-/](\d{1,2})[.\-/](\d{4})", s)
        if not m:
            return None
        d, mo, y = m.groups()
    try:
        return dt.date(int(y), int(mo), int(d)).isoformat()
    except ValueError:
        return None


def _liczba(s):
    s = s.strip().strip('"').replace(" ", "").replace("\xa0", "")
    if "," in s and "." not in s:
        s = s.replace(",", ".")
    try:
        q = float(s)
    except ValueError:
        return None
    return q if q == q else None


def yahoo(symbol, od):
    try:
        import yfinance as yf
    except ImportError:
        raise BladZrodla("brak biblioteki yfinance")
    df = yf.download(symbol, start=od, interval="1d", auto_adjust=True, progress=False, threads=False)
    if df is None or df.empty:
        raise BladZrodla(f"Yahoo nie zwróciło danych dla {symbol}")
    col = df["Close"]
    if hasattr(col, "columns"):
        col = col.iloc[:, 0]
    return [(i.date().isoformat(), float(v)) for i, v in col.dropna().items()]


def fred(symbol, od):
    r = _requests().get("https://fred.stlouisfed.org/graph/fredgraph.csv", params={"id": symbol, "cosd": od}, headers=UA, timeout=30)
    if r.status_code != 200 or "<html" in r.text[:200].lower():
        raise BladZrodla(f"FRED: błąd {r.status_code} dla {symbol}")
    return parsuj_csv(r.text)


def nbp(kod, od, tabela="a"):
    req = _requests()
    start = dt.date.fromisoformat(od)
    koniec = dt.date.today()
    out = []
    while start <= koniec:
        stop = min(start + dt.timedelta(days=360), koniec)
        url = f"https://api.nbp.pl/api/exchangerates/rates/{tabela}/{kod.lower()}/{start}/{stop}/?format=json"
        r = req.get(url, headers=UA, timeout=30)
        if r.status_code == 200:
            out += [(x["effectiveDate"], float(x["mid"])) for x in r.json().get("rates", [])]
        elif r.status_code != 404:
            raise BladZrodla(f"NBP: błąd {r.status_code} dla {kod}")
        start = stop + dt.timedelta(days=1)
    if not out:
        raise BladZrodla(f"NBP nie zwróciło kursów dla {kod}")
    return out


def stooq(symbol, od, apikey):
    if not apikey:
        raise BladZrodla("Stooq wymaga klucza: zmienna środowiskowa STOOQ_APIKEY albo pole apikey w ustawienia.ini")
    p = {"s": symbol.lower(), "i": "d", "d1": od.replace("-", ""), "d2": dt.date.today().strftime("%Y%m%d"), "apikey": apikey}
    r = _requests().get("https://stooq.pl/q/d/l/", params=p, headers=UA, timeout=30)
    t = r.text
    if r.status_code != 200 or "<html" in t[:300].lower() or "apikey" in t[:300].lower():
        raise BladZrodla(f"Stooq odrzucił zapytanie dla {symbol} (sprawdź klucz)")
    if t.strip().lower().startswith("brak danych") or t.strip().lower().startswith("no data"):
        raise BladZrodla(f"Stooq: brak danych dla {symbol}")
    return parsuj_csv(t)


def plik(sciezka, katalog):
    p = sciezka if os.path.isabs(sciezka) else os.path.join(katalog, sciezka)
    if not os.path.exists(p):
        raise BladZrodla(f"nie ma pliku {p}")
    with open(p, encoding="utf-8-sig", errors="replace") as f:
        return parsuj_csv(f.read())


def pobierz(instr, od, ustawienia, katalog):
    z = instr["zrodlo"].lower()
    s = instr["symbol"]
    if z == "yahoo":
        return yahoo(s, od)
    if z == "fred":
        return fred(s, od)
    if z == "nbp":
        return nbp(s, od)
    if z == "stooq":
        return stooq(s, od, ustawienia.get("stooq_apikey", ""))
    if z == "plik":
        return plik(s, katalog)
    raise BladZrodla(f"nieznane źródło „{instr['zrodlo']}”")


def wczytaj_cache(p):
    if not os.path.exists(p):
        return {}
    with open(p, encoding="utf-8") as f:
        return {r[0]: float(r[1]) for r in csv.reader(f) if len(r) == 2 and r[0][:1].isdigit()}


def zapisz_cache(p, dane):
    with open(p, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["data", "wartosc"])
        for d, v in sorted(dane.items()):
            w.writerow([d, repr(v)])
