// Foxy, carte d'essai (renarde 3D) pour un dashboard Home Assistant.
// La bulle vient du capteur « Foxy » du moteur ; les questions passent par foxcat_energy.ask_foxy.
// Lecture seule : la carte ne commande aucun appareil.
// three.js n'est chargé qu'au premier affichage de la carte, pas sur les autres dashboards.
const THREE_URL = 'https://cdn.jsdelivr.net/npm/three@0.188.0/build/three.module.min.js';
let THREE;

// ---- Expressions : une seule liste de réglages par humeur ----
const BASE={eye:1,eyeS:1,wink:0,happy:0,sleep:0,browY:0,browA:0,mw:.13,smile:.5,open:0,round:0,ears:0,tilt:0,pitch:0,
  lz:.28,lx:0,rz:.28,rx:0,wag:1,blush:.25,lookX:0,lookY:0,wave:0};
const MOODS=[
  ['neutre','Neutre','Tout va bien à la maison.','',{}],
  ['contente','Contente','Le soleil donne : on consomme chez soi.','',{happy:1,smile:1,open:.05,mw:.16,blush:.8,wag:2,ears:-.05}],
  ['rit','Elle rit','Journée presque gratuite !','✨',{happy:1,smile:1,open:.19,mw:.17,blush:.9,wag:3,lz:1.15,rz:1.15,pitch:-.12}],
  ['coucou','Coucou','Coucou ! Une question sur la maison ?','',{smile:1,open:.1,rz:2.15,rx:-.45,wave:1,tilt:.12,wag:2}],
  ['clin','Clin d’œil','Astuce : lancez le lave-linge maintenant.','',{wink:1,smile:1,open:.06,tilt:-.16,rz:1.9,rx:-.35,blush:.5}],
  ['explique','Elle explique','Le boiler chauffe grâce au surplus solaire.','',{rz:1.45,rx:-.45,open:.07,mw:.11,browY:.04,tilt:.07}],
  ['fiere','Fière','Belle autonomie aujourd’hui !','★',{happy:1,smile:1,mw:.15,pitch:-.18,lz:.8,rz:.8,lx:.25,rx:.25,browY:.03}],
  ['reflechit','Elle réfléchit','Hmm… je regarde les prix à venir.','?',{lookX:.045,lookY:.045,browA:-.1,browY:.04,smile:-.1,mw:.08,rz:.35,rx:-2.15,tilt:.2,wag:.4}],
  ['surprise','Surprise','Oh ! Une grosse consommation vient de démarrer.','!',{eyeS:1.3,browY:.11,open:.15,round:1,mw:.09,ears:-.1,lz:.9,rz:.9,lx:-.5,rx:-.5}],
  ['inquiete','Inquiète','Attention, on approche du pic de puissance.','💧',{eyeS:1.1,browA:.38,browY:.03,smile:-.6,open:.04,round:.4,mw:.1,ears:.45,lz:.05,rz:.05,lx:-1,rx:-1,wag:.2,blush:0}],
  ['triste','Triste','Peu de soleil aujourd’hui…','',{eye:.75,browA:.48,smile:-1,mw:.11,ears:.9,pitch:.2,wag:0,lz:.1,rz:.1,blush:0,lookY:-.03}],
  ['saut','Saut de joie','Record d’autoproduction !','✨',{happy:1,smile:1,open:.16,mw:.16,blush:.9,wag:3},'saut',.37],
  ['danse','Elle danse','Le soleil fait tourner toute la maison !','♪',{happy:1,smile:1,open:.08,blush:.7,wag:3},'danse',.31],
  ['bravo','Elle applaudit','Bravo, vous avez évité le pic !','👏',{smile:1,open:.12,mw:.15,wag:2},'bravo',.0],
  ['cherche','Elle cherche','Je cherche l’appareil qui consomme.','🔍',{smile:0,mw:.09,browY:.05,open:.02,round:.6},'cherche',1.0],
  ['froid','Elle a froid','Il fait frais : le chauffage démarre.','❄',{smile:-.6,open:.05,round:.3,browA:.35,ears:.5,wag:.2},'froid',.12],
  ['chaud','Elle a chaud','Le boiler est bien chaud.','🔥',{eye:.55,smile:.2,mw:.11,ears:.35,wag:.4,blush:.8},'chaud',.14],
  ['baille','Elle bâille','Heures creuses : je lance la nuit.','',{sleep:1,smile:0,mw:.1,round:1,ears:.3,wag:.3},'baille',1.0],
  ['fachee','Fâchée','Encore un appareil en veille !','💢',{browA:-.42,browY:-.02,smile:-1,mw:.1,ears:.3,wag:1.8,blush:0},'fachee',.22],
  ['amour','Elle adore','J’adore cette facture !','♥',{happy:1,smile:1,open:.06,blush:1,wag:2.5},'amour',.55],
  ['court','Elle court','Vite, le tarif change bientôt !','💨',{smile:.6,open:.11,browA:.15,ears:-.15,wag:2},'court',.14],
  ['dort','Elle dort','La nuit, tout est calme.','z z',{sleep:1,smile:.3,open:.05,round:1,mw:.05,ears:.55,tilt:.24,pitch:.16,wag:.15}],
];

