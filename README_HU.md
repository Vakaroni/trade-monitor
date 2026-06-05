# Trade Monitor

Lokális, böngészőben megnyitható részvényfigyelő app. Monitorozási célú árfolyam-idősorokat húz a Yahoo Finance chart API-ból, friss hírfolyamot olvas Google News RSS-ből, majd technikai trend + hír-szentiment + kézi tézis/trigger alapján ad egy transzparens jelzést.

Ez nem automatikus kereskedési bot és nem személyre szabott pénzügyi tanács. Valódi pénz előtt ellenőrizni kell a brókernél az elérhetőséget, short esetén a borrow/locate feltételeket, az adózást, a stop/logikai kilépést és a saját kockázati keretet.

## Indítás

Windows alatt dupla kattintással:

```text
START_HERE.bat
```

Vagy PowerShellből:

```powershell
python app.py
```

Ezután nyisd meg:

```text
http://127.0.0.1:8765
```

## Mit figyel

- Long watchlist: `NVDA`, `AVGO`, `MU`, `DELL`, `GOOGL`
- Short watchlist: `LULU`, `PLTR`, `TSLA`, `LCID`, `CRWV`
- Dinamikus jelöltek: Yahoo Finance `day_gainers`, `day_losers`, `most_actives` szűrőkből, 15 perces cache-sel
- A dinamikus jelöltek csak akkor jelennek meg, ha a végső jelzőmotor legalább támogató irányt ad; ellenkező esetben kiszűrődnek
- Frissülés: a böngészős oldal automatikusan 5 percenként kér új adatcsomagot, kézi frissítő gombbal azonnal
- Árfolyam frissessége: a backend 4 perces árfolyam-cache-t használ; a Yahoo Finance forrás tőzsdei késleltetést vagy forrásoldali csúszást tartalmazhat
- `1 hó hozam`: visszatekintő számítás, aktuális árfolyam / kb. 22 kereskedési nappal korábbi záróár mínusz 1; nem egyhavi előrejelzés
- Hírek frissessége: Google News RSS, 15 perces cache-sel
- Források és tézisek: `data/watchlist.json`

## Mennyire élő?

Ez nem brókeri, tick-by-tick, order-book vagy végrehajtási feed. Piacfigyelésre és döntés-előkészítésre alkalmas, de order beadása előtt a brókeredben kell ellenőrizni az aktuális bid/ask árat, likviditást, short borrow/locate feltételeket és minden pozícióméretet.

## Jelzés értelmezése

- `Long tézis` / `Short tézis`: a kutatási watchlist kézi iránya, nem önmagában kereskedési jelzés.
- Az `Akció` mező mondja meg, hogy a mostani árfolyamkép és hírfolyam alapján van-e aktuális belépési/short/cover figyelő.
- `LONG JEL / VÉTELI FIGYELŐ`: a long setup erősödik, de a kézi trigger még számít.
- `SHORT JEL / SHORT FIGYELŐ`: a short setup erősödik, de borrow/locate és squeeze-kockázat ellenőrzése kell.
- `ENYHE LONG` / `ENYHE SHORT`: támogató, de nem elég erős jel.
- `VÁRAKOZÁS`: nincs elég edge vagy ellentmondásos a kép.
- `ÓVATOSSÁG`: romló vagy bizonytalan jel.
- `KILÉPÉS / COVER FIGYELŐ`: short esetén cover/óvatosság, long esetén elkerülés/trim figyelés.

A jelzés nem “jóslat”. A részleteknél látható, mennyi jött technikai trendből, mennyi hírből, és milyen manuális szabályt kell nézni.

## Következő praktikus lépés valódi portfólióhoz

1. Add meg a valós tőkét és maximális pozíciónkénti veszteséget.
2. Shortoknál ellenőrizd a borrow díjat és locate elérhetőséget.
3. A `starter_weight_pct` mezőket csak kutatási alapnak használd, ne vakon order méretnek.
4. Rögzítsd a belépési árat és stop/exit szabályt még a trade előtt.
