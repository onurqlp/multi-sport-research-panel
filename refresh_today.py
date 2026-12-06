"""Public sporting results research. No betting selections, odds or transactions."""
from pathlib import Path
import argparse, collections, datetime as dt, hashlib, itertools, json, math, urllib.request
from zoneinfo import ZoneInfo
from forecast_model import Models, outcome, score_one
UTC=dt.timezone.utc
# Fixed UTC+3 Turkey, no reliance on Windows tzdata.
TR=dt.timezone(dt.timedelta(hours=3))
SOURCES={"bl1":"Bundesliga","bl2":"2. Bundesliga","pl":"Premier League"}
LICENSE="ODbL-1.0"
BASE="https://api.openligadb.de/getmatchdata"
def parse_time(s):
    x=dt.datetime.fromisoformat(s.replace("Z","+00:00"))
    if x.utcoffset()!=dt.timedelta(0):raise ValueError("UTC time required")
    return x
def pull(league,year):
    url=f"{BASE}/{league}/{year}"
    with urllib.request.urlopen(urllib.request.Request(url,headers={"User-Agent":"MultiSportResearch/3.2 (daily public sports research)"}),timeout=20) as response:
        b=response.read()
    raw=json.loads(b)
    if not isinstance(raw,list):raise ValueError("invalid source")
    return raw,{"url":url,"sha256":hashlib.sha256(b).hexdigest(),"records":len(raw),"license":LICENSE}
def normalize(raw,league,year):
    out=[];seen=set()
    for m in raw:
        key=m["matchID"];start=parse_time(m["matchDateTimeUTC"])
        if key in seen or not dt.date(year,7,1)<=start.date()<dt.date(year+1,7,1):raise ValueError("duplicate or season mismatch")
        seen.add(key)
        h,a=m["team1"],m["team2"]
        if h["teamId"]==a["teamId"]:raise ValueError("same team")
        g={"id":str(key),"match_date":start.astimezone(TR).date().isoformat(),"start":start,"home_id":str(h["teamId"]),"away_id":str(a["teamId"]),"home":h["teamName"],"away":a["teamName"],"neutral":0,"finished":m["matchIsFinished"],"league":league}
        if g["finished"]:
            finals=[r for r in m["matchResults"] if r.get("resultTypeKind")=="After90Minutes"]
            if len(finals)!=1:raise ValueError("ambiguous final score")
            g["home_score"],g["away_score"]=finals[0]["pointsTeam1"],finals[0]["pointsTeam2"]
            if any(type(v)!=int or v<0 for v in (g["home_score"],g["away_score"])):raise ValueError("bad score")
        out.append(g)
    return out
def evaluate(games,test_start):
    model=Models(3);metrics=collections.defaultdict(lambda:[0.,0.,0.,0]);hist=collections.Counter()
    for day,gg in itertools.groupby(sorted(games,key=lambda x:(x["match_date"],x["id"])),key=lambda x:x["match_date"]):
        batch=list(gg);ps=[model.predict(g) for g in batch]
        for g,p in zip(batch,ps):
            if day>=test_start:
                for name,probs in p.items():
                    v=score_one(outcome(g,3),probs);m=metrics[name];m[0]+=1
                    for i,z in enumerate(v,1):m[i]+=z
            hist.update((g["home_id"],g["away_id"]))
        model.update_day(batch,ps)
    return model,hist,{n:{"n":int(x[0]),"log_loss":x[1]/x[0],"brier":x[2]/x[0],"accuracy":x[3]/x[0]} for n,x in metrics.items() if x[0]}
def build(now,fetch=pull):
    today=now.astimezone(TR).date();year=today.year if today.month>=7 else today.year-1
    output={"generated_at":now.isoformat(),"local_date":today.isoformat(),"scope":"sporting outcome probabilities; no odds or betting recommendations","license":LICENSE,"attribution":"Data from OpenLigaDB (www.openligadb.de), licensed under ODbL 1.0","leagues":[],"matches":[],"sources":[]}
    for league,label in SOURCES.items():
        try:
            years=range(year-3,year+1) if league!="pl" else [year]
            allgames=[]
            for y in years:
                raw,meta=fetch(league,y);output["sources"].append(meta)
                allgames+=normalize(raw,league,y)
            if len({g["id"] for g in allgames})!=len(allgames):raise ValueError("duplicate across seasons")
            prior=[g for g in allgames if g["finished"] and g["start"]<now and g["match_date"]<today.isoformat()]
            latest=max((g["match_date"] for g in prior),default=None)
            complete_history=league!="pl" and all(sum(g["finished"] and g["start"].year>=y and dt.date(y,7,1)<=g["start"].date()<dt.date(y+1,7,1) for g in allgames)==306 for y in range(year-3,year))
            model,hist,validation=evaluate(prior, f"{year-1}-07-01")
            # Freeze validation to the previous completed season only.
            _,_,validation=evaluate([g for g in prior if g["match_date"]<f"{year}-07-01"],f"{year-1}-07-01")
            valid=complete_history and latest and (today-dt.date.fromisoformat(latest)).days<=7 and all(validation.get(n,{}).get("n")==306 for n in ("frequency","elo","poisson"))
            upcoming=[g for g in allgames if not g["finished"] and now<g["start"] and g["match_date"]==today.isoformat()]
            for g in sorted(upcoming,key=lambda x:x["start"]):
                probs=None
                if valid and min(hist[g["home_id"]],hist[g["away_id"]])>=10:
                    probs={k:[round(x,8) for x in v] for k,v in model.predict(g).items()}
                    if not all(len(v)==3 and all(0<=x<=1 and math.isfinite(x) for x in v) and abs(sum(v)-1)<1e-6 for v in probs.values()):raise ValueError("invalid probabilities")
                output["matches"].append({"id":g["id"],"league":label,"home":g["home"],"away":g["away"],"kickoff_utc":g["start"].isoformat(),"probabilities":probs,"status":"model_available" if probs else "insufficient_history"})
            output["leagues"].append({"league":label,"last_result":latest,"history_games":len(prior),"model_status":"available" if valid else "insufficient_history_or_stale","validation":validation if valid else {},"upcoming":len(upcoming)})
        except Exception as e:
            output["leagues"].append({"league":label,"model_status":"source_error","error":str(e)[:160],"upcoming":0})
    output["matches"].sort(key=lambda g:g["kickoff_utc"])
    return output
def main():
    p=argparse.ArgumentParser();p.add_argument("--output",default="today.json");args=p.parse_args()
    result=build(dt.datetime.now(UTC))
    if not any(l["model_status"]=="available" for l in result["leagues"]):raise SystemExit("No verified active model source; retaining previous snapshot")
    target=Path(args.output);temp=target.with_suffix(".tmp")
    temp.write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n",encoding="utf-8");temp.replace(target)
    for l in result["leagues"]:print(l["league"],l["model_status"],l["upcoming"],l.get("last_result"))
    print("upcoming",len(result["matches"]),"model outputs",sum(g["probabilities"] is not None for g in result["matches"]))
if __name__=="__main__":main()
