import unittest,datetime as d,json,copy
from monitor import *
NOW=d.datetime(2026,12,6,12,tzinfo=UTC)
EMPTY={"schema":"v4-source-audit-1","runs":[]}
def sample(day="2026-12-05",score=[1,0]):return json.dumps({"matches":[{"date":day,"team1":"A","team2":"B","score":{"ft":score}}]}).encode()
class QC(unittest.TestCase):
 def test_ok(self):
  x,c=update(EMPTY,NOW,"one",lambda u:sample());self.assertTrue(c);self.assertTrue(validate(x));self.assertEqual(x["runs"][0]["status"],"ok")
 def test_idempotence(self):
  x,_=update(EMPTY,NOW,"one",lambda u:sample());y,c=update(x,NOW,"one",lambda u:None);self.assertFalse(c);self.assertEqual(x,y)
 def test_chain(self):
  x,_=update(EMPTY,NOW,"one",lambda u:sample());y,_=update(x,NOW+d.timedelta(days=1),"two",lambda u:sample());self.assertEqual(y["runs"][1]["previous_hash"],x["runs"][0]["hash"])
 def test_tamper(self):
  x,_=update(EMPTY,NOW,"one",lambda u:sample());x["runs"][0]["status"]="bad"
  with self.assertRaises(ValueError):validate(x)
 def test_stale(self):
  x,_=update(EMPTY,NOW,"one",lambda u:sample("2026-09-20"));self.assertTrue(all(r["status"]=="stale_results" for r in x["runs"][0]["sources"]))
 def test_future(self):
  x,_=update(EMPTY,NOW,"one",lambda u:sample("2026-12-07"));self.assertEqual(x["runs"][0]["status"],"source_error")
 def test_failure_retained(self):
  x,_=update(EMPTY,NOW,"one",lambda u:sample());y,_=update(x,NOW,"two",lambda u:b"bad");self.assertEqual(y["runs"][0],x["runs"][0]);self.assertEqual(y["runs"][1]["status"],"source_error")
 def test_no_raw(self):
  x,_=update(EMPTY,NOW,"one",lambda u:sample());self.assertNotIn("team1",json.dumps(x));self.assertNotIn("score",json.dumps(x))
 def test_expiry(self):
  x,_=update(EMPTY,NOW,"one",lambda u:sample());self.assertEqual(d.datetime.fromisoformat(x["runs"][0]["expires_at"])-NOW,d.timedelta(hours=30))
 def test_rehashed_false_freshness(self):
  x,_=update(EMPTY,NOW,"one",lambda u:sample("2026-09-20"));r=x["runs"][0];r["sources"][0]["status"]="recent_results";r["hash"]=digest({k:v for k,v in r.items() if k!="hash"})
  with self.assertRaises(ValueError):validate(x)
 def test_rehashed_bad_counts(self):
  x,_=update(EMPTY,NOW,"one",lambda u:sample());r=x["runs"][0];r["sources"][0]["completed"]=2;r["hash"]=digest({k:v for k,v in r.items() if k!="hash"})
  with self.assertRaises(ValueError):validate(x)
 def test_rehashed_wrong_time(self):
  x,_=update(EMPTY,NOW,"one",lambda u:sample());r=x["runs"][0];r["sources"][0]["checked_at"]="2026-12-05T12:00:00+00:00";r["hash"]=digest({k:v for k,v in r.items() if k!="hash"})
  with self.assertRaises(ValueError):validate(x)
if __name__=="__main__":unittest.main()
