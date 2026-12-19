"""Read-only Q2.2 market adapter. No trading or account credentials.
Provider contract references: simonlin1212/a-stock-data (Apache-2.0),
https://github.com/simonlin1212/a-stock-data/blob/main/docs/source-integration-v3.11.0.md
"""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, asdict
from datetime import date, datetime, time, timedelta, timezone
import gzip
import json
import os
from math import isfinite
from pathlib import Path
import re
from statistics import median
from time import sleep
import subprocess
import sys
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

CN = timezone(timedelta(hours=8))
ROOT = Path(__file__).resolve().parent
SKILL = ROOT/'score_quant_snapshot.py'
DATA_HOME = Path(os.environ.get('LOCALAPPDATA', str(Path.home()/'.local/share')))/'AStock-Q22'
VERSION = 'Q2.2-research'
THS = 'https://quota-h.10jqka.com.cn/fuyao/common_hq_aggr/quote/v1/single_kline'
QQ = 'https://qt.gtimg.cn/q='
RANK = 'https://proxy.finance.qq.com/cgi/cgi-bin/rank/hs/getBoardRankList'
FIELDS = ['1','7','8','9','11','13','19']
DEFAULT = ('sh600519','sz000001','sz300750','sh688981','sh000300')
ENDS = tuple(
    (datetime.combine(date(2000,1,1), start)+timedelta(minutes=5*i)).time()
    for start in (time(9,30),time(13)) for i in range(1,25)
)

def now(): return datetime.now(CN)

def wire(url, *, body=None, referer=None, timeout=12):
    headers={'User-Agent':'Mozilla/5.0'}
    if referer: headers['Referer']=referer
    if body is not None: headers['Content-Type']='application/json'
    req=Request(url, headers=headers, data=None if body is None else json.dumps(body).encode())
    for attempt in range(2):
        try:
            with urlopen(req,timeout=timeout) as res:
                data=res.read(20_000_001)
            if len(data)>20_000_000: raise ValueError('Response too large')
            return data
        except HTTPError as exc:
            # Never retry access denials or rate limits.
            if attempt or exc.code not in (500,502,503,504): raise
        except (URLError,TimeoutError,ConnectionError):
            if attempt: raise
        sleep(0.8)

def num(v):
    if isinstance(v,bool): raise ValueError('Boolean numeric field')
    x=float(v)
    if not isfinite(x): raise ValueError('Non-finite value')
    return x

def symbol(value):
    x=value.lower().strip()
    if re.fullmatch(r'\d{6}\.(sh|sz|bj)',x): x=x[7:]+x[:6]
    if not re.fullmatch(r'(sh|sz|bj)\d{6}',x):
        raise ValueError('Use sh600126, sz000721 or 600126.SH; 000001 alone is ambiguous')
    return x

def ths_code(x):
    d=x[2:]
    if x.startswith('bj'): return d,'151'
    if x.startswith('sh'):
        if d.startswith('000'): return ('1A' if d in ('000001','000002','000003') else '1B')+d[2:],'16'
        if d.startswith('5'): return d,'20'
        if d.startswith('11'): return d,'19'
        return d,'18' if d.startswith('900') else '17'
    if d.startswith('399'): return d,'32'
    if d.startswith(('15','16','18')): return d,'36'
    if d.startswith('12'): return d,'35'
    return d,'34' if d.startswith('200') else '33'

@dataclass(frozen=True)
class Bar:
    end: datetime
    open: float
    high: float
    low: float
    close: float
    volume: float
    amount: float
    def row(self):
        return {**asdict(self),'end':self.end.isoformat()}

