#!/usr/bin/env python3
"""1탄 물림·회복 계산기 — data.json 자동 갱신 (Yahoo Finance chart API, 표준 라이브러리만 사용)

- 미국: SOXL, TQQQ, QQQ
- 국내: 005930.KS(삼성전자), 035720.KS(카카오), 122630.KS(KODEX 레버리지)
- 환율: USDKRW=X (KRW=X)

마지막 '완료된' 거래일 종가만 사용한다. 장중에 실행되면 아직 끝나지 않은 당일 봉은 제외한다.
data.json 내용이 그대로면 파일을 다시 쓰지 않는다(불필요한 커밋 방지).
"""
import datetime
import json
import os
import sys
import time
import urllib.parse
import urllib.request
from zoneinfo import ZoneInfo

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, 'data.json')

UA = 'Mozilla/5.0'

US = [('SOXL', 'SOXL'), ('TQQQ', 'TQQQ'), ('QQQ', 'QQQ')]
KR = [('005930.KS', '삼성전자'), ('035720.KS', '카카오'), ('122630.KS', 'KODEX 레버리지')]


def fetch_chart(symbol, days=70):
    p2 = int(time.time())
    p1 = p2 - days * 86400
    qs = urllib.parse.urlencode({
        'period1': p1, 'period2': p2, 'interval': '1d',
        'events': 'div,split', 'includeAdjustedClose': 'true',
    })
    last_err = None
    for host in ('query1.finance.yahoo.com', 'query2.finance.yahoo.com'):
        for attempt in range(3):
            try:
                url = f'https://{host}/v8/finance/chart/{urllib.parse.quote(symbol)}?{qs}'
                req = urllib.request.Request(url, headers={'User-Agent': UA, 'Accept': 'application/json'})
                with urllib.request.urlopen(req, timeout=30) as resp:
                    data = json.load(resp)
                res = data['chart']['result'][0]
                if not res.get('timestamp'):
                    raise RuntimeError('empty timestamp')
                return res
            except Exception as e:  # noqa: BLE001
                last_err = e
                time.sleep(1.5 * (attempt + 1))
    raise RuntimeError(f'Yahoo chart fetch failed for {symbol}: {last_err}')


def completed_bars(res, date_tz=None):
    """완료된 일봉만 [(epoch, date, close)] 으로 반환. 미완성 당일 봉은 제외."""
    meta = res['meta']
    ts = res['timestamp']
    close = res['indicators']['quote'][0]['close']
    tz = ZoneInfo(meta['exchangeTimezoneName']) if date_tz is None else date_tz
    reg = (meta.get('currentTradingPeriod') or {}).get('regular') or {}
    now = time.time()
    bars = []
    for i, t in enumerate(ts):
        c = close[i]
        if c is None:
            continue
        bars.append((t, datetime.datetime.fromtimestamp(t, tz).date(), float(c)))
    if bars and reg.get('end') and now < reg['end'] and bars[-1][0] >= reg.get('start', 0):
        bars = bars[:-1]
    if not bars:
        raise RuntimeError('no completed daily bar')
    return bars


def main():
    out = {
        'as_of': None,
        'source': 'Yahoo Finance chart API (일별 종가)',
        'fx': None,
        'fx_date': None,
        'usd': [],
        'krw': [],
    }

    for sym, name in US:
        bars = completed_bars(fetch_chart(sym))
        _, d, c = bars[-1]
        out['usd'].append({'sym': sym, 'name': name, 'price': round(c, 2), 'date': d.isoformat()})

    for sym, name in KR:
        bars = completed_bars(fetch_chart(sym))
        _, d, c = bars[-1]
        out['krw'].append({'sym': sym, 'name': name, 'price': int(round(c)), 'date': d.isoformat()})

    # USD/KRW: 야후 일봉 타임스탬프(런던 00:00)를 UTC 날짜로 환산해 사용(기존 환율 관례와 동일)
    bars = completed_bars(fetch_chart('KRW=X'), date_tz=datetime.timezone.utc)
    _, d, c = bars[-1]
    out['fx'] = round(c, 2)
    out['fx_date'] = d.isoformat()

    dates = [x['date'] for x in out['usd']] + [x['date'] for x in out['krw']]
    out['as_of'] = max(dates)

    # --- 검증 ---
    assert 500 < out['fx'] < 3000, f"fx out of range: {out['fx']}"
    for row in out['usd'] + out['krw']:
        assert row['price'] > 0, row
    today = datetime.datetime.now(datetime.timezone.utc).date()
    last = datetime.date.fromisoformat(out['as_of'])
    if (today - last).days > 10:
        raise RuntimeError(f'stale data: as_of {out["as_of"]} is {(today - last).days} days old')

    text = json.dumps(out, ensure_ascii=False, indent=1) + '\n'
    old = open(OUT, encoding='utf-8').read() if os.path.exists(OUT) else None
    if old != text:
        with open(OUT, 'w', encoding='utf-8') as f:
            f.write(text)
        print('wrote', OUT)
    else:
        print('data.json unchanged')

    print(f"as_of {out['as_of']} · fx {out['fx']} ({out['fx_date']})")
    for row in out['usd'] + out['krw']:
        print(f"  {row['name']:10s} {row['sym']:10s} {row['price']:>12} ({row['date']})")


if __name__ == '__main__':
    try:
        main()
    except Exception as e:  # noqa: BLE001
        print('ERROR:', e, file=sys.stderr)
        sys.exit(1)
