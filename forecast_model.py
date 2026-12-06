"""GO2 retrospective, results-only probability research; no real-time or betting outputs."""
import argparse, collections, datetime, hashlib, itertools, json, math, random, sqlite3
from contextlib import closing
from pathlib import Path

SPLITS = {
 "football:eng-premier-league": ("2024-07-01","2025-01-01",3),
 "basketball:nba": ("2008-07-01","2011-07-01",2),
 "basketball:aba": ("1972-07-01","1974-07-01",2),
}
NAMES = {3:("frequency","elo","poisson"),2:("frequency","elo","gaussian")}
# fixed a priori parameters; no fitting or selecting on validation/test.
PARAMETERS={"laplace":1,"elo_k":24,"elo_home":65,"elo_scale":400,
 "football_draw_prior":0.28,"football_home_goal_prior":1.5,"football_away_goal_prior":1.2,
 "goal_prior_games":10,"goal_league_prior_games":30,"basket_margin_home":3.0,
 "margin_lr":0.06,"margin_sd_prior":12.0,"margin_sd_prior_games":40}

def outcome(g,k):
    h,a=g["home_score"],g["away_score"]
    if h==a:
        if k==2: raise ValueError("tied basketball result")
        return 1
    return 0 if h>a else k-1

def poisson_probs(lam):
    vals=[math.exp(-lam)]
    for i in range(1,65): vals.append(vals[-1]*lam/i)
    total=sum(vals)
    return [x/total for x in vals]

def poisson_result(h,a):
    x,y=poisson_probs(h),poisson_probs(a)
    draw=sum(u*v for u,v in zip(x,y))
    cum=0.; win=0.
    for u,v in zip(x,y):
        win+=u*cum; cum+=v
    lose=max(0.,1.-win-draw)
    return normalize([win,draw,lose])

def normalize(p):
    p=[max(1e-12,v) for v in p]; s=sum(p)
    return [v/s for v in p]

class Models:
    def __init__(self,k):
        self.k=k; self.freq=[float(PARAMETERS['laplace'])]*k; self.allfreq=self.freq[:]
        self.ratings=collections.defaultdict(float)
        self.margin=collections.defaultdict(float); self.resid2=float(PARAMETERS['margin_sd_prior_games'])*PARAMETERS['margin_sd_prior']**2; self.resid_n=PARAMETERS['margin_sd_prior_games']
        self.goal=collections.defaultdict(lambda: [0.,0.,0.])
        self.hn=PARAMETERS['goal_league_prior_games']; self.hsum=self.hn*PARAMETERS['football_home_goal_prior']; self.asum=self.hn*PARAMETERS['football_away_goal_prior']
    def frequencies(self,neutral):
        a=self.allfreq[:] if neutral else self.freq[:]
        if neutral: a[0]=a[-1]=(a[0]+a[-1])/2
        return normalize(a)
    def elo(self,g):
        h,a=g["home_id"],g["away_id"]
        diff=self.ratings.get(h,0.)-self.ratings.get(a,0.)+(0 if g['neutral'] else PARAMETERS['elo_home'])
        r=10**(max(-2000,min(2000,diff))/PARAMETERS['elo_scale'])
        if self.k==2: return normalize([r,1.])
        # Davidson: neutral equal strengths draw probability = .28.
        draw=PARAMETERS['football_draw_prior']; nu=2*draw/(1-draw)
        return normalize([r,nu*math.sqrt(r),1.])
    def poisson(self,g):
        lh,la=self.hsum/self.hn,self.asum/self.hn
        m=(lh+la)/2
        h,a=g["home_id"],g["away_id"]
        hn,hf,ha=self.goal.get(h,(0.,0.,0.)); an,af,aa=self.goal.get(a,(0.,0.,0.))
        prior=PARAMETERS['goal_prior_games']; attack_h=(hf+prior*m)/(hn+prior)/m; defense_h=(ha+prior*m)/(hn+prior)/m
        attack_a=(af+prior*m)/(an+prior)/m; defense_a=(aa+prior*m)/(an+prior)/m
        baseh,basea=(m,m) if g["neutral"] else (lh,la)
        return poisson_result(max(.05,min(8.,baseh*attack_h*defense_a)),max(.05,min(8.,basea*attack_a*defense_h)))
    def gaussian_mean(self,g):
        return self.margin.get(g["home_id"],0.)-self.margin.get(g["away_id"],0.)+(0 if g['neutral'] else PARAMETERS['basket_margin_home'])
    def predict(self,g):
        out={"frequency":self.frequencies(g["neutral"]),"elo":self.elo(g)}
        if self.k==3: out["poisson"]=self.poisson(g)
        else:
            mu=self.gaussian_mean(g); sd=max(5.,math.sqrt(self.resid2/self.resid_n))
            w=(1+math.erf(mu/(sd*math.sqrt(2))))/2
            out["gaussian"]=normalize([w,1-w])
        return out
    def update_day(self,day,predictions):
        # All parameter changes computed from start-of-date state and forecasts.
        rd=collections.defaultdict(float); md=collections.defaultdict(float)
        for g,p in zip(day,predictions):
            y=outcome(g,self.k); h,a=g["home_id"],g["away_id"]; hs,as_=g["home_score"],g["away_score"]
            self.allfreq[y]+=1
            if not g["neutral"]: self.freq[y]+=1
            exp=p["elo"][0]+(p["elo"][1]/2 if self.k==3 else 0)
            actual=1 if y==0 else .5 if self.k==3 and y==1 else 0
            delta=PARAMETERS['elo_k']*(actual-exp); rd[h]+=delta; rd[a]-=delta
            if self.k==2:
                err=(hs-as_)-self.gaussian_mean(g)
                md[h]+=PARAMETERS['margin_lr']*err; md[a]-=PARAMETERS['margin_lr']*err
                self.resid2+=err*err; self.resid_n+=1
            else:
                for t,own,opp in ((h,hs,as_),(a,as_,hs)):
                    z=self.goal[t];z[0]+=1;z[1]+=own;z[2]+=opp
                if not g["neutral"]: self.hsum+=hs;self.asum+=as_;self.hn+=1
        for t,v in rd.items(): self.ratings[t]+=v
        for t,v in md.items(): self.margin[t]+=v

