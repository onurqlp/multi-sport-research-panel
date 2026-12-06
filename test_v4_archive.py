import copy,datetime as dt,json,sqlite3,unittest
from contextlib import closing
import v4_archive as a
class ArchiveTests(unittest.TestCase):
 def setUp(self):
    self.c=a.connect(":memory:")
    self.b=(a.ROOT/"today.json").read_bytes()
    self.x=json.loads(self.b)
    self.now=a.parse(self.x["generated_at"])+dt.timedelta(minutes=10)
 def tearDown(self):self.c.close()
 def put(self,x=None,now=None):
    b=self.b if x is None else json.dumps(x).encode()
    with self.c:return a.ingest(self.c,b,now or self.now)
 def test_ingest_and_repeat(self):
    r=self.put();self.assertEqual(r["new_records"],8)
    self.assertEqual(self.put()["new_records"],0)
    self.assertEqual(a.check(self.c)["snapshots"],1)
 def test_append_only(self):
    self.put()
    for op in ("DELETE FROM records","UPDATE records SET sha='bad'"):
      with self.assertRaises(sqlite3.IntegrityError):self.c.execute(op)
 def test_actual_observation(self):
    self.put()
    for _,r in a.rows(self.c,"records"):
      self.assertEqual(r["first_observed_at"],a.ts(self.now));self.assertEqual(r["as_of"],"AS_OF_DOGRULANMADI")
 def test_expiry(self):
    self.put(now=self.now+dt.timedelta(days=1))
    self.assertFalse(any(r["observed_before_expiry"] for _,r in a.rows(self.c,"records")))
    self.assertFalse(any(r["observed_before_kickoff"] for _,r in a.rows(self.c,"records")))
 def test_no_future_claim(self):
    with self.assertRaises(ValueError):self.put(now=self.now-dt.timedelta(hours=1))
 def test_invalid_vector(self):
    x=copy.deepcopy(self.x);next(m for m in x["matches"] if m["probabilities"])["probabilities"]["elo"]=[.7,.7,.7]
    with self.assertRaises(ValueError):self.put(x)
 def test_unsupported_source(self):
    x=copy.deepcopy(self.x);x["sources"][0]["url"]="https://example.com/no"
    with self.assertRaises(ValueError):self.put(x)
 def test_duplicate_match(self):
    x=copy.deepcopy(self.x);x["matches"].append(x["matches"][0])
    with self.assertRaises(ValueError):self.put(x)
 def test_eligibility(self):
    x=copy.deepcopy(self.x);m=next(m for m in x["matches"] if m["league"]=="Premier League")
    m["probabilities"]={n:[.4,.3,.3] for n in a.MODELS};m["status"]="model_available"
    with self.assertRaises(ValueError):self.put(x)
 def test_failure_retains_archive(self):
    self.put()
    def fail(url):raise TimeoutError()
    r=a.execute(self.c,fail,False)
    self.assertEqual(r["status"],"source_error");self.assertEqual(a.check(self.c)["records"],8)
    self.assertEqual(a.check(self.c)["runs"],1)
 def test_distinct_version(self):
    self.put();x=copy.deepcopy(self.x);x["generated_at"]=a.ts(a.parse(x["generated_at"])+dt.timedelta(seconds=1))
    self.assertEqual(self.put(x)["new_records"],8);self.assertEqual(a.check(self.c)["records"],16)
 def test_hash_tamper(self):
    self.put();self.c.execute("DROP TRIGGER no_records_update")
    self.c.execute("UPDATE records SET sha='bad'")
    with self.assertRaises(ValueError):a.check(self.c)
 def test_reconcile_missing_and_repeat(self):
    self.put()
    def fetch(url):return b"[]"
    with self.c:r=a.reconcile_all(self.c,fetch)
    self.assertEqual(r["statuses"],{"missing":8})
    with self.c:a.reconcile_all(self.c,fetch)
    self.assertEqual(a.check(self.c)["events"],8)
 def test_reconcile_error(self):
    self.put()
    def fail(url):raise TimeoutError()
    with self.c:r=a.reconcile_all(self.c,fail)
    self.assertEqual(r["statuses"],{"source_error":8});self.assertEqual(len(r["errors"]),3)
 def test_dashboard_expired_and_unmodeled(self):
    self.put()
    r=a.dashboard_summary(self.c,self.now+dt.timedelta(days=1))
    self.assertEqual(r["availability"],{"active_observation":0,"expired":5,"unmodeled":3,"unavailable":0})
 def test_reconciliation_resolved_never_active(self):
    self.put()
    rid,r=next((i,r) for i,r in a.rows(self.c,"records") if r["probabilities"])
    with self.c:a.append(self.c,"events",{"record_id":rid,"source_url":"test","source_sha256":"test","observed_at":a.ts(self.now),"result":{"status":"resolved","home_score":0,"away_score":0}})
    self.assertEqual(a.dashboard_summary(self.c,self.now)["availability"]["active_observation"],0)
 def test_summary_read_only(self):
    self.put();before=a.check(self.c);a.dashboard_summary(self.c,self.now)
    self.assertEqual(before,a.check(self.c))
 def test_unique_fixture_counter(self):
    self.put();x=copy.deepcopy(self.x);x["generated_at"]=a.ts(a.parse(x["generated_at"])+dt.timedelta(seconds=1))
    self.put(x)
    r=a.dashboard_summary(self.c,self.now)
    self.assertEqual(r["counts"]["records"],16)
    self.assertEqual(r["unique_fixtures"],8)
 def test_pending_vs_unavailable(self):
    self.put()
    r=a.dashboard_summary(self.c,self.now)
    self.assertEqual(r["availability"]["unavailable"],5)
    self.assertEqual(r["availability"]["expired"],0)
 def test_replace_protected(self):
    self.put();r=self.c.execute("SELECT * FROM records LIMIT 1").fetchone()
    with self.assertRaises(sqlite3.IntegrityError):
        self.c.execute("INSERT OR REPLACE INTO records VALUES(?,?,?)",(r["id"],r["payload"],r["sha"]))
if __name__=="__main__":unittest.main(verbosity=2)