const S_=Math.sin,A_=Math.abs;
const MOVES={
  saut:t=>{const h=A_(S_(t*4.2));return {by:h*.42,sq:1-(1-h)**4*.07,lz:2.1+h*.3,rz:2.1+h*.3,legL:-.16*h,legR:.16*h,kick:-.5*h};},
  danse:t=>{const a=S_(t*5);return {bx:a*.16,brz:-a*.14,by:A_(a)*.06,bry:S_(t*2.5)*.35,lz:1.25+a*.9,rz:1.25-a*.9,htilt:a*.18,legL:Math.max(0,a)*.35,legR:Math.min(0,a)*.35};},
  bravo:t=>{const c=A_(S_(t*9));return {lx:-1.45,rx:-1.45,lz:-.36+c*.5,rz:-.36+c*.5,by:c*.04};},
  cherche:t=>{const a=S_(t*1.3);return {bry:a*.55,hyaw:a*.35,rz:-.15,rx:-2.45,lookX:a*.03,brx:.08};},
  froid:t=>{const f=S_(t*38)*.02;return {bx:f,brz:f*.8,lx:-1.05,rx:-1.0,lz:-.55,rz:-.55,htilt:f*2,hpitch:.1,legL:.07,legR:-.07};},
  chaud:t=>({rz:-.1,rx:-2.0+S_(t*11)*.28,lz:.45,hpitch:-.1+S_(t*3)*.04,open:.1+A_(S_(t*5))*.04,brz:S_(t*1.5)*.05}),
  baille:t=>{const k=Math.max(0,S_(t*1.6))**.6;return {lz:.3+k*2.35,rz:.3+k*2.35,open:.02+k*.17,hpitch:-k*.3,by:k*.06,sq:1+k*.04};},
  fachee:t=>{const p=Math.max(0,S_(t*7));return {lz:.75,rz:.75,lx:.3,rx:.3,legR:-p*.55,by:-(1-p)*.015,hyaw:S_(t*14)*.09,brx:.1};},
  amour:t=>({lx:-1.2,rx:-1.2,lz:-.42,rz:-.42,brz:S_(t*2.2)*.12,htilt:S_(t*2.2)*.2,by:S_(t*4.4)*.03+.03}),
  court:t=>{const a=S_(t*11);return {legL:a*.95,legR:-a*.95,lx:-a*1.1,rx:a*1.1,lz:.2,rz:.2,by:A_(a)*.1,brx:.22,bry:.75};},
};
const V=(x,y,z)=>new THREE.Vector3(x,y,z);
function fuzz(){const c=document.createElement('canvas');c.width=c.height=256;const g=c.getContext('2d'),d=g.createImageData(256,256);
  let s=7;for(let i=0;i<d.data.length;i+=4){s=(s*16807)%2147483647;const v=s%256;d.data[i]=d.data[i+1]=d.data[i+2]=v;d.data[i+3]=255;}
  g.putImageData(d,0,0);const t=new THREE.CanvasTexture(c);t.wrapS=t.wrapT=THREE.RepeatWrapping;t.repeat.set(3,3);return t;}

