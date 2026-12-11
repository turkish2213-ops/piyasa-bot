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


def yahoo(sembol):
    url = "https://query1.finance.yahoo.com/v8/finance/chart/" + urllib.parse.quote(sembol) + "?interval=5m&range=1d"
    res = get_json(url)["chart"]["result"][0]
    meta = res["meta"]
    fiyat = meta.get("regularMarketPrice")
    kap = meta.get("chartPreviousClose") or meta.get("previousClose")
    if fiyat is None:
        fiyat = [c for c in res["indicators"]["quote"][0]["close"] if c is not None][-1]
    return float(fiyat), (float(kap) if kap else None)


def binance_btc():
    d = get_json("https://api.binance.com/api/v3/ticker/24hr?symbol=BTCUSDT")
    kap = float(d.get("prevClosePrice") or 0)
    return float(d["lastPrice"]), (kap if kap else None)


def fmt(x):
    s = f"{x:,.2f}" if x < 100000 else f"{x:,.0f}"
    return s.replace(",", "X").replace(".", ",").replace("X", ".")


def yuzde(y):
    return ("+" if y >= 0 else "") + f"{y:.2f}".replace(".", ",") + "%"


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
            fiyat, kap = yahoo(sembol)
        except Exception as e:
            if ad != "Bitcoin":
                print(ad, "alınamadı:", e); continue
            try:
                fiyat, kap = binance_btc()
            except Exception as e2:
                print(ad, "alınamadı:", e2); continue
        yeni[ad] = {"fiyat": fiyat, "kapanis": kap}

    if "Ons altın" in yeni and "Dolar/TL" in yeni:
        yeni["Gram altın"] = {"fiyat": yeni["Ons altın"]["fiyat"] * yeni["Dolar/TL"]["fiyat"] / 31.1035, "kapanis": None}

    for ad, v in yeni.items():
        esik, birim = (GRAM_ESIK, "TL") if ad == "Gram altın" else VARLIKLAR[ad][1:]
        onceki = son.get(ad)
        if not onceki:
            continue
        deg = (v["fiyat"] - onceki["fiyat"]) / onceki["fiyat"] * 100
        dk = (simdi - onceki["zaman"]) / 60
        if abs(deg) >= esik and simdi - sus.get(ad, 0) >= SUSTURMA_DK * 60:
            s = f"{ad}: {fmt(v['fiyat'])} {birim}".strip() + f", {int(round(dk))} dk'da {yuzde(deg)}"
            if v.get("kapanis"):
                s += f" (gün {yuzde((v['fiyat'] - v['kapanis']) / v['kapanis'] * 100)})"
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
        bark("Piyasa botu test", "\n".join(f"{k}: {fmt(v['fiyat'])}" for k, v in yeni.items()) or "Fiyat alınamadı")

    os.makedirs(os.path.dirname(STATE_FILE), exist_ok=True)
    json.dump({"fiyatlar": son, "susturma": sus}, open(STATE_FILE, "w"))


if __name__ == "__main__":
    main()
