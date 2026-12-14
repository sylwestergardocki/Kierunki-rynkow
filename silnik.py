"""Silnik prognoz kierunku: cztery modele, zespół ważony trafnością, test historyczny (walk-forward)."""
import numpy as np

HORYZONTY = [
    dict(h=1, n="1 dzień", g="jednego dnia", L=5, f=5, s=20),
    dict(h=3, n="3 dni", g="3 dni", L=10, f=10, s=30),
    dict(h=5, n="Tydzień", g="tygodnia", L=20, f=10, s=50),
    dict(h=10, n="2 tygodnie", g="2 tygodni", L=40, f=20, s=100),
    dict(h=21, n="Miesiąc", g="miesiąca", L=63, f=50, s=200),
]
MODELE = [("mom", "Momentum"), ("ema", "Średnie wykładnicze"), ("reg", "Regresja trendu"), ("rev", "Powrót do średniej")]
WIN = 250            # okno oceny modeli (rozliczone prognozy)
WARM = 210           # sesje potrzebne do policzenia wskaźników
E0 = WARM + 60       # początek oceny historycznej
MIN_SESJI = 300


def _ema(x, p):
    a = 2.0 / (p + 1)
    e = np.empty_like(x)
    e[0] = x[0]
    for i in range(1, len(x)):
        e[i] = a * x[i] + (1 - a) * e[i - 1]
    return e


def _prefix(sig, y, known):
    ok = (sig != 0) & (y != 0) & known
    ok[:WARM] = False
    cn = np.concatenate([[0], np.cumsum(ok)])
    cc = np.concatenate([[0], np.cumsum(ok & (sig == y))])
    return cn, cc


def analizuj(v, rentownosc=False):
    """v: wartości zamknięcia (rosnąco w czasie). Zwraca słownik z prognozami i statystyką."""
    v = np.asarray(v, dtype=float)
    n = len(v)
    if n < MIN_SESJI:
        raise ValueError(f"za mało danych ({n} sesji, potrzeba {MIN_SESJI})")
    x = v.copy() if rentownosc else np.log(v)
    inv = (lambda u: u) if rentownosc else np.exp
    d = np.zeros(n)
    d[1:] = np.diff(x)

    # zmienność dzienna z 60 sesji
    S1 = np.concatenate([[0], np.cumsum(d)])
    S2 = np.concatenate([[0], np.cumsum(d * d)])
    t = np.arange(n)
    a = np.maximum(1, t - 59)
    m = np.maximum(1, t - a + 1)
    mu = (S1[t + 1] - S1[a]) / m
    sig = np.sqrt(np.maximum(1e-14, (S2[t + 1] - S2[a]) / m - mu * mu))

    # odchylenie od 20-sesyjnej średniej
    X1 = np.concatenate([[0], np.cumsum(x)])
    X2 = np.concatenate([[0], np.cumsum(x * x)])
    z = np.zeros(n)
    tt = np.arange(19, n)
    mm = (X1[tt + 1] - X1[tt - 19]) / 20
    va = (X2[tt + 1] - X2[tt - 19]) / 20 - mm * mm
    z[tt] = np.where(va > 1e-14, (x[tt] - mm) / np.sqrt(np.maximum(va, 1e-14)), 0)

    # RSI(14) Wildera
    rsi = np.full(n, 50.0)
    g = l = 0.0
    for i in range(1, n):
        u, w = max(d[i], 0), max(-d[i], 0)
        if i <= 14:
            g += u / 14
            l += w / 14
        else:
            g = (g * 13 + u) / 14
            l = (l * 13 + w) / 14
        if i >= 14:
            rsi[i] = 100.0 if l == 0 else 100 - 100 / (1 + g / l)

    T = np.arange(WARM, n)
    wyniki = []
    for H in HORYZONTY:
        h, L = H["h"], H["L"]
        ef, es = _ema(x, H["f"]), _ema(x, H["s"])
        N = max(20, 2 * L)
        sg = {k: np.zeros(n, dtype=np.int8) for k, _ in MODELE}
        sd = sig[T]
        mo = x[T] - x[T - L]
        sg["mom"][T] = np.where(np.abs(mo) > .25 * sd * np.sqrt(L), np.sign(mo), 0)
        e = ef[T] - es[T]
        sg["ema"][T] = np.where(np.abs(e) > .1 * sd * np.sqrt(L), np.sign(e), 0)
        # nachylenie regresji liniowej w oknie N (sumy kroczące)
        k = np.arange(N, dtype=float)
        sy = X1[T + 1] - X1[T + 1 - N]
        sky = np.convolve(x, k[::-1], mode="full")[T]
        sx, sxx = k.sum(), (k * k).sum()
        b = (N * sky - sx * sy) / (N * sxx - sx * sx)
        sg["reg"][T] = np.where(np.abs(b * N) > .5 * sd * np.sqrt(N), np.sign(b), 0)
        zz, rr = z[T], rsi[T]
        sg["rev"][T] = np.where((zz > 1.8) | (rr > 70), -1, np.where((zz < -1.8) | (rr < 30), 1, 0))

        y = np.zeros(n, dtype=np.int8)
        known = np.zeros(n, dtype=bool)
        y[: n - h] = np.sign(x[h:] - x[: n - h])
        known[: n - h] = True
        P = {kk: _prefix(sg[kk], y, known) for kk, _ in MODELE}

        ens = np.zeros(n, dtype=np.int8)
        score = np.zeros(n)
        for t in range(WARM, n):
            hi_ = t - h
            lo_ = max(WARM, hi_ - WIN + 1)
            if hi_ < lo_:
                continue
            num = den = 0.0
            for kk, _ in MODELE:
                cn, cc = P[kk]
                nn = cn[hi_ + 1] - cn[lo_]
                if nn >= 20:
                    w = max(0.0, (cc[hi_ + 1] - cc[lo_] + 1) / (nn + 2) - .5)
                    num += w * sg[kk][t]
                    den += w
            score[t] = num / den if den > 0 else 0
            ens[t] = int(np.sign(score[t])) if abs(score[t]) >= .2 else 0
        sg["ens"] = ens
        P["ens"] = _prefix(ens, y, known)
        P["base"] = _prefix(np.ones(n, dtype=np.int8), y, known)

        last = n - 1 - h
        st = {}
        for kk in [m_[0] for m_ in MODELE] + ["ens", "base"]:
            cn, cc = P[kk]
            def seg(a_, b_):
                return (0, 0) if b_ < a_ else (int(cn[b_ + 1] - cn[a_]), int(cc[b_ + 1] - cc[a_]))
            st[kk] = dict(all=seg(E0, last), rec=seg(max(E0, last - WIN + 1), last))
        cn, cc = P["ens"]
        roll = []
        for t in range(E0 + 119, last + 1):
            nn = cn[t + 1] - cn[t - 119]
            if nn >= 20:
                roll.append((t, (cc[t + 1] - cc[t - 119]) / nn))
        t = n - 1
        rn, rc = st["ens"]["rec"]
        s1 = sig[t]
        wyniki.append(dict(
            H=H, st=st, roll=roll,
            kierunek=int(ens[t]), wynik_zespolu=float(score[t]),
            trafnosc=(rc + 1) / (rn + 2), n_trafnosci=rn, sd1=float(s1),
            od=float(inv(x[t] - s1 * np.sqrt(h))), do=float(inv(x[t] + s1 * np.sqrt(h))),
            glosy={kk: int(sg[kk][t]) for kk, _ in MODELE},
        ))
    return dict(x=x, inv=inv, wyniki=wyniki)
