(function(){
function q(s,x){return (x||document).querySelector(s)}
function qa(s,x){return [].slice.call((x||document).querySelectorAll(s))}
// Ponctuation française : jamais de « ? » seul en début de ligne.
for(var nt,mar=document.createTreeWalker(document.body,4);nt=mar.nextNode();)if(/ [?!:;»]|« /.test(nt.data)&&!/SCRIPT|STYLE/.test(nt.parentNode.tagName))nt.data=nt.data.replace(/ (?=[?!:;»])/g,'\u00a0').replace(/« /g,'«\u00a0');
var d=new Date(),auj=d.getFullYear()+'-'+String(d.getMonth()+1).padStart(2,'0')+'-'+String(d.getDate()).padStart(2,'0');
// La page du jour : celle d'aujourd'hui, sinon la dernière parue avant.
function duJour(js){return js.filter(function(j){return j<=auj}).pop()||js[js.length-1]}
var parus=fetch('jours.json').then(function(x){return x.ok?x.json():[]}).catch(function(){return []});
parus.then(function(js){var j=duJour(js);if(j)qa('[data-du-jour]').forEach(function(a){a.href='./'+j+'.html'})}).catch(function(){});

/* La barre prend la couleur de ce qui passe dessous. */
var barre=q('.barre'),sections=qa('main>section');
function teinter(){var s=sections.filter(function(x){return x.getBoundingClientRect().top<=barre.offsetHeight+2}).pop(),c=!s||s===sections[0]?'':s.dataset.teinte||'comprendre';if(barre.dataset.sous!==c)barre.dataset.sous=c}
addEventListener('scroll',teinter,{passive:true});addEventListener('resize',teinter);teinter();

/* Accueil */
var cartes=qa('.jours a');
if(cartes.length){
  var a=cartes.find(function(c){return c.dataset.jour<=auj})||cartes[0],o=q('.ouverture'),pareil=a.dataset.jour===auj;
  document.body.style.setProperty('--ciel',a.dataset.fond);
  q('.quoi',o).textContent=pareil?'Aujourd\'hui':'Dernière page parue';q('.date span',o).textContent=q('.quand',a).textContent.replace(/^./,function(c){return c.toUpperCase()});
  q('h1',o).textContent=q('b',a).textContent;q('.chapeau',o).textContent=a.title;q('.refs',o).textContent=q('small',a).textContent;
  q('.accueil-image img',o).src=q('img',a).getAttribute('src');qa('a.vers-jour',o).forEach(function(x){x.href=a.href});
  if(pareil)a.classList.add('auj');
  var mois=qa('.mois'),onglets=qa('[data-mois]'),champ=q('#chercher'),rien=q('.rien');
  function plat(s){return s.normalize('NFD').replace(/[\u0300-\u036f]/g,'').toLowerCase()}
  var fonds=cartes.map(function(c){return plat(c.textContent+' '+c.title)}),choisi=a.closest('.mois').id;
  function montrer(){var m=plat(champ.value.trim()),n=0;
    cartes.forEach(function(c,i){var oui=!m||fonds[i].indexOf(m)>-1;c.parentNode.classList.toggle('clos',!oui);if(oui)n++});
    mois.forEach(function(s){s.classList.toggle('clos',m?!q('li:not(.clos)',s):s.id!==choisi)});
    onglets.forEach(function(b){b.setAttribute('aria-pressed',!m&&b.dataset.mois===choisi)});rien.hidden=!!n}
  onglets.forEach(function(b){b.addEventListener('click',function(){choisi=b.dataset.mois;champ.value='';montrer()})});
  champ.addEventListener('input',montrer);montrer();
}

/* Guide : le mot d'exemple s'ouvre comme sur une vraie page. */
var fiche=q('.demo .fiche'),mot=q('.demo .mot');
if(mot)mot.addEventListener('click',function(){var o=mot.getAttribute('aria-pressed')!=='true';mot.setAttribute('aria-pressed',o);q('.invite',fiche).hidden=o;q('.contenu',fiche).hidden=!o});

/* Année liturgique : où en sommes-nous ? */
if(q('.anneau-annee')){
  function jour(a,m,j){return new Date(a,m,j,12)}
  function plus(x,n){return new Date(x.getFullYear(),x.getMonth(),x.getDate()+n,12)}
  function paques(a){var A=a%19,b=Math.floor(a/100),c=a%100,h=(19*A+b-Math.floor(b/4)-Math.floor((b-Math.floor((b+8)/25)+1)/3)+15)%30,l=(32+2*(b%4)+2*Math.floor(c/4)-h-c%4)%7,m=Math.floor((A+11*h+22*l)/451),n=h+l-7*m+114;return jour(a,Math.floor(n/31)-1,n%31+1)}
  function avent(a){var x=jour(a,10,27);return plus(x,(7-x.getDay())%7)}
  // Épiphanie le dimanche entre le 2 et le 8 janvier (France) ; le Baptême suit.
  function bapteme(a){var x=jour(a,0,2),e=plus(x,(7-x.getDay())%7);return plus(e,e.getDate()>6?1:7)}
  var t=jour(d.getFullYear(),d.getMonth(),d.getDate()),an=t>=avent(t.getFullYear())?t.getFullYear()+1:t.getFullYear(),P=paques(an);
  // Les mêmes tronçons que l'anneau, avec leurs vraies dates cette année.
  var b=[avent(an-1),jour(an-1,11,25),plus(bapteme(an),1),plus(P,-46),P,plus(P,50),avent(an)];
  // L'anneau se parcourt jour par jour : n compte depuis le premier dimanche de l'Avent.
  function ecart(x,y){return Math.round((y-x)/864e5)}
  var arcs=qa('.arc').map(function(e,k){return {e:e,de:-e.getAttribute('stroke-dashoffset')/565.5*360,long:e.getAttribute('stroke-dasharray').split(' ')[0]/565.5*360,n:ecart(b[0],b[k]),jours:ecart(b[k],b[k+1])}});
  var total=ecart(b[0],b[6]),ici=ecart(b[0],t),n=ici,tour=0,liste=[],fig=q('.anneau-annee'),svg=q('svg',fig),R=q('.repere'),trait=q('.auj-trait');
  function arcDe(x){return arcs.findIndex(function(c){return x<c.n+c.jours})}
  function angle(x){var c=arcs[arcDe(x)];return c.de+c.long*(x-c.n+.5)/c.jours}
  function dateDe(x,o){return x.toLocaleDateString('fr-FR',o).replace(/(^|\s)1 /,'$11er ')}
  function iso(x){return x.getFullYear()+'-'+String(x.getMonth()+1).padStart(2,'0')+'-'+String(x.getDate()).padStart(2,'0')}
  function aller(x){
    n=(x+total)%total;
    var k=arcDe(n),c=arcs[k],j=plus(b[0],n),e=n-ici,v=angle(n),jm={day:'numeric',month:'long'};
    tour+=((v-tour)%360+540)%360-180; // toujours par le chemin le plus court
    R.style.transform='rotate('+tour+'deg)';
    arcs.forEach(function(o,m){o.e.classList.toggle('ici',m===k)});
    qa('text[data-arc]',svg).forEach(function(o){o.classList.toggle('ici',+o.dataset.arc===k)});
    var date=dateDe(j,{weekday:'long',day:'numeric',month:'long'}),mot=!e?'aujourd\'hui':e===1?'demain':e===-1?'hier':(e>0?'dans ':'il y a ')+Math.abs(e)+' jours';
    q('#c-nom').textContent=c.e.dataset.nom;q('#c-date').textContent=dateDe(j,{weekday:'short',day:'numeric',month:'long'});q('#c-ecart').textContent=mot;
    R.setAttribute('aria-valuenow',n+1);R.setAttribute('aria-valuetext',date+', '+c.e.dataset.nom+', '+mot);
    q('#a-dates').textContent='Du '+dateDe(b[k],jm)+' au '+dateDe(plus(b[k+1],-1),jm);
    q('#a-temps').href='#'+c.e.dataset.temps;
    var p=q('#a-page');p.hidden=liste.indexOf(iso(j))<0;p.href='./'+iso(j)+'.html';
    q('#a-auj').hidden=!e;q('#a-aide').hidden=!!e;
  }
  function sousLeDoigt(ev){
    var p=new DOMPoint(ev.clientX,ev.clientY).matrixTransform(svg.getScreenCTM().inverse()),v=(Math.atan2(p.x-150,150-p.y)*180/Math.PI+360)%360;
    var c=arcs.filter(function(o){return o.de<=v}).pop();
    return c.n+Math.min(c.jours-1,Math.floor((v-c.de)/c.long*c.jours));
  }
  fig.classList.add('vivant');R.removeAttribute('hidden');trait.removeAttribute('hidden');
  R.setAttribute('aria-valuemin',1);R.setAttribute('aria-valuemax',total);
  trait.style.transform='rotate('+angle(ici)+'deg)';tour=angle(ici);aller(ici);
  parus.then(function(js){liste=js;aller(n)});
  // Au doigt, seul le point se glisse : l'anneau laisse défiler la page et répond au toucher.
  svg.addEventListener('pointerdown',function(ev){if(ev.button||!ev.target.closest('.repere'))return;ev.preventDefault();R.focus({preventScroll:true});svg.setPointerCapture(ev.pointerId);fig.classList.add('glisse');
    // La prise est plus large que le point : la toucher à côté, c'est toucher l'anneau dessous.
    if(ev.target.matches('.prise'))aller(sousLeDoigt(ev))});
  svg.addEventListener('pointermove',function(ev){if(fig.classList.contains('glisse'))aller(sousLeDoigt(ev))});
  ['pointerup','pointercancel'].forEach(function(x){svg.addEventListener(x,function(){fig.classList.remove('glisse')})});
  arcs.forEach(function(c){c.e.addEventListener('click',function(ev){aller(sousLeDoigt(ev))})});
  qa('text[data-arc]',svg).forEach(function(o){o.addEventListener('click',function(){aller(arcs[o.dataset.arc].n)})});
  q('#a-auj').addEventListener('click',function(){aller(ici);R.focus({preventScroll:true})});
  R.addEventListener('keydown',function(ev){
    var k=arcDe(n),x={ArrowRight:n+1,ArrowUp:n+1,ArrowLeft:n-1,ArrowDown:n-1,PageUp:arcs[(k+1)%6].n,PageDown:arcs[(k+5)%6].n,Home:0,End:total-1}[ev.key];
    if(x!==undefined){ev.preventDefault();aller(x)}});
  var s=q('#'+arcs[arcDe(ici)].e.dataset.temps);s.classList.add('ici');s.firstElementChild.append(Object.assign(document.createElement('p'),{className:'maintenant',textContent:'Nous y sommes'}));
}
})();