def parse_series(payload,x,period,start,stop):
    d,m=ths_code(x)
    if payload.get('status_code')!=0: raise ValueError('THS provider returned an error')
    series=payload['data']['quote_data']
    if len(series)!=1: raise ValueError('THS series count mismatch')
    block=series[0]
    if (str(block.get('code')),str(block.get('market'))) != (d,m) or block.get('data_fields')!=FIELDS:
        raise ValueError('THS symbol or schema mismatch')
    out=[]
    previous=None
    for values in block.get('value') or ():
        if len(values)!=7: raise ValueError('THS unexpected bar length')
        stamp=datetime.fromtimestamp(num(values[0])/1000,CN)
        if previous is not None and stamp<=previous: raise ValueError('Duplicate or unsorted bars')
        previous=stamp
        if not start<=stamp.date()<=stop: continue
        if period=='m5' and stamp.time() not in ENDS:
            raise ValueError('Unexpected m5 bar boundary: '+stamp.isoformat())
        if period=='day': stamp=datetime.combine(stamp.date(),time(15),CN)
        o,h,l,c,v,a=map(num,values[1:])
        if min(o,h,l,c)<=0 or l>min(o,c) or h<max(o,c) or v<0 or a<0:
            raise ValueError('Invalid OHLCVA')
        out.append(Bar(stamp,o,h,l,c,v,a))
    if not out: raise ValueError('THS returned no usable bars')
    return out

def ths(x,period,start,stop):
    d,m=ths_code(x)
    ts=lambda z: int(datetime.combine(z,time(),CN).timestamp()*1000)
    body=dict(code_list=[dict(codes=[d],market=m)],data_fields=FIELDS,trade_class='intraday',
              time_period={'m5':'min_5','day':'day_1'}[period],trade_date=-1,
              begin_time=ts(start),end_time=ts(stop+timedelta(days=1))-1,adjust_type='actual')
    return parse_series(json.loads(wire(THS,body=body,referer='https://stock.10jqka.com.cn/')),x,period,start,stop)

def quotes(codes):
    seen={}
    payload=wire(QQ+','.join(codes)).decode('gb18030')
    captured=now().isoformat()
    for line in payload.splitlines():
        m=re.match(r'v_((?:sh|sz|bj)\d{6})="([^"]*)";?',line)
        if not m or m[1] not in codes: continue
        x=m[1]; f=m[2].split('~')
        if len(f)<52 or f[2]!=x[2:]: continue
        try:
            stamp=datetime.strptime(f[30],'%Y%m%d%H%M%S').replace(tzinfo=CN)
            price,prev,pct,high,low,avg=(num(f[j]) for j in (3,4,32,33,34,51))
            if price<=0 or prev<=0: continue
            seen[x]=dict(code=x,name=f[1],price=price,reference_close=prev,change_pct=pct,
                         high=high,low=low,provider_average=avg,event_time=stamp.isoformat(),
                         captured_at=captured,source='tencent_quote')
        except (ValueError,IndexError): continue
    return seen