const HEADS=[
  {name:'Fine',note:'Museau effilé, yeux ambrés en amande.',sw:.6,sy:-.27,snout:.3,cheek:.05,tuft:.85,eye:1,ex:.23,tiltE:.2,ear:1,mouth:.86},
  {name:'Animée',note:'Grands yeux, museau court, plus mignonne.',sw:.62,sy:-.27,snout:.19,cheek:.07,tuft:.6,eye:1.22,ex:.235,tiltE:.09,ear:.95,mouth:.9},
  {name:'Renarde',note:'Plus proche d’un vrai renard : long museau, grandes oreilles.',sw:.62,sy:-.26,snout:.46,cheek:.04,tuft:1.1,eye:.88,ex:.22,tiltE:.3,ear:1.12,mouth:.82},
];
function buildFox(){
  const variant=2;
  const bump=fuzz();
  const plush=(c,sheen)=>new THREE.MeshPhysicalMaterial({color:c,roughness:.95,sheen:1,sheenRoughness:.55,sheenColor:new THREE.Color(sheen),bumpMap:bump,bumpScale:1.6});
  const M={fur:plush(0xe8661f,0xffb27a),light:plush(0xfbeacd,0xffffff),dark:plush(0x4a2316,0x9a6a52),inner:plush(0xef9a82,0xffd0c2),
    eye:new THREE.MeshStandardMaterial({color:0x1a0d09,roughness:.08}),sclera:new THREE.MeshStandardMaterial({color:0xfff8ee,roughness:.2}),iris:new THREE.MeshStandardMaterial({color:0xd98a12,roughness:.1,emissive:0x3a1e00}),white:new THREE.MeshBasicMaterial({color:0xffffff}),
    mouth:new THREE.MeshStandardMaterial({color:0x4d130f,roughness:.6,side:THREE.DoubleSide}),
    tongue:new THREE.MeshStandardMaterial({color:0xf0707a,roughness:.6,side:THREE.DoubleSide}),
    blush:new THREE.MeshBasicMaterial({color:0xff5a5a,transparent:true,opacity:.2,depthWrite:false}),
    scarf:plush(0x0f9f92,0x7ff5e6)};
  const root=new THREE.Group();
  const add=(p,geo,mat,pos=[0,0,0],s=[1,1,1],r=[0,0,0])=>{const m=new THREE.Mesh(geo,mat);m.position.set(...pos);m.scale.set(...s);m.rotation.set(...r);p.add(m);return m;};
  const ball=(r=1)=>new THREE.SphereGeometry(r,48,36), cone=(r,h)=>new THREE.ConeGeometry(r,h,36), cap=(r,l)=>new THREE.CapsuleGeometry(r,l,10,28);

  // torse en poire, debout
  const lathe=pts=>new THREE.LatheGeometry(new THREE.SplineCurve(pts.map(p=>new THREE.Vector2(...p))).getPoints(40),48);
  add(root,lathe([[.001,-1.12],[.22,-1.09],[.295,-.9],[.255,-.65],[.21,-.38],[.15,-.18],[.001,-.1]]),M.fur,[0,0,0],[1,1,.82]);
  add(root,ball(),M.light,[0,-.66,.11],[.155,.4,.135]);
  const legs=[-1,1].map(s=>{const g=new THREE.Group();g.position.set(s*.14,-1.06,0);root.add(g);
    add(g,cap(.112,.48),M.fur,[0,-.26,0]);add(g,ball(),M.dark,[s*.015,-.62,.08],[.125,.085,.21]);return g;});
  // bras articulés à l'épaule
  const arms=[-1,1].map(s=>{const g=new THREE.Group();g.position.set(s*.2,-.37,.04);root.add(g);
    add(g,cap(.086,.4),M.fur,[0,-.27,0]);add(g,ball(.098),M.dark,[0,-.57,0],[1,1.05,.9]);return g;});
  // tête
  const head=new THREE.Group();head.position.set(0,-.12,.02);root.add(head);
  const h=new THREE.Group();h.position.y=.5;head.add(h);
  // ---- tête sculptée d'un seul tenant ----
  const H=HEADS[variant];
  const gauss=(q)=>Math.exp(-q);
  const sm=(a,b,x)=>{const t=Math.min(1,Math.max(0,(x-a)/(b-a)));return t*t*(3-2*t);};
  const TUFTS=[[.93,-.22,.3,.17],[.84,-.45,.3,.15],[.66,-.66,.36,.08]];
  const S=(dx,dy,dz)=>{
    let x=dx*.58,y=dy*.54,z=dz*.5;
    if(dy>0)x*=1-.12*dy*dy;
    // joues en collerette et mèches pointues
    const ax=Math.abs(dx),sg=Math.sign(dx);
    const ruff=gauss(((ax-.82)/.3)**2+((dy+.34)/.28)**2);x+=sg*ruff*H.cheek;y-=ruff*H.cheek*.25;
    for(const [tx,ty,tz,len] of TUFTS){const n=Math.hypot(tx,ty,tz),d2=(ax-tx/n)**2+(dy-ty/n)**2+(dz-tz/n)**2;
      const k=Math.max(0,1-Math.sqrt(d2)/.23)**1.6*len*H.tuft;x+=sg*k;y-=k*.35;}
    // museau effilé, fondu dans le visage
    if(dz>0){const q=Math.sqrt((dx/H.sw)**2+((dy-H.sy)/(H.sw*.8))**2),g=Math.max(0,1-q)**1.35*.55+gauss(q*q*1.7)*.45;
      const k=g*sm(0,.45,dz);z+=k*H.snout;x*=1-.34*k;y+=(H.sy*.54-y)*.3*k;}
    // creux des yeux et arcade
    z-=.035*gauss(((ax-.36)/.14)**2+((dy-.08)/.13)**2)*(dz>0);
    z+=.02*gauss(((ax-.34)/.18)**2+((dy-.3)/.09)**2)*(dz>0);
    return [x,y,z];};
  // point de la face avant au-dessus de (x,y)
  const front=(x,y)=>{let u=x/.58,v=y/.54,p;for(let i=0;i<40;i++){const r=u*u+v*v;if(r>.98){const k=Math.sqrt(.98/r);u*=k;v*=k;}
      p=S(u,v,Math.sqrt(Math.max(0,1-u*u-v*v)));u+=(x-p[0])*.7;v+=(y-p[1])*.7;}return p[2];};
  // pelage peint pixel par pixel : limites nettes
  const tex=(()=>{const W=1024,Hh=512,c=document.createElement('canvas');c.width=W;c.height=Hh;const g=c.getContext('2d'),im=g.createImageData(W,Hh);
    const orange=[232,102,31],deep=[196,74,18],cream=[253,240,218],shade=[120,48,20];
    const mix=(a,b,t)=>a.map((v,i)=>v+(b[i]-v)*t);
    const curve=[[0,H.sy-.035],[.09,H.sy-.02],[.2,-.13],[.34,-.1],[.5,-.2],[.68,-.17],[.84,-.12],[1,-.2]];
    const edge=ax=>{for(let i=1;i<curve.length;i++)if(ax<=curve[i][0]){const [x0,y0]=curve[i-1],[x1,y1]=curve[i];return y0+(y1-y0)*(ax-x0)/(x1-x0);}return -.2;};
    for(let j=0;j<Hh;j++){const th=(j+.5)/Hh*Math.PI;for(let i=0;i<W;i++){const ph=(i+.5)/W*Math.PI*2;
      const dx=-Math.cos(ph)*Math.sin(th),dy=Math.cos(th),dz=Math.sin(ph)*Math.sin(th),ax=Math.abs(dx);
      let col=mix(orange,deep,sm(.35,.95,dy));
      col=mix(col,deep,.7*gauss((ax/.07)**2)*sm(.1,.5,dy)*(dz>0));
      col=mix(col,shade,.55*gauss(((ax-.2)/.075)**2+((dy+.03-(ax-.2)*.6)/.1)**2)*(dz>0));
      const e=edge(ax),w=sm(e+.012,e-.012,dy)*sm(-.12,.12,dz);col=mix(col,cream,w);
      col=mix(col,cream,.9*gauss(((ax-.34)/.09)**2+((dy-.3-(ax-.34)*.5)/.045)**2)*(dz>0));
      const k=(j*W+i)*4;im.data[k]=col[0];im.data[k+1]=col[1];im.data[k+2]=col[2];im.data[k+3]=255;}}
    g.putImageData(im,0,0);const t=new THREE.CanvasTexture(c);t.colorSpace=THREE.SRGBColorSpace;t.anisotropy=8;return t;})();
  {const geo=new THREE.SphereGeometry(1,200,150),p=geo.attributes.position;
    for(let i=0;i<p.count;i++)p.setXYZ(i,...S(p.getX(i),p.getY(i),p.getZ(i)));geo.computeVertexNormals();
    const m=M.fur.clone();m.color.set(0xffffff);m.map=tex;m.sheen=.5;m.sheenColor.set(0xffa060);m.bumpScale=1;add(h,geo,m);}
  // oreilles découpées, pointes sombres
  const leaf=(pts,depth,mat,z,p)=>{const sh=new THREE.Shape();sh.moveTo(...pts[0]);for(let i=1;i<pts.length;i+=2)sh.quadraticCurveTo(...pts[i],...pts[i+1]);
    const geo=new THREE.ExtrudeGeometry(sh,{depth,bevelEnabled:true,bevelSize:.028,bevelThickness:.035,bevelSegments:5,curveSegments:24});return add(p,geo,mat,[0,0,z]);};
  const ears=[],eyes=[],brows=[],blush=[];
  for(const s of [-1,1]){
    const ear=new THREE.Group();ear.position.set(s*.31,.34,-.06);ear.scale.set(H.ear,H.ear,1);h.add(ear);ears.push(ear);
    leaf([[-.22,0],[-.24,.36],[0,.72],[.24,.36],[.22,0],[0,-.08],[-.22,0]],.07,M.fur,-.04,ear);
    leaf([[-.13,.06],[-.15,.34],[0,.57],[.15,.34],[.13,.06],[0,.02],[-.13,.06]],.012,M.inner,.058,ear);
    leaf([[-.115,.53],[-.06,.64],[0,.73],[.06,.64],[.115,.53],[0,.57],[-.115,.53]],.1,M.dark,-.055,ear);
    for(const [x,a,l] of [[-.07,.5,.2],[0,.12,.24],[.07,-.3,.18]]) add(ear,cone(.028,l),M.light,[x,.14,.1],[1,1,.5],[0,0,a]);
    // yeux en amande
    const ex=s*H.ex,ey=.04;const e=new THREE.Group();e.position.set(ex,ey,front(ex,ey)+.004);e.rotation.set(0,s*.3,s*H.tiltE);h.add(e);
    const b_=new THREE.Group();e.add(b_);const es=H.eye;
    add(b_,ball(.112*es),M.eye,[0,0,0],[1.12,.92,.34]);
    add(b_,ball(.096*es),M.sclera,[0,0,.012],[1.08,.88,.34]);
    add(b_,ball(.08*es),M.iris,[-s*.006,-.004,.028],[1,1,.34]);
    add(b_,ball(.052*es),M.eye,[-s*.008,-.004,.043],[1,1.1,.34]);
    add(b_,ball(.025*es),M.white,[.028*es,.033*es,.062],[1,1,.4]);add(b_,ball(.011*es),M.white,[-.03*es,-.028*es,.064],[1,1,.4]);
    add(b_,new THREE.TorusGeometry(.108*es,.013,8,40,Math.PI*.92),M.eye,[0,.012,.038],[1.13,.93,1],[0,0,Math.PI*.04]);
    add(b_,cone(.018,.085),M.eye,[s*.128*es,.05*es,.03],[1,1,.5],[0,0,-s*1.05]);
    const arc=add(e,new THREE.TorusGeometry(.098,.019,10,32,Math.PI),M.eye,[0,-.02,.05]);
    eyes.push({g:e,ball:b_,arc,s});
    const bx=s*(H.ex+.005);brows.push(add(h,cap(.017,.12),M.dark,[bx,.24,front(bx,.24)+.012]));
    const cx=s*.33,cy=-.12;blush.push(add(h,new THREE.CircleGeometry(.07,28),M.blush,[cx,cy,front(cx,cy)+.02],[1.25,.6,1],[0,s*.6,0]));
  }
  // mèche
  for(const [x,a,l] of [[-.07,.55,.2],[0,.12,.27],[.08,-.35,.19]]) add(h,cone(.05,l),M.fur,[x,.55,.2],[1,1,.55],[.45,0,a]);
  // truffe au bout du museau, babines
  const ny=H.sy*.54*.62-.045,nz=front(0,ny);
  {const sh=new THREE.Shape();sh.moveTo(-.062,.028);sh.quadraticCurveTo(0,.07,.062,.028);sh.quadraticCurveTo(.05,-.025,0,-.048);sh.quadraticCurveTo(-.05,-.025,-.062,.028);
    add(h,new THREE.ExtrudeGeometry(sh,{depth:.02,bevelEnabled:true,bevelSize:.016,bevelThickness:.028,bevelSegments:6,curveSegments:24}),M.eye,[0,ny+.015,nz-.015]);}
  add(h,ball(.014),M.white,[.026,ny+.043,nz+.035]);
  const y0=ny-.098;
  {const p=[];for(let i=0;i<=8;i++){const y=ny-.02-(ny-.02-y0)*i/8;p.push(V(0,y,front(0,y)+.008));}
    add(h,new THREE.TubeGeometry(new THREE.CatmullRomCurve3(p),24,.007,8),M.dark);}
  for(const s of [-1,1])for(const [dx,dy] of [[.075,-.03],[.115,-.055],[.085,-.075]]){const x=s*dx,y=ny+dy;add(h,ball(.008),M.dark,[x,y,front(x,y)+.002]);}
  const strip=(mat,off)=>{const g=new THREE.PlaneGeometry(1,1,24,6);const m=add(h,g,mat);m.frustumCulled=false;
    return (top,bot,w)=>{const p=g.attributes.position;for(let i=0;i<p.count;i++){const col=i%25,row=Math.floor(i/25),u=col/12-1,v=row/6;
      const x=u*w*H.mouth,y=top(u)+(bot(u)-top(u))*v;p.setXYZ(i,x,y,front(x,y)+off);}p.needsUpdate=true;g.computeVertexNormals();};};
  const mouth=strip(M.mouth,.01), tongue=strip(M.tongue,.018);
  // foulard
  add(root,new THREE.TorusGeometry(.18,.062,16,48),M.scarf,[0,-.2,.01],[1.05,1,.9],[Math.PI/2+.1,0,0]);
  add(root,cone(.13,.3),M.scarf,[.03,-.36,.19],[1,1,.28],[Math.PI-.28,0,.08]);
  // queue en panache
  const tail=new THREE.Group();tail.position.set(.14,-.92,-.24);root.add(tail);
  const curve=new THREE.CatmullRomCurve3([V(0,0,0),V(.42,-.22,-.14),V(.82,-.02,-.1),V(.92,.46,-.06),V(.74,.86,-.04)]);
  const rad=t=>.055+.27*Math.pow(Math.sin(Math.PI*Math.min(.94,t*.84+.04)),1.2)*(t>.84?Math.sqrt(Math.max(0,(1-t)/.16)):1);
  const fr=curve.computeFrenetFrames(200,false);
  const part=(a,b,mat)=>{const R=40,S=36,pts=[],uv=[],idx=[];
    for(let i=0;i<=R;i++){const t=a+(b-a)*i/R,c=curve.getPointAt(t),k=Math.round(t*200),r=(t<.005||t>.995)?.001:rad(t);
      for(let j=0;j<=S;j++){const g=j/S*Math.PI*2,p=c.clone().addScaledVector(fr.normals[k],Math.cos(g)*r).addScaledVector(fr.binormals[k],Math.sin(g)*r);pts.push(p.x,p.y,p.z);uv.push(j/S,t);}}
    for(let i=0;i<R;i++)for(let j=0;j<S;j++){const q=i*(S+1)+j,e=q+S+1;idx.push(q,q+1,e,q+1,e+1,e);}
    const g=new THREE.BufferGeometry();g.setAttribute('position',new THREE.Float32BufferAttribute(pts,3));g.setAttribute('uv',new THREE.Float32BufferAttribute(uv,2));g.setIndex(idx);g.computeVertexNormals();
    const m=mat.clone();m.side=THREE.DoubleSide;add(tail,g,m);};
  part(0,.68,M.fur);part(.68,1,M.light);

  // applique les réglages d'une humeur à l'instant t
  root.userData.tail=tail;
  root.userData.pose=(base,t,blink,px=0,py=0,move=null,amp=1)=>{
    const m=move&&MOVES[move]?MOVES[move](t):{};
    const p={...base};for(const k of ['lz','rz','lx','rx','open','lookX'])if(k in m)p[k]=base[k]+(m[k]-base[k])*amp;
    const g=k=>(m[k]||0)*amp;
    body.position.set(g('bx'),g('by'),0);body.rotation.set(g('brx'),g('bry'),g('brz'));body.scale.y=1+((m.sq||1)-1)*amp;
    legs[0].rotation.set(g('kick'),0,g('legL')*(move==='saut'?1:0));legs[1].rotation.set(g('kick'),0,g('legR')*(move==='saut'?1:0));
    if(move!=='saut'){legs[0].rotation.x=g('legL');legs[1].rotation.x=g('legR');}
    for(const e of eyes){
      const shut=p.happy>.5||p.sleep>.5||(p.wink>.5&&e.s>0);
      e.ball.visible=!shut;e.arc.visible=shut;e.arc.rotation.z=p.sleep>.5?Math.PI:0;e.arc.position.y=p.sleep>.5?.04:-.02;
      e.ball.scale.set(p.eyeS,p.eyeS*p.eye*blink,1);e.ball.position.set(p.lookX+px*.02,p.lookY-py*.015,0);
    }
    brows.forEach((b,i)=>{const s=i?1:-1;b.position.y=.21+H.eye*.04+p.browY+(p.eyeS-1)*.1;b.rotation.z=Math.PI/2-s*(.12+p.browA);});
    const sm=p.smile,o=p.open,w=p.mw;
    const top=u=>y0+sm*(u*u-.5)*.075+p.round*o*.45*Math.sqrt(1-u*u);
    const bot=u=>top(u)-.02*(1-u*u*.6)-o*Math.sqrt(1-u*u)*(1+p.round*.1);
    mouth(top,bot,w);
    tongue(u=>bot(u*.62)+Math.max(0,o-.05)*.55*Math.sqrt(1-u*u),u=>bot(u*.62),w*.62);
    ears.forEach((e,i)=>{const s=i?1:-1;e.rotation.z=-s*(.3+p.ears);e.rotation.x=-p.ears*.3;});
    blush.forEach(b=>b.material.opacity=p.blush*.5);
    head.rotation.set(p.pitch+py*.14+g('hpitch'),px*.3+g('hyaw'),p.tilt+Math.sin(t*.8)*.02+g('htilt'));
    arms[0].rotation.set(p.lx,0,-p.lz);
    arms[1].rotation.set(p.rx,0,p.rz+(p.wave>.5?Math.sin(t*9)*.28:0));arms[1].scale.y=1+.35*p.wave;
    tail.rotation.z=Math.sin(t*2.4*Math.max(.5,p.wag))*.07*p.wag;tail.rotation.y=Math.sin(t*1.7)*.09*Math.min(1,p.wag);
  };
  const body=new THREE.Group();while(root.children.length)body.add(root.children[0]);root.add(body);
  return root;
}

