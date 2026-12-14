"""Kierunki rynków: pobiera notowania, liczy prognozy, rozlicza dziennik i tworzy raport HTML.

Użycie:  python prognozy.py [--chmura] [--bez-pobierania] [--nie-otwieraj] [--harmonogram]
  --chmura  tryb GitHub Actions: raport do docs/index.html (GitHub Pages) i docs/archiwum/
"""
import configparser
import csv
import datetime as dt
import os
import pathlib
import re
import sys
import traceback
import webbrowser

import silnik
import zrodla
import raport

KAT = os.path.dirname(os.path.abspath(__file__))
P_DANE = os.path.join(KAT, "dane")
P_RAP = os.path.join(KAT, "raporty")
P_DZ = os.path.join(KAT, "dziennik.csv")
POLA_DZ = ["instrument", "data_prognozy", "horyzont_sesji", "kierunek", "trafnosc_modelu",
           "wartosc_bazowa", "data_rozliczenia", "wartosc_koncowa", "wynik"]
MAX_SESJI = 2500


def ustawienia():
    c = configparser.ConfigParser()
    c.read(os.path.join(KAT, "ustawienia.ini"), encoding="utf-8")
    return dict(
        lata=c.getint("ogolne", "lata_historii", fallback=10),
        stooq_apikey=(os.environ.get("STOOQ_APIKEY") or c.get("stooq", "apikey", fallback="")).strip(),
    )


def instrumenty():
    out = []
    with open(os.path.join(KAT, "instrumenty.csv"), encoding="utf-8-sig") as f:
        for r in csv.reader(f, delimiter=";"):
            if not r or not r[0].strip() or r[0].strip().startswith("#") or r[0].strip().lower() == "nazwa":
                continue
            r = [x.strip() for x in r] + [""] * 5
            out.append(dict(nazwa=r[0], rynek=r[1].lower() or "inne", rentownosc=r[2].lower().startswith("rent"),
                            zrodlo=r[3], symbol=r[4]))
    return out


def plik_cache(i):
    return os.path.join(P_DANE, re.sub(r"[^A-Za-z0-9_.-]+", "_", f"{i['zrodlo']}_{i['symbol']}") + ".csv")


def wczytaj_dziennik():
    if not os.path.exists(P_DZ):
        return []
    with open(P_DZ, encoding="utf-8-sig") as f:
        return list(csv.DictReader(f, delimiter=";"))


def zapisz_dziennik(rows):
    tmp = P_DZ + ".tmp"
    with open(tmp, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=POLA_DZ, delimiter=";")
        w.writeheader()
        w.writerows(rows)
    os.replace(tmp, P_DZ)


def aktualizuj_dziennik(dz, nazwa, daty, wart, A):
    """Dopisuje dzisiejsze prognozy i rozlicza te, których horyzont minął."""
    ost = daty[-1]
    istn = {(r["instrument"], r["data_prognozy"], r["horyzont_sesji"]) for r in dz}
    for w in A["wyniki"]:
        k = (nazwa, ost, str(w["H"]["h"]))
        if k not in istn and w["kierunek"] != 0:
            dz.append(dict(instrument=nazwa, data_prognozy=ost, horyzont_sesji=w["H"]["h"],
                           kierunek="wzrost" if w["kierunek"] > 0 else "spadek",
                           trafnosc_modelu=f"{w['trafnosc']:.3f}", wartosc_bazowa=repr(wart[-1]),
                           data_rozliczenia="", wartosc_koncowa="", wynik="oczekuje"))
    idx = {d: i for i, d in enumerate(daty)}
    for r in dz:
        if r["instrument"] != nazwa or r["wynik"] != "oczekuje":
            continue
        i = idx.get(r["data_prognozy"])
        if i is None:
            prz = [j for j, d in enumerate(daty) if d <= r["data_prognozy"]]
            if not prz:
                continue
            i = prz[-1]
        h = int(r["horyzont_sesji"])
        if i + h < len(daty):
            zm = wart[i + h] - float(r["wartosc_bazowa"])
            kier = 1 if r["kierunek"] == "wzrost" else -1
            r["data_rozliczenia"] = daty[i + h]
            r["wartosc_koncowa"] = repr(wart[i + h])
            r["wynik"] = "bez zmian" if zm == 0 else ("trafiona" if zm * kier > 0 else "chybiona")


