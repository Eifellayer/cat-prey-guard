"""Testseite (Ingress). Alle Pfade relativ, damit sie hinter dem Home-Assistant-Ingress funktionieren."""

SEITE = r"""<!DOCTYPE html>
<html lang="de"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Cat Prey Guard</title>
<style>
:root{color-scheme:light dark;--rand:#8884;--akzent:#2e7d32;--warn:#c62828}
body{font-family:system-ui,sans-serif;margin:0;padding:16px;max-width:1100px;margin:auto}
h1{font-size:1.4rem;margin:0 0 4px} h2{font-size:1.05rem;margin:0 0 8px}
.hinweis{opacity:.7;font-size:.85rem}
.raster{display:grid;grid-template-columns:repeat(auto-fit,minmax(320px,1fr));gap:16px;margin-top:16px}
.karte{border:1px solid var(--rand);border-radius:10px;padding:14px}
img.live{width:100%;border-radius:8px;background:#0002;min-height:180px}
.status{font-size:1.3rem;font-weight:600;margin:8px 0}
.beute{color:var(--warn)} .ok{color:var(--akzent)}
.balken{display:grid;grid-template-columns:130px 1fr 52px;gap:6px;align-items:center;font-size:.85rem;margin:3px 0}
.balken div.b{height:10px;border-radius:5px;background:#8883;overflow:hidden}
.balken div.b span{display:block;height:100%;background:var(--akzent)}
table{font-size:.85rem;border-collapse:collapse} td{padding:2px 10px 2px 0}
label{display:block;font-size:.85rem;margin:8px 0 2px}
input[type=range]{width:100%} select,button{font-size:.95rem;padding:4px 8px}
.galerie{display:grid;grid-template-columns:repeat(auto-fill,minmax(150px,1fr));gap:8px}
.galerie a{font-size:.75rem;text-decoration:none;color:inherit}
.galerie img{width:100%;border-radius:6px;display:block}
#testergebnis img{max-width:100%;border-radius:8px;margin-top:8px}
.dg{border-top:1px solid var(--rand);padding:10px 0}
.dg .kopf{display:flex;flex-wrap:wrap;gap:4px 14px;align-items:baseline;font-size:.9rem}
.dg .bilder{display:grid;grid-template-columns:repeat(6,1fr);gap:4px;margin:6px 0}
.dg .bilder img{width:100%;border-radius:4px;display:block;border:2px solid transparent}
.dg .bilder img.max{border-color:var(--warn)}
.dg button{font-size:.85rem;padding:3px 8px;margin:2px 4px 2px 0}
.dg button.an{background:var(--akzent);color:#fff}
.verdacht{color:var(--warn);font-weight:600}
</style></head><body>
<h1>Cat Prey Guard <span class="hinweis" id="version"></span></h1>
<p class="hinweis" id="k2zeile" style="display:none"><a href="k2/">Zur zweiten Kamera</a></p>
<div class="hinweis">Schattenmodus: Es wird nur erkannt und protokolliert, die Klappe wird nicht gesteuert.</div>

<div class="raster">
 <div class="karte">
  <h2>Live</h2>
  <div style="position:relative"><img class="live" id="live" alt="Kamerabild" draggable="false">
   <div id="rahmen" style="position:absolute;border:2px solid #e53935;pointer-events:none;display:none"></div></div>
  <div class="hinweis">Mit der Maus bzw. dem Finger einen Rahmen um die Klappe ziehen: Nur dieser Bereich wird ausgewertet.
   <button id="rahmen_weg">ganzes Bild</button></div>
  <div class="status" id="status">…</div>
  <div id="klassen"></div>
  <div class="hinweis" id="fehler"></div>
 </div>

 <div class="karte">
  <h2>Eigenes Foto testen</h2>
  <div class="hinweis">Foto einer Katze mit oder ohne Maus hochladen. Wird unter „testbilder“ gespeichert.</div>
  <input type="file" id="datei" accept="image/*">
  <div id="testergebnis"></div>
 </div>

 <div class="karte">
  <h2>Einstellungen</h2>
  <div class="hinweis">Am besten die RTSP-Adresse in den App-Einstellungen eintragen (eine dauerhafte Verbindung). Die Auswahl hier gilt nur ohne RTSP-Adresse.</div>
  <label for="kamera">Home-Assistant-Kamera</label>
  <select id="kamera"></select>
  <label>Katzen-Schwelle <b id="ks_w"></b></label><input type="range" id="ks" min="0.1" max="0.95" step="0.05">
  <label>Beute-Schwelle <b id="bs_w"></b></label><input type="range" id="bs" min="0.1" max="0.95" step="0.05">
  <label>Bewegungsschwelle <b id="bw_w"></b> <span class="hinweis">(höher = seltener rechnen)</span></label><input type="range" id="bw" min="0" max="20" step="0.5">
  <p><button id="speichern">Speichern</button> <span class="hinweis" id="gespeichert"></span></p>
  <h2 style="margin-top:14px">Leeres Bild</h2>
  <div class="hinweis">Gerade keine Katze im Bild? Dann merken. Bilder, die dem sehr ähneln, gelten als leer.
   Die App lernt das auch selbst, wenn sich eine Minute nichts bewegt.</div>
  <p><button id="leer">Jetzt ist keine Katze da – merken</button> <button id="leer_weg">vergessen</button>
   <span class="hinweis" id="leer_anz"></span></p>
 </div>

 <div class="karte">
  <h2>Leistung</h2>
  <table id="leistung"></table>
  <div class="hinweis">Gerechnet wird nur bei Bewegung im Bild, sonst einmal pro Minute.</div>
 </div>
</div>

<div class="karte" style="margin-top:16px">
 <h2>Durchgänge prüfen und markieren</h2>
 <div class="hinweis">Jeder Durchgang der Kamera bekommt die Katze aus der Meldung der Klappe (Chip). Bitte markieren,
  ob Beute dabei war. Markierte Durchgänge werden mit allen Bildern als Trainingsbilder gesichert
  (Medien → cat_prey_guard_training) und nie automatisch gelöscht. Der Beute-Wert gilt für den ganzen Durchgang;
  rot umrandet ist das Bild mit dem höchsten Einzelwert. Es wird nichts gesperrt.</div>
 <p id="sammlung" class="hinweis"></p>
 <p><label style="display:inline">Zeigen: <select id="dg_filter">
  <option value="alle">alle</option><option value="offen">noch nicht markiert</option>
  <option value="verdacht">mit Beute-Verdacht</option><option value="markiert">markiert</option></select></label></p>
 <div id="durchgaenge"></div>
 <p><button id="dg_mehr">weitere laden</button></p>
 <h2 style="margin-top:14px">Auswertung der Markierungen</h2>
 <div id="auswertung" class="hinweis">Noch nichts markiert.</div>
</div>

<div class="karte" style="margin-top:16px">
 <h2>Letzte Erkennungen</h2>
 <div class="galerie" id="galerie"></div>
</div>

<script>
const NAMEN={leer:"leer",katze:"Katze",katze_maus:"Katze mit Maus",katze_vogel:"Katze mit Vogel",anderes_tier:"anderes Tier",waschbaer:"Waschbär",mensch:"Mensch"};
const $=id=>document.getElementById(id);
const pz=v=>(v*100).toFixed(0)+" %";
function balken(klassen){return Object.entries(klassen).sort((a,b)=>b[1]-a[1]).map(([k,v])=>
 `<div class="balken"><span>${NAMEN[k]||k}</span><div class="b"><span style="width:${(v*100).toFixed(1)}%"></span></div><span>${pz(v)}</span></div>`).join("");}
function statusklasse(s){return s.includes("Beute")?"status beute":(s.includes("Katze ohne")?"status ok":"status");}
let geladen=false;
async function zustand(){
 try{
  const z=await (await fetch("api/zustand")).json();
  // Ist nur die zweite Kamera eingerichtet, gleich deren Seite zeigen statt einer leeren ersten.
  if(z.kamera==="1"&&!z.eingerichtet&&z.kamera2_eingerichtet&&!location.hash.includes("k1")){location.replace("k2/");return;}
  if(z.kamera==="1"&&z.kamera2_eingerichtet){$("k2zeile").style.display="block";}
  if(z.kamera!=="1"){$("version").textContent="Kamera "+z.kamera;}
  $("version").textContent="v"+z.version;
  $("status").textContent=z.status; $("status").className=statusklasse(z.status);
  $("klassen").innerHTML=z.ergebnis?balken(z.ergebnis.klassen):"";
  $("fehler").textContent=z.fehler?("Fehler: "+z.fehler):"";
  const e=z.einstellungen;
  $("leistung").innerHTML=`<tr><td>Analysen</td><td>${z.analysen}</td></tr><tr><td>übersprungen (keine Bewegung)</td><td>${z.uebersprungen}</td></tr>
   <tr><td>Rechenzeit letzte</td><td>${z.dauer_letzte_ms??"–"} ms</td></tr><tr><td>Rechenzeit Mittel</td><td>${z.dauer_mittel_ms??"–"} ms</td></tr>
   <tr><td>Systemlast (1 min)</td><td>${z.systemlast_1min??"–"}</td></tr><tr><td>Rechenkerne</td><td>${e.rechenkerne}</td></tr>
   <tr><td>Quelle</td><td>${z.quelle.art}</td></tr><tr><td>Kamera</td><td>${z.quelle.adresse||"–"}</td></tr>
   <tr><td>Ähnlichkeit zu leerem Bild</td><td>${z.ergebnis&&z.ergebnis.hintergrund_aehnlichkeit!=null?pz(z.ergebnis.hintergrund_aehnlichkeit):"–"}</td></tr>
   ${z.quelle.status?`<tr><td>Verbindung</td><td>${z.quelle.status} (${z.quelle.verbindungsaufbauten} Aufbauten)</td></tr>`:""}
   ${z.quelle.bild_alter_s!=null?`<tr><td>letztes neues Bild</td><td>vor ${z.quelle.bild_alter_s} s (${z.quelle.stillstaende}× Stillstand behoben)</td></tr>`:""}`;
  $("leer_anz").textContent=z.hintergrund_bilder+" gemerkt";
  zeichneRahmen(e.ausschnitt);
  if(!geladen){geladen=true;
   for(const [id,key] of [["ks","katzen_schwelle"],["bs","beute_schwelle"],["bw","bewegungsschwelle"]]){$(id).value=e[key];$(id+"_w").textContent=e[key];}
   const k=await (await fetch("api/kameras")).json();
   $("kamera").innerHTML='<option value="">– bitte wählen –</option>'+k.map(([id,n])=>`<option value="${id}" ${id===e.kamera_entitaet?"selected":""}>${n} (${id})</option>`).join("");
  }
 }catch(err){$("fehler").textContent="Keine Verbindung zur App";}
 $("live").src="bild.jpg?t="+Date.now();
}
async function galerie(){
 const l=await (await fetch("api/ereignisse")).json();
 $("galerie").innerHTML=l.map(e=>`<a href="medien/${e.bild}" target="_blank"><img loading="lazy" src="medien/${e.bild}"><b>${e.status}</b><br>${e.zeit.slice(0,19).replace("T"," ")} · Beute ${pz(e.beute)}</a>`).join("")||'<span class="hinweis">Noch keine.</span>';
}
for(const id of ["ks","bs","bw"]) $(id).oninput=()=>$(id+"_w").textContent=$(id).value;
$("speichern").onclick=async()=>{
 await fetch("api/einstellungen",{method:"POST",body:JSON.stringify({kamera_entitaet:$("kamera").value,
  katzen_schwelle:+$("ks").value,beute_schwelle:+$("bs").value,bewegungsschwelle:+$("bw").value})});
 $("gespeichert").textContent="gespeichert"; setTimeout(()=>$("gespeichert").textContent="",2000);
};
$("datei").onchange=async()=>{
 const f=$("datei").files[0]; if(!f) return;
 $("testergebnis").textContent="wird geprüft …";
 const r=await (await fetch("api/pruefen",{method:"POST",body:f})).json();
 if(r.fehler){$("testergebnis").textContent=r.fehler;return;}
 $("testergebnis").innerHTML=`<div class="${statusklasse(r.status)}">${r.status}</div>${balken(r.klassen)}<div class="hinweis">${r.dauer_ms} ms</div><img src="${URL.createObjectURL(f)}">`;
 galerie();
};
function zeichneRahmen(a){const r=$("rahmen"),img=$("live");
 const w=(a||"").split(",").map(Number); if(w.length!==4||w.some(isNaN)){r.style.display="none";return;}
 r.style.display="block";r.style.left=(img.offsetLeft+img.clientWidth*w[0]/100)+"px";r.style.top=(img.offsetTop+img.clientHeight*w[1]/100)+"px";
 r.style.width=(img.clientWidth*(w[2]-w[0])/100)+"px";r.style.height=(img.clientHeight*(w[3]-w[1])/100)+"px";}
let start=null;
function pos(ev){const b=$("live").getBoundingClientRect(),p=ev.touches?ev.touches[0]:ev;
 return [Math.min(100,Math.max(0,(p.clientX-b.left)/b.width*100)),Math.min(100,Math.max(0,(p.clientY-b.top)/b.height*100))];}
let zuletzt=null;
function down(ev){ev.preventDefault();start=pos(ev);zuletzt=start;}
function move(ev){if(!start)return;ev.preventDefault();zuletzt=pos(ev);
 zeichneRahmen([Math.min(start[0],zuletzt[0]),Math.min(start[1],zuletzt[1]),Math.max(start[0],zuletzt[0]),Math.max(start[1],zuletzt[1])].join(","));}
async function up(){if(!start)return;const a=[Math.min(start[0],zuletzt[0]),Math.min(start[1],zuletzt[1]),Math.max(start[0],zuletzt[0]),Math.max(start[1],zuletzt[1])].map(v=>v.toFixed(1));start=null;
 if(a[2]-a[0]<5||a[3]-a[1]<5)return;
 await fetch("api/einstellungen",{method:"POST",body:JSON.stringify({ausschnitt:a.join(",")})});}
for(const [e,f] of [["mousedown",down],["touchstart",down]]) $("live").addEventListener(e,f,{passive:false});
for(const [e,f] of [["mousemove",move],["touchmove",move]]) document.addEventListener(e,f,{passive:false});
for(const e of ["mouseup","touchend"]) document.addEventListener(e,up);
$("rahmen_weg").onclick=()=>fetch("api/einstellungen",{method:"POST",body:JSON.stringify({ausschnitt:""})});
$("leer").onclick=async()=>{const r=await (await fetch("api/hintergrund",{method:"POST"})).json();$("leer_anz").textContent=(r.hintergrund_bilder??r.fehler)+" gemerkt";};
$("leer_weg").onclick=async()=>{await fetch("api/hintergrund_loeschen",{method:"POST"});$("leer_anz").textContent="0 gemerkt";};
const AKTION={rein:"rein",raus:"raus",reingeschaut:"nur reingeschaut",["wollte raus"]:"wollte raus"};
const BEUTE=[["keine","keine Beute"],["maus","Maus"],["vogel","Vogel"],["sonstiges","sonstige Beute"]];
let dgAnzahl=30; const dgAlle=new Set();
function auswahl(l,n){if(l.length<=n)return l.map((b,i)=>i);const r=[];for(let i=0;i<n;i++)r.push(Math.round(i*(l.length-1)/(n-1)));return r;}
function dgHtml(d){
 const k=d.klappe, m=(d.markierung||{}).beute||"";
 const katze=k?`<b>${k.katze||"unbekanntes Tier"}</b> ${AKTION[k.aktion]||k.aktion} (Klappe)`:(k===null?"keine Klappenmeldung":"Klappe: noch offen");
 const l=d.bildliste||[]; let imax=-1,bmax=-1;
 l.forEach((b,i)=>{if(b.beute!=null&&b.katze>=0.5&&b.beute>bmax){bmax=b.beute;imax=i;}});
 const idx=dgAlle.has(d.zeit)?l.map((b,i)=>i):auswahl(l,12); if(imax>=0&&!idx.includes(imax)){idx[idx.length-1]=imax;idx.sort((a,b)=>a-b);}
 const bilder=idx.map(i=>`<a href="medien/${l[i].bild}" target="_blank"><img loading="lazy" class="${i===imax?"max":""}" src="medien/${l[i].bild}" title="Katze ${pz(l[i].katze)} · Beute ${pz(l[i].beute)}"></a>`).join("");
 const wert=d.beute_wert!=null?`<span class="${d.beute_verdacht?"verdacht":""}">Beute-Wert ${pz(d.beute_wert)}</span>`:"kein Beute-Wert";
 const knoepfe=BEUTE.map(([w,t])=>`<button class="${m===w?"an":""}" data-zeit="${d.zeit}" data-beute="${m===w?"":w}">${t}</button>`).join("");
 return `<div class="dg"><div class="kopf"><span>${d.zeit.replace("T"," ")}</span><span>${katze}</span>
  <span>Kamera: ${d.richtung}</span><span>${wert}</span><span class="hinweis">${l.length} Bilder · ${d.dauer_s} s</span></div>
  <div class="bilder">${bilder||'<span class="hinweis">keine Bilder mehr vorhanden</span>'}</div>${l.length>12?`<button data-alle="${d.zeit}">${dgAlle.has(d.zeit)?"weniger Bilder":`alle ${l.length} Bilder zeigen`}</button> `:""}${knoepfe}</div>`;}
async function durchgaenge(){
 const f=$("dg_filter").value;
 let l=await (await fetch(`api/durchgaenge?bilder=1&anzahl=${f==="alle"?dgAnzahl:2000}`)).json();
 if(f==="offen")l=l.filter(d=>!d.markierung); if(f==="verdacht")l=l.filter(d=>d.beute_verdacht); if(f==="markiert")l=l.filter(d=>d.markierung);
 $("durchgaenge").innerHTML=l.slice(0,dgAnzahl).map(dgHtml).join("")||'<span class="hinweis">Keine.</span>';
 const s=await (await fetch("api/sammlung")).json();
 const kz=Object.entries(s.je_katze).map(([k,n])=>`${k} ${n}`).join(", ")||"–";
 const mk=Object.entries(s.markiert).map(([k,n])=>`${k} ${n}`).join(", ")||"noch keine";
 const vp=s.ohne_kamerabilder_24h||[];
 $("sammlung").innerHTML=`Gesammelt: ${s.durchgaenge} Durchgänge, davon ${s.mit_klappenmeldung} mit Katze laut Klappe (${kz}). Markiert: ${mk}.`+
  (s.klappe_24h!=null?`<br>Letzte 24 Stunden: ${s.klappe_24h} Meldungen der Klappe, davon ${vp.length} ohne Kamerabilder`+
  (vp.length?` (${vp.map(m=>m.zeit.slice(11,16)+" "+m.katze).join(", ")})`:"")+".":"");
 const a=await (await fetch("api/beute_auswertung")).json();
 if(a.mit_beute+a.ohne_beute>0){
  const z=a.schwellen.filter(x=>Math.round(x.schwelle*100)%10===0).map(x=>`<tr><td>ab ${pz(x.schwelle)}</td><td>${x.erkannt} von ${a.mit_beute}</td><td>${x.fehlalarme} von ${a.ohne_beute}</td></tr>`).join("");
  $("auswertung").innerHTML=`<table><tr><td>Schwelle</td><td>Beute erkannt</td><td>Fehlalarme</td></tr>${z}</table>`;
 }
}
$("durchgaenge").onclick=async ev=>{const a=ev.target.closest("button[data-alle]");
 if(a){const z=a.dataset.alle;dgAlle.has(z)?dgAlle.delete(z):dgAlle.add(z);durchgaenge();return;}
 const b=ev.target.closest("button[data-zeit]");if(!b)return;
 b.disabled=true;
 await fetch("api/durchgang_markieren",{method:"POST",body:JSON.stringify({zeit:b.dataset.zeit,beute:b.dataset.beute})});
 durchgaenge();};
$("dg_filter").onchange=()=>{dgAnzahl=30;durchgaenge();};
$("dg_mehr").onclick=()=>{dgAnzahl+=30;durchgaenge();};
zustand(); galerie(); durchgaenge(); setInterval(zustand,2000); setInterval(galerie,15000);
</script></body></html>
"""
