"""Piyasa ani değişim botu: altın, gümüş, BIST 100, USD/TRY, DXY, Bitcoin."""
import json, os, time, urllib.request, urllib.parse

STATE_FILE = "state/state.json"
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}

VARLIKLAR = {
    "Ons altın":  ("GC=F",     1.0, "$"),
    "Ons gümüş":  ("SI=F",     1.0, "$"),
    "BIST 100":   ("XU100.IS", 1.0, ""),
    "Dolar/TL":   ("TRY=X",    1.0, "TL"),
    "DXY":        ("DX-Y.NYB", 0.5, ""),
    "Bitcoin":    ("BTC-USD",  3.0, "$"),
}
GRAM_ESIK = 1.0
SUSTURMA_DK = 30


def get_json(url, data=None):
    h = dict(UA)
    if data:
        h["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=h)
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read().decode())


def gece_yarisi():
    # Bugün İstanbul saatiyle 00:00 (UTC+3)
    t = time.time() + 3 * 3600
    return int(t // 86400 * 86400 - 3 * 3600)


def yahoo(sembol):
    url = "https://query1.finance.yahoo.com/v8/finance/chart/" + urllib.parse.quote(sembol) + "?interval=5m&range=2d"
    res = get_json(url)["chart"]["result"][0]
    ts = res.get("timestamp") or []
    seri = [(t, c) for t, c in zip(ts, res["indicators"]["quote"][0]["close"]) if c is not None]
    fiyat = res["meta"].get("regularMarketPrice") or seri[-1][1]
    gy = gece_yarisi()
    sonra = [c for t, c in seri if t >= gy]
    once = [c for t, c in seri if t < gy]
    gece = sonra[0] if sonra else (once[-1] if once else None)
    return float(fiyat), (float(gece) if gece else None)


def binance_btc():
    d = get_json("https://api.binance.com/api/v3/ticker/price?symbol=BTCUSDT")
    gece = None
    try:
        k = get_json("https://api.binance.com/api/v3/klines?symbol=BTCUSDT&interval=5m&limit=1&startTime=" + str(gece_yarisi() * 1000))
        gece = float(k[0][1])
    except Exception:
        pass
    return float(d["price"]), gece


def fmt(x):
    s = f"{x:,.2f}" if x < 100000 else f"{x:,.0f}"
    return s.replace(",", "X").replace(".", ",").replace("X", ".")


def yuzde(y):
    return ("+" if y >= 0 else "") + f"{y:.2f}".replace(".", ",") + "%"


def puan(x):
    return ("+" if x >= 0 else "-") + fmt(abs(x))


def gece_farki(v):
    if not v.get("gece"):
        return " (00:00 fiyatı alınamadı)"
    fark = v["fiyat"] - v["gece"]
    return f" | 00:00: {fmt(v['gece'])} | {puan(fark)} puan, {yuzde(fark / v['gece'] * 100)}"


def bark(baslik, govde):
    keys = [k.strip() for k in os.environ.get("BARK_KEYS", "").split(",") if k.strip()]
    if not keys:
        print("BARK_KEYS yok"); return
    for k in keys:
        try:
            body = json.dumps({"device_key": k, "title": baslik, "body": govde, "group": "piyasa", "level": "timeSensitive"}).encode()
            get_json("https://api.day.app/push", data=body)
        except Exception as e:
            print("Bark hatası:", e)


def main():
    state = {}
    if os.path.exists(STATE_FILE):
        try:
            state = json.load(open(STATE_FILE))
        except Exception:
            state = {}
    son = state.get("fiyatlar", {})
    sus = state.get("susturma", {})
    simdi = time.time()
    yeni, satirlar = {}, []

    for ad, (sembol, esik, birim) in VARLIKLAR.items():
        try:
            fiyat, gece = yahoo(sembol)
        except Exception as e:
            if ad != "Bitcoin":
                print(ad, "alınamadı:", e); continue
            try:
                fiyat, gece = binance_btc()
            except Exception as e2:
                print(ad, "alınamadı:", e2); continue
        yeni[ad] = {"fiyat": fiyat, "gece": gece}

    if "Ons altın" in yeni and "Dolar/TL" in yeni:
        o, d = yeni["Ons altın"], yeni["Dolar/TL"]
        g = o["gece"] * d["gece"] / 31.1035 if o["gece"] and d["gece"] else None
        yeni["Gram altın"] = {"fiyat": o["fiyat"] * d["fiyat"] / 31.1035, "gece": g}

    for ad, v in yeni.items():
        esik, birim = (GRAM_ESIK, "TL") if ad == "Gram altın" else VARLIKLAR[ad][1:]
        onceki = son.get(ad)
        if not onceki:
            continue
        deg = (v["fiyat"] - onceki["fiyat"]) / onceki["fiyat"] * 100
        dk = (simdi - onceki["zaman"]) / 60
        if abs(deg) >= esik and simdi - sus.get(ad, 0) >= SUSTURMA_DK * 60:
            s = f"{ad}: {fmt(v['fiyat'])} {birim}".strip() + f", {int(round(dk))} dk'da {yuzde(deg)}" + gece_farki(v)
            satirlar.append(s)
            sus[ad] = simdi

    for ad, v in yeni.items():
        son[ad] = {"fiyat": v["fiyat"], "zaman": simdi}

    if satirlar:
        print("\n".join(satirlar))
        bark("Piyasada ani hareket", "\n".join(satirlar))
    else:
        print("Eşik aşılmadı:", {k: round(v["fiyat"], 4) for k, v in yeni.items()})

    if os.environ.get("TEST_BILDIRIM") == "1":
        bark("Piyasa botu test", "\n".join(f"{k}: {fmt(v['fiyat'])}" + gece_farki(v) for k, v in yeni.items()) or "Fiyat alınamadı")

    os.makedirs(os.path.dirname(STATE_FILE), exist_ok=True)
    json.dump({"fiyatlar": son, "susturma": sus}, open(STATE_FILE, "w"))


if __name__ == "__main__":
    main()
