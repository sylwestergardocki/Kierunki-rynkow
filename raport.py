"""Raport HTML (jeden plik, bez połączeń z internetem)."""
import datetime as dt
import html
import math

from silnik import HORYZONTY, MODELE

RYNKI = [("akcje", "Akcje i indeksy"), ("obligacje", "Obligacje"), ("forex", "Forex"), ("inne", "Inne")]
e = html.escape


def liczba(v, rent=False):
    k = 2 if rent else (4 if abs(v) < 10 else 2 if abs(v) < 1000 else 1)
    return f"{v:,.{k}f}".replace(",", " ").replace(".", ",")


def proc(p):
    return f"{round(p * 100)}%"


def slowo(kier, rent):
    if rent:
        return {1: "↑ rentowność w górę", -1: "↓ rentowność w dół"}.get(kier, "→ bez przewagi")
    return {1: "↑ wzrost", -1: "↓ spadek"}.get(kier, "→ bez przewagi")


def komorka(w, rent):
    k = w["kierunek"]
    slaba = w["n_trafnosci"] < 30 or w["trafnosc"] < .5
    kl = "mut" if (k == 0 or slaba) else ("up" if k > 0 else "dn")
    uw = "słabe lub sprzeczne sygnały" if k == 0 else "za krótka historia" if w["n_trafnosci"] < 30 else ("poniżej 50%, niewiarygodny" if w["trafnosc"] < .5 else f"trafność {proc(w['trafnosc'])}")
    return f'<td class="c {kl}"><b>{slowo(k, rent)}</b><span>{uw}</span><span class="z">{liczba(w["od"], rent)} – {liczba(w["do"], rent)}</span></td>'


def wykres(r, W=760, H=230):
    daty, wart, A = r["daty"], r["wart"], r["A"]
    rent = r["ins"]["rentownosc"]
    n = len(wart)
    K = min(250, n)
    vals = wart[-K:]
    w21 = A["wyniki"][-1]
    h = 21
    x0 = A["x"][-1]
    inv = A["inv"]
    cone = [(float(inv(x0 - w21["sd1"] * math.sqrt(k))), float(inv(x0 + w21["sd1"] * math.sqrt(k)))) for k in range(h + 1)]
    lo = min(min(vals), min(c[0] for c in cone))
    hi = max(max(vals), max(c[1] for c in cone))
    pd = (hi - lo) * .06 or 1
    lo, hi = lo - pd, hi + pd
    pl, pr, pt, pb = 4, 70, 8, 24
    T = K - 1 + h
    X = lambda i: pl + i / T * (W - pl - pr)
    Y = lambda v: pt + (1 - (v - lo) / (hi - lo)) * (H - pt - pb)
    kol = "var(--up)" if w21["kierunek"] > 0 else "var(--dn)" if w21["kierunek"] < 0 else "var(--mut)"
    g = ""
    for j in range(5):
        v = lo + pd + (hi - lo - 2 * pd) * j / 4
        g += f'<line x1="{pl}" x2="{W-pr}" y1="{Y(v):.1f}" y2="{Y(v):.1f}" stroke="var(--line)"/><text x="{W-pr+6}" y="{Y(v)+4:.1f}">{liczba(v, rent)}</text>'
    line = "".join(f"{'L' if i else 'M'}{X(i):.1f} {Y(v):.1f}" for i, v in enumerate(vals))
    poly = " ".join(f"{X(K-1+i):.1f},{Y(c[1]):.1f}" for i, c in enumerate(cone)) + " " + " ".join(
        f"{X(K-1+i):.1f},{Y(c[0]):.1f}" for i, c in reversed(list(enumerate(cone))))
    return (f'<svg viewBox="0 0 {W} {H}" class="ch" role="img" aria-label="Kurs i zakres prognozy na miesiąc">{g}'
            f'<polygon points="{poly}" fill="{kol}" opacity=".18"/><line x1="{X(K-1):.1f}" x2="{X(K-1):.1f}" y1="{pt}" y2="{H-pb}" stroke="var(--mut)" stroke-dasharray="3 4"/>'
            f'<path d="{line}" fill="none" stroke="var(--ink)" stroke-width="1.5"/>'
            f'<text x="{pl}" y="{H-6}">{e(daty[-K])}</text><text x="{X(K-1)-4:.1f}" y="{H-6}" text-anchor="end">{e(daty[-1])}</text>'
            f'<text x="{W-pr}" y="{H-6}" text-anchor="end" fill="{kol}">+21 sesji</text></svg>')