def main(argv):
    bez_pob = "--bez-pobierania" in argv
    chmura = "--chmura" in argv
    harm = "--harmonogram" in argv or chmura
    otworz = not ("--nie-otwieraj" in argv or harm)
    os.makedirs(P_DANE, exist_ok=True)
    os.makedirs(P_RAP, exist_ok=True)
    U = ustawienia()
    od = (dt.date.today() - dt.timedelta(days=365 * U["lata"] + 30)).isoformat()
    dz = wczytaj_dziennik()
    wyniki, bledy, pominiete = [], [], []
    lista = instrumenty()
    print(f"Kierunki rynków – {dt.datetime.now():%Y-%m-%d %H:%M}, instrumentów: {len(lista)}\n")
    for ins in lista:
        nazwa = ins["nazwa"]
        pc = plik_cache(ins)
        dane = zrodla.wczytaj_cache(pc)
        if ins["zrodlo"].lower() == "stooq" and not U["stooq_apikey"] and not dane:
            pominiete.append(nazwa)
            continue
        if not bez_pob and not (ins["zrodlo"].lower() == "stooq" and not U["stooq_apikey"]):
            try:
                od_i = od
                if dane and ins["zrodlo"].lower() == "nbp":
                    od_i = (dt.date.fromisoformat(max(dane)) - dt.timedelta(days=14)).isoformat()
                nowe = zrodla.pobierz(ins, od_i, U, KAT)
                dane.update(dict(nowe))
                zrodla.zapisz_cache(pc, dane)
            except Exception as e:
                msg = str(e) or e.__class__.__name__
                bledy.append((nazwa, msg + (" (użyto danych zapisanych wcześniej)" if dane else "")))
                print(f"  ! {nazwa}: {msg}")
        if not dane:
            continue
        pary = sorted(dane.items())
        if not ins["rentownosc"]:
            pary = [p for p in pary if p[1] > 0]
        pary = pary[-MAX_SESJI:]
        daty, wart = [p[0] for p in pary], [p[1] for p in pary]
        try:
            A = silnik.analizuj(wart, ins["rentownosc"])
        except Exception as e:
            bledy.append((nazwa, str(e)))
            print(f"  ! {nazwa}: {e}")
            continue
        aktualizuj_dziennik(dz, nazwa, daty, wart, A)
        wyniki.append(dict(ins=ins, daty=daty, wart=wart, A=A))
        print(f"  {nazwa:<34} {daty[-1]}  " + "  ".join(
            f"{w['H']['n']}: {'↑' if w['kierunek'] > 0 else '↓' if w['kierunek'] < 0 else '→'} {w['trafnosc']:.0%}"
            for w in A["wyniki"]))
    if pominiete:
        bledy.append(("Stooq", f"pominięto {len(pominiete)} instrumenty bez klucza Stooq: " + ", ".join(pominiete)))
    zapisz_dziennik(dz)
    html = raport.zbuduj(wyniki, dz, bledy)
    p = os.path.join(P_RAP, f"raport_{dt.date.today():%Y-%m-%d}.html")
    for q in (p, os.path.join(KAT, "raport_najnowszy.html")):
        with open(q, "w", encoding="utf-8") as f:
            f.write(html)
    if chmura:
        P_DOC = os.path.join(KAT, "docs")
        P_ARCH = os.path.join(P_DOC, "archiwum")
        os.makedirs(P_ARCH, exist_ok=True)
        open(os.path.join(P_DOC, ".nojekyll"), "w").close()
        for q in (os.path.join(P_DOC, "index.html"), os.path.join(P_ARCH, f"raport_{dt.date.today():%Y-%m-%d}.html")):
            with open(q, "w", encoding="utf-8") as f:
                f.write(html)
        for stary in sorted(os.listdir(P_ARCH))[:-90]:
            os.remove(os.path.join(P_ARCH, stary))
        if os.path.exists(p):
            os.remove(p)
    print(f"\nRaport: {p}")
    if otworz:
        webbrowser.open(pathlib.Path(KAT, "raport_najnowszy.html").as_uri())


if __name__ == "__main__":
    try:
        main(sys.argv[1:])
    except Exception:
        traceback.print_exc()
        with open(os.path.join(KAT, "bledy.log"), "a", encoding="utf-8") as f:
            f.write(f"\n--- {dt.datetime.now()}\n{traceback.format_exc()}")
        sys.exit(1)
