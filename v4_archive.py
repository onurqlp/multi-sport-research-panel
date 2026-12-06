"""GO3 local archive of already published sports research. No generation of new forecasts."""
import argparse, datetime as dt, hashlib, json, math, sqlite3, urllib.request, uuid
from pathlib import Path
from contextlib import closing
ROOT=Path(__file__).resolve().parent
UTC=dt.timezone.utc
URL="https://raw.githubusercontent.com/onurqlp/multi-sport-research-panel/main/today.json"
LEAGUES={"Bundesliga":"bl1","2. Bundesliga":"bl2","Premier League":"pl"}
MODELS={"frequency","elo","poisson"}
def utc():return dt.datetime.now(UTC)
def ts(t):return t.astimezone(UTC).isoformat(timespec="microseconds")
def parse(s):
    t=dt.datetime.fromisoformat(s.replace("Z","+00:00"))
    if t.utcoffset() is None:raise ValueError("timezone required")
    return t.astimezone(UTC)
def digest(b):return hashlib.sha256(b).hexdigest()
def canonical(v):return json.dumps(v,sort_keys=True,separators=(",",":"),ensure_ascii=False,allow_nan=False)
def key(v):return digest(canonical(v).encode())
def download(url):
    with urllib.request.urlopen(urllib.request.Request(url,headers={"User-Agent":"MSI/4.0 archive research"}),timeout=20) as r:
        b=r.read(8_000_001)
    if len(b)>8_000_000:raise ValueError("response size")
    return b
def connect(path):
    c=sqlite3.connect(path,timeout=15);c.row_factory=sqlite3.Row
    c.execute("PRAGMA foreign_keys=ON");c.execute("PRAGMA recursive_triggers=ON")
    for table in ("snapshots","records","events","runs"):
        c.execute(f"CREATE TABLE IF NOT EXISTS {table}(id TEXT PRIMARY KEY, payload TEXT NOT NULL, sha TEXT NOT NULL)")
        for action in ("UPDATE","DELETE"):
            c.execute(f"CREATE TRIGGER IF NOT EXISTS no_{table}_{action.lower()} BEFORE {action} ON {table} BEGIN SELECT RAISE(ABORT,'append only'); END")
    c.commit();return c
def append(c,table,value):
    h=key(value);row=c.execute(f"SELECT sha,payload FROM {table} WHERE id=?",(h,)).fetchone()
    if row:
        if row["sha"]!=h or key(json.loads(row["payload"]))!=h:raise ValueError("existing hash mismatch")
        return h,False
    c.execute(f"INSERT INTO {table} VALUES(?,?,?)",(h,canonical(value),h));return h,True
def rows(c,table):
    for r in c.execute(f"SELECT * FROM {table} ORDER BY rowid"):
        v=json.loads(r["payload"])
        if key(v)!=r["sha"] or r["id"]!=r["sha"]:raise ValueError("archive integrity")
        yield r["id"],v
def validate(b,observed):
    x=json.loads(b)
    if x.get("license")!="ODbL-1.0" or not x.get("attribution"):raise ValueError("rights")
    gen=parse(x["generated_at"])
    if gen>observed:raise ValueError("future generated timestamp")
    if gen.astimezone(dt.timezone(dt.timedelta(hours=3))).date().isoformat()!=x["local_date"]:raise ValueError("snapshot date")
    sources=x["sources"]; seen=set(); source_ids=set()
    if not sources:raise ValueError("missing sources")
    for s in sources:
        if not s["url"].startswith("https://api.openligadb.de/getmatchdata/") or s.get("license")!="ODbL-1.0":raise ValueError("source allowlist")
        h=s["sha256"]
        if len(h)!=64 or any(ch not in "0123456789abcdef" for ch in h) or type(s["records"])!=int or s["records"]<0:raise ValueError("source hash/count")
        if s["url"] in source_ids:raise ValueError("duplicate source")
        source_ids.add(s["url"])
    for m in x["matches"]:
        if m["league"] not in LEAGUES or not str(m["id"]).isdigit() or not m["home"] or not m["away"] or m["home"]==m["away"]:raise ValueError("identity")
        k=(m["league"],str(m["id"]));kick=parse(m["kickoff_utc"])
        if k in seen or kick<=gen:raise ValueError("duplicate or kickoff before claimed generation")
        seen.add(k)
        if kick.astimezone(dt.timezone(dt.timedelta(hours=3))).date().isoformat()!=x["local_date"]:raise ValueError("fixture date")
        p=m["probabilities"]
        if p is not None:
            if m["league"]=="Premier League" or m["status"]!="model_available" or set(p)!=MODELS:raise ValueError("model eligibility")
            for v in p.values():
                if len(v)!=3 or any(type(n) not in (int,float) or not math.isfinite(n) or n<0 or n>1 for n in v) or abs(sum(v)-1)>1e-6:raise ValueError("probability")
        elif m["status"]=="model_available":raise ValueError("missing output")
    return x,gen
