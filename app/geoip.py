"""Country of a client address, for the access analytics' per-country counts.

The table comes from DB-IP's free "IP to Country Lite" database (CC BY 4.0,
https://db-ip.com), downloaded once a month by the public-data container and
passed to CHUCK over its API in a compact form. CHUCK looks the address up in
memory and keeps only the two-letter country code; the address is never stored.

Compact form: b'CHUCKGEO1', a JSON header line, then the range starts and
country indexes as little-endian arrays (IPv4 as 32-bit starts, IPv6 as the
upper 64 bits of each start, which is finer than any country boundary).
"""
from array import array
from bisect import bisect_right
import csv
import gzip
import io
import ipaddress
import json
import sys

MAGIC=b'CHUCKGEO1\n'
UNKNOWN='--'


def _little(a):
    if sys.byteorder!='little':a.byteswap()
    return a


def build(csv_bytes):
    """DB-IP country CSV (gzip or plain; start,end,country per line) -> compact bytes."""
    if csv_bytes[:2]==b'\x1f\x8b':csv_bytes=gzip.decompress(csv_bytes)
    codes=[UNKNOWN];index={UNKNOWN:0}
    tables={4:([],[]),6:([],[])}
    last={4:None,6:None}
    for row in csv.reader(io.StringIO(csv_bytes.decode('ascii'))):
        if len(row)<3:continue
        start=ipaddress.ip_address(row[0].strip());code=row[2].strip().upper()
        if len(code)!=2 or not code.isalpha() or code=='ZZ':code=UNKNOWN
        if code not in index:index[code]=len(codes);codes.append(code)
        version=start.version;value=int(start) if version==4 else int(start)>>64
        starts,idx=tables[version]
        if last[version]==code:continue # merged with the previous range of the same country
        if starts and starts[-1]==value:idx[-1]=index[code]
        else:starts.append(value);idx.append(index[code])
        last[version]=code
    if not tables[4][0] and not tables[6][0]:raise ValueError('no ranges')
    if len(codes)>255:raise ValueError('too many countries')
    head=json.dumps(dict(codes=codes,v4=len(tables[4][0]),v6=len(tables[6][0]))).encode()+b'\n'
    return MAGIC+head+b''.join([_little(array('I',tables[4][0])).tobytes(),array('B',tables[4][1]).tobytes(),
                                _little(array('Q',tables[6][0])).tobytes(),array('B',tables[6][1]).tobytes()])


class Countries:
    """In-memory lookup; empty until a table is loaded."""
    def __init__(self):
        self.table=None

    @property
    def loaded(self):
        return self.table is not None

    def load(self,raw):
        if not raw.startswith(MAGIC):raise ValueError('not a country table')
        line,_,rest=raw[len(MAGIC):].partition(b'\n')
        head=json.loads(line);n4,n6=int(head['v4']),int(head['v6'])
        if len(rest)!=n4*5+n6*9:raise ValueError('truncated country table')
        cut=lambda a,b:rest[a:b]
        v4=_little(array('I',cut(0,n4*4)));i4=array('B',cut(n4*4,n4*5))
        v6=_little(array('Q',cut(n4*5,n4*5+n6*8)));i6=array('B',cut(n4*5+n6*8,len(rest)))
        codes=[c if isinstance(c,str) and len(c)==2 else UNKNOWN for c in head['codes']]
        if any(i>=len(codes) for i in (*i4,*i6)):raise ValueError('invalid country index')
        self.table=(codes,{4:(v4,i4),6:(v6,i6)})

    def lookup(self,address):
        """Two-letter code, or '--' when unknown (no table, private or unlisted address)."""
        table=self.table
        if table is None:return UNKNOWN
        try:ip=ipaddress.ip_address(address.strip())
        except ValueError:return UNKNOWN
        if ip.version==6 and ip.ipv4_mapped:ip=ip.ipv4_mapped
        if not ip.is_global:return UNKNOWN
        codes,ranges=table;starts,idx=ranges[ip.version]
        value=int(ip) if ip.version==4 else int(ip)>>64
        at=bisect_right(starts,value)-1
        return codes[idx[at]] if at>=0 else UNKNOWN