def phase(date,split):
    return "train" if date<split[0] else "validation" if date<split[1] else "test"

def run_league(games,split,store_predictions=False):
    games=list(games)
    if any(a['match_date']>b['match_date'] for a,b in zip(games,games[1:])): raise ValueError('dates must be sorted')
    k=split[2]; model=Models(k)
    logs={part:{n:[] for n in NAMES[k]} for part in ("train","validation","test")}
    counts=collections.Counter()
    for day,group in itertools.groupby(games,key=lambda g:g["match_date"]):
        batch=list(group); guesses=[model.predict(g) for g in batch]
        part=phase(day,split);counts[part]+=len(batch)
        for g,p in zip(batch,guesses):
            y=outcome(g,k)
            for n,probs in p.items(): logs[part][n].append((day,y,probs))
        model.update_day(batch,guesses)
    return counts,logs

def percentile(values,q):
    a=sorted(values); return a[round(q*(len(a)-1))]

def score_one(y,p):
    return (-math.log(p[y]),sum((v-(i==y))**2 for i,v in enumerate(p)),int(max(range(len(p)),key=lambda i:p[i])==y))

def metric(records,bootstrap=False):
    n=len(records)
    if n==0:return {"n":0}
    sums=[0.,0.,0.]; bins=[[0,0.,0] for _ in range(10)]
    classbins=[[[0,0.,0] for _ in range(10)] for _ in records[0][2]]
    clusters=collections.defaultdict(lambda:[0,0.,0.,0.])
    for day,y,p in records:
        v=score_one(y,p)
        for i,x in enumerate(v): sums[i]+=x
        top=max(range(len(p)),key=lambda i:p[i]); conf=p[top]; b=bins[min(9,int(conf*10))]
        b[0]+=1;b[1]+=conf;b[2]+=(top==y)
        for i,x in enumerate(p):
            z=classbins[i][min(9,int(x*10))];z[0]+=1;z[1]+=x;z[2]+=(i==y)
        c=clusters[day[:7]];c[0]+=1
        for i,x in enumerate(v):c[i+1]+=x
    ece=lambda bs:sum(abs(b[1]-b[2]) for b in bs)/n
    result=dict(n=n,log_loss=sums[0]/n,brier=sums[1]/n,accuracy=sums[2]/n,
         top_ece=ece(bins),class_ece=[ece(bs) for bs in classbins],
         top_calibration=[{"bin":i,"n":b[0],"mean_conf":b[1]/b[0],"observed":b[2]/b[0]} for i,b in enumerate(bins) if b[0]])
    if bootstrap and len(clusters)>1:
        rng=random.Random(20261206); data=list(clusters.values()); reps=[[],[],[]]
        for _ in range(500):
            draw=rng.choices(data,k=len(data));den=sum(x[0] for x in draw)
            for i in range(3):reps[i].append(sum(x[i+1] for x in draw)/den)
        result["month_cluster_bootstrap_95"]={key:[percentile(v,.025),percentile(v,.975)] for key,v in zip(("log_loss","brier","accuracy"),reps)}
        result["month_clusters"]=len(data)
    return result