def ingest(c,b,observed,origin=URL):
    x,gen=validate(b,observed);raw_hash=digest(b)
    # Keep first actual observation only; source's generation timestamp is self-reported.
    existing=next(((i,v) for i,v in rows(c,"snapshots") if v["raw_sha256"]==raw_hash),None)
    if existing:return {"snapshot":existing[0],"new_snapshot":0,"new_records":0}
    meta={"raw_sha256":raw_hash,"observed_at":ts(observed),"claimed_generated_at":ts(gen),"origin":origin,"license":x["license"],"attribution":x["attribution"],"sources":x["sources"],"local_reference_model_sha256":digest((ROOT/"forecast_model.py").read_bytes()),"model_hash_verified_for_original_run":False,"publication_time_verified":False}
    sid,_=append(c,"snapshots",meta)
    count=0
    for m in x["matches"]:
        kick=parse(m["kickoff_utc"]);expiry=min(kick,gen+dt.timedelta(hours=12))
        r={"snapshot_id":sid,"match_id":str(m["id"]),"league":m["league"],"home":m["home"],"away":m["away"],"kickoff_utc":ts(kick),"first_observed_at":ts(observed),"expires_at":ts(expiry),"observed_before_kickoff":observed<kick,"observed_before_expiry":observed<expiry,"source":"OpenLigaDB","model_status":m["status"],"probabilities":m["probabilities"],"as_of":"AS_OF_DOGRULANMADI"}
        _,new=append(c,"records",r);count+=new
    return {"snapshot":sid,"new_snapshot":1,"new_records":count}
def check(c):
    if c.execute("PRAGMA integrity_check").fetchone()[0]!="ok":raise ValueError("sqlite integrity")
    tables={t:dict(rows(c,t)) for t in ("snapshots","records","events","runs")}
    for v in tables["records"].values():
        if v["snapshot_id"] not in tables["snapshots"]:raise ValueError("missing snapshot")
    for v in tables["events"].values():
        if v["record_id"] not in tables["records"]:raise ValueError("missing record")
    return {t:len(x) for t,x in tables.items()}
def reconcile_all(c,fetch=download):
    from v4_reconcile import reconcile
    cache={};counts={}; errors=[]
    for rid,r in rows(c,"records"):
        kick=parse(r["kickoff_utc"]);year=kick.year if kick.month>=7 else kick.year-1
        url=f"https://api.openligadb.de/getmatchdata/{LEAGUES[r['league']]}/{year}"
        if url not in cache:
            try:
                raw=fetch(url);observed=ts(utc());data=json.loads(raw)
                if not isinstance(data,list):raise ValueError("result list")
                index={}
                for m in data:
                    k=str(m["matchID"])
                    if k in index:raise ValueError("duplicate matchID")
                    index[k]=m
                cache[url]=(index,digest(raw),observed,None)
            except Exception as exc:
                cache[url]=(None,None,ts(utc()),type(exc).__name__)
                errors.append({"source":url,"error":type(exc).__name__})
        index,h,observed,err=cache[url]
        result={"status":"source_error"} if err else reconcile(r,index.get(r["match_id"]))
        event={"record_id":rid,"source_url":url,"source_sha256":h,"observed_at":observed,"result":result}
        # New observation recorded only if evidence or outcome changed.
        prev=next((v for _,v in reversed(list(rows(c,"events"))) if v["record_id"]==rid),None)
        if not prev or (prev["source_sha256"],prev["result"])!=(h,result):append(c,"events",event)
        status=result["status"];counts[status]=counts.get(status,0)+1
    return {"statuses":counts,"errors":errors}
