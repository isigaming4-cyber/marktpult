#!/usr/bin/env python3
"""Kurs-Dienst für Marktpult.

Läuft alle 15 Minuten als GitHub Action. Holt verzögerte Kurse (Yahoo Finance,
Ersatz Stooq) für Börsen weltweit und schreibt sie als JSON in den Ordner OUT.
Die Webseite lädt diese Dateien über raw.githubusercontent.com.

liste.json: [[symbol_auf_der_seite, yahoo_symbol, stufe], ...]
  stufe 0: Kernwerte (Kurse alle 15 Min. + Chart-Historie)
  stufe 1: wichtige Werte (Kurse alle 15 Min.)
  stufe 2: alle übrigen (Schlusskurse einmal täglich)
"""
import json, os, sys, time, urllib.request, urllib.parse, urllib.error, csv, io, datetime, http.cookiejar
CJ = http.cookiejar.CookieJar()
OPENER = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(CJ))

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = sys.argv[1] if len(sys.argv) > 1 else 'out'
os.makedirs(os.path.join(OUT, 'hist'), exist_ok=True)
UA = {'User-Agent': 'Mozilla/5.0 (Macintosh; Intel Mac OS X 13_5) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Safari/605.1.15',
      'Accept': 'application/json,text/plain,*/*'}
LOG = []
def log(*a):
    s = ' '.join(str(x) for x in a); print(s, flush=True)
    if len(LOG) < 60: LOG.append(s)

def get(url, tries=2):
    for k in range(tries):
        try:
            with OPENER.open(urllib.request.Request(url, headers=UA), timeout=12) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code in (429, 500, 502, 503, 504) and k < tries - 1:
                time.sleep(2 + 3 * k); continue
            raise
        except Exception:
            if k < tries - 1: time.sleep(1 + k); continue
            raise

def rjson(p, d):
    try:
        with open(p) as f: return json.load(f)
    except Exception: return d

def wjson(p, o):
    tmp = p + '.tmp'
    with open(tmp, 'w') as f: json.dump(o, f, separators=(',', ':'))
    os.replace(tmp, p)

def r4(x):
    if x is None: return None
    x = float(x)
    return round(x, 6 if abs(x) < 1 else 4 if abs(x) < 100 else 2)

HOSTS = ['https://query1.finance.yahoo.com', 'https://query2.finance.yahoo.com']
host_i = 0
YDEAD = {'n': 0}

def spark(ysyms, rng='1d', iv='5m'):
    """Gibt {ysym: (price, prev, time, open, high, low)} zurück."""
    global host_i
    res = {}
    if YDEAD['n'] >= 3: raise RuntimeError('Yahoo in diesem Lauf abgeschaltet')
    q = urllib.parse.quote(','.join(ysyms), safe=',')
    last_err = None
    for k in range(len(HOSTS)):
        h = HOSTS[(host_i + k) % len(HOSTS)]
        for path in (f'/v7/finance/spark?symbols={q}&range={rng}&interval={iv}', f'/v8/finance/spark?symbols={q}&range={rng}&interval={iv}'):
            try:
                d = json.loads(get(h + path, tries=1))
            except Exception as e:
                last_err = e; continue
            items = []
            if isinstance(d, dict) and 'spark' in d:
                for r in (d['spark'].get('result') or []):
                    for resp in (r.get('response') or []):
                        m = resp.get('meta') or {}
                        cl = (((resp.get('indicators') or {}).get('quote') or [{}])[0].get('close')) or []
                        items.append((r.get('symbol'), m, resp.get('timestamp') or [], cl))
            elif isinstance(d, dict):
                for s, r in d.items():
                    if isinstance(r, dict):
                        items.append((s, r, r.get('timestamp') or [], r.get('close') or []))
            for s, m, ts, cl in items:
                pts = [(t, c) for t, c in zip(ts, cl) if c is not None]
                p = m.get('regularMarketPrice') or (pts[-1][1] if pts else None)
                if p is None: continue
                if iv == '1d':
                    prev = pts[-2][1] if len(pts) > 1 else m.get('chartPreviousClose')
                else:
                    prev = m.get('previousClose') or m.get('chartPreviousClose')
                t = m.get('regularMarketTime') or (pts[-1][0] if pts else None)
                vals = [c for _, c in pts] if iv != '1d' else [p]
                o = vals[0] if vals else p
                res[s] = [r4(p), r4(prev), t, r4(o), r4(max(vals) if vals else p), r4(min(vals) if vals else p)]
            if items:
                host_i = (host_i + k) % len(HOSTS); YDEAD['n'] = 0
                return res
    YDEAD['n'] += 1
    if last_err:
        if YDEAD['n'] <= 2: log('spark Detail', type(last_err).__name__, str(last_err)[:150])
        raise last_err
    return res


