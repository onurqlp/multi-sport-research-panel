(function(root){"use strict";
function summarize(raw,now){
 if(!Array.isArray(raw)||!raw.length)throw Error("empty source");
 const teams=new Map(),ids=new Set();let excluded=0,completed=0,last=null;
 function team(t){if(!teams.has(t.teamId))teams.set(t.teamId,{id:t.teamId,name:t.teamName,history:[]});return teams.get(t.teamId)}
 for(const m of raw){
  if(!m||m.matchIsFinished!==true)continue;
  const t=Date.parse(m.matchDateTimeUTC),h=m.team1,a=m.team2,f=Array.isArray(m.matchResults)?m.matchResults.filter(x=>x.resultTypeKind==="After90Minutes"):[];
  if(!Number.isFinite(t)||t>=now||!Number.isInteger(m.matchID)||ids.has(m.matchID)||!Number.isInteger(h?.teamId)||!Number.isInteger(a?.teamId)||h.teamId===a.teamId||typeof h.teamName!=="string"||typeof a.teamName!=="string"||f.length!==1||![f[0].pointsTeam1,f[0].pointsTeam2].every(x=>Number.isInteger(x)&&x>=0)){excluded++;continue}
  ids.add(m.matchID);completed++;last=Math.max(last||0,t);const [x,y]=[f[0].pointsTeam1,f[0].pointsTeam2];team(h).history.push({time:t,opponent:a.teamName,venue:"Ev",gf:x,ga:y});team(a).history.push({time:t,opponent:h.teamName,venue:"Deplasman",gf:y,ga:x});
 }
 const result=[...teams.values()].map(t=>{t.history.sort((a,b)=>b.time-a.time);const h=t.history.slice(0,5);return {...t,n:t.history.length,w:t.history.filter(x=>x.gf>x.ga).length,d:t.history.filter(x=>x.gf===x.ga).length,l:t.history.filter(x=>x.gf<x.ga).length,gf:t.history.reduce((s,x)=>s+x.gf,0),ga:t.history.reduce((s,x)=>s+x.ga,0),recent:h.map(x=>x.gf>x.ga?"G":x.gf===x.ga?"B":"M"),history:h}});
 return {teams:result.sort((a,b)=>a.name.localeCompare(b.name,"tr")),completed,excluded,last};
}
if(typeof module!=="undefined")module.exports={summarize};else root.FormStats={summarize};
})(typeof globalThis!=="undefined"?globalThis:this);