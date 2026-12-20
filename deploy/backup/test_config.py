import unittest
from config_backup import expiry,DAY
class Retention(unittest.TestCase):
    def test_prune(self):
        import datetime as dt
        now=dt.datetime(2026,12,19,10,tzinfo=dt.timezone.utc).timestamp()
        keep='lwcfg-20251015T090000Z-00000000.tar.age'
        expired='lwcfg-20261205T100000Z-1234abcd.tar.age'
        fresh='lwcfg-20261205T100001Z-1234abcd.tar.age'
        db=expired.replace('lwcfg-', 'lw-')
        unrelated='other.tar.age'
        items=[keep,expired,fresh,db,unrelated,'subdir/'+expired]
        all_names=set(items+[x+'.sha256' for x in items]+[expired.replace('abcd','aaaa')])
        self.assertEqual(list(expiry(all_names,'identity',keep,now)),[expired])
        self.assertEqual(list(expiry(all_names,'postgres',fresh,now)),[db])
        self.assertEqual(list(expiry(all_names,'postgres',db,now+DAY)),[])
