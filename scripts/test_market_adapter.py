
"""Offline regression tests for Q2.2 data route and version compatibility."""
import copy
import unittest
from datetime import date, datetime, time, timedelta

from q22_market import CN, FIELDS, ENDS, Bar, features, parse_series, snapshot_for_score, symbol
from score_quant_snapshot import score_snapshot
from test_quant_snapshot import fusion_fixture

class AdapterTests(unittest.TestCase):
    def test_prior_replays_match(self):
        for green in (False,True):
            good=fusion_fixture(green)
            failed=copy.deepcopy(good);failed["flags"]=["membership_unverifiable"]
            for original in (good,failed):
                newer=copy.deepcopy(original); newer["version"]="Q2.2-research"
                a=score_snapshot(original);b=score_snapshot(newer)
                self.assertEqual(a.pop('version'),"Q2.1-research")
                self.assertEqual(b.pop('version'),"Q2.2-research")
                self.assertEqual(a,b)

    def test_market_prefix_required(self):
        self.assertEqual(symbol('600519.SH'),'sh600519')
        self.assertRaises(ValueError,symbol,'000001')

    def test_provider_schema_and_bar_boundary(self):
        d=date(2026,12,18)
        def package(h,m):
            tt=datetime.combine(d,time(h,m),CN).timestamp()*1000
            return {'status_code':0,'data':{'quote_data':[{'code':'600519','market':'17',
                 'data_fields':FIELDS,'value':[[tt,10,11,9,10,100,1000]]}]}}
        self.assertEqual(parse_series(package(9,35),'sh600519','m5',d,d)[0].volume,100)
        self.assertRaises(ValueError,parse_series,package(9,34),'sh600519','m5',d,d)
        self.assertRaises(ValueError,parse_series,package(9,35),'sh600126','m5',d,d)

    def test_missing_bar_or_historical_slot_closes_gate(self):
        d=date(2026,12,18)
        days=[d-timedelta(days=n) for n in range(20,-1,-1)]
        cut=datetime.combine(d,ENDS[7],CN)
        bars=[Bar(datetime.combine(day,t,CN),10,11,9,10,100,1000) for day in days for t in ENDS]
        def check(b):return features(b,{},days,d,cut,None)
        result=check(bars)
        self.assertTrue(result['closed_price_pipe_ready'])
        self.assertEqual(result['last8'][-1]['end'],cut.isoformat())
        self.assertEqual(result['last8'][-1]['vwap'],10)
        self.assertFalse(check([b for b in bars if b.end!=cut])['same_slot_template_ready'])
        self.assertFalse(check(bars[1:])['same_slot_template_ready'])

    def test_missing_membership_is_not_a_candidate(self):
        rt={'asof':'2026-12-18T10:30:00+08:00','captured_at':'2026-12-18T10:30:10+08:00','mode':'live'}
        snap=snapshot_for_score('sh600519',{},rt,None)
        self.assertEqual(snap['version'],'Q2.2-research')
        self.assertIn('membership_unverifiable',snap['flags'])
        self.assertIn('membership_unverifiable',score_snapshot(snap)['reasons'])

if __name__=='__main__': unittest.main()
