import contextlib
from datetime import datetime, timezone
import gzip
import io
from pathlib import Path
import sys
import tempfile
import unittest
import unittest.mock

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
import geoip

# Same layout as DB-IP's dbip-country-lite CSV: start,end,country.
CSV=b'''0.0.0.0,0.255.255.255,ZZ
1.0.0.0,1.0.0.255,AU
1.0.1.0,1.0.3.255,CN
1.0.4.0,1.0.7.255,AU
1.0.8.0,1.0.15.255,CN
1.0.16.0,1.0.16.255,JP
1.0.17.0,1.0.17.255,JP
1.0.18.0,203.0.112.255,US
203.0.113.0,255.255.255.255,ZZ
::,2001:200:ffff:ffff:ffff:ffff:ffff:ffff,ZZ
2001:201::,2001:201:0:ffff:ffff:ffff:ffff:ffff,JP
2001:201:1::,2a00:ffff:ffff:ffff:ffff:ffff:ffff:ffff,US
2a01::,2a01:0:0:ffff:ffff:ffff:ffff:ffff,FR
2a01:0:1::,ffff:ffff:ffff:ffff:ffff:ffff:ffff:ffff,ZZ
'''


class GeoIPTests(unittest.TestCase):
    def table(self,raw=CSV):
        countries=geoip.Countries();countries.load(geoip.build(raw));return countries

    def test_lookup(self):
        countries=self.table(gzip.compress(CSV))
        for address,code in [('1.0.0.1','AU'),('1.0.2.9','CN'),('1.0.16.5','JP'),('1.0.17.200','JP'),('8.8.8.8','US'),('203.0.113.5','--'),
                             ('2001:201::1','JP'),('2001:4860::8888','US'),('2a01::5','FR'),('::ffff:1.0.0.1','AU'),
                             ('10.0.0.1','--'),('127.0.0.1','--'),('192.168.1.1','--'),('not an ip','--')]:
            self.assertEqual(countries.lookup(address),code,address)
        self.assertEqual(geoip.Countries().lookup('1.0.0.1'),'--')

    def test_adjacent_ranges_are_merged(self):
        raw=geoip.build(CSV)
        self.assertLess(len(raw),len(geoip.build(CSV.replace(b'1.0.17.255,JP',b'1.0.17.255,KR'))))

    def test_broken_tables_are_rejected(self):
        raw=geoip.build(CSV)
        for bad in (raw[:-3],b'nonsense',raw.replace(b'"v4": ',b'"v4": 9')):
            with self.assertRaises(Exception):geoip.Countries().load(bad)
        with self.assertRaises(ValueError):geoip.build(b'')


class Response(io.BytesIO):
    pass


class CountryTableTests(unittest.TestCase):
    def test_monthly_download_with_fallback(self):
        import public_data_server
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        urls=[]
        def opener(url):
            urls.append(url)
            if '2026-12' in url:raise OSError('not yet published')
            return contextlib.closing(Response(gzip.compress(CSV)))
        now=datetime(2026,12,1,1,0,tzinfo=timezone.utc).timestamp()
        table=public_data_server.CountryTable(tmp.name,opener,clock=lambda:now)
        with unittest.mock.patch.dict('os.environ',{'HF_PUBLIC_DATA_SOURCE':'internet'}):
            self.assertTrue(table.due())
            self.assertIsNone(table.refresh())
            self.assertEqual([u.rsplit('/',1)[1] for u in urls],['dbip-country-lite-2026-12.csv.gz','dbip-country-lite-2026-11.csv.gz'])
            raw,meta=table.latest()
            self.assertEqual(meta['edition'],'2026-11')
            countries=geoip.Countries();countries.load(raw);self.assertEqual(countries.lookup('1.0.16.1'),'JP')
            # The new edition is tried again only after the retry interval.
            self.assertFalse(table.due())
            now+=7*3600;self.assertTrue(table.due())
        with unittest.mock.patch.dict('os.environ',{'HF_PUBLIC_DATA_SOURCE':'file'}):
            self.assertFalse(table.due())


if __name__=='__main__':unittest.main()
