// Trame : le HTML est déjà complet ; ce script le dévoile pas à pas.
(function(){
var r=document.body,rac=document.documentElement;
var REDUIT=matchMedia('(prefers-reduced-motion: reduce)').matches,large=matchMedia('(min-width:961px)'),cote=matchMedia('(min-width:761px)');
function q(s,x){return (x||r).querySelector(s)}
function qa(s,x){return [].slice.call((x||r).querySelectorAll(s))}
function el(n,c,t){var e=document.createElement(n);if(c)e.className=c;if(t!=null)e.textContent=t;return e}
function lire(k){try{return localStorage.getItem(k)}catch(e){return null}}
function ecrire(k,v){try{if(v===null)localStorage.removeItem(k);else localStorage.setItem(k,v)}catch(e){}}
function defiler(e,ou){e.scrollIntoView({behavior:REDUIT?'auto':'smooth',block:ou||'start'})}
function rejouer(e,c){e.classList.remove(c);void e.offsetWidth;e.classList.add(c)}

// Ponctuation française : jamais de « ? » seul en début de ligne.
for(var nt,mar=document.createTreeWalker(r,4);nt=mar.nextNode();)if(/ [?!:;»]|« /.test(nt.data)&&!/SCRIPT|STYLE/.test(nt.parentNode.tagName))nt.data=nt.data.replace(/ (?=[?!:;»])/g,'\u00a0').replace(/« /g,'«\u00a0');

/* ---------- Un texte long commence par une phrase ; le reste vient quand on le demande. ---------- */
/* La première phrase garde ses balises : un mot hébreu ou grec reste reconnaissable. */
function debut(boite,n){
  var p=el('p'),z=document.createRange(),m=document.createTreeWalker(boite,4),t,reste=n+boite.textContent.search(/\S/);
  while((t=m.nextNode())&&reste>t.length)reste-=t.length;
  z.setStart(boite,0);z.setEnd(t,reste);p.append(z.cloneContents());
  qa('p',p).forEach(function(x){x.replaceWith.apply(x,[].slice.call(x.childNodes))});return p}
function abreger(boite,voir){
  var t=boite.textContent.trim(),c=t.split(/(?<=[.!?])\s+(?=[A-ZÀ-Ý«])/)[0];
  if(t.length<=c.length+40)return;
  var entier=[].slice.call(boite.childNodes),court=debut(boite,c.length),b=el('button','lien',voir);b.setAttribute('aria-expanded','false');
  boite.replaceChildren(court);boite.after(b);
  b.addEventListener('click',function(){var o=b.getAttribute('aria-expanded')!=='true';
    boite.replaceChildren.apply(boite,o?entier:[court]);b.setAttribute('aria-expanded',o);b.textContent=o?'Réduire':voir})}
qa('.volet .long').forEach(function(b){abreger(b,'Lire la suite')});

/* ---------- Les étapes s'ouvrent l'une après l'autre. ---------- */
var etapes=qa('main>.etape');
function montrerVers(){qa('[data-vers]').forEach(function(x){x.classList.toggle('clos',!q('#'+x.dataset.vers).classList.contains('clos'))})}
function ouvrirEtape(s){var n=etapes.indexOf(s);etapes.forEach(function(e,i){if(i<=n&&e.classList.contains('clos')){e.classList.remove('clos');e.classList.add('ouvre')}});montrerVers()}
etapes.slice(1).forEach(function(e){e.classList.add('clos')});montrerVers();
var volets=qa('.volet'),bv=qa('[data-volet]');
function volet(id){volets.forEach(function(v){v.classList.toggle('clos',v.id!==id)});bv.forEach(function(b){var o=b.dataset.volet===id;b.setAttribute('aria-pressed',o);if(o&&b.parentNode.scrollWidth>b.parentNode.clientWidth)b.parentNode.scrollLeft=b.offsetLeft-b.parentNode.offsetLeft-20})}
volet(volets[0].id);
bv.forEach(function(b){b.addEventListener('click',function(){volet(b.dataset.volet)})});
/* Aller à un endroit de la page, même s'il est encore replié. */
function vers(id,ou){var e=document.getElementById(id);if(!e)return false;
  var s=e.closest('.etape'),v=e.closest('.volet'),l=e.closest('.lecture');
  if(s)ouvrirEtape(s);if(v){volet(v.id);e=q('.volets')===v.parentNode&&e===v?q('#comprendre'):e}
  if(l)lecture(lectures.indexOf(l));if(e.tagName==='DETAILS')e.open=true;
  defiler(l&&e===l?q('.lecteur'):e,ou);return true}

/* ---------- Le lecteur ---------- */
var lectures=qa('.lecture'),lect=q('.lecteur'),svg=q('.fil-svg'),pan=q('.panneau'),rouvre=q('[data-etude]'),pied=q('.pied');
var iLec=0,pg=0,entier=false,sel=null;
var groupes=lectures.map(function(l){var out=[],cur=[],n=0;
  qa('.v',l).forEach(function(v){var k=v.textContent.trim().split(/\s+/).length;if(cur.length&&n+k>58){out.push(cur);cur=[];n=0}cur.push(v);n+=k});
  if(cur.length)out.push(cur);return out});
function glosesDe(l){return qa('.glose',l)}
function page(){
  var l=lectures[iLec],gr=groupes[iLec],brut=!gr.length,tout=entier||brut,fin=tout||pg===gr.length-1,suivante=lectures[iLec+1],av=q('[data-page="1"]'),pts=q('.points'),e=q('.ecriture',l);
  lectures.forEach(function(x){x.classList.toggle('clos',x!==l)});
  gr.forEach(function(g,i){g.forEach(function(v){v.classList.toggle('clos',!tout&&i!==pg)})});
  e.classList.toggle('passages',!tout&&gr.length>1);rejouer(e,'tourne');
  pied.classList.toggle('tout',tout||gr.length===1);q('[data-page="-1"]').disabled=pg===0;
  pts.replaceChildren.apply(pts,gr.map(function(_,i){return el('i',i===pg?'on':'')}));pts.setAttribute('aria-label','Passage '+(pg+1)+' sur '+gr.length);
  av.hidden=fin&&!suivante;av.textContent=fin&&suivante?suivante.dataset.etiquette+' →':'La suite';
  var b=q('[data-entier]');b.hidden=brut||gr.length===1;b.textContent=entier?'Lire par passages':'Tout le texte';
  q('[data-foyer]').hidden=brut;
  qa('[data-lec]').forEach(function(x){x.setAttribute('aria-pressed',+x.dataset.lec===iLec)});
  qa('button[data-lecture]').forEach(function(x){x.classList.toggle('on',+x.dataset.lecture===iLec)})}
function lecture(i,mot){iLec=i;pg=0;page();if(mot)choisir(mot);else etudier()}
function visible(m){return m&&!m.closest('.clos')}
function tourner(d){var n=groupes[iLec].length||1;
  if(d>0&&(entier||pg===n-1)){if(iLec<lectures.length-1){lecture(iLec+1);remonter()}return}
  if(entier||pg+d<0)return;pg+=d;page();etudier();remonter()}
function remonter(){var c=q('.lectures');if(c.getBoundingClientRect().top<56)defiler(c)}

/* L'étude d'un mot : même contenu dans le panneau et dans la feuille. */
function fiche(id){
  var g=document.getElementById(id),d=el('div'),o=g.dataset.original,lem=g.dataset.lemme;
  d.append(el('p','orig',o),el('p','lemme',(lem&&lem!==o?lem+', ':'')+g.dataset.lecture));
  var s=el('div','sens');s.append.apply(s,[].slice.call(q('.g-prose',g).cloneNode(true).childNodes));d.append(s);abreger(s,'En savoir plus');
  var a=q('.aujourdhui',g);if(a){var t=el('details','toi');t.append(el('summary','','Et pour toi, aujourd\'hui'),el('p','',a.textContent));d.append(t)}
  var gs=glosesDe(g.closest('.lecture')),i=gs.indexOf(g),n=gs.length;
  if(n>1){var p=el('div','pas');p.append(el('span','','Mot '+(i+1)+' sur '+n));
    [[n-1,'←','Mot précédent'],[1,'→','Mot suivant']].forEach(function(x){var b=el('button','b',x[1]);b.dataset.mot=gs[(i+x[0])%n].id;b.setAttribute('aria-label',x[2]);p.append(b)});d.append(p)}
  return d}
var vitre=q('[data-vitre=mot]',pan),feuille=document.getElementById('feuille');
function choisir(id){
  // Un mot peut revenir dans plusieurs passages : on ne tourne la page que s'il manque à celui-ci.
  var ici=groupes[iLec].map(function(g){return g.some(function(v){return q('.mot[data-g="'+id+'"]',v)})}),ou=ici.indexOf(true);
  if(!entier&&ou>-1&&!ici[pg]){pg=ou;page()}
  sel=id;qa('.mot').forEach(function(m){m.setAttribute('aria-pressed',m.dataset.g===id)});
  vitre.replaceChildren(fiche(id));pan.scrollTop=0;retracer()}
function etudier(){var l=lectures[iLec],m=qa('.mot',l).find(visible);if(m)return choisir(m.dataset.g);
  sel=null;qa('.mot').forEach(function(x){x.setAttribute('aria-pressed','false')});fil();
  var d=el('div'),gs=glosesDe(l);d.append(el('p','sens',gs.length?'Pas de mot à étudier dans ce passage. Ailleurs dans ce texte :':'Pas de mot à étudier dans ce texte.'));
  if(gs.length){var b=el('div','boutons');gs.forEach(function(g){var x=el('button','b',g.dataset.lemme||g.id);x.dataset.mot=g.id;b.append(x)});d.append(b)}
  vitre.replaceChildren(d)}
function remplirFeuille(id){q('[data-vitre=mot]',feuille).replaceChildren(fiche(id));feuille.scrollTop=0}
function ouvrirFeuille(id){remplirFeuille(id);feuille.showModal()}
/* Mot précédent ou suivant : là où on lit, panneau ou feuille ; le bouton garde le focus. */
function motVoisin(b){var ou=b.closest('[data-vitre]'),nom=b.getAttribute('aria-label');choisir(b.dataset.mot);if(feuille.open)remplirFeuille(b.dataset.mot);
  var n=nom&&q('.pas [aria-label="'+nom+'"]',ou);if(n)n.focus({preventScroll:true})}
function allerMot(id){var l=document.getElementById(id).closest('.lecture');ouvrirEtape(etapes[0]);lecture(lectures.indexOf(l),id);replier(false);
  var m=q('.mot[data-g="'+id+'"]',l);if(m)defiler(m,'center');if(!large.matches)ouvrirFeuille(id)}
/* Le fil : du mot au panneau, sous la ligne de texte puis dans la gouttière. */
function fil(){
  var m=sel&&qa('.mot[data-g="'+sel+'"]').find(visible),o=q('.orig',pan);svg.style.visibility=m&&o?'':'hidden';if(!m||!o||!large.matches||lect.classList.contains('replie'))return;
  var z=lect.getBoundingClientRect(),rs=m.getClientRects(),a=rs[rs.length-1],w=o.getBoundingClientRect(),bord=q('.lateral').getBoundingClientRect().left-z.left;
  var x=a.right-z.left,y=a.bottom-z.top-.75,g=bord-22,Y=w.top-z.top+w.height/2,X=w.left-z.left-10,d=Y>y?1:-1,k=Math.min(10,Math.abs(Y-y)/2);
  q('path',svg).setAttribute('d','M'+x+' '+y+'H'+(g-k)+'Q'+g+' '+y+' '+g+' '+(y+d*k)+'V'+(Y-d*k)+'Q'+g+' '+Y+' '+(g+k)+' '+Y+'H'+X);
  var c=qa('circle',svg);c[0].setAttribute('cx',x);c[0].setAttribute('cy',y);c[1].setAttribute('cx',X);c[1].setAttribute('cy',Y)}
function retracer(){rejouer(svg,'trace');fil()}
function replier(o){lect.classList.toggle('replie',o);rouvre.hidden=!o;if(!o)retracer()}
lect.addEventListener('transitionend',function(e){if(e.target===lect)fil()});
lect.addEventListener('animationend',function(e){if(e.target.classList.contains('ecriture'))fil()});
pan.addEventListener('scroll',fil,{passive:true});

/* Verset par verset */
var foyer=q('.foyer'),vi=0;
function verset(){var l=lectures[iLec],vs=qa('.v',l),u=q('.un',foyer),n=vs[vi].cloneNode(true);n.className='un';u.replaceWith(n);
  var num=q('.s',n);q('.ou',foyer).textContent=l.dataset.reference+(num?', verset '+num.textContent:'');
  q('.avance i',foyer).style.transform='scaleX('+(vi+1)/vs.length+')';
  q('[data-pas="-1"]',foyer).disabled=vi===0;q('[data-pas="1"]',foyer).textContent=vi===vs.length-1?'Terminer':'Suivant'}
function pas(d){if(vi+d>=qa('.v',lectures[iLec]).length)return foyer.close();vi=Math.max(0,vi+d);verset()}
function ouvrirFoyer(){if(!groupes[iLec].length)return;vi=0;verset();foyer.showModal()}

/* ---------- Une minute de silence ---------- */
var stop=null;
function silence(b){if(stop)return stop();
  var l=b.closest('.silence,.question'),d=q('.dit',l),avant=d.textContent;
  l.classList.add('va');b.textContent='Arrêter';d.textContent='Inspire quand le cercle grandit, expire quand il redescend.';
  var id=setTimeout(function(){stop();d.textContent='La minute est passée. Reste si tu veux.'},60000);
  stop=function(){clearTimeout(id);l.classList.remove('va');b.textContent='Une minute de silence';d.textContent=avant;stop=null}}

/* ---------- Volets : le fil du jour (gauche), le compagnon (droite) ---------- */
var volFil=document.getElementById('fil'),bFil=document.getElementById('ouvrir-fil');
function ouvrirFil(o){volFil.classList.toggle('ouvert',o);bFil.setAttribute('aria-expanded',o);if(o)q('.replier',volFil).focus({preventScroll:true});else if(volFil.contains(document.activeElement))bFil.focus({preventScroll:true})}
bFil.addEventListener('click',function(){ouvrirFil(!volFil.classList.contains('ouvert'))});
q('.replier',volFil).addEventListener('click',function(){ouvrirFil(false)});
document.addEventListener('click',function(e){if(volFil.classList.contains('ouvert')&&!volFil.contains(e.target)&&!bFil.contains(e.target))ouvrirFil(false)});
// Veille et lendemain parmi les jours publiés.
var ici=location.pathname.split('/').pop().replace('.html','');
fetch('jours.json').then(function(x){return x.ok?x.json():[]}).then(function(js){var i=js.indexOf(ici);if(i<0)return;
  [['fil-veille',js[i-1]],['fil-lendemain',js[i+1]]].forEach(function(x){var a=document.getElementById(x[0]);if(x[1]){a.href='./'+x[1]+'.html';a.hidden=false}})}).catch(function(){});

var comp=document.getElementById('compagnon'),ecran=document.getElementById('ecran'),ouvert=null,rappel=null;
function ouvrir(o,par){
  if(o&&!ouvert)rappel=par||document.activeElement;
  var ferme=!o&&ouvert;ouvert=o;comp.classList.toggle('ouvert',!!o);
  if(o)qa('[data-vitre]',comp).forEach(function(v){v.hidden=v.dataset.vitre!==o});
  qa('[data-onglet]',comp).forEach(function(b){b.setAttribute('aria-pressed',b.dataset.onglet===o)});
  if(o!=='voir'&&ecran&&q('iframe',ecran))facade();  // quitter les vidéos coupe la lecture
  if(o==='demander')initLibre();
  if(ferme&&comp.contains(document.activeElement)&&rappel&&rappel.isConnected)rappel.focus({preventScroll:true});
  if(o&&!comp.contains(document.activeElement))q('.replier',comp).focus({preventScroll:true});
  peindre()}
q('.replier',comp).addEventListener('click',function(){ouvrir(null)});
qa('[data-onglet]',comp).forEach(function(b){b.addEventListener('click',function(){ouvrir(b.dataset.onglet)})});
var position='lire';
function peindre(){qa('[data-porte]').forEach(function(e){var p=e.dataset.porte,v=p==='voir'||p==='demander';
  e.classList.toggle('on',v?ouvert===p:!ouvert&&p===position);if(v)e.setAttribute('aria-expanded',ouvert===p)})}
qa('button[data-porte]').forEach(function(b){b.addEventListener('click',function(){ouvrir(ouvert===b.dataset.porte?null:b.dataset.porte,b)})});
// Poignées : glisser pour élargir ; sur téléphone la feuille s'aimante à 45, 78
// ou 92 %, un tap bascule, tirer en bas replie. Double-clic : taille d'origine.
function redimension(v,cle,sens){
  var p=q('.poignee',v),depart=null;
  function vert(){return v===comp&&!cote.matches}
  function nom(){return vert()?'volet':cle}
  function poser(t){var h=vert();t=h?Math.min(92,Math.max(15,t)):Math.min(Math.max(340,innerWidth*.7),Math.max(260,t));rac.style.setProperty('--'+nom(),t+(h?'vh':'px'));return t}
  function taille(){return vert()?v.offsetHeight/innerHeight*100:v.offsetWidth}
  function garder(t){ecrire('trame-'+nom(),Math.round(t))}
  function retrouver(){var t=lire('trame-'+nom());if(t)poser(+t)}
  retrouver();cote.addEventListener('change',retrouver);
  p.addEventListener('pointerdown',function(e){e.preventDefault();depart={x:e.clientX,y:e.clientY,t:taille()};p.setPointerCapture(e.pointerId);p.classList.add('tire');r.classList.add('redim')});
  function vise(e){return vert()?depart.t+(depart.y-e.clientY)/innerHeight*100:depart.t+(e.clientX-depart.x)*sens}
  p.addEventListener('pointermove',function(e){if(depart)poser(vise(e))});
  function lacher(e){if(!depart)return;var h=vise(e),d=depart,tap=Math.abs(d.y-e.clientY)<6;depart=null;p.classList.remove('tire');r.classList.remove('redim');
    if(!vert())return garder(taille());
    if(tap)h=d.t>70?45:92;else if(h<30){poser(d.t);return ouvrir(null)}
    else h=[45,78,92].reduce(function(a,b){return Math.abs(b-h)<Math.abs(a-h)?b:a});
    garder(poser(h))}
  p.addEventListener('pointerup',lacher);p.addEventListener('pointercancel',lacher);
  p.addEventListener('dblclick',function(){rac.style.removeProperty('--'+nom());ecrire('trame-'+nom(),null)});
  p.addEventListener('keydown',function(e){var d=vert()?{ArrowUp:8,ArrowDown:-8}[e.key]:{ArrowLeft:-40*sens,ArrowRight:40*sens}[e.key];if(d){e.preventDefault();e.stopPropagation();garder(poser(taille()+d))}})}
redimension(volFil,'fil',1);redimension(comp,'panneau',-1);

/* ---------- Vidéos : YouTube n'est contacté qu'au clic. ---------- */
function facade(){var f,src=ecran.dataset.vignette;if(src){f=el('img');f.src=src;f.alt=''}else f=el('span','facade-titre',ecran.dataset.titre);ecran.replaceChildren(f,el('span','lire','Regarder'))}
function jouer(){var f=el('iframe');f.src='https://www.youtube-nocookie.com/embed/'+encodeURIComponent(ecran.dataset.yt)+'?autoplay=1&rel=0&hl=fr';
  f.title=ecran.dataset.titre;f.allow='autoplay; encrypted-media; picture-in-picture';f.allowFullscreen=true;ecran.replaceChildren(f)}
var films=qa('.pellicule button');
function film(b){['yt','titre','vignette'].forEach(function(k){ecran.dataset[k]=b.dataset[k]});ecran.setAttribute('aria-label','Lire la vidéo '+b.dataset.titre);
  document.getElementById('ecran-titre').textContent=b.dataset.titre;document.getElementById('ecran-raison').textContent=b.dataset.raison;
  document.getElementById('ecran-yt').href='https://www.youtube.com/watch?v='+encodeURIComponent(b.dataset.yt);
  document.getElementById('compteur').textContent='Vidéo '+(+b.dataset.i+1)+' sur '+films.length;
  films.forEach(function(x){x.classList.toggle('on',x===b)});jouer()}
if(ecran){
  ecran.addEventListener('click',function(){if(!q('iframe',ecran))jouer()});
  ecran.addEventListener('keydown',function(e){if((e.key==='Enter'||e.key===' ')&&!q('iframe',ecran)){e.preventDefault();jouer()}});
  films.forEach(function(b){b.addEventListener('click',function(){film(b)})});
  qa('[data-film]').forEach(function(a){a.addEventListener('click',function(e){if(e.metaKey||e.ctrlKey)return;e.preventDefault();ouvrir('voir',a);var b=films[+a.dataset.film];if(b)film(b);else jouer()})})}

/* ---------- La conversation ---------- */
var echange=q('.echange',comp),libre=q('.carnet-libre',comp),demande=false,widget=null;
function bulle(qui){var b=el('div','bulle '+qui);b.append.apply(b,[].slice.call(arguments,1));echange.append(b);return b}
// Une question préparée : sa réponse relue est déjà dans la page.
qa('[data-amorce]',comp).forEach(function(b){b.addEventListener('click',function(){
  var moi=bulle('moi',b.textContent);bulle.apply(null,['lui'].concat([].slice.call(q('.rep',document.getElementById(b.dataset.amorce)).cloneNode(true).childNodes)));
  b.remove();var a=q('.amorces',comp);if(!q('button',a))a.hidden=true;else q('p',a).textContent='Autres questions';defiler(moi)})});
function fermeLibre(msg){var f=q('.libre-ferme',comp);libre.hidden=true;f.textContent=msg;f.hidden=false}
var INDISPO='Les questions en direct ne sont pas disponibles pour le moment.';
// Question libre : on demande d'abord si le carnet est ouvert ; Turnstile
// n'est chargé qu'à ce moment-là, jamais à l'ouverture de la page.
function initLibre(){if(demande)return;demande=true;
  fetch('/api/carnet',{headers:{'Accept':'application/json'}}).then(function(x){return x.ok?x.json():null}).then(function(e){
    if(!e||!e.ouvert)return fermeLibre(e&&e.message||INDISPO);
    var s=el('script');s.src='https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit';s.async=true;
    s.onload=function(){widget=window.turnstile.render(q('.libre-turnstile',libre),{sitekey:e.sitekey,size:'flexible'});libre.hidden=false};
    s.onerror=function(){fermeLibre(INDISPO)};document.head.appendChild(s)}).catch(function(){fermeLibre(INDISPO)})}
libre.addEventListener('submit',function(ev){ev.preventDefault();
  var etat=q('.libre-etat',libre),btn=q('button',libre),txt=libre.question.value.trim();
  var jeton=window.turnstile&&widget!==null?window.turnstile.getResponse(widget):'',rate='Le carnet n\'a pas pu répondre. Réessaie dans un instant.';
  if(!jeton){etat.textContent='Merci de valider la vérification anti-robot.';return}
  btn.disabled=true;etat.textContent='Le carnet cherche dans les textes du jour…';
  fetch('/api/carnet',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({date:libre.dataset.date,question:txt,jeton:jeton})})
    .then(function(x){return x.json().then(function(c){return {s:x.status,c:c}})}).then(function(x){
      if(x.c.raison==='plafond')return fermeLibre(x.c.message);
      if(x.s!==200){etat.textContent=rate;return}
      var m=q('.libre-reponse',libre).cloneNode(true),zone=q('.libre-texte',m),src=q('.libre-sources',m);
      x.c.reponse.split(/\n\s*\n/).forEach(function(p){zone.append(el('p','',p.trim()))});
      if(x.c.sources&&x.c.sources.length){var l=el('div','trad');
        x.c.sources.forEach(function(s){var a=el('a','',s.titre+' ('+s.credit+')'),sp=el('span');a.href=s.url;a.target='_blank';a.rel='noopener';sp.append(a);l.append(sp)});
        src.append(el('p','','Pères et Réformateurs'),l);src.hidden=false}
      var moi=bulle('moi',txt);bulle.apply(null,['lui'].concat([].slice.call(m.childNodes)));defiler(moi);libre.question.value='';
      etat.textContent=x.c.restant>0?'Encore '+x.c.restant+' question'+(x.c.restant>1?'s':'')+' aujourd\'hui.':'C\'était ta dernière question pour aujourd\'hui.';
      if(x.c.restant<=0)q('.libre-saisie',libre).hidden=true})
    .catch(function(){etat.textContent=rate})
    .then(function(){btn.disabled=false;if(window.turnstile&&widget!==null)window.turnstile.reset(widget)})});

/* ---------- Rechercher ---------- */
var pal=q('.palette'),champ=q('input',pal),liste=q('ul',pal),vus=[],cur=0;
if(!/Mac|iPhone|iPad/.test(navigator.platform))q('.cherche kbd').textContent='Ctrl K';
var entrees=lectures.map(function(l){return {t:l.dataset.reference,k:l.dataset.etiquette,f:function(){vers(l.id)}}})
  .concat(qa('.glose').map(function(g){var o=g.dataset.original,m=g.dataset.lemme;return {t:m&&m!==o?m+'  '+o:o,k:g.dataset.lecture,f:function(){allerMot(g.id)}}}))
  .concat(qa('.fil-plan a').map(function(a){return {t:a.textContent,k:'Section',f:function(){vers(a.hash.slice(1))}}}))
  .concat(qa('.qr').map(function(d){return {t:q('summary',d).textContent,k:'Question',f:function(){vers(d.id)}}}))
  .concat(qa('[data-film]').map(function(a){return {t:q('b',a).textContent,k:'Vidéo',f:function(){a.click()}}}))
  .concat([{t:'Poser ma question',k:'Action',f:function(){ouvrir('demander')}},{t:'Lire verset par verset',k:'Action',f:function(){ouvrirFoyer()}}]);
function plat(s){return s.normalize('NFD').replace(/[\u0300-\u036f]/g,'').toLowerCase()}
function filtrer(){var m=plat(champ.value.trim());vus=entrees.filter(function(e){return plat(e.t+' '+e.k).indexOf(m)>-1});cur=0;
  liste.replaceChildren.apply(liste,vus.length?vus.map(function(e,i){var l=el('li');l.id='o'+i;l.setAttribute('role','option');l.append(el('span','',e.t),el('small','',e.k));l.addEventListener('click',function(){lancer(i)});return l}):[el('li','vide','Rien à ce nom dans la page du jour.')]);marquer()}
function marquer(){qa('[role=option]',liste).forEach(function(l,i){l.setAttribute('aria-selected',i===cur);if(i===cur)l.scrollIntoView({block:'nearest'})});champ.setAttribute('aria-activedescendant',vus.length?'o'+cur:'')}
function lancer(i){var e=vus[i];pal.close();if(e)e.f()}
function palette(){champ.value='';filtrer();pal.showModal();champ.focus()}
champ.addEventListener('input',filtrer);
champ.addEventListener('keydown',function(e){var n=vus.length;if((e.key==='ArrowDown'||e.key==='ArrowUp')&&n){cur=(cur+(e.key==='ArrowDown'?1:n-1))%n;marquer();e.preventDefault()}else if(e.key==='Enter'){e.preventDefault();lancer(cur)}});
pal.addEventListener('click',function(e){if(e.target===pal)pal.close()});

/* ---------- Clics et clavier ---------- */
r.addEventListener('click',function(ev){
  var a=ev.target.closest('a[href^="#"]');
  if(a){if(vers(a.hash.slice(1))){ev.preventDefault();history.replaceState(null,'',a.hash);if(volFil.contains(a))ouvrirFil(false);if(ouvert&&!cote.matches)ouvrir(null);if(stop)stop()}return}
  var b=ev.target.closest('button');if(!b)return;var D=b.dataset;
  if(D.g){if(foyer.open||!large.matches)return ouvrirFeuille(D.g);
    var plie=lect.classList.contains('replie');if(D.g===sel&&!plie)return replier(true);choisir(D.g);if(plie)replier(false);return}
  if(D.mot)return motVoisin(b);
  if(D.aller)return allerMot(D.aller);
  if('replier' in D){replier(true);return rouvre.focus({preventScroll:true})}
  if('etude' in D){replier(false);return q('[data-replier]').focus({preventScroll:true})}
  if(D.page)return tourner(+D.page);
  if('entier' in D){entier=!entier;pg=0;page();etudier();return remonter()}
  if(D.lec)return lecture(+D.lec);
  if(D.lecture){ouvrirFil(false);return vers('lecture-'+D.lecture)}
  if(D.pas)return pas(+D.pas);
  if('foyer' in D)return ouvrirFoyer();
  if('sortir' in D)return foyer.close();
  if('palette' in D)return palette();
  if('silence' in D)return silence(b);
  if('partage' in D){var txt=q('#question .grand').textContent+' — '+document.title,etat=q('.etat'),url=location.href.split('#')[0];
    if(navigator.share)navigator.share({text:txt,url:url}).catch(function(){});
    else if(navigator.clipboard)navigator.clipboard.writeText(txt+' '+url).then(function(){etat.textContent='Question copiée.'},function(){etat.textContent='La copie n\'a pas marché.'})}
});
addEventListener('keydown',function(ev){
  if((ev.metaKey||ev.ctrlKey)&&ev.key.toLowerCase()==='k'){ev.preventDefault();if(pal.open)pal.close();else if(!q('dialog[open]'))palette();return}
  if(q('dialog[open]')){if(foyer.open&&!feuille.open){if(ev.key==='ArrowRight')pas(1);if(ev.key==='ArrowLeft')pas(-1)}return}
  if(ev.key==='Escape'){if(volFil.classList.contains('ouvert'))ouvrirFil(false);else if(ouvert)ouvrir(null);return}
  if(entier||ouvert||/INPUT|TEXTAREA/.test(ev.target.tagName)||!/^Arrow(Left|Right)$/.test(ev.key))return;
  var c=q('.lectures').getBoundingClientRect();if(c.top<innerHeight*.7&&c.bottom>innerHeight*.3)tourner(ev.key==='ArrowRight'?1:-1)});
var x0=null,y0=0,zone=q('.lectures');
zone.addEventListener('touchstart',function(e){x0=e.touches[0].clientX;y0=e.touches[0].clientY},{passive:true});
zone.addEventListener('touchend',function(e){if(x0===null||entier)return;var t=e.changedTouches[0],dx=t.clientX-x0;if(Math.abs(dx)>60&&Math.abs(dx)>2*Math.abs(t.clientY-y0))tourner(dx<0?1:-1);x0=null});

/* ---------- La barre suit la page : couleur, section, avancée. ---------- */
var barre=q('.barre'),avance=q('.barre-portes .avance i'),attend=false;
function suivre(){attend=false;var id='',milieu='';
  etapes.forEach(function(s){if(s.classList.contains('clos'))return;var t=s.getBoundingClientRect().top;if(t<=barre.offsetHeight+2)id=s.id;if(t<=innerHeight*.5)milieu=s.id});
  if(barre.dataset.sous!==id)barre.dataset.sous=id;
  qa('nav a',barre).forEach(function(a){if(a.hash==='#'+milieu)a.setAttribute('aria-current','true');else a.removeAttribute('aria-current')});
  var v=volets.find(function(x){return !x.classList.contains('clos')});
  qa('.fil-plan a').forEach(function(a){a.classList.toggle('on',a.hash==='#'+(milieu==='comprendre'?v.id:milieu))});
  position=!milieu||milieu==='textes'||milieu==='mediter'?'lire':'comprendre';peindre();
  var n=etapes.findIndex(function(s){return s.id===milieu});avance.style.transform='scaleX('+(n+1)/etapes.length+')';fil()}
function bientot(){if(!attend){attend=true;requestAnimationFrame(suivre)}}
addEventListener('scroll',bientot,{passive:true});addEventListener('resize',bientot);r.addEventListener('animationend',bientot);
if(document.fonts)document.fonts.ready.then(fil);
lecture(0);suivre();
function ancre(){if(location.hash.length>1)vers(decodeURIComponent(location.hash.slice(1)))}
ancre();addEventListener('hashchange',ancre);

/* ---------- La météo, si un lieu est réglé ---------- */
var c=JSON.parse(document.getElementById('meteo-config').textContent);
if(c.ville&&Number.isFinite(c.latitude)&&Number.isFinite(c.longitude)){
  var lieu=document.getElementById('ambiance');
  fetch('https://api.open-meteo.com/v1/forecast?'+new URLSearchParams({latitude:c.latitude,longitude:c.longitude,current:'weather_code',timezone:'auto',forecast_days:1}),{signal:AbortSignal.timeout(6000)})
  .then(function(x){if(!x.ok)throw Error('meteo');return x.json()}).then(function(d){
    var code=d.current&&d.current.weather_code;if(!Number.isInteger(code))throw Error('meteo');
    var a=[71,73,75,77,85,86].includes(code)?'Ivoire d’hiver':[51,53,55,56,57,61,63,65,66,67,80,81,82,95,96,97,99].includes(code)?'Terre après la pluie':code<=1?'Lumière de miel':'Lin sous les nuages';
    lieu.textContent=c.ville+' · '+a+' · météo du '+d.current.time.replace('T',' à ')+'. ';var s=el('a','','Open-Meteo');s.href='https://open-meteo.com/';lieu.append(s);lieu.hidden=false}).catch(function(){})}
})();
