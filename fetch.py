# -*- coding: utf-8 -*-
"""指数全收益数据每日采集管道（GitHub Actions / 本地均可运行，仅Python标准库）

数据源（全部免费公开）：
- FT Markets chartapi：标普500 TR / 纳指100 TR / 标普全球1200医疗保健 TR
- FRED fredgraph.csv：NASDAQXNDX（纳指100 TR官方，FT失败时的备用源）
- 中证指数官网：H20955 红利低波100全收益

护栏：新数据行数不得少于旧数据95%；原子写入；失败不覆盖旧文件；状态写 data/status.json
"""
import json
import os
import csv
import io
import sys
import datetime
import subprocess
import urllib.request

BASE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(BASE, 'data')
os.makedirs(DATA, exist_ok=True)

UA = 'IndexTR-Pipeline/1.0 (personal research; GitHub Actions)'

FT_INDICES = {
    'spx_tr': {'xid': '588464', 'name': 'S&P 500 Total Return', 'min_date': '1988-01-04'},
    'ndx_tr': {'xid': '5938030', 'name': 'NASDAQ-100 Total Return', 'min_date': None},
    'spg1200hc_tr': {'xid': '418050775', 'name': 'S&P Global 1200 Health Care Sector TR', 'min_date': None},
}


def curl_get(url, timeout=60):
    """curl兜底：FRED等源对urllib有滴流干扰，curl实测稳定"""
    r = subprocess.run(['curl', '-sL', '--max-time', str(timeout),
                        '-H', 'User-Agent: ' + UA, url],
                       capture_output=True, text=True)
    if r.returncode != 0 or not r.stdout:
        raise RuntimeError('curl失败 rc=%d' % r.returncode)
    return r.stdout


def fetch_ft(xid, days=14600):
    url = 'https://markets.ft.com/data/chartapi/series'
    payload = {
        'days': days, 'dataNormalized': False, 'dataPeriod': 'Day',
        'dataInterval': 1, 'realtime': False, 'yFormat': '0.###',
        'timeServiceFormat': 'JSON', 'rulerIntradayStart': 26,
        'rulerIntradayStop': 3, 'rulerInterdayStart': 10957,
        'rulerInterdayStop': 365, 'returnDateType': 'ISO8601',
        'elements': [{'Type': 'price', 'Symbol': str(xid)}],
    }
    req = urllib.request.Request(url, data=json.dumps(payload).encode(),
                                 headers={'Content-Type': 'application/json',
                                          'User-Agent': 'Mozilla/5.0'})
    with urllib.request.urlopen(req, timeout=60) as r:
        d = json.loads(r.read().decode('utf-8', 'ignore'))
    dates = d.get('Dates') or []
    els = d.get('Elements') or []
    vals = els[0]['ComponentSeries'][0]['Values'] if els else []
    rows = [(dt[:10], float(v)) for dt, v in zip(dates, vals) if v is not None]
    if not rows:
        raise RuntimeError('FT返回空数据')
    return rows


def fetch_fred(series_id):
    body = curl_get('https://fred.stlouisfed.org/graph/fredgraph.csv?id=' + series_id)
    rd = csv.reader(io.StringIO(body))
    next(rd, None)
    rows = []
    for r in rd:
        if len(r) == 2 and r[1] and r[1] != '.':
            rows.append((r[0], float(r[1])))
    if not rows:
        raise RuntimeError('FRED返回空数据')
    return rows


def fetch_csi(code):
    today = datetime.date.today().strftime('%Y%m%d')
    url = ('https://www.csindex.com.cn/csindex-home/perf/index-perf'
           f'?indexCode={code}&startDate=20040101&endDate={today}')
    req = urllib.request.Request(url, headers={
        'User-Agent': 'Mozilla/5.0', 'Referer': 'https://www.csindex.com.cn/'})
    with urllib.request.urlopen(req, timeout=60) as r:
        d = json.loads(r.read().decode('utf-8', 'ignore'))
    rows = []
    for it in d.get('data') or []:
        dt, c = it.get('tradeDate'), it.get('close')
        if dt and c not in (None, '', 0):
            rows.append((f'{dt[:4]}-{dt[4:6]}-{dt[6:]}', float(c)))
    if not rows:
        raise RuntimeError('中证返回空数据')
    # 剔除基期占位行：开头连续等值段（如2004-01-01与2004-12-31同为基值1000，非真实交易日）
    while len(rows) >= 2 and rows[0][1] == rows[1][1]:
        rows.pop(0)
    return rows


