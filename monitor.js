(()=>{"use strict";
const o=window.OPERATIONS,el=id=>document.getElementById(id);if(!o)return;
const num=new Intl.NumberFormat("tr-TR"),pct=new Intl.NumberFormat("tr-TR",{style:"percent",maximumFractionDigits:1});
el("run-status").textContent="Tamamlandı";el("run-date").textContent=new Intl.DateTimeFormat("tr-TR",{dateStyle:"short",timeStyle:"short",timeZone:"Europe/Istanbul"}).format(new Date(o.generated_at));el("run-matches").textContent=num.format(o.matches.length);el("run-evaluations").textContent=num.format(o.matches.reduce((a,b)=>a+b.models_checked,0));el("run-source").textContent=o.source_last_date;
for(const day of [...new Set(o.matches.map(x=>x.date))].sort().reverse()){const opt=document.createElement("option");opt.value=day;opt.textContent=day;el("ops-date-filter").append(opt)}
let limit=15;const mk=(tag,cls,t)=>{const e=document.createElement(tag);if(cls)e.className=cls;if(t!==undefined)e.textContent=t;return e};
function render(){
const sport=el("ops-sport").value,league=el("ops-league").value,day=el("ops-date-filter").value,search=el("ops-search").value.trim().toLocaleLowerCase("tr-TR");
const rows=sport==="football"?o.matches.filter(r=>(!league||r.league===league)&&(!day||r.date===day)&&(!search||(r.home+" "+r.away).toLocaleLowerCase("tr-TR").includes(search))):[];
const out=el("ops-list");out.replaceChildren();const empty=el("ops-empty");empty.hidden=rows.length>0;empty.textContent=sport==="basketball"?"Basketbol: güncel kaynak yayın hakları doğrulanmadı; bu ekranda maç verisi yok.":sport==="tennis"?"Tenis: gerçek veri bağlantısı henüz yok.":"Seçime uygun maç bulunamadı.";
for(const r of rows.slice(0,limit)){
const card=mk("details","ops-match"),summary=mk("summary","match-summary");
for(const [cls,t,sub] of [["ops-date",r.league,r.date],["ops-team",r.home+" – "+r.away,"Detayı aç ▾"],["ops-score",r.score,""],["ops-check",r.correct_models+" / "+r.models_checked,"İsabetli model"]]){const box=mk("div",cls);box.append(mk("strong","",t));if(sub)box.append(mk("small","",sub));summary.append(box)}card.append(summary);
const detail=mk("div","match-detail");detail.append(mk("p","","Geçmiş maç üzerinde yeniden hesaplanan dağılımlar. Maçtan önce yayımlanmış kayıt değildir. Gerçekleşen sonuç: "+["Ev sahibi","Beraberlik","Deplasman"][r.actual_class]+"."));
const grid=mk("div","prob-grid");grid.setAttribute("role","table");grid.setAttribute("aria-label","Tarihsel model olasılıkları");for(const title of ["Model","Ev sahibi","Beraberlik","Deplasman"])grid.append(mk("span","prob-head",title));
for(const [k,label] of [["frequency","Sıklık"],["elo","Elo"],["poisson","Poisson"]]){grid.append(mk("span","",label));for(const x of r.model_probabilities[k])grid.append(mk("span","",pct.format(x)))}detail.append(grid);card.append(detail);out.append(card)}
el("ops-count").textContent=num.format(rows.length)+" tamamlanmış maç · "+Math.min(limit,rows.length)+" gösteriliyor";el("ops-more").hidden=limit>=rows.length;
}
for(const id of ["ops-sport","ops-league","ops-date-filter","ops-search"])el(id).addEventListener(id==="ops-search"?"input":"change",()=>{limit=15;render()});el("ops-more").addEventListener("click",()=>{limit+=15;render()});render()})();