def tabela_testu(A):
    rows = MODELE + [("ens", "Zespół (ważony trafnością)"), ("base", "Naiwna: zawsze wzrost")]
    s = "<table class='t'><thead><tr><th>Model</th>" + "".join(f"<th class='n'>{H['n']}</th>" for H in HORYZONTY) + "</tr></thead><tbody>"
    for k, nm in rows:
        s += f"<tr class='{'ens' if k == 'ens' else ''}'><td>{nm}</td>"
        for w in A["wyniki"]:
            n_, c_ = w["st"][k]["all"]
            rn, rc = w["st"][k]["rec"]
            if not n_:
                s += "<td class='n'>–</td>"
                continue
            z = (c_ - n_ / 2) / math.sqrt(n_ / 4)
            s += f"<td class='n {'ok' if z > 2 and k != 'base' else ''}'><b>{proc(c_ / n_)}</b><span>n {n_} · ost. {proc(rc / rn) if rn else '–'}</span></td>"
        s += "</tr>"
    return s + "</tbody></table>"


def zbuduj(wyniki, dziennik, bledy):
    dzis = dt.date.today().isoformat()
    # podsumowanie główne
    tab = ""
    for kod, nazwa in RYNKI:
        grp = [r for r in wyniki if r["ins"]["rynek"] == kod or (kod == "inne" and r["ins"]["rynek"] not in dict(RYNKI))]
        if not grp:
            continue
        tab += f"<tr class='grp'><th colspan='{len(HORYZONTY) + 1}'>{nazwa}</th></tr>"
        for r in grp:
            rent = r["ins"]["rentownosc"]
            tab += (f"<tr><td class='i'><a href='#i{wyniki.index(r)}'>{e(r['ins']['nazwa'])}</a>"
                    f"<span>{e(r['daty'][-1])} · {liczba(r['wart'][-1], rent)}{'%' if rent else ''}</span></td>"
                    + "".join(komorka(w, rent) for w in r["A"]["wyniki"]) + "</tr>")
    # najmocniejsze sygnały
    sil = []
    for r in wyniki:
        for w in r["A"]["wyniki"]:
            if w["kierunek"] and w["n_trafnosci"] >= 30 and w["trafnosc"] >= .55:
                sil.append((w["trafnosc"], r, w))
    sil.sort(key=lambda t: -t[0])
    lead = "".join(f"<li><b>{e(r['ins']['nazwa'])}</b>, {w['H']['n'].lower()}: <span class='{'up' if w['kierunek'] > 0 else 'dn'}'>{slowo(w['kierunek'], r['ins']['rentownosc'])}</span>, trafność {proc(p)}</li>"
                   for p, r, w in sil[:8]) or "<li>Żaden instrument nie ma dziś sygnału o trafności co najmniej 55%.</li>"
    # dziennik
    rozl = [d for d in dziennik if d["wynik"] in ("trafiona", "chybiona")]
    oczek = sum(1 for d in dziennik if d["wynik"] == "oczekuje")
    dz_h = ""
    for H in HORYZONTY:
        g = [d for d in rozl if d["horyzont_sesji"] == str(H["h"])]
        c = sum(d["wynik"] == "trafiona" for d in g)
        dz_h += f"<div>{H['n']}<b>{proc(c / len(g)) if g else '–'}</b>{len(g)} rozliczonych</div>"
    instr = sorted({d["instrument"] for d in rozl})
    dz_t = ""
    if instr:
        dz_t = "<table class='t'><thead><tr><th>Instrument</th>" + "".join(f"<th class='n'>{H['n']}</th>" for H in HORYZONTY) + "</tr></thead><tbody>"
        for i in instr:
            dz_t += f"<tr><td>{e(i)}</td>"
            for H in HORYZONTY:
                g = [d for d in rozl if d["instrument"] == i and d["horyzont_sesji"] == str(H["h"])]
                c = sum(d["wynik"] == "trafiona" for d in g)
                dz_t += f"<td class='n'>{proc(c / len(g)) if g else '–'}<span>{len(g) or ''}</span></td>"
            dz_t += "</tr>"
        dz_t += "</tbody></table>"
    ost = sorted(rozl, key=lambda d: d["data_rozliczenia"], reverse=True)[:40]
    dz_l = "".join(f"<tr><td>{e(d['data_prognozy'])}</td><td>{e(d['instrument'])}</td><td class='n'>{e(d['horyzont_sesji'])}</td><td>{e(d['kierunek'])}</td><td>{e(d['data_rozliczenia'])}</td><td class='{'up' if d['wynik'] == 'trafiona' else 'dn'}'>{e(d['wynik'])}</td></tr>" for d in ost)
    # szczegóły
    det = ""
    for j, r in enumerate(wyniki):
        rent = r["ins"]["rentownosc"]
        det += (f"<details id='i{j}'><summary><b>{e(r['ins']['nazwa'])}</b> <span>{e(r['ins']['zrodlo'])}: {e(r['ins']['symbol'])} · {len(r['wart'])} sesji</span></summary>"
                f"<div class='fig'>{wykres(r)}</div><p class='mut s'>Wachlarz: typowy zakres ruchu w ciągu miesiąca (±1 odchylenie standardowe).{' Seria to rentowność: jej wzrost oznacza spadek cen obligacji.' if rent else ''}</p>"
                f"<div class='sc'>{tabela_testu(r['A'])}</div></details>")
    err = "".join(f"<li><b>{e(n)}</b>: {e(m)}</li>" for n, m in bledy)
    return f"""<!DOCTYPE html><html lang="pl"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="theme-color" content="#1d2bd8"><meta name="apple-mobile-web-app-title" content="Kierunki">
<title>Kierunki rynków {dzis}</title><style>
:root{{color-scheme:light dark;--bg:#fff;--ink:#14110f;--mut:#62646d;--line:#e2e3e8;--up:#1d2bd8;--dn:#b3311d;--soft:#f4f5f9}}
@media(prefers-color-scheme:dark){{:root{{--bg:#0d0e18;--ink:#ecebf3;--mut:#9c9eae;--line:#272a3c;--up:#8f9aff;--dn:#ff8b77;--soft:#151726}}}}
*{{box-sizing:border-box}}body{{margin:0;background:var(--bg);color:var(--ink);font:15px/1.5 Segoe UI,Inter,system-ui,sans-serif}}
.w{{max-width:1240px;margin:0 auto;padding:28px max(4vw,14px)}}h1,h2{{font-family:Georgia,Spectral,serif;font-weight:500;line-height:1.1;margin:0 0 .4em}}h1{{font-size:clamp(28px,4vw,42px)}}h2{{font-size:26px;margin-top:40px;padding-top:24px;border-top:1px solid var(--line)}}
.mut{{color:var(--mut)}}.s{{font-size:13px}}.up{{color:var(--up)}}.dn{{color:var(--dn)}}a{{color:inherit}}
table{{border-collapse:collapse;width:100%}}th,td{{padding:8px;border-bottom:1px solid var(--line);text-align:left;vertical-align:top}}th{{font-weight:500;font-size:13px;color:var(--mut)}}
td span{{display:block;font-size:12px;color:var(--mut);font-weight:400}}.n{{text-align:right;white-space:nowrap;font-variant-numeric:tabular-nums}}
td.c b{{font-weight:600;white-space:nowrap}}td.c .z{{font-variant-numeric:tabular-nums}}td.c.mut b{{color:var(--mut);font-weight:500}}
tr.grp th{{background:var(--soft);color:var(--ink);font-size:14px;font-weight:600}}td.i a{{font-weight:600;text-decoration:none}}
.sc{{overflow-x:auto}}.ok b{{color:var(--up)}}tr.ens td{{background:var(--soft)}}
.sum{{display:flex;flex-wrap:wrap;gap:8px 28px;margin:10px 0 18px}}.sum div{{font-size:13px;color:var(--mut)}}.sum b{{display:block;font-size:24px;color:var(--ink);font-family:Georgia,serif;font-weight:500}}
details{{border-top:1px solid var(--line);padding:10px 0}}summary{{cursor:pointer;font-size:17px}}summary span{{font-size:13px;color:var(--mut)}}
.ch{{width:100%;height:auto;font-size:11px;fill:var(--mut)}}.err{{color:var(--dn)}}ul.lead li{{margin:4px 0}}
@media(max-width:700px){{.sc,.main{{overflow-x:auto}}td.c span.z{{display:none}}}}
</style></head><body><div class="w">
<p class="mut s">Raport z {dzis} · {len(wyniki)} instrumentów · prognozy kierunku, nie rekomendacje inwestycyjne</p>
<h1>Kierunki rynków</h1>
<h3 style="font-weight:500;margin:18px 0 4px">Najmocniejsze sygnały dziś</h3><ul class="lead">{lead}</ul>
{f'<p class="err s">Problemy z pobraniem danych:</p><ul class="err s">{err}</ul>' if err else ''}
<h2>Prognozy dla wszystkich instrumentów</h2>
<p class="mut s">Trafność: odsetek trafionych prognoz zespołu modeli w ostatnich 250 rozliczonych przypadkach dla danego instrumentu i horyzontu. Zakres: typowy ruch w danym horyzoncie (około 2 na 3 przypadki). Wyszarzone: brak sygnału albo sygnał niewiarygodny.</p>
<div class="main sc"><table><thead><tr><th>Instrument</th>{''.join(f"<th>{H['n']}</th>" for H in HORYZONTY)}</tr></thead><tbody>{tab}</tbody></table></div>
<h2>Dziennik: jak sprawdzają się prognozy na żywo</h2>
<p class="mut s">Prognozy zapisywane przy każdym uruchomieniu i rozliczane po upływie horyzontu. Oczekuje na rozliczenie: {oczek}.</p>
<div class="sum">{dz_h}</div>
<div class="sc">{dz_t or '<p class="mut">Pierwsze prognozy zostaną rozliczone po kolejnych sesjach.</p>'}</div>
{f'<h3 style="font-weight:500;margin-top:20px">Ostatnio rozliczone</h3><div class="sc"><table class="t"><thead><tr><th>Prognoza z</th><th>Instrument</th><th class="n">Sesji</th><th>Kierunek</th><th>Rozliczona</th><th>Wynik</th></tr></thead><tbody>{dz_l}</tbody></table></div>' if dz_l else ''}
<h2>Szczegóły i test historyczny</h2>
<p class="mut s">Tabela pokazuje, jak często każdy model miał rację w historii: każda prognoza z przeszłości używała tylko danych dostępnych w danym dniu. Pogrubienie w kolorze oznacza wynik wyraźnie lepszy od rzutu monetą (z &gt; 2). „Ost.” to ostatnie 250 prognoz.</p>
{det}
<h2>Metoda i ograniczenia</h2>
<p class="s">Cztery modele kierunku dla każdego horyzontu (1, 3, 5, 10, 21 sesji): momentum, przecięcie średnich wykładniczych, nachylenie regresji trendu oraz powrót do średniej (odchylenie od średniej 20-sesyjnej i RSI). Zespół łączy ich sygnały z wagami równymi przewadze nad 50% w ostatnich 250 rozliczonych prognozach. Model słabszy od rzutu monetą dostaje wagę zero, więc program sam dostosowuje się do skuteczności modeli.</p>
<p class="s mut">Modele korzystają wyłącznie z historii notowań i nie widzą danych makro, wyników spółek ani wiadomości. Trafność z przeszłości nie gwarantuje trafności w przyszłości. Raport jest narzędziem analitycznym, nie rekomendacją inwestycyjną.</p>
</div></body></html>"""
