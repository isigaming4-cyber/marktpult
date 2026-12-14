# Marktpult

Trading-Dashboard im Browser: Kerzencharts mit Zeichenwerkzeugen, Watchlist, alle US-Aktien durchsuchbar, Weltkarte mit Nachrichten nach Region, Zinsen & Notenbanken, Wirtschaftskalender, Devisen, Krypto, Hedgefonds-Positionen (13F) und Paper-Trading.

**Nur Übung: Paper-Trading mit Spielgeld, keine Broker-Anbindung, keine Anlageberatung.**

## Datenquellen
- Krypto: Binance (öffentlich, Echtzeit, ohne Schlüssel)
- US-Aktien, ETFs, Devisen, CFDs, Nachrichten: Finnhub (eigener kostenloser Schlüssel, nur im Browser gespeichert)
- Optional ältere Kerzen: Twelve Data (eigener kostenloser Schlüssel)
- Aktienliste: github.com/rreichel3/US-Stock-Symbols
- Weltkarte: world-atlas (Natural Earth)
- Charts: KLineChart (Apache-2.0)

Ohne Schlüssel laufen Aktien-Kurse nicht. Mit `#demo` am Ende der Adresse startet die Simulation.
