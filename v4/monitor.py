"""V4 open-source freshness audit only. No match-level data or forecasts."""
import datetime as dt, hashlib,json,os,sys,urllib.request,re
from pathlib import Path
UTC=dt.timezone.utc
ROOT=Path(__file__).resolve().parent
LEAGUES={"en.1":"Premier League","de.1":"Bundesliga","es.1":"La Liga","it.1":"Serie A","fr.1":"Ligue 1"}
def stamp(t):return t.astimezone(UTC).isoformat(timespec="seconds")
def hashbytes(b):return hashlib.sha256(b).hexdigest()
def digest(v):return hashbytes(json.dumps(v,sort_keys=True,separators=(",",":"),ensure_ascii=False,allow_nan=False).encode())
def fetch(url):
    with urllib.request.urlopen(urllib.request.Request(url,headers={"User-Agent":"Public sports source audit V4"}),timeout=15) as r:
        b=r.read(4_000_001)
    if len(b)>4_000_000:raise ValueError("size_limit")
    return b
def inspect(code,now,fetcher):
    today=now.date();y=today.year if today.month>=7 else today.year-1
    season=f"{y}-{str(y+1)[-2:]}"
    url=f"https://raw.githubusercontent.com/openfootball/football.json/master/{season}/{code}.json"
    result={"code":code,"league":LEAGUES[code],"url":url,"license":"CC0-1.0","checked_at":stamp(now)}
    try:
        b=fetcher(url);x=json.loads(b)["matches"];seen=set();dates=[]
        if not isinstance(x,list) or not x:raise ValueError("empty")
        for m in x:
            day=dt.date.fromisoformat(m["date"]);h=m["team1"];a=m["team2"];k=(h,a)
            if not h or not a or h==a or k in seen or not dt.date(y,7,1)<=day<dt.date(y+1,7,1):raise ValueError("identity")
            seen.add(k);s=m.get("score");ft=s if isinstance(s,list) else (s or {}).get("ft")
            if ft is None:continue
            if not isinstance(ft,list) or len(ft)!=2 or any(type(v)!=int or v<0 for v in ft) or day>today:raise ValueError("score")
            dates.append(day)
        last=max(dates) if dates else None
        age=(today-last).days if last else None
        result.update(status="recent_results" if age is not None and age<=7 else "stale_results",records=len(x),completed=len(dates),last_result=last.isoformat() if last else None,age_days=age,sha256=hashbytes(b))
    except Exception as e:
        result.update(status="source_error",error=type(e).__name__,records=None,completed=None,last_result=None,age_days=None,sha256=None)
    return result
def validate(log):
    if set(log)!={"schema","runs"} or log["schema"]!="v4-source-audit-1" or not isinstance(log["runs"],list):raise ValueError("log_schema")
    prev=None;ids=set();last_time=None
    for run in log["runs"]:
        if set(run)!={"observed_at","expires_at","run_key","sources","status","previous_hash","hash"}:raise ValueError("run_schema")
        h=run["hash"];body={k:v for k,v in run.items() if k!="hash"}
        if h!=digest(body) or run["previous_hash"]!=prev or run["run_key"] in ids:raise ValueError("chain")
        t=dt.datetime.fromisoformat(run["observed_at"]);end=dt.datetime.fromisoformat(run["expires_at"])
        if t.utcoffset()!=dt.timedelta(0) or end-t!=dt.timedelta(hours=30) or (last_time is not None and t<last_time):raise ValueError("time")
        last_time=t
        if not isinstance(run["run_key"],str) or not re.fullmatch(r"[A-Za-z0-9:+-]{1,80}",run["run_key"]):raise ValueError("run_key")
        if [r["code"] for r in run["sources"]]!=list(LEAGUES):raise ValueError("sources")
        for r in run["sources"]:
            allowed={"code","league","url","license","checked_at","status","records","completed","last_result","age_days","sha256","error"}
            y=t.year if t.month>=7 else t.year-1
            url=f"https://raw.githubusercontent.com/openfootball/football.json/master/{y}-{str(y+1)[-2:]}/{r['code']}.json"
            if set(r)!=(allowed if r.get("status")=="source_error" else allowed-{"error"}) or r["league"]!=LEAGUES[r["code"]] or r["license"]!="CC0-1.0" or r["url"]!=url or r["checked_at"]!=run["observed_at"]:raise ValueError("source_scope")
            if r["status"]=="source_error":
                if any(r[k] is not None for k in ("records","completed","last_result","age_days","sha256")) or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*",r["error"]):raise ValueError("error_payload")
            else:
                if any(type(r[k])!=int or r[k]<0 for k in ("records","completed")) or r["completed"]>r["records"] or not re.fullmatch(r"[0-9a-f]{64}",r["sha256"]):raise ValueError("source_counts")
                age=(t.date()-dt.date.fromisoformat(r["last_result"])).days if r["last_result"] is not None else None
                if (r["completed"]==0)!=(age is None) or (age is not None and age<0) or r["age_days"]!=age or r["status"]!=("recent_results" if age is not None and age<=7 else "stale_results"):raise ValueError("source_freshness")
        failures=sum(r["status"]=="source_error" for r in run["sources"])
        if run["status"]!=("ok" if failures==0 else "source_error" if failures==len(LEAGUES) else "partial"):raise ValueError("run_status")
        prev=h;ids.add(run["run_key"])
    return True
def update(log,now,run_key,fetcher=fetch):
    validate(log)
    if any(r["run_key"]==run_key for r in log["runs"]):return log,False
    sources=[inspect(code,now,fetcher) for code in LEAGUES]
    status="ok" if all(r["status"]!="source_error" for r in sources) else "partial" if any(r["status"]!="source_error" for r in sources) else "source_error"
    body={"observed_at":stamp(now),"expires_at":stamp(now+dt.timedelta(hours=30)),"run_key":run_key,"sources":sources,"status":status,"previous_hash":log["runs"][-1]["hash"] if log["runs"] else None}
    run={**body,"hash":digest(body)};result={"schema":log["schema"],"runs":[*log["runs"],run]};validate(result);return result,True
def main():
    path=ROOT/"audit.json";log=json.loads(path.read_text(encoding="utf-8")) if path.exists() else {"schema":"v4-source-audit-1","runs":[]}
    now=dt.datetime.now(UTC);run_key=os.getenv("GITHUB_RUN_ID","local-"+stamp(now))+"-"+os.getenv("GITHUB_RUN_ATTEMPT","1")
    out,changed=update(log,now,run_key)
    if changed:
        if len(json.dumps(out).encode())>20_000_000:raise ValueError("audit_size_limit")
        tmp=path.with_suffix(".tmp");tmp.write_text(json.dumps(out,ensure_ascii=False,indent=2)+"\n",encoding="utf-8");tmp.replace(path)
    r=out["runs"][-1];print("audit",len(out["runs"]),r["status"],"changed",changed,[(s["code"],s["status"],s["last_result"],s["completed"]) for s in r["sources"]])
if __name__=="__main__":main()