def load_old(path):
    if not os.path.exists(path):
        return []
    with open(path, 'r', encoding='utf-8-sig') as f:
        rd = csv.reader(f)
        next(rd, None)
        return [(r[0], float(r[1])) for r in rd if len(r) >= 2 and r[1]]


def save_guarded(key, rows, source):
    """行数护栏 + 合并旧数据（防截断）+ 原子写"""
    path = os.path.join(DATA, key + '.csv')
    old = load_old(path)
    merged = {d: v for d, v in old}
    for d, v in rows:
        merged[d] = v
    final = sorted(merged.items())
    if old and len(final) < len(old) * 0.95:
        raise RuntimeError('行数护栏触发：新%d < 旧%d×0.95' % (len(final), len(old)))
    tmp = path + '.tmp'
    with open(tmp, 'w', newline='', encoding='utf-8') as f:
        w = csv.writer(f)
        w.writerow(['date', 'close'])
        for d, v in final:
            w.writerow([d, v])
    os.replace(tmp, path)
    return {'ok': True, 'source': source, 'rows': len(final),
            'start': final[0][0], 'end': final[-1][0],
            'added': sum(1 for d, _ in rows if d > (old[-1][0] if old else '0000'))}


def main():
    status = {'updated_utc': datetime.datetime.now(datetime.UTC).strftime('%Y-%m-%d %H:%M:%S'), 'indices': {}}

    for key, cfg in FT_INDICES.items():
        try:
            rows = fetch_ft(cfg['xid'])
            if cfg['min_date']:
                rows = [(d, v) for d, v in rows if d >= cfg['min_date']]
            status['indices'][key] = save_guarded(key, rows, 'FT Markets (' + cfg['name'] + ')')
        except Exception as e:
            # 纳指备用源：FRED官方XNDX（与FT同源，日期口径以本管道单一来源为准）
            if key == 'ndx_tr':
                try:
                    rows = fetch_fred('NASDAQXNDX')
                    status['indices'][key] = save_guarded(key, rows, 'FRED NASDAQXNDX (备用源)')
                    status['indices'][key]['note'] = 'FT失败已切FRED: ' + str(e)[:100]
                    continue
                except Exception as e2:
                    e = str(e) + ' | FRED备用也失败: ' + str(e2)[:100]
            old = load_old(os.path.join(DATA, key + '.csv'))
            status['indices'][key] = {'ok': False, 'error': str(e)[:200], 'kept_old': bool(old)}

    # 中证系指数：官网免费接口，全历史一次拉取，护栏合并
    CSI_INDICES = {
        'csi_divlv100_tr': ('H20955', '中证红利低波动100全收益'),
        'csi_div_tr': ('H00922', '中证红利全收益'),
    }
    for key, (code, name) in CSI_INDICES.items():
        try:
            rows = fetch_csi(code)
            status['indices'][key] = save_guarded(key, rows, '中证指数官网 ' + code + ' ' + name)
        except Exception as e:
            old = load_old(os.path.join(DATA, key + '.csv'))
            status['indices'][key] = {'ok': False, 'error': str(e)[:200], 'kept_old': bool(old)}

    with open(os.path.join(DATA, 'status.json'), 'w', encoding='utf-8') as f:
        json.dump(status, f, ensure_ascii=False, indent=1)

    ok = sum(1 for v in status['indices'].values() if v.get('ok'))
    print(json.dumps(status, ensure_ascii=False, indent=1))
    if ok == 0:
        sys.exit(1)  # 全失败让workflow变红发通知


if __name__ == '__main__':
    main()