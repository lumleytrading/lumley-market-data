"""Pulls long-run market history for the performance panels on both sites and writes markets_data.json.

This runs automatically every weekday on GitHub (see .github/workflows/update.yml in market_data_repo), so nobody has to run it.
To test it by hand: python update_markets.py   (needs only an internet connection, standard library only).
Data comes from Yahoo Finance's public chart endpoint, with Stooq as a fallback for a few indices.
Indices are index levels in local currency, price return only (no dividends).
The three 'Global' series (MSCI ACWI, MSCI World and global bonds) are tracked through US-listed funds in dollars and use Yahoo's adjusted close, so they are TOTAL return (dividends and bond interest reinvested). That is what makes the portfolio blends on the wealth site fair: bonds earn most of their return as interest.
It also records each market's latest daily move, which the homepage board shows. Run it once a day after the US close for a fresh board, or weekly if you only care about the panels.
"""
import json, os, sys, time, urllib.request, urllib.error
from datetime import datetime, timedelta, timezone, date

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, 'markets_data.json')

# id, name, group, yahoo symbol, stooq symbol (fallback)
ASSETS = [
    ('sp500', 'S&P 500', 'US', '^GSPC', '^spx'), ('nasdaq100', 'Nasdaq 100', 'US', '^NDX', '^ndx'),
    ('dow', 'Dow Jones', 'US', '^DJI', '^dji'), ('russell2000', 'Russell 2000', 'US', '^RUT', None),
    ('ftse100', 'FTSE 100', 'Europe', '^FTSE', '^ukx'), ('dax', 'DAX', 'Europe', '^GDAXI', '^dax'),
    ('cac40', 'CAC 40', 'Europe', '^FCHI', '^cac'), ('eurostoxx50', 'Euro Stoxx 50', 'Europe', '^STOXX50E', None),
    ('nikkei225', 'Nikkei 225', 'Asia Pacific', '^N225', '^nkx'), ('hangseng', 'Hang Seng', 'Asia Pacific', '^HSI', '^hsi'),
    ('shanghai', 'Shanghai Composite', 'Asia Pacific', '000001.SS', None), ('nifty50', 'Nifty 50', 'Asia Pacific', '^NSEI', None),
    ('kospi', 'KOSPI', 'Asia Pacific', '^KS11', None), ('asx200', 'ASX 200', 'Asia Pacific', '^AXJO', None),
    ('tadawul', 'Tadawul (Saudi)', 'Middle East', '^TASI.SR', None),
    ('gold', 'Gold', 'Commodities', 'GC=F', None), ('silver', 'Silver', 'Commodities', 'SI=F', None),
    ('brent', 'Brent crude', 'Commodities', 'BZ=F', None), ('copper', 'Copper', 'Commodities', 'HG=F', None),
    ('acwi', 'MSCI ACWI', 'Global', 'ACWI', None), ('msciworld', 'MSCI World', 'Global', 'URTH', None),
    ('globalbond', 'Global bonds', 'Global', 'BNDW', None),
    ('dxy', 'US dollar index', 'Currencies and crypto', 'DX-Y.NYB', None), ('gbpusd', 'GBP/USD', 'Currencies and crypto', 'GBPUSD=X', None),
    ('eurusd', 'EUR/USD', 'Currencies and crypto', 'EURUSD=X', None), ('bitcoin', 'Bitcoin', 'Currencies and crypto', 'BTC-USD', None),
]
# total return series (Yahoo adjusted close), tracked through US-listed funds
TR = {'acwi': 'iShares MSCI ACWI ETF (ACWI)', 'msciworld': 'iShares MSCI World ETF (URTH)', 'globalbond': 'Vanguard Total World Bond ETF (BNDW), Bloomberg Global Aggregate, USD hedged'}
UA = {'User-Agent': 'Mozilla/5.0 (compatible; LumleyMarkets/1.0)'}

def http(url, timeout=25):
    req = urllib.request.Request(url, headers=UA)
    return urllib.request.urlopen(req, timeout=timeout).read().decode('utf-8', 'replace')

def parse_yahoo(txt, adj=False):
    j = json.loads(txt); r = j['chart']['result'][0]; ts = r['timestamp']; cl = r['indicators']['quote'][0]['close']
    if adj:
        ac = (r['indicators'].get('adjclose') or [{}])[0].get('adjclose')
        if not ac: raise ValueError('no adjusted close in response')
        cl = ac
    out = []
    for t, c in zip(ts, cl):
        if c is not None and c > 0: out.append((datetime.fromtimestamp(t, timezone.utc).date(), float(c)))
    return out