def breadth():
    started=now()
    for attempt in range(2):
        total=None; found={}; offset=0
        for page in range(55):
            q={'_appver':'11.17.0','board_code':'aStock','sort_type':'price','direct':'down','offset':offset,'count':200}
            got=json.loads(wire(RANK+'?'+urlencode(q),referer='https://stockapp.finance.qq.com/'))
            if got.get('code')!=0: raise ValueError('Tencent market list error')
            data=got['data']; n=int(data['total']); rows=data['rank_list']
            if not 3000<=n<=15000 or not rows or (total is not None and n!=total): break
            total=n
            fetched=now().isoformat()
            for row in rows:
                code=symbol(row['code'])
                if code in found: continue
                try: pct=num(row['zdf'])
                except (ValueError,TypeError): pct=None
                found[code]=dict(change_pct=pct,suspended=row.get('state')=='S',captured_at=fetched)
            if offset+len(rows)>=total:
                if len(found)==total:
                    eligible=[v['change_pct'] for k,v in found.items() if k.startswith(('sh','sz')) and not v['suspended']]
                    valid=[p for p in eligible if p is not None]
                    if not eligible or len(valid)/len(eligible)<.99: raise ValueError('Market breadth field coverage below 99%')
                    return dict(source='tencent_market_snapshot',provider_total=total,valid_sh_sz=len(valid),
                                eligible_sh_sz=len(eligible),up=sum(x>0 for x in valid),down=sum(x<0 for x in valid),
                                flat=sum(x==0 for x in valid),up_fraction=sum(x>0 for x in valid)/len(valid),
                                started_at=started.isoformat(),captured_at=now().isoformat(),
                                event_time=None,rows=found)
                break
            offset+=max(1,len(rows)*4//5)
    raise ValueError('Full-market pagination incomplete; do not infer breadth from partial list')

def features(m5, daily, market_days, day, cutoff, quote):
    prior_days=[d for d in market_days if d<day]
    last20=prior_days[-20:]
    previous=daily.get(prior_days[-1]) if prior_days else None
    byday={}
    for b in m5: byday.setdefault(b.end.date(),{})[b.end.time()]=b
    target=[t for t in ENDS if datetime.combine(day,t,CN)<=cutoff]
    todays=byday.get(day,{})
    closed=[todays[t] for t in target if t in todays]
    slots_ok=len(last20)==20 and len(target)>=8 and len(closed)==len(target)
    v=money=0.
    bars=[]
    exact=True
    for b in closed:
        v+=b.volume; money+=b.amount
        exact=exact and v>0 and (b.volume==0 or b.amount>0)
        samples=[byday.get(d,{}).get(b.end.time()) for d in last20]
        template=median(k.volume for k in samples) if len(samples)==20 and all(k is not None and k.volume>0 for k in samples) else None
        avg=money/v if exact and len(closed)==len(target) else None
        bars.append({**b.row(),'seasonal_volume':template,'vwap':avg})
    last8=bars[-8:]
    template_ok=slots_ok and len(last8)==8 and all(b['seasonal_volume'] is not None for b in last8)
    strict=not [d for d in last20 if set(byday.get(d,{}))!=set(ENDS)]
    pre_close=quote['reference_close'] if quote and datetime.fromisoformat(quote['event_time']).date()==day else None
    actions_agree=previous is not None and pre_close is not None and abs(previous.close-pre_close)<.00001
    prior_risk_daily = len([d for d in prior_days if d in daily])
    return dict(m5_rows=len(m5), daily_rows=len(daily), prior_sessions=prior_risk_daily,
                first_bar=m5[0].end.isoformat(),last_bar=m5[-1].end.isoformat(),
                expected_intraday_bars=len(target),observed_intraday_bars=len(closed),last8=last8,
                closed_price_pipe_ready=template_ok and exact and len(last8)==8,
                last20_complete_sessions=strict and len(last20)==20,
                same_slot_template_ready=template_ok, daily_prev_close=previous.close if previous else None,
                provider_prev_close=pre_close,prev_close_matches=actions_agree,
                vwap_kind='observed_bar_amount_over_shares' if exact and len(closed)==len(target) and closed else None,
                mode='price_structure_only_not_candidate')

def save(path,data,zipped=False):
    path.parent.mkdir(parents=True,exist_ok=True)
    tmp=path.with_suffix(path.suffix+'.part')
    raw=json.dumps(data,ensure_ascii=False,allow_nan=False,indent=None if zipped else 2).encode('utf-8')
    tmp.write_bytes(gzip.compress(raw) if zipped else raw)
    tmp.replace(path)

def snapshot_for_score(symbol_, info, report, audited):
    """Exact scorer contract. An audited input must explicitly cover its own sources.
    Historical downloads cannot be certified as what was seen live.
    """
    cut=datetime.fromisoformat(report['asof'])
    collected=datetime.fromisoformat(report['captured_at'])
    waiting={'version':VERSION,'asof':cut.isoformat(),'setup':'red_pullback',
             'data_level':'L1','flags':['insufficient_data','membership_unverifiable']}
    if audited is None: return waiting
    if not re.fullmatch(r'(?:sh(?:60|68)|sz(?:00|30))\d{4}',symbol_):
        return waiting
    if report['mode']!='live' or not info['closed_price_pipe_ready'] or not info['prev_close_matches']:
        return {**waiting,'flags':['insufficient_data']}
    if not (cut <= collected < cut+timedelta(minutes=1)):
        return {**waiting,'flags':['stale_quote']}
    quote=report['quotes'].get(symbol_)
    if not quote:return waiting
    qt=datetime.fromisoformat(quote['event_time'])
    if qt>collected or (collected-qt).total_seconds()>120:return {**waiting,'flags':['stale_quote']}
    if audited.get('symbol')!=symbol_ or datetime.fromisoformat(audited['asof'])!=cut:
        raise ValueError('Audited evidence does not match symbol and as-of')
    bars=info['last8']
    if datetime.fromisoformat(bars[-1]['end'])!=cut:return {**waiting,'flags':['stale_quote']}
    payload={k:audited[k] for k in ('timestamps','universe','prior','intraday','support','risk')}
    payload['timestamps']={**payload['timestamps'],'snapshot_available_at':collected.isoformat()}
    if abs(num(payload['prior']['prev_close'])-quote['reference_close'])>1e-6:
        raise ValueError('Audited prev_close differs from quote')
    setup='red_pullback' if bars[-1]['close']>=quote['reference_close'] else 'green_reclaim'
    if setup=='red_pullback':
        if (payload['timestamps'].get('support_frozen_at')!=bars[2]['end']
                or payload['support'].get('source')!='u3_vwap'
                or abs(num(payload['support']['price'])-bars[2]['vwap'])>1e-6):
            raise ValueError('Audited U3 support does not match the completed bars')
    else:
        if not payload['support'].get('source')=='prev_low_adjusted':
            return waiting
    return dict(payload,version=VERSION,setup=setup,data_level='L1',asof=collected.isoformat(),
                vwap_kind='actual',bars=bars,flags=audited.get('flags',[]))

def main():
    p=argparse.ArgumentParser(description='Q2.2 read-only market data; no order routing')
    p.add_argument('codes',nargs='*'); p.add_argument('--live',action='store_true')
    p.add_argument('--date',type=date.fromisoformat); p.add_argument('--market',action='store_true')
    p.add_argument('--audited',type=Path,help='One externally audited Q2.2 feature JSON; explicit --live and one symbol only')
    a=p.parse_args()
    if a.live and a.date: p.error('--live and --date are mutually exclusive')
    codes=list(dict.fromkeys(map(symbol,a.codes or DEFAULT)))
    if len(codes)>12: p.error('Use at most 12 symbols in one run')
    if a.audited and (not a.live or len(codes)!=1): p.error('--audited requires --live and one symbol')
    index='sh000300'; allcodes=list(dict.fromkeys([*codes,index]))
    t=now()
    errors={}
    try: q=quotes(allcodes)
    except Exception as exc: q={};errors['quote']=str(exc)
    ref=q.get(index)
    day=t.date() if a.live else a.date or (datetime.fromisoformat(ref['event_time']).date() if ref else None)
    if not day: raise SystemExit('Cannot determine last market date; try explicit --date YYYY-MM-DD')
    if day>t.date(): p.error('Future date')
    if a.live:
        ends=[datetime.combine(day,e,CN) for e in ENDS if datetime.combine(day,e,CN)<=t]
        if day.weekday()>=5 or not ends or not (time(9,35)<=t.time()<=time(11,31) or time(13,5)<=t.time()<=time(15,1)):
            raise SystemExit('Outside continuous sessions; omit --live for the latest completed trading-day report')
        cut=ends[-1]
    else:
        cut=datetime.combine(day,time(15),CN)
        if cut>t: p.error('The session is not completed: use --live')
    def pull(k):
        res={}
        for period,n in [('day',160),('m5',49)]:
            try: res[period]=ths(k,period,day-timedelta(days=n),day)
            except Exception as exc: res[period]=str(exc)
        return res
    jobs=min(4,len(allcodes)+int(a.market))
    with ThreadPoolExecutor(max_workers=jobs) as pool:
        breadth_job=pool.submit(breadth) if a.market else None
        series=dict(zip(allcodes,pool.map(pull,allcodes)))
        broad=None
        if breadth_job:
            try: broad=breadth_job.result()
            except Exception as exc: errors['breadth']=str(exc)
    captured=now()
    cal=series[index]['day']
    market_days=sorted({b.end.date() for b in cal}) if isinstance(cal,list) else []
    if not a.live and day not in market_days: errors['calendar']='Benchmark daily bar missing; not a verified completed session'
    q={k:v for k,v in q.items() if datetime.fromisoformat(v['event_time']).date()==day}
    market_meta={k:v for k,v in broad.items() if k!='rows'} if broad else None
    if market_meta:
        market_meta['classification']='timestamp_unverified_for_scoring'
        if not q or day!=t.date(): market_meta['classification']='latest_market_board_not_historical'
    infos={}
    serialized={}
    for k,v in series.items():
        for f in ('day','m5'):
            if isinstance(v[f],str): errors[k+'/'+f]=v[f]
        if all(isinstance(v[f],list) for f in ('day','m5')) and market_days:
            data=features(v['m5'],{b.end.date():b for b in v['day']},market_days,day,cut,q.get(k))
            infos[k]={i:x for i,x in data.items() if k!=index or i not in {'vwap_kind','last8'}}
        serialized[k]={f:[b.row() for b in v[f] if b.end<=cut] for f in ('day','m5') if isinstance(v[f],list)}
    report=dict(version=VERSION,mode='live' if a.live else 'review',asof=cut.isoformat(),captured_at=captured.isoformat(),
                trade_date=str(day),quotes=q,market=market_meta,price_evidence=infos,errors=errors,
                sources=dict(m5=THS,daily=THS,quote=QQ,market=RANK),
                q2_candidate_ready=False,
                q2_note='No trading signals without audited point-in-time theme, synchronized breadth and risk evidence.')
    out=DATA_HOME/'output'/captured.strftime('%Y%m%d-%H%M%S-%f')
    save(out/'raw.json.gz',dict(data=serialized,quotes=q,market=broad,sources=report['sources'],
                               captured_at=captured.isoformat(),adjust='actual',units='share,CNY; benchmark volume as reported'),True)
    audited=json.loads(a.audited.read_text(encoding='utf-8-sig')) if a.audited else None
    results={}
    for k in codes:
        try:
            snap=snapshot_for_score(k,infos.get(k,{}),report,audited)
            sf=out/f'snapshot-{k}.json'
            save(sf,snap)
            run=subprocess.run([sys.executable,'-X','utf8','-B',str(SKILL),str(sf)],encoding='utf-8',capture_output=True,timeout=8)
            if run.returncode: raise ValueError(run.stderr or 'Original scorer failed')
            results[k]=json.loads(run.stdout)
        except Exception as exc: errors[k+'/scorer']=str(exc)
    report['scores']=results
    report['q2_candidate_ready']=any(str(r.get('decision','')).startswith('\u5019\u9009\u901a\u8fc7') for r in results.values())
    save(out/'report.json',report)
    print(json.dumps({'report':str(out/'report.json'),'mode':report['mode'],'trade_date':str(day),
          'quotes':{k:v['change_pct'] for k,v in q.items()},
          'coverage':{k:{n:v[n] for n in ('m5_rows','daily_rows','last20_complete_sessions','same_slot_template_ready','prev_close_matches')} for k,v in infos.items()},
          'market':market_meta,'decisions':{k:v.get('decision') for k,v in results.items()},'errors':errors},ensure_ascii=False,indent=2))
    return 0 if any(i['same_slot_template_ready'] for k,i in infos.items() if k!=index) else 2

if __name__=='__main__': sys.exit(main())
