# Publikus telepítés

Az app most felkészített publikus hostingra. Platformon a szerver a `PORT` környezeti változót használja, és `0.0.0.0` címen hallgat.

## Opció 1: Render

Előny: egyszerű GitHub-integráció, Python web service-t közvetlenül tud futtatni.

Hátrány: a free web service inaktivitás után elalszik, ezért az első látogató hidegindítást tapasztalhat.

Lépések:

1. Tedd fel a projektet egy GitHub repositoryba.
2. Render Dashboard → New → Web Service.
3. Válaszd ki a repositoryt.
4. Build command: `pip install -r requirements.txt`
5. Start command: `python app.py`
6. Plan: Free.
7. Health check path: `/api/health`

A `render.yaml` ezt a beállítást tartalmazza, így Render Blueprintként is használható.

## Opció 2: Koyeb

Előny: jelenleg van free web service kategória kis appokra.

Hátrány: fiók- és régiófeltételek változhatnak, és nagyon kicsi CPU/RAM keretet ad.

Lépések:

1. Tedd fel a projektet GitHubra.
2. Koyeb → Create App → GitHub repository.
3. Ha buildpack helyett container kell, a repo tartalmaz `Dockerfile`-t.
4. Port: a platform `PORT` környezeti változója alapján fut; Dockerben alapértelmezésként `8000`.

## Folyamatosan frissül-e publikusan?

Az oldal frontendje ugyanúgy 5 percenként kér új adatcsomagot, ha valaki nyitva tartja a böngészőben. Az árfolyam-cache 4 perc, a hírcache 15 perc.

Fontos: ingyenes hostingon ez nem garantált 24/7 háttérmonitor. Render free például inaktivitás után elaltatja a web service-t. Ilyenkor nem fut háttérben aktív monitorozás; a következő látogató ébreszti fel. Valódi folyamatos riasztáshoz külön cron/scheduler vagy fizetős, always-on kis szerver kell.