def yahoo(sym, adj=False):
    q = urllib.parse.quote(sym, safe='')
    last = None
    for attempt in range(3):
        for host in ('query1', 'query2'):
            try: return parse_yahoo(http(f'https://{host}.finance.yahoo.com/v8/finance/chart/{q}?range=5y&interval=1d&includePrePost=false&events=div%2Csplit'), adj)
            except Exception as e: last = e
        time.sleep(3 * (attempt + 1))
    raise last

def stooq(sym):
    txt = http(f'https://stooq.com/q/d/l/?s={urllib.parse.quote(sym)}&i=d')
    rows = [l.split(',') for l in txt.strip().splitlines()[1:]]
    out = []
    for r in rows:
        try: out.append((date.fromisoformat(r[0]), float(r[4])))
        except Exception: pass
    start = date.today() - timedelta(days=366 * 5 + 10)
    out = [x for x in out if x[0] >= start]
    if len(out) < 100: raise ValueError('too little data from stooq')
    return out

def close_on_or_before(series, d):
    lo, hi, ans = 0, len(series) - 1, None
    while lo <= hi:
        mid = (lo + hi) // 2
        if series[mid][0] <= d: ans = mid; lo = mid + 1
        else: hi = mid - 1
    return series[ans][1] if ans is not None else None

def returns(series):
    last_d, last = series[-1]; first_d = series[0][0]; r = {}
    def back(months):
        y, m = last_d.year, last_d.month - months
        while m <= 0: m += 12; y -= 1
        import calendar
        return date(y, m, min(last_d.day, calendar.monthrange(y, m)[1]))
    targets = {'m3': back(3), 'm6': back(6), 'ytd': date(last_d.year - 1, 12, 31), 'y1': back(12), 'y3': back(36), 'y5': back(60)}
    for k, d in targets.items():
        if first_d > d + timedelta(days=7): r[k] = None; continue
        base = close_on_or_before(series, d)
        if base is None: base = series[0][1]
        r[k] = round((last / base - 1) * 100, 2)
    return r

def build_grid(end):
    daily_from = end - timedelta(days=130); grid = []
    d = end - timedelta(days=366 * 5)
    while d < daily_from: grid.append(d); d += timedelta(days=7)
    d = daily_from
    while d <= end:
        if d.weekday() < 5: grid.append(d)
        d += timedelta(days=1)
    if grid[-1] != end: grid.append(end)
    return grid

def aligned(series, grid):
    out = []
    for g in grid:
        if series[0][0] > g: out.append(None); continue
        v = close_on_or_before(series, g); out.append(round(v, 2 if v >= 100 else 4))
    return out

def main():
    got = {}; fails = []
    for aid, name, grp, ysym, ssym in ASSETS:
        series = None; src = None
        try: series = yahoo(ysym, aid in TR); src = 'yahoo'
        except Exception as e:
            err = str(e)[:60]
            if ssym:
                try: series = stooq(ssym); src = 'stooq'
                except Exception as e2: err += ' / stooq ' + str(e2)[:40]
            if series is None: fails.append((name, err))
        if series and len(series) > 200:
            got[aid] = (name, grp, series, src); print(f'ok    {name:<22} {src:<6} {len(series)} days, last {series[-1][0]} close {series[-1][1]:.2f}')
        elif series is not None:
            fails.append((name, 'only %d rows' % len(series)))
        time.sleep(0.4)
    for n, e in fails: print(f'FAIL  {n:<22} {e}')
    if len(got) < 6: print('Too few assets came back, so markets_data.json was not written.'); sys.exit(1)
    end = max(s[-1][0] for _, _, s, _ in got.values()); grid = build_grid(end); items = []
    for aid, name, grp, ysym, ssym in ASSETS:
        if aid not in got: continue
        nm, g, s, src = got[aid]
        extra = {'tr': True, 'via': TR[aid]} if aid in TR else {}
        items.append({**extra, 'id': aid, 'name': nm, 'g': g, 'r': returns(s), 'v': aligned(s, grid), 'last': round(s[-1][1], 2), 'ld': s[-1][0].isoformat(), 'd1': round((s[-1][1] / s[-2][1] - 1) * 100, 2) if len(s) > 1 else None})
    data = {'asof': end.isoformat(), 'generated': datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%MZ'), 't': [int(datetime(g.year, g.month, g.day, tzinfo=timezone.utc).timestamp()) for g in grid], 'items': items}
    json.dump(data, open(OUT, 'w'), separators=(',', ':'))
    print(f'\nWrote {OUT} with {len(items)} markets, data to {end}. Now run: python build_all.py')

if __name__ == '__main__':
    import urllib.parse
    main()
