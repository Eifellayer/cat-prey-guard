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
</style></head><body>
<h1>Cat Prey Guard <span class="hinweis" id="version"></span></h1>
<div class="hinweis">Schattenmodus: Es wird nur erkannt und protokolliert, die Klappe wird nicht gesteuert.</div>

<div class="raster">
 <div class="karte">
  <h2>Live</h2>
  <img class="live" id="live" alt="Kamerabild">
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
  <label>Bewegungsschwelle <b id="bw_w"></b> <span class="hinweis">(höher = seltener rechnen)</span></label><input type="range" id="bw" min="0" max="30" step="0.5">
  <p><button id="speichern">Speichern</button> <span class="hinweis" id="gespeichert"></span></p>
 </div>

 <div class="karte">
  <h2>Leistung</h2>
  <table id="leistung"></table>
  <div class="hinweis">Gerechnet wird nur bei Bewegung im Bild, sonst einmal pro Minute.</div>
 </div>
</div>

<div class="karte" style="margin-top:16px">
 <h2>Letzte Erkennungen</h2>
 <div class="galerie" id="galerie"></div>
</div>

<script>
const NAMEN={leer:"leer",katze:"Katze",katze_maus:"Katze mit Maus",katze_vogel:"Katze mit Vogel",anderes_tier:"anderes Tier",mensch:"Mensch"};
const $=id=>document.getElementById(id);
const pz=v=>(v*100).toFixed(0)+" %";
function balken(klassen){return Object.entries(klassen).sort((a,b)=>b[1]-a[1]).map(([k,v])=>
 `<div class="balken"><span>${NAMEN[k]||k}</span><div class="b"><span style="width:${(v*100).toFixed(1)}%"></span></div><span>${pz(v)}</span></div>`).join("");}
function statusklasse(s){return s.includes("Beute")?"status beute":(s.includes("Katze ohne")?"status ok":"status");}
let geladen=false;
async function zustand(){
 try{
  const z=await (await fetch("api/zustand")).json();
  $("version").textContent="v"+z.version;
  $("status").textContent=z.status; $("status").className=statusklasse(z.status);
  $("klassen").innerHTML=z.ergebnis?balken(z.ergebnis.klassen):"";
  $("fehler").textContent=z.fehler?("Fehler: "+z.fehler):"";
  const e=z.einstellungen;
  $("leistung").innerHTML=`<tr><td>Analysen</td><td>${z.analysen}</td></tr><tr><td>übersprungen (keine Bewegung)</td><td>${z.uebersprungen}</td></tr>
   <tr><td>Rechenzeit letzte</td><td>${z.dauer_letzte_ms??"–"} ms</td></tr><tr><td>Rechenzeit Mittel</td><td>${z.dauer_mittel_ms??"–"} ms</td></tr>
   <tr><td>Systemlast (1 min)</td><td>${z.systemlast_1min??"–"}</td></tr><tr><td>Rechenkerne</td><td>${e.rechenkerne}</td></tr>
   <tr><td>Quelle</td><td>${z.quelle.art}</td></tr><tr><td>Kamera</td><td>${z.quelle.adresse||"–"}</td></tr>
   ${z.quelle.status?`<tr><td>Verbindung</td><td>${z.quelle.status} (${z.quelle.verbindungsaufbauten} Aufbauten)</td></tr>`:""}`;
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
zustand(); galerie(); setInterval(zustand,2000); setInterval(galerie,15000);
</script></body></html>
"""
