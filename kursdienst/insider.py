#!/usr/bin/env python3
"""Insider-Dienst für Marktpult.

1) SEC EDGAR: die neuesten Form-4-Meldungen (Käufe/Verkäufe von Vorständen,
   Direktoren und Großaktionären in US-Firmen). Öffentliche Daten der SEC.
2) US-Kongress: Aktiengeschäfte von Abgeordneten (House/Senate Stock Watcher,
   öffentliche Pflichtmeldungen), falls erreichbar.
Schreibt OUT/insider.json.
"""
import json, os, sys, time, re, urllib.request
import xml.etree.ElementTree as ET

OUT = sys.argv[1] if len(sys.argv) > 1 else 'out'
os.makedirs(OUT, exist_ok=True)
UA = {'User-Agent': 'Marktpult Kursdienst (github.com/isigaming4-cyber/marktpult) marktpult-bot@users.noreply.github.com', 'Accept-Encoding': 'identity'}
LOG = []
def log(*a):
    s = ' '.join(str(x) for x in a); print(s, flush=True)
    if len(LOG) < 40: LOG.append(s)

def get(url, timeout=15):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
        return r.read()

NS = {'a': 'http://www.w3.org/2005/Atom'}
CODES = {'P': 'Kauf', 'S': 'Verkauf', 'A': 'Zuteilung', 'M': 'Optionsausübung', 'F': 'Steuerabzug', 'G': 'Schenkung', 'D': 'Rückgabe', 'C': 'Umwandlung', 'X': 'Optionsausübung', 'J': 'Sonstiges'}

def t(el, path):
    x = el.find(path)
    return (x.text or '').strip() if x is not None and x.text else ''

def form4(xml):
    r = ET.fromstring(xml)
    iss = r.find('issuer')
    own = r.find('reportingOwner')
    rel = own.find('reportingOwnerRelationship') if own is not None else None
    role = []
    if rel is not None:
        if t(rel, 'isDirector') in ('1', 'true'): role.append('Direktor')
        if t(rel, 'isOfficer') in ('1', 'true'): role.append(t(rel, 'officerTitle') or 'Vorstand')
        if t(rel, 'isTenPercentOwner') in ('1', 'true'): role.append('10-%-Aktionär')
    base = {'sym': t(iss, 'issuerTradingSymbol').upper(), 'firma': t(iss, 'issuerName'),
            'person': t(own, 'reportingOwnerId/rptOwnerName') if own is not None else '', 'rolle': ', '.join(role)}
    rows = []
    for tr in r.findall('nonDerivativeTable/nonDerivativeTransaction'):
        code = t(tr, 'transactionCoding/transactionCode')
        try: sh = float(t(tr, 'transactionAmounts/transactionShares/value') or 0)
        except ValueError: sh = 0
        try: px = float(t(tr, 'transactionAmounts/transactionPricePerShare/value') or 0)
        except ValueError: px = 0
        try: after = float(t(tr, 'postTransactionAmounts/sharesOwnedFollowingTransaction/value') or 0)
        except ValueError: after = 0
        rows.append(dict(base, datum=t(tr, 'transactionDate/value')[:10], code=code, art=CODES.get(code, code),
                         ad=t(tr, 'transactionAmounts/transactionAcquiredDisposedCode/value'), stk=sh, preis=px, wert=round(sh * px), danach=after))
    return rows

def sec():
    out = []
    feed = get('https://www.sec.gov/cgi-bin/browse-edgar?action=getcurrent&type=4&company=&dateb=&owner=include&start=0&count=100&output=atom')
    root = ET.fromstring(feed)
    seen = set()
    for e in root.findall('a:entry', NS):
        link = e.find('a:link', NS).get('href')
        upd = t(e, 'a:updated')
        m = re.search(r'/data/(\d+)/(\d{18})/', link) or re.search(r'/data/(\d+)/(\d+)/', link)
        if not m: continue
        acc = m.group(2)
        if acc in seen: continue
        seen.add(acc)
        try:
            idx = json.loads(get(f'https://www.sec.gov/Archives/edgar/data/{m.group(1)}/{acc}/index.json'))
            xmls = [i['name'] for i in idx['directory']['item'] if i['name'].endswith('.xml') and not i['name'].startswith('xsl')]
            if not xmls: continue
            rows = form4(get(f'https://www.sec.gov/Archives/edgar/data/{m.group(1)}/{acc}/{xmls[0]}'))
            for r in rows: r['gemeldet'] = upd; r['url'] = link
            out += rows
        except Exception as ex:
            if len(LOG) < 10: log('Form 4 Fehler', acc, type(ex).__name__, str(ex)[:80])
        time.sleep(0.15)
    return out

def congress():
    res = []
    for name, url in (('Repräsentantenhaus', 'https://house-stock-watcher-data.s3-us-west-2.amazonaws.com/data/all_transactions.json'),
                      ('Senat', 'https://senate-stock-watcher-data.s3-us-west-2.amazonaws.com/aggregate/all_transactions.json')):
        try:
            d = json.loads(get(url, timeout=40))
            rows = []
            for x in d:
                datum = x.get('transaction_date') or ''
                if re.match(r'\d\d/\d\d/\d{4}', datum): datum = datum[6:] + '-' + datum[:2] + '-' + datum[3:5]
                rows.append({'kammer': name, 'person': x.get('representative') or x.get('senator') or '', 'sym': (x.get('ticker') or '').strip('-').upper(),
                             'firma': x.get('asset_description') or '', 'art': x.get('type') or '', 'betrag': x.get('amount') or '', 'datum': datum[:10],
                             'gemeldet': x.get('disclosure_date') or '', 'url': x.get('ptr_link') or x.get('link') or ''})
            rows.sort(key=lambda r: r['datum'], reverse=True)
            res += rows[:300]
            log(name, len(d), 'Meldungen, neueste', rows[0]['datum'] if rows else '-')
        except Exception as ex:
            log('Kongress Fehler', name, type(ex).__name__, str(ex)[:80])
    return res

def main():
    t0 = time.time()
    p = os.path.join(OUT, 'insider.json')
    try:
        with open(p) as f: old = json.load(f)
    except Exception: old = {}
    try:
        s = sec(); log('SEC Form 4:', len(s), 'Geschäfte')
    except Exception as ex:
        s = []; log('SEC Fehler', type(ex).__name__, str(ex)[:120])
    key = lambda r: (r.get('sym'), r.get('person'), r.get('datum'), r.get('code'), r.get('stk'))
    merged, seen = [], set()
    for r in s + old.get('sec', []):
        k = key(r)
        if k in seen: continue
        seen.add(k); merged.append(r)
    merged.sort(key=lambda r: (r.get('gemeldet', ''), r.get('datum', '')), reverse=True)
    kon = old.get('kongress', [])
    if not kon or old.get('kt', 0) < time.time() - 6 * 3600:
        k2 = congress()
        if k2: kon = k2; old['kt'] = int(time.time())
    with open(p, 'w') as f:
        json.dump({'t': int(time.time()), 'sec': merged[:600], 'kongress': kon, 'kt': old.get('kt', 0), 'log': LOG, 'dauer_s': round(time.time() - t0)}, f, separators=(',', ':'))

if __name__ == '__main__':
    main()