CRUMB = {'v': None, 'tried': False}
def crumb():
    if CRUMB['tried']: return CRUMB['v']
    CRUMB['tried'] = True
    for u in ('https://fc.yahoo.com', 'https://finance.yahoo.com/'):
        try: get(u, tries=1)
        except Exception as e: log('Cookie', u, type(e).__name__, str(e)[:80])
        if any(True for _ in CJ): break
    for h in HOSTS:
        try:
            c = get(h + '/v1/test/getcrumb', tries=1).decode().strip()
            if c and '<' not in c and len(c) < 40:
                CRUMB['v'] = c; log('Crumb ok'); return c
        except Exception as e: log('Crumb Fehler', h, str(e)[:100])
    return None

def yquote(ysyms):
    """v7 quote mit Crumb, bis 150 Symbole: {ysym: [p, prev, t, o, h, l]}"""
    c = crumb()
    if not c: raise RuntimeError('kein Crumb')
    q = urllib.parse.quote(','.join(ysyms), safe=',')
    last = None
    for h in HOSTS:
        try:
            d = json.loads(get(f'{h}/v7/finance/quote?symbols={q}&crumb={urllib.parse.quote(c)}', tries=2))
            res = {}
            for r in (d.get('quoteResponse') or {}).get('result') or []:
                p = r.get('regularMarketPrice')
                if p is None: continue
                res[r['symbol']] = [r4(p), r4(r.get('regularMarketPreviousClose')), r.get('regularMarketTime'), r4(r.get('regularMarketOpen')), r4(r.get('regularMarketDayHigh')), r4(r.get('regularMarketDayLow'))]
            return res
        except Exception as e:
            last = e
    raise last

def chart(ysym, rng, iv):
    global host_i
    if YDEAD['n'] >= 3: raise RuntimeError('Yahoo aus')
    for k in range(len(HOSTS)):
        h = HOSTS[(host_i + k) % len(HOSTS)]
        try:
            d = json.loads(get(f'{h}/v8/finance/chart/{urllib.parse.quote(ysym)}?range={rng}&interval={iv}&includePrePost=false'))
        except Exception as e:
            err = e; continue
        r = ((d.get('chart') or {}).get('result') or [None])[0]
        if not r: return None, []
        q = (r.get('indicators') or {}).get('quote') or [{}]
        q = q[0]
        bars = []
        for i, t in enumerate(r.get('timestamp') or []):
            try:
                o, hh, l, c, v = q['open'][i], q['high'][i], q['low'][i], q['close'][i], (q.get('volume') or [0] * (i + 1))[i]
            except Exception: continue
            if None in (o, hh, l, c): continue
            bars.append([t, r4(o), r4(hh), r4(l), r4(c), int(v or 0)])
        return r.get('meta') or {}, bars
    raise err

# ---------- Stooq als Ersatz für Kurse ----------
STQ = {'DE': 'de', 'T': 'jp', 'L': 'uk', 'HK': 'hk', 'PA': 'fr', 'F': 'de'}
STQI = {'^GSPC': '^spx', '^NDX': '^ndx', '^DJI': '^dji', '^GDAXI': '^dax', '^FTSE': '^ukx', '^N225': '^nkx', '^HSI': '^hsi', '^FCHI': '^cac', '^STOXX50E': '^sx5e'}
def stooq_sym(y):
    if y in STQI: return STQI[y]
    if y.startswith('^') or '=' in y: return None
    if '.' in y:
        b, suf = y.rsplit('.', 1)
        return (b + '.' + STQ[suf]).lower() if suf in STQ else None
    return y.lower().replace('-', '.') + '.us'

def stooq(ysyms):
    m = {stooq_sym(y): y for y in ysyms if stooq_sym(y)}
    if not m: return {}
    res = {}
    raw = get('https://stooq.com/q/l/?s=' + '+'.join(m) + '&f=sd2t2ohlcp&h&e=csv').decode('utf-8', 'replace')
    for row in csv.DictReader(io.StringIO(raw)):
        y = m.get((row.get('Symbol') or '').lower())
        try: c = float(row['Close'])
        except Exception: continue
        try: t = int(datetime.datetime.strptime(row['Date'] + ' ' + row['Time'], '%Y-%m-%d %H:%M:%S').replace(tzinfo=datetime.timezone.utc).timestamp())
        except Exception: t = None
        def f(k):
            try: return r4(float(row[k]))
            except Exception: return None
        res[y] = [r4(c), f('Prev') if 'Prev' in row else None, t, f('Open'), f('High'), f('Low')]
    return res