function stage(renderer){
  const scene=new THREE.Scene(),cam=new THREE.PerspectiveCamera(30,1,.1,50);
  cam.position.set(0,.2,8.1);cam.lookAt(0,-.17,0);
  scene.add(new THREE.HemisphereLight(0xfff3e4,0x3a3550,1.9));
  const k=new THREE.DirectionalLight(0xffffff,1.9);k.position.set(2,3,4);scene.add(k);
  const rim=new THREE.DirectionalLight(0x7dd3fc,1.8);rim.position.set(-4,1.5,-2.5);scene.add(rim);
  const fox=buildFox();fox.position.x=-.08;fox.rotation.y=-.12;scene.add(fox);
  return {scene,cam,fox,draw:()=>renderer.render(scene,cam)};
}
const params=m=>({...BASE,...m[4]});


class FoxCatFoxyCard extends HTMLElement {
  setConfig(config){this.config=config||{};this.current=this.current||0;}
  set hass(h){this._hass=h;this.sync();}
  // La phrase et l'humeur viennent du moteur FoxCat (capteur « Foxy ») ; la carte ne calcule rien.
  sync(){
    if(!this.shadowRoot||!this._hass)return;
    const st=this._hass.states;
    if(!this._id||!st[this._id])this._id=Object.keys(st).find(k=>k.startsWith('sensor.')&&st[k].attributes.foxcat_foxy);
    const a=this._id&&st[this._id].attributes;
    const key=a?a.humeur+'|'+a.message:'absent';
    if(key===this._key||this._busy||Date.now()<(this._hold||0))return;
    this._key=key;
    if(!a){this.say('Le moteur FoxCat de cette maison ne me parle pas encore : mettez FoxCat à jour.');return;}
    const i=MOODS.findIndex(m=>m[0]===a.humeur);
    this.choose(i<0?0:i,a.message);
  }
  say(text){this.shadowRoot.querySelector('.say').textContent=text;}
  async ask(question){
    question=question.trim();
    if(!question||this._busy||!this._hass)return;
    const mood=id=>MOODS.findIndex(m=>m[0]===id);
    this._busy=true;this.choose(mood('reflechit'),'Je réfléchis…');
    let text;
    try{
      const r=await this._hass.callWS({type:'call_service',domain:'foxcat_energy',service:'ask_foxy',service_data:{question},return_response:true});
      text=r.response.reponse;this.choose(mood('explique'),text);
    }catch(err){text='Je n’arrive pas à répondre : mettez FoxCat à jour, puis redémarrez Home Assistant.';this.choose(mood('triste'),text);}
    this._busy=false;this._hold=Date.now()+60000;this._key=null;
  }
  getCardSize(){return 10;}
  connectedCallback(){if(!this.shadowRoot)this.render();this.start();}
  disconnectedCallback(){this.stop();}
  render(){
    const root=this.attachShadow({mode:'open'});
    root.innerHTML=`<style>
      ha-card{display:block;position:relative;overflow:hidden;background:radial-gradient(circle at 50% 55%,#1d3049,#0b1420 72%);color:#f1f5f9}
      canvas{display:block;width:100%;height:${Number(this.config.height)||430}px;cursor:pointer;touch-action:pan-y}
      .say{position:absolute;left:12px;top:12px;max-width:52%;background:#f8fafc;color:#0f172a;border-radius:16px 16px 16px 4px;padding:9px 12px;font-weight:600;font-size:14px;line-height:1.35}
      .sym{position:absolute;right:14%;top:14px;font-size:38px;font-weight:800;color:#fbbf24;font-style:normal}
      .say{max-height:45%;overflow-y:auto}
      form{display:flex;gap:8px;padding:10px 12px 0}
      input{flex:1;min-width:0;font:inherit;font-size:16px;color:#f1f5f9;background:#ffffff10;border:1px solid #ffffff30;border-radius:999px;padding:9px 14px}
      .row{display:flex;gap:6px;overflow-x:auto;padding:10px 12px}
      button{flex:none;font:inherit;font-size:13px;color:#cbd5e1;background:#ffffff10;border:1px solid #ffffff24;border-radius:999px;padding:8px 13px;cursor:pointer}
      button[aria-pressed=true]{background:#38bdf8;color:#06121f;font-weight:700}
    </style><ha-card><canvas aria-label="Foxy"></canvas><div class="say"></div><i class="sym"></i>
    <form><input type="text" maxlength="500" enterkeyhint="send" placeholder="Demandez à Foxy…" aria-label="Question à Foxy"><button type="submit">Envoyer</button></form>
    <div class="row"></div></ha-card>`;
    const row=root.querySelector('.row');
    const form=root.querySelector('form'),input=root.querySelector('input');
    form.onsubmit=e=>{e.preventDefault();const q=input.value;if(!this._busy){input.value='';this.ask(q);}};
    MOODS.forEach((m,i)=>{const b=document.createElement('button');b.type='button';b.textContent=m[1];b.onclick=()=>{this._hold=Date.now()+15000;this._key=null;this.choose(i);};row.appendChild(b);});
    this.choose(this.current,'Coucou !');
    this._key=null;this.sync();
  }
  choose(i,text){this.current=i;const q=s=>this.shadowRoot.querySelector(s);
    if(text)q('.say').textContent=text;q('.sym').textContent=MOODS[i][3];
    this.shadowRoot.querySelectorAll('.row button').forEach((b,j)=>b.setAttribute('aria-pressed',i===j));}
  async start(){
    if(this.renderer||this.loading)return;
    this.loading=true;
    try{THREE=THREE||await import(THREE_URL);}
    catch(err){this.shadowRoot.querySelector('.say').textContent='Impossible de charger la 3D (pas d’accès à Internet ?).';return;}
    finally{this.loading=false;}
    if(!this.isConnected||this.renderer)return;
    const canvas=this.shadowRoot.querySelector('canvas');
    let r;
    try{r=new THREE.WebGLRenderer({canvas,alpha:true,antialias:true});}
    catch(err){this.shadowRoot.querySelector('.say').textContent='La 3D n’est pas disponible sur cet appareil.';return;}
    this.renderer=r;r.setPixelRatio(Math.min(devicePixelRatio,2));
    const S=this.scene||(this.scene=stage(r));S.draw=()=>r.render(S.scene,S.cam);
    const p=params(MOODS[this.current]);let seen=this.current,amp=1,yaw=-.12,x0=null,moved=0,w0=0;
    canvas.onpointerdown=e=>{x0=e.clientX;moved=0;};
    canvas.onpointermove=e=>{if(x0===null)return;yaw+=(e.clientX-x0)*.012;moved+=Math.abs(e.clientX-x0);x0=e.clientX;};
    canvas.onpointerup=()=>{if(x0!==null&&moved<6){this.choose(MOODS.findIndex(m=>m[0]==='coucou'));this._hold=Date.now()+8000;this._key=null;this.shadowRoot.querySelector('input').focus();}x0=null;};
    canvas.onpointercancel=()=>x0=null;
    const calm=matchMedia('(prefers-reduced-motion: reduce)').matches;
    r.setAnimationLoop(ms=>{const t=calm?0:ms/1000,w=canvas.clientWidth,h=canvas.clientHeight;
      if(!w||!h)return;
      if(w!==w0){w0=w;r.setSize(w,h,false);S.cam.aspect=w/h;S.cam.updateProjectionMatrix();}
      if(seen!==this.current){seen=this.current;amp=0;}amp+=(1-amp)*.07;
      const goal=params(MOODS[this.current]);for(const k in p)p[k]+=(goal[k]-p[k])*(calm?1:.18);
      S.fox.position.y=-.25+Math.sin(t*1.8)*.02;S.fox.rotation.y=yaw;
      S.fox.userData.pose(p,t,(t%3.6)>3.47?.1:1,0,0,calm?null:MOODS[this.current][5],amp);S.draw();});
  }
  stop(){if(!this.renderer)return;this.renderer.setAnimationLoop(null);this.renderer.dispose();this.renderer=null;}
}
if(!customElements.get('foxcat-foxy-card')){
  customElements.define('foxcat-foxy-card',FoxCatFoxyCard);
  window.customCards=window.customCards||[];
  window.customCards.push({type:'foxcat-foxy-card',name:'Foxy (essai)',description:'La renarde FoxCat en 3D'});
}
