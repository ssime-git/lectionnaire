(function(){
function q(s,x){return (x||document).querySelector(s)}
function qa(s,x){return [].slice.call((x||document).querySelectorAll(s))}
// Ponctuation française : jamais de « ? » seul en début de ligne.
for(var nt,mar=document.createTreeWalker(document.body,4);nt=mar.nextNode();)if(/ [?!:;»]|« /.test(nt.data)&&!/SCRIPT|STYLE/.test(nt.parentNode.tagName))nt.data=nt.data.replace(/ (?=[?!:;»])/g,'\u00a0').replace(/« /g,'«\u00a0');
var d=new Date(),auj=d.getFullYear()+'-'+String(d.getMonth()+1).padStart(2,'0')+'-'+String(d.getDate()).padStart(2,'0');
// La page du jour : celle d'aujourd'hui, sinon la dernière parue avant.
function duJour(js){return js.filter(function(j){return j<=auj}).pop()||js[js.length-1]}
fetch('jours.json').then(function(x){return x.ok?x.json():[]}).then(function(js){var j=duJour(js);if(j)qa('[data-du-jour]').forEach(function(a){a.href='./'+j+'.html'})}).catch(function(){});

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
  var i=b.findIndex(function(x,k){return t>=x&&t<b[k+1]}),arc=qa('.arc')[i],long=+arc.getAttribute('stroke-dasharray').split(' ')[0],debut=-arc.getAttribute('stroke-dashoffset');
  var angle=(debut+long*(t-b[i])/(b[i+1]-b[i]))/90-Math.PI/2,R=q('.repere');
  R.setAttribute('cx',150+90*Math.cos(angle));R.setAttribute('cy',150+90*Math.sin(angle));R.removeAttribute('hidden');arc.classList.add('ici');
  var s=q('#'+arc.dataset.temps);s.classList.add('ici');s.firstElementChild.append(Object.assign(document.createElement('p'),{className:'maintenant',textContent:'Nous y sommes'}));
  qa('.arc').forEach(function(x){x.addEventListener('click',function(){q('#'+x.dataset.temps).scrollIntoView({behavior:matchMedia('(prefers-reduced-motion: reduce)').matches?'auto':'smooth',block:'center'})})});
}
})();