SDEAD = {'n': 0}
QDEAD = {'n': 0}
T0 = time.time()
def batch_quotes(pairs, rng, iv, size=100, pause=0.35, budget=540):
    """pairs: [(site, ysym)] -> {site: quote}"""
    out, fails = {}, 0
    by_y = {}
    for s, y in pairs: by_y.setdefault(y, []).append(s)
    ys = list(by_y)
    for i in range(0, len(ys), size):
        if time.time() - T0 > budget: log('Zeitlimit Kurse bei', i); break
        chunk = ys[i:i + size]
        r = {}
        if QDEAD['n'] < 3:
            try:
                r = yquote(chunk); QDEAD['n'] = 0
            except Exception as e:
                QDEAD['n'] += 1
                if QDEAD['n'] <= 3: log('quote Fehler', chunk[0], type(e).__name__, str(e)[:120])
        miss0 = [y for y in chunk if y not in r]
        if miss0 and YDEAD['n'] < 3:
            try:
                r.update(spark(miss0[:20], rng, iv))
            except Exception as e:
                fails += 1
                if fails <= 3: log('spark Fehler', chunk[0], type(e).__name__, str(e)[:120])
        miss = [y for y in chunk if y not in r]
        if miss and SDEAD['n'] < 3:
            try:
                got = stooq(miss); r.update(got); SDEAD['n'] = 0 if got else SDEAD['n'] + 1
            except Exception as e:
                SDEAD['n'] += 1
                if SDEAD['n'] <= 3: log('stooq Fehler', type(e).__name__, str(e)[:150])
        for y, q in r.items():
            for s in by_y.get(y, []): out[s] = q
        time.sleep(pause)
    return out, fails

def main():
    t0 = time.time()
    crumb()
    liste = rjson(os.path.join(HERE, 'liste.json'), [])
    now = datetime.datetime.now(datetime.timezone.utc)
    kurse = rjson(os.path.join(OUT, 'kurse.json'), {}).get('q', {})
    eod = rjson(os.path.join(OUT, 'eod.json'), {})
    eq = eod.get('q', {})
    meta = rjson(os.path.join(OUT, 'status.json'), {})

    # 1) Stufe 0 und 1 alle 15 Minuten
    hot = [(s, y) for s, y, st in liste if st <= 1]
    q, f = batch_quotes(hot, '1d', '5m')
    kurse.update(q)
    log(f'Kurse: {len(q)}/{len(hot)} aktualisiert, {f} Fehler')
    wjson(os.path.join(OUT, 'kurse.json'), {'t': int(time.time()), 'q': kurse})
    wjson(os.path.join(OUT, 'status.json'), dict(meta, t=int(time.time()), log=LOG))

    # 2) Chart-Historie für Kernwerte: je Runde höchstens 120 Werte, reihum
    core = [(s, y) for s, y, st in liste if st == 0]
    off = meta.get('hist_off', 0) % max(1, len(core))
    todo = (core[off:] + core[:off])[:120]
    day = now.strftime('%Y-%m-%d')
    hn = 0
    for s, y in todo:
        if time.time() - t0 > 360: log('Zeitlimit Historie'); break
        p = os.path.join(OUT, 'hist', s.replace('/', '_').replace('^', '_') + '.json')
        h = rjson(p, {})
        try:
            m, bars = chart(y, '5d', '15m')
            if bars: h['i'] = bars
            if not h.get('d') or h.get('dd') != day:
                m2, d = chart(y, '1y', '1d')
                if d: h['d'] = d; h['dd'] = day
                time.sleep(0.2)
            if m:
                h['m'] = {'cur': m.get('currency'), 'ex': m.get('fullExchangeName') or m.get('exchangeName'), 'tz': m.get('exchangeTimezoneName')}
            h['t'] = int(time.time())
            wjson(p, h); hn += 1
        except Exception as e:
            if hn < 3 and len(LOG) < 20: log('Historie Fehler', s, type(e).__name__, str(e)[:120])
        time.sleep(0.2)
    meta['hist_off'] = off + max(hn, 1)
    log(f'Historie: {hn}/{len(todo)}')

    # 3) Schlusskurse aller übrigen Werte: je Runde eine Portion von 2000, reihum
    rest = [(s, y) for s, y, st in liste if st == 2]
    eo = meta.get('eod_off', 0) % max(1, len(rest))
    part = rest[eo:eo + 4000]
    if part and time.time() - t0 < 480:
        q2, f2 = batch_quotes(part, '5d', '1d', size=100, pause=0.25, budget=600)
        eq.update(q2)
        meta['eod_off'] = eo + len(part)
        log(f'Schlusskurse: {len(q2)}/{len(part)} (ab {eo}), {f2} Fehler')
        wjson(os.path.join(OUT, 'eod.json'), {'t': int(time.time()), 'q': eq})

    meta.update({'t': int(time.time()), 'dauer_s': round(time.time() - t0), 'log': LOG})
    wjson(os.path.join(OUT, 'status.json'), meta)

if __name__ == '__main__':
    main()