def compare(records,reference):
    # Paired month-block bootstrap of score difference; negative better.
    assert len(records)==len(reference)
    groups=collections.defaultdict(lambda:[0,0.,0.])
    for (d,y,p),(d0,y0,p0) in zip(records,reference):
        assert (d,y)==(d0,y0)
        a,b=score_one(y,p),score_one(y,p0)
        z=groups[d[:7]];z[0]+=1;z[1]+=a[0]-b[0];z[2]+=a[1]-b[1]
    data=list(groups.values());n=sum(x[0] for x in data)
    if not n:return {}
    result={}
    for idx,name in enumerate(("log_loss","brier"),1):
        value=sum(x[idx] for x in data)/n
        rng=random.Random(20261206); vals=[]
        for _ in range(500):
            draw=rng.choices(data,k=len(data));vals.append(sum(x[idx] for x in draw)/sum(x[0] for x in draw))
        result[name]={"delta":value,"approx_95_ci":[percentile(vals,.025),percentile(vals,.975)]}
    return result

def load(db):
    uri=Path(db).resolve().as_uri()+"?mode=ro"
    with closing(sqlite3.connect(uri,uri=True)) as c:
        c.row_factory=sqlite3.Row
        assert c.execute("PRAGMA integrity_check").fetchone()[0]=="ok"
        for league in SPLITS:
            rows=[dict(r) for r in c.execute("""SELECT id,match_date,home_id,away_id,home_score,away_score,neutral
                FROM fixtures WHERE competition_id=? AND status='result' ORDER BY match_date,id""",(league,))]
            if not rows: raise ValueError(f'empty league: {league}')
            yield league,rows

def evaluate(db):
    report={"protocol":"fixed dates, online/prequential, same-day results excluded, retrospective dates only",
      "parameters":PARAMETERS,"splits":SPLITS,"leagues":{},"uncertainty":"paired calendar-month cluster bootstrap, 500 replicates; exploratory, no correction for multiple comparisons"}
    for league,rows in load(db):
        counts,logs=run_league(rows,SPLITS[league]); r={"counts":dict(counts),"range":[rows[0]["match_date"],rows[-1]["match_date"]],"neutral":sum(x["neutral"] for x in rows)}
        for part in ("validation","test"):
            r[part]={name:metric(rec,part=="test") for name,rec in logs[part].items()}
        r["paired_test_vs_frequency"]={n:compare(rec,logs["test"]["frequency"]) for n,rec in logs["test"].items() if n!="frequency"}
        report["leagues"][league]=r
    return report

def main():
    parser=argparse.ArgumentParser();parser.add_argument("--db",default="data/results.sqlite3");parser.add_argument("--output",default="go2_metrics.json");args=parser.parse_args()
    result=evaluate(args.db)
    Path(args.output).write_text(json.dumps(result,indent=2,sort_keys=True)+"\n",encoding="utf-8")
    for name,r in result["leagues"].items():
        print(name,r["counts"])
        for m,x in r["test"].items():print(m,"n",x["n"],"accuracy",round(x["accuracy"],6),"log_loss",round(x["log_loss"],6),"brier",round(x["brier"],6),"ece",round(x["top_ece"],6))
        print("paired",json.dumps(r["paired_test_vs_frequency"]))
if __name__=="__main__":main()
