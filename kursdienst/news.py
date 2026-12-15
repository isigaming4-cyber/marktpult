#!/usr/bin/env python3
"""Nachrichten-Dienst für Marktpult.

Holt Schlagzeilen aus öffentlichen RSS-Feeds (CNBC, Bloomberg, Reuters über
Google News) und schreibt sie nach OUT/news.json. Nur Titel, kurzer Anrisstext
aus dem Feed und Link zum Original, keine Volltexte.
"""
import json, os, sys, time, re, html, urllib.request, urllib.parse, email.utils
import xml.etree.ElementTree as ET

OUT = sys.argv[1] if len(sys.argv) > 1 else 'out'
os.makedirs(OUT, exist_ok=True)
UA = {'User-Agent': 'Mozilla/5.0 (compatible; MarktpultNews/1.0; RSS reader)', 'Accept': 'application/rss+xml,application/xml,text/xml,*/*'}

GN = lambda q: 'https://news.google.com/rss/search?' + urllib.parse.urlencode({'q': q, 'hl': 'en-US', 'gl': 'US', 'ceid': 'US:en'})
CN = lambda i: f'https://search.cnbc.com/rs/search/combinedcms/view.xml?partnerId=wrss01&id={i}'
FEEDS = [
    ('CNBC', CN(100003114)), ('CNBC', CN(10000664)), ('CNBC', CN(100727362)), ('CNBC', CN(20910258)),
    ('CNBC', CN(10001147)), ('CNBC', CN(15839069)), ('CNBC', CN(19854910)), ('CNBC', CN(10000115)),
    ('Bloomberg', 'https://feeds.bloomberg.com/markets/news.rss'), ('Bloomberg', 'https://feeds.bloomberg.com/economics/news.rss'),
    ('Bloomberg', 'https://feeds.bloomberg.com/technology/news.rss'), ('Bloomberg', 'https://feeds.bloomberg.com/politics/news.rss'),
    ('Bloomberg', 'https://feeds.bloomberg.com/wealth/news.rss'),
    ('Bloomberg', GN('site:bloomberg.com when:1d')),
    ('Reuters', GN('site:reuters.com when:1d')), ('Reuters', GN('site:reuters.com markets when:1d')),
    ('Reuters', GN('site:reuters.com business when:1d')), ('Reuters', GN('site:reuters.com world when:1d')),
    ('Reuters', GN('site:reuters.com economy when:1d')),
]
LOG = []
def log(*a):
    s = ' '.join(str(x) for x in a); print(s, flush=True); LOG.append(s)

def clean(t):
    t = html.unescape(re.sub(r'<[^>]+>', ' ', t or ''))
    return re.sub(r'\s+', ' ', t).strip()

def fetch(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=15) as r:
        return r.read()

def parse(src, raw):
    out = []
    root = ET.fromstring(raw)
    for it in root.iter('item'):
        g = lambda k: (it.findtext(k) or '').strip()
        title, link = clean(g('title')), g('link')
        if not title or not link: continue
        source = src
        s_el = it.find('source')
        if s_el is not None and s_el.text:
            sname = s_el.text.strip()
            if 'news.google' in link:
                if src == 'Reuters' and 'reuters' not in sname.lower(): continue
                if src == 'Bloomberg' and 'bloomberg' not in sname.lower(): continue
                title = re.sub(r'\s+-\s+' + re.escape(sname) + r'$', '', title)
        try: ts = int(email.utils.parsedate_to_datetime(g('pubDate')).timestamp() * 1000)
        except Exception: ts = int(time.time() * 1000)
        summ = clean(g('description'))
        if 'news.google' in link or summ.startswith(title[:30]): summ = ''
        out.append({'ts': ts, 'title': title, 'summary': summ[:260], 'source': source, 'url': link})
    return out

def main():
    p = os.path.join(OUT, 'news.json')
    try:
        with open(p) as f: old = json.load(f).get('items', [])
    except Exception: old = []
    items, ok = [], {}
    for src, url in FEEDS:
        try:
            got = parse(src, fetch(url)); items += got; ok[src] = ok.get(src, 0) + len(got)
        except Exception as e:
            log('Feed Fehler', src, url[:70], type(e).__name__, str(e)[:80])
        time.sleep(0.4)
    seen, res = set(), []
    cut = (time.time() - 3 * 86400) * 1000
    for n in sorted(items + old, key=lambda x: -x['ts']):
        k = re.sub(r'\W+', '', n['title'].lower())[:80]
        if k in seen or n['ts'] < cut: continue
        seen.add(k); res.append(n)
    res = res[:400]
    log('Meldungen je Quelle', ok, 'gesamt', len(res))
    with open(p, 'w') as f: json.dump({'t': int(time.time()), 'items': res, 'log': LOG}, f, separators=(',', ':'))

if __name__ == '__main__':
    main()