def execute(c,fetch=download,reconcile_now=True):
    run_id=str(uuid.uuid4());start=utc();summary={"run_id":run_id,"started_at":ts(start)}
    try:
        b=fetch(URL);observed=utc()
        c.execute("BEGIN IMMEDIATE")
        summary.update(ingest(c,b,observed));c.commit()
        summary["status"]="ok"
    except Exception as exc:
        c.rollback();summary.update(status="source_error",error=type(exc).__name__,retained_archive=True)
    if reconcile_now:
        try:
            c.execute("BEGIN IMMEDIATE");summary["reconciliation"]=reconcile_all(c,fetch);c.commit()
        except Exception as exc:
            c.rollback();summary["reconciliation"]={"errors":[{"error":type(exc).__name__}]}
        if summary["reconciliation"]["errors"] and summary["status"]=="ok":summary["status"]="partial"
    summary["finished_at"]=ts(utc());summary["counts_before_run_record"]=check(c)
    c.execute("BEGIN IMMEDIATE");append(c,"runs",summary);c.commit()
    return summary
def dashboard_summary(c,now):
    """Read-only derived view; never creates or modifies archive records."""
    if now.utcoffset() is None:raise ValueError("timezone required")
    latest={}
    for _,ev in rows(c,"events"):latest[ev["record_id"]]=ev
    counts={"active_observation":0,"expired":0,"unmodeled":0,"unavailable":0}
    status={};unique={}
    for rid,r in rows(c,"records"):
        k=(r["league"],r["match_id"])
        if k not in unique or parse(r["first_observed_at"])>=parse(unique[k][1]["first_observed_at"]):unique[k]=(rid,r)
    for rid,r in unique.values():
        event=latest.get(rid)
        state=event["result"]["status"] if event else "unreconciled"
        status[state]=status.get(state,0)+1
        if r["probabilities"] is None:counts["unmodeled"]+=1
        elif now>=parse(r["expires_at"]) or not r["observed_before_expiry"]:counts["expired"]+=1
        elif state=="pending":counts["active_observation"]+=1
        else:counts["unavailable"]+=1
    return {"as_of":ts(now),"counts":check(c),"availability":counts,"unique_fixtures":len(unique),"result_status":status,
            "scope":"observed research archive, not verified original publication or new forecasts; source manifest hashes are publisher claims unless separately fetched",
            "last_runs":[r for _,r in list(rows(c,"runs"))[-10:]]}

def main():
    ap=argparse.ArgumentParser();ap.add_argument("--db",default="go3_local/archive.sqlite3");ap.add_argument("--output",default="go3_local/run_summary.json");ap.add_argument("--no-reconcile",action="store_true");args=ap.parse_args()
    p=Path(args.db);p.parent.mkdir(parents=True,exist_ok=True)
    try:
        with closing(connect(p)) as c:
            check(c)
            result=execute(c,reconcile_now=not args.no_reconcile);result["final_counts"]=check(c);result["dashboard"]=dashboard_summary(c,utc())
    except Exception as exc:
        # If the database itself cannot be trusted, do not write to it or retain a stale summary as valid.
        result={"status":"archive_error","observed_at":ts(utc()),"error":type(exc).__name__,"dashboard":None,"valid":False}
    target=Path(args.output);target.parent.mkdir(parents=True,exist_ok=True)
    tmp=target.with_suffix(".tmp");tmp.write_text(json.dumps(result,indent=2)+"\n",encoding="utf-8");tmp.replace(target)
    print(json.dumps(result,ensure_ascii=True,indent=2))
    if result["status"]!="ok":raise SystemExit(2)
if __name__=="__main__":main()
