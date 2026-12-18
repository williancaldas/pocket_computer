# web_onibus.py — aba "Onibus" do app Web: linhas de onibus do DF (dados abertos da Semob-DF)
#
# Carregado pelo web.py (extensoes(): todo web_*.py da flash com registrar(web)).
# Paginas:  /onibus             busca por linha, bairro ou "perto de mim" (localizacao do celular), favoritas,
#                               baixar/atualizar as linhas no Mirim
#           /onibus/linha?c=    trajeto no mapa (ida/volta), paradas, proximos horarios, todos os horarios,
#                               onibus ao vivo (o Mirim pergunta a Semob; precisa de internet)
#           /onibus/api/...     buscar, perto, linha, aovivo (JSON)
# Mapa de fundo: OpenStreetMap (so quando o celular/PC tem internet); sem internet so o trajeto e as paradas.

import json, time
import storage

_B = [None]


def _base():
    if _B[0] is None:
        import sys
        sys.modules.pop('onibus_dados', None)        # ao reabrir o app Web, pega a versao gravada mais recente
        import onibus_dados as D
        _B[0] = D.Base()
    return _B[0]


def _resumo(l):
    import onibus_dados as D
    return {'c': l[0], 'nome': l[1], 'tarifa': l[2],
            'sentidos': [{'s': it[0], 'nome': D.NOME_SENTIDO.get(it[0], it[0]), 'km': it[3]} for it in l[4]]}


CSS = r'''<style>
.bus-l{display:flex;gap:10px;align-items:center;padding:9px 4px;border-bottom:1px solid var(--linha);color:var(--txt)}
.bus-l:hover{background:var(--sel)}.bus-n{min-width:62px;font:700 15px var(--mono);color:var(--fundo);background:var(--laranja);
 padding:3px 6px;text-align:center}.bus-l small{color:var(--dim);margin-left:auto;white-space:nowrap}
.bus-k{display:grid;grid-template-columns:repeat(auto-fill,minmax(140px,1fr));gap:10px;margin-bottom:12px}
.bus-k div{background:var(--painel);border:1px solid var(--linha);padding:10px 12px}
.bus-k small{display:block;color:var(--dim);text-transform:uppercase;letter-spacing:1px;font-size:11px}
.bus-k b{display:block;font:700 20px/1.2 var(--mono);margin-top:2px}
.hrs{display:flex;flex-wrap:wrap;gap:6px}.hrs span{font:14px var(--mono);padding:3px 7px;background:var(--painel);border:1px solid var(--linha)}
.hrs span.p{opacity:.45}.hrs span.n{background:var(--sel);border-color:var(--verde);color:var(--verde);font-weight:700}
.par{max-height:340px;overflow:auto;font-size:14px}.par div{padding:6px 4px;border-bottom:1px solid var(--linha);cursor:pointer;display:flex;gap:8px}
.par div:hover{background:var(--sel)}.par i{font-style:normal;color:var(--dim);min-width:48px;text-align:right}
.tabs{display:inline-flex;border:1px solid var(--linha);overflow:hidden}.tabs button{border:0;background:transparent}
.tabs button.on{box-shadow:inset 0 -2px var(--verde);background:var(--sel);color:var(--verde)}
#cv{width:100%;display:block;background:var(--painel);touch-action:none;cursor:grab}
.mapa-wrap{position:relative}.zoom{position:absolute;right:8px;top:8px;display:flex;flex-direction:column;gap:6px}
.zoom button{width:38px;height:38px;padding:0;font-size:20px;background:var(--painel)}
.am{color:var(--laranja)}.vd{color:var(--verde)}.dica{font-size:13px;color:var(--dim)}
</style>'''

# mapa no navegador: fundo do OpenStreetMap (com internet), trajeto, paradas e onibus ao vivo
JS_MAPA = r'''<script>
const $=id=>document.getElementById(id);
const E=s=>String(s==null?'':s).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const LAT0=-15.78,LON0=-47.85,KX=111320*Math.cos(LAT0*Math.PI/180),KY=110540;
const xy=(la,lo)=>[(lo-LON0)*KX,(la-LAT0)*KY];
const ll=(x,y)=>[LAT0+y/KY,LON0+x/KX];
const TILES={};
function tile(z,x,y){const k=z+'/'+x+'/'+y;let t=TILES[k];if(!t){t=new Image();t.crossOrigin='anonymous';t.onload=()=>V&&V.desenha();
 t.src=`https://tile.openstreetmap.org/${k}.png`;TILES[k]=t}return t}
class Mapa{constructor(cv,extra){this.cv=cv;this.extra=extra;this.cx=0;this.cy=0;this.s=0.02;this.ptr=new Map();this.ajusta();this.liga();addEventListener('resize',()=>this.ajusta())}
 ajusta(){const r=this.cv.getBoundingClientRect(),dp=devicePixelRatio||1;this.W=r.width;this.H=Math.max(300,Math.min(innerHeight*0.62,r.width*0.85));
  this.cv.style.height=this.H+'px';this.cv.width=this.W*dp;this.cv.height=this.H*dp;this.g=this.cv.getContext('2d');this.g.setTransform(dp,0,0,dp,0,0);this.desenha()}
 enquadra(x0,y0,x1,y1){this.cx=(x0+x1)/2;this.cy=(y0+y1)/2;this.s=Math.min(this.W/Math.max(80,x1-x0),this.H/Math.max(80,y1-y0))*0.9;this.desenha()}
 tela(x,y){return [this.W/2+(x-this.cx)*this.s,this.H/2-(y-this.cy)*this.s]}
 mundo(px,py){return [this.cx+(px-this.W/2)/this.s,this.cy-(py-this.H/2)/this.s]}
 zoom(f,px,py){px=px??this.W/2;py=py??this.H/2;const [mx,my]=this.mundo(px,py);this.s=Math.max(0.002,Math.min(8,this.s*f));
  const [nx,ny]=this.mundo(px,py);this.cx+=mx-nx;this.cy+=my-ny;this.desenha()}
 fundo(g){if(!navigator.onLine)return;const lat=ll(this.cx,this.cy)[0],z=Math.max(9,Math.min(18,Math.round(Math.log2(156543*Math.cos(lat*Math.PI/180)*this.s))));
  const n=2**z,tx=lo=>(lo+180)/360*n,ty=la=>{const r=la*Math.PI/180;return (1-Math.log(Math.tan(r)+1/Math.cos(r))/Math.PI)/2*n};
  const [la1,lo0]=ll(...this.mundo(0,0)),[la0,lo1]=ll(...this.mundo(this.W,this.H));
  g.save();g.filter='invert(1) hue-rotate(180deg) brightness(.75) contrast(.9)';g.globalAlpha=.85;
  for(let x=Math.floor(tx(lo0));x<=Math.floor(tx(lo1));x++)for(let y=Math.floor(ty(la1));y<=Math.floor(ty(la0));y++){
   const t=tile(z,x,y);if(!t.complete||!t.naturalWidth)continue;
   const loA=x/n*360-180,loB=(x+1)/n*360-180,laA=Math.atan(Math.sinh(Math.PI*(1-2*y/n)))*180/Math.PI,laB=Math.atan(Math.sinh(Math.PI*(1-2*(y+1)/n)))*180/Math.PI;
   const [ax,ay]=this.tela(...xy(laA,loA)),[bx,by]=this.tela(...xy(laB,loB));g.drawImage(t,ax,ay,bx-ax+0.5,by-ay+0.5)}
  g.restore()}
 desenha(){const g=this.g;if(!g)return;g.fillStyle=COR.painel;g.fillRect(0,0,this.W,this.H);this.fundo(g);if(this.extra)this.extra(g,this);
  const L=[50,100,200,500,1000,2000,5000,10000,20000].find(v=>v*this.s>=60)||20000,lw=L*this.s;g.strokeStyle=COR.txt;g.lineWidth=1.5;
  g.beginPath();g.moveTo(10,this.H-12);g.lineTo(10+lw,this.H-12);g.stroke();g.fillStyle=COR.txt;g.font='11px ui-monospace,Menlo,monospace';
  g.fillText(L>=1000?(L/1000)+' km':L+' m',12,this.H-17);g.fillText('(c) OpenStreetMap',this.W-126,this.H-6)}
 liga(){const c=this.cv;let ini=null,mov=0,d0=0,s0=0;
  c.addEventListener('wheel',e=>{e.preventDefault();const r=c.getBoundingClientRect();this.zoom(e.deltaY<0?1.25:0.8,e.clientX-r.left,e.clientY-r.top)},{passive:false});
  c.addEventListener('pointerdown',e=>{c.setPointerCapture(e.pointerId);this.ptr.set(e.pointerId,[e.clientX,e.clientY]);mov=0;ini=[e.clientX,e.clientY,this.cx,this.cy];
   if(this.ptr.size==2){const [a,b]=[...this.ptr.values()];d0=Math.hypot(a[0]-b[0],a[1]-b[1]);s0=this.s}});
  c.addEventListener('pointermove',e=>{if(!this.ptr.has(e.pointerId))return;this.ptr.set(e.pointerId,[e.clientX,e.clientY]);
   if(this.ptr.size==2){const [a,b]=[...this.ptr.values()],d=Math.hypot(a[0]-b[0],a[1]-b[1]);if(d0){const r=c.getBoundingClientRect();
     this.zoom(s0*d/d0/this.s,(a[0]+b[0])/2-r.left,(a[1]+b[1])/2-r.top)}mov=99;return}
   if(!ini)return;const dx=e.clientX-ini[0],dy=e.clientY-ini[1];mov=Math.max(mov,Math.hypot(dx,dy));
   if(mov>5){this.cx=ini[2]-dx/this.s;this.cy=ini[3]+dy/this.s;this.desenha()}});
  const fim=e=>{this.ptr.delete(e.pointerId);if(!this.ptr.size){ini=null;d0=0}};c.addEventListener('pointerup',fim);c.addEventListener('pointercancel',fim)}}
let V=null;
</script>'''

JS_INICIO = r'''<script>
const $=id=>document.getElementById(id);
const E=s=>String(s==null?'':s).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const item=(l,extra)=>`<a class="bus-l" href="/onibus/linha?c=${encodeURIComponent(l.c)}"><span class="bus-n">${E(l.c)}</span>`+
 `<span>${E(l.nome)}</span><small>${extra||l.sentidos.map(s=>s.nome+' '+s.km.toFixed(1)+' km').join(' · ')}</small></a>`;
async function lista(url,alvo,titulo){const r=$(alvo);r.innerHTML='<p class="dica">procurando...</p>';
 try{const j=await (await fetch(url)).json();if(j.erro){r.innerHTML='<p class="am">'+E(j.erro)+'</p>';return}
  let h=titulo?'<p class="dica">'+E(titulo)+'</p>':'';
  if(j.paradas&&j.paradas.length)h+='<p class="dica" style="margin:8px 0 4px">Paradas mais perto: '+j.paradas.map(p=>`${E(p.nome)} (${p.m} m)`).join(' · ')+'</p>';
  h+=(j.linhas||[]).map(l=>item(l,l.m!=null?l.m+' m':'')).join('')||'<p class="k">Nenhuma linha.</p>';r.innerHTML=h}
 catch(e){r.innerHTML='<p class="am">Sem resposta do Mirim: '+E(e)+'</p>'}}
let tq=null;if($('q')){$('q').oninput=()=>{clearTimeout(tq);const q=$('q').value.trim();if(!q){$('res').innerHTML='';return}
 tq=setTimeout(()=>lista('/onibus/api/buscar?q='+encodeURIComponent(q),'res'),250)};
$('reg').onchange=()=>{const v=$('reg').value;if(!v)return;const [la,lo,n]=v.split('|');
 lista(`/onibus/api/perto?lat=${la}&lon=${lo}&r=800`,'res','Linhas que passam a ate 800 m de '+n)};
$('gps').onclick=()=>{if(!navigator.geolocation){alert('O navegador nao tem localizacao.');return}
 $('res').innerHTML='<p class="dica">pegando a localizacao do celular...</p>';
 navigator.geolocation.getCurrentPosition(p=>lista(`/onibus/api/perto?lat=${p.coords.latitude}&lon=${p.coords.longitude}&r=400`,'res',
  'Perto de voce (precisao '+Math.round(p.coords.accuracy)+' m)'),e=>{$('res').innerHTML='<p class="am">Sem localizacao: '+E(e.message)+
  ' (no celular, a localizacao so funciona em https ou localhost; use a busca por bairro).</p>'},{enableHighAccuracy:true,timeout:15000})}}
const bx=$('bx');if(bx)bx.onclick=async()=>{const st=$('bxst');bx.disabled=true;const t0=Date.now();
 const tk=setInterval(()=>{st.innerHTML=`${ESP}Baixando no Mirim: ${Math.round((Date.now()-t0)/1000)} s (leva alguns minutos; a tela do Mirim mostra o progresso)`},500);
 try{const j=await (await fetch('/onibus/baixar',{method:'POST'})).json();clearInterval(tk);
  if(j.erro){st.innerHTML='<span class="am">Nao baixou: '+E(j.erro)+'</span>';bx.disabled=false;return}
  location.href='/onibus?msg='+encodeURIComponent(`Pronto: ${j.linhas} linhas, ${j.paradas} paradas e ${j.horarios} horarios em ${j.segundos} s.`)}
 catch(e){clearInterval(tk);st.innerHTML='<span class="am">Sem resposta do Mirim: '+E(e)+'</span>';bx.disabled=false}};
</script>'''

JS_LINHA = r'''<script>
let it=0,par=[],vivo=[],selPar=-1;
const fmtH=m=>{m=((m%1440)+1440)%1440;return String(m/60|0).padStart(2,'0')+':'+String(m%60).padStart(2,'0')};
const DIAS=['seg','ter','qua','qui','sex','sab','dom'];
const diasTxt=d=>d==31?'seg a sex':d==127?'todos os dias':d==96?'sab e dom':DIAS.filter((_,i)=>d&(1<<i)).join(' ');
function desenhaLinha(g,v){const I=L.its[it];if(!I)return;g.lineCap='round';g.lineJoin='round';
 g.strokeStyle=COR.painel;g.lineWidth=8;g.beginPath();I.xy.forEach((p,k)=>{const [x,y]=v.tela(p[0],p[1]);k?g.lineTo(x,y):g.moveTo(x,y)});g.stroke();
 g.strokeStyle=COR.verde;g.lineWidth=4.5;g.stroke();
 const r=v.s>0.05?5:3;I.par.forEach((p,k)=>{const [x,y]=v.tela(p.x,p.y);g.fillStyle=k==selPar?COR.laranja:COR.branco;g.strokeStyle=COR.painel;g.lineWidth=2;
  g.beginPath();g.arc(x,y,k==selPar?8:r,0,7);g.fill();g.stroke()});
 const [ax,ay]=v.tela(...I.xy[0]);g.fillStyle=COR.verde;g.beginPath();g.arc(ax,ay,9,0,7);g.fill();g.fillStyle=COR.fundo;g.font='bold 11px ui-monospace,Menlo,monospace';g.textAlign='center';g.fillText('A',ax,ay+4);
 const [bx,by]=v.tela(...I.xy[I.xy.length-1]);g.fillStyle=COR.laranja;g.beginPath();g.arc(bx,by,9,0,7);g.fill();g.fillStyle=COR.fundo;g.fillText('B',bx,by+4);g.textAlign='left';
 vivo.forEach(b=>{const [x,y]=v.tela(...xy(b.lat,b.lon));g.fillStyle=COR.amarelo;g.strokeStyle=COR.painel;g.lineWidth=2;g.beginPath();g.roundRect(x-9,y-7,18,14,3);g.fill();g.stroke();
  g.fillStyle=COR.painel;g.fillRect(x-6,y-3,12,3);g.font='10px ui-monospace,Menlo,monospace';g.fillStyle=COR.amarelo;g.fillText(b.hora,x+11,y+4)})}
function mostra(){const I=L.its[it];document.querySelectorAll('#tabs button').forEach((b,k)=>b.classList.toggle('on',k==it));
 if(I.xy.length){const xs=I.xy.map(p=>p[0]),ys=I.xy.map(p=>p[1]);V.enquadra(Math.min(...xs),Math.min(...ys),Math.max(...xs),Math.max(...ys))}
 $('info').innerHTML=`${E(I.nome)} · ${I.km.toFixed(1)} km · ${I.par.length} paradas`;
 $('par').innerHTML=I.par.map((p,k)=>`<div onclick="vePar(${k})"><i>${(p.s/1000).toFixed(1)} km</i><span>${k+1}. ${E(p.nome)}</span></div>`).join('')||'<p class="k">Nenhuma parada perto do trajeto.</p>';
 horarios()}
function vePar(k){selPar=k;const p=L.its[it].par[k];V.cx=p.x;V.cy=p.y;V.s=Math.max(V.s,0.4);V.desenha();$('cv').scrollIntoView({behavior:'smooth',block:'center'})}
function horarios(){const I=L.its[it],hs=(L.hor[I.s]||[]),d=new Date(),dia=(d.getDay()+6)%7,agora=d.getHours()*60+d.getMinutes();
 let hoje=[],tempo=0;hs.forEach(g=>{if(g[0]&(1<<dia)){hoje=hoje.concat(g[2]);tempo=tempo||g[1]}});hoje=[...new Set(hoje)].sort((a,b)=>a-b);
 const prox=hoje.find(m=>m>=agora);
 $('prox').innerHTML=hoje.length?(prox!=null?`Proximo: <b class="vd">${fmtH(prox)}</b> (em ${prox-agora} min)`:'Acabaram os horarios de hoje.')+
  (tempo?` · viagem de ~${tempo} min`:'')+`<div class="hrs" style="margin-top:8px">${hoje.map(m=>`<span class="${m<agora?'p':m==prox?'n':''}">${fmtH(m)}</span>`).join('')}</div>`:
  '<span class="k">Sem horario hoje ('+DIAS[dia]+').</span>';
 $('todos').innerHTML=hs.map(g=>`<p style="margin:10px 0 4px"><b>${diasTxt(g[0])}</b> <span class="k">(${g[2].length} partidas${g[1]?', ~'+g[1]+' min':''})</span></p>`+
  `<div class="hrs">${g[2].map(m=>`<span>${fmtH(m)}</span>`).join('')}</div>`).join('')||'<p class="k">Sem horarios.</p>'}
async function aoVivo(){const st=$('vst');st.innerHTML=ESP+'perguntando a Semob';
 try{const j=await (await fetch('/onibus/api/aovivo?c='+encodeURIComponent(L.c))).json();if(j.erro){st.innerHTML='<span class="am">'+E(j.erro)+'</span>';return}
  vivo=j.onibus;V.desenha();const h=new Date().toTimeString().slice(0,8);
  st.innerHTML=(vivo.length?`<b class="am">AO VIVO</b> &middot; <b>${vivo.length}</b> onibus`:
   'Nenhum onibus desta linha mandou posicao nos ultimos 10 minutos')+` &middot; atualizado as ${h} &middot; proxima em <b id="vcd">30</b> s`}
 catch(e){st.innerHTML='<span class="am">Sem resposta: '+E(e)+'</span> &middot; tenta de novo em <b id="vcd">30</b> s'}
 prox=Date.now()+30000}
let tv=null,prox=0;$('vv').onclick=()=>{if(tv){clearInterval(tv);tv=null;vivo=[];V.desenha();$('vst').innerHTML='';$('vv').innerHTML='&#9670; onibus ao vivo';return}
 $('vv').innerHTML='&#9632; parar ao vivo';aoVivo();tv=setInterval(()=>{const f=Math.max(0,Math.round((prox-Date.now())/1000)),el=$('vcd');
  if(el)el.textContent=f;if(prox&&f<=0){prox=0;aoVivo()}},1000)};
L.its.forEach(I=>{I.xy=I.pts.map(p=>xy(p[0],p[1]));I.par.forEach(p=>{[p.x,p.y]=xy(p.lat,p.lon)})});
$('tabs').innerHTML=L.its.map((I,k)=>`<button type="button" onclick="it=${k};selPar=-1;mostra()">${E(I.nome)}</button>`).join('');
V=new Mapa($('cv'),desenhaLinha);$('zi').onclick=()=>V.zoom(1.5);$('zo').onclick=()=>V.zoom(1/1.5);mostra();
</script>'''


def registrar(web):
    app, pagina, esc, msg_html, redirect = web.app, web.pagina, web.esc, web.msg_html, web.redirect
    nav = list(web.NAV)
    if ('/onibus', 'Onibus') not in nav:
        hs = [h for h, _ in nav]
        nav.insert(hs.index('/tela') if '/tela' in hs else len(nav), ('/onibus', 'Onibus'))
        web.NAV = tuple(nav)
    if hasattr(web, 'TILES_EXTRA'):
        web.TILES_EXTRA.append(('/onibus', 'onibus', 'Onibus', 'linhas e horarios do DF'))

    def cartao(rot, val, cor=''):
        return '<div><small>%s</small><b class="%s">%s</b></div>' % (rot, cor, esc(str(val)))

    @app.route('/onibus')
    def onibus_inicio(req):
        import onibus_dados as D
        inf = D.info() if storage.mounted() else None
        corpo = CSS + msg_html(req.args.get('msg', ''))
        if inf:
            corpo += '<div class="bus-k">%s%s%s%s</div>' % (
                cartao('linhas', inf.get('linhas', 0), 'vd'), cartao('paradas', inf.get('paradas', 0)),
                cartao('horarios', inf.get('horarios', 0)), cartao('baixado em', inf.get('quando', '')[:10]))
            regs = ''.join('<option value="%.4f|%.4f|%s">%s</option>' % (la, lo, esc(n), esc(n))
                           for n, la, lo in sorted(D.REGIOES, key=lambda r: r[0]))
            corpo += ('<div class="card"><input id="q" placeholder="linha (0.111) ou nome (papuda, gama)" style="width:100%%" autocomplete="off">'
                      '<div class="row" style="margin-top:10px;gap:8px;flex-wrap:wrap"><select id="reg"><option value="">bairro ou regiao...</option>%s</select>'
                      '<button type="button" id="gps">&#9678; perto de mim</button></div><div id="res" style="margin-top:8px"></div></div>' % regs)
            from onibus import ler_fav
            favs = [l for l in (_base().linha(cd) for cd in ler_fav()) if l]
            if favs:
                corpo += '<h2>Favoritas</h2><div class="card">' + ''.join(
                    '<a class="bus-l" href="/onibus/linha?c=%s"><span class="bus-n">%s</span><span>%s</span></a>' % (
                        _q(l[0]), esc(l[0]), esc(l[1])) for l in favs) + '</div>'
        elif not storage.mounted():
            corpo += msg_html('Sem cartao SD: as linhas ficam em /sd/onibus.', True)
        else:
            corpo += ('<div class="card"><p style="margin-top:0">As linhas de onibus do DF ainda nao foram baixadas.</p>'
                      '<p class="dica">O Mirim baixa da Semob-DF (dados abertos) todas as linhas, paradas e horarios: cerca de '
                      '6 MB no cartao e uns 25 minutos. Depois tudo funciona sem internet.</p></div>')
        corpo += ('<div class="card"><b>%s as linhas</b><p class="dica" style="margin:4px 0 10px">O Mirim precisa estar numa rede '
                  '<b>com internet</b>. Leva alguns minutos; a pagina espera.</p><button class="p" id="bx">%s</button>'
                  '<div id="bxst" class="dica" style="margin-top:8px"></div></div>' % (
                      'Atualizar' if inf else 'Baixar', 'Atualizar agora' if inf else 'Baixar as linhas do DF'))
        corpo += '<p class="k">Dados: Semob-DF (dados abertos) &middot; mapa &copy; colaboradores do OpenStreetMap.</p>'
        return pagina('Onibus', corpo, '/onibus', JS_INICIO)

    @app.route('/onibus/baixar', methods=['POST'])
    def onibus_baixar(req):
        import sys
        sys.modules.pop('onibus_dados', None)        # usa sempre a versao gravada mais recente
        import onibus_dados as D, network, gc
        if not storage.mounted():
            return {'erro': 'sem cartao SD'}
        if not network.WLAN(network.STA_IF).isconnected():
            return {'erro': 'o Mirim esta no modo offline (rede propria), sem internet. Conecte-o na rede Wi-Fi da casa.'}
        web.log('Onibus: baixando linhas do DF')
        ult = [0]

        def aviso(t, f=None):
            n = time.ticks_ms()
            if time.ticks_diff(n, ult[0]) > 2000 or f == 1.0:
                ult[0] = n
                web.log('Onibus ' + t[:28])
        _B[0] = None
        gc.collect()
        try:
            inf = D.baixar(aviso)
        except MemoryError:
            return {'erro': 'sem memoria'}
        except Exception as e:
            web.log('Onibus erro: ' + str(e)[:24])
            return {'erro': str(e)[:160]}
        _B[0] = None
        return inf

    @app.route('/onibus/api/buscar')
    def onibus_buscar(req):
        try:
            return {'linhas': [_resumo(l) for l in _base().buscar(req.args.get('q', ''), 40)]}
        except OSError as e:
            return {'erro': str(e)}

    @app.route('/onibus/api/perto')
    def onibus_perto(req):
        import onibus_dados as D
        from onibus import nome_parada
        try:
            la, lo = float(req.args.get('lat')), float(req.args.get('lon'))
            r = max(50, min(2000, int(req.args.get('r', 500))))
        except (TypeError, ValueError):
            return {'erro': 'posicao invalida'}
        B = _base()
        x, y = D.xy(la, lo)
        ls = []
        for m, l, it in B.perto(x, y, r, 60):
            d = _resumo(l)
            d['m'] = int(m)
            ls.append(d)
        ps = [{'nome': nome_parada(B.parada_info(i)[1], 60, False), 'm': int(m)} for m, i in B.paradas_perto(x, y, min(r, 500), 4)]
        return {'linhas': ls, 'paradas': ps}

    @app.route('/onibus/api/linha')
    def onibus_api_linha(req):
        B = _base()
        l = B.linha(req.args.get('c', ''))
        if not l:
            return {'erro': 'linha nao encontrada'}
        return _linha_json(B, l)

    @app.route('/onibus/api/aovivo')
    def onibus_aovivo(req):
        import onibus_dados as D, network
        if not network.WLAN(network.STA_IF).isconnected():
            return {'erro': 'o Mirim esta sem internet (modo offline)'}
        try:
            bs, ref = D.ao_vivo(req.args.get('c', ''))
        except Exception as e:
            return {'erro': 'Semob nao respondeu: ' + str(e)[:80]}
        return {'onibus': [{'lat': b['lat'], 'lon': b['lon'], 'vel': b['vel'], 'hora': b['hora'], 'prefixo': b['prefixo']} for b in bs],
                'ref': ref}

    @app.route('/onibus/fav', methods=['POST'])
    def onibus_fav(req):
        from onibus import ler_fav, salvar_fav
        cd = (req.form or {}).get('c', '')
        favs = ler_fav()
        if cd in favs:
            favs.remove(cd)
        elif _base().linha(cd):
            favs.append(cd)
        salvar_fav(favs)
        return redirect('/onibus/linha?c=' + _q(cd))

    @app.route('/onibus/linha')
    def onibus_linha(req):
        B = _base()
        cd = req.args.get('c', '')
        l = B.linha(cd)
        if not l:
            return redirect('/onibus?msg=' + _q('Linha %s nao encontrada.' % cd))
        from onibus import ler_fav
        fav = cd in ler_fav()
        corpo = CSS + '<p class="crumb"><a href="/onibus">Onibus</a> / <b>linha %s</b></p>' % esc(cd)
        corpo += ('<div class="card" style="display:flex;gap:12px;align-items:center;flex-wrap:wrap"><span class="bus-n" style="font-size:20px">%s</span>'
                  '<div style="flex:1;min-width:200px"><b>%s</b><div class="dica">R$ %.2f &middot; %s</div></div>'
                  '<form method="post" action="/onibus/fav" style="margin:0"><input type="hidden" name="c" value="%s">'
                  '<button class="s">%s</button></form></div>' % (
                      esc(cd), esc(l[1]), l[2], esc(l[3]), esc(cd), '&#9733; favorita' if fav else '&#9734; favoritar'))
        corpo += ('<div class="card"><div class="row" style="justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap">'
                  '<div class="tabs" id="tabs"></div><button type="button" id="vv">&#9670; onibus ao vivo</button></div>'
                  '<p id="info" class="dica" style="margin:8px 0"></p><div class="mapa-wrap"><canvas id="cv"></canvas>'
                  '<div class="zoom"><button id="zi">+</button><button id="zo">&minus;</button></div></div>'
                  '<p id="vst" class="dica" style="margin:6px 0 0"></p></div>'
                  '<h2>Proximos horarios (hoje)</h2><div class="card" id="prox"></div>'
                  '<h2>Paradas</h2><div class="card par" id="par"></div>'
                  '<details class="card"><summary>Todos os horarios</summary><div id="todos"></div></details>'
                  '<p class="k">No Mirim: Onibus &rarr; Buscar linha &rarr; %s &rarr; <b>Acompanhar a viagem</b> para o GPS avisar a hora de descer. '
                  'Dados: Semob-DF &middot; mapa &copy; OpenStreetMap.</p>' % esc(cd))
        dados = '<script>const L=%s;</script>' % json.dumps(_linha_json(B, l))
        return pagina('Linha ' + cd, corpo, '/onibus', JS_MAPA + dados + JS_LINHA)


def _linha_json(B, l):
    import onibus_dados as D
    from onibus import nome_parada
    its = []
    for it in l[4]:
        pts = [D.latlon(x, y) for x, y in B.tracado(it)]
        par = []
        for s, i in B.paradas_da(it):
            la, lo = D.latlon(*B.parada_xy(i))
            inf = B.parada_info(i)
            par.append({'s': int(s), 'lat': round(la, 6), 'lon': round(lo, 6), 'cod': inf[0], 'nome': nome_parada(inf[1], 80, False)})
        its.append({'s': it[0], 'nome': D.NOME_SENTIDO.get(it[0], it[0]), 'km': it[3],
                    'pts': [[round(a, 6), round(b, 6)] for a, b in pts], 'par': par})
    return {'c': l[0], 'nome': l[1], 'tarifa': l[2], 'faixa': l[3], 'its': its, 'hor': B.horarios(l[0])}


def _q(s):
    import mapas
    return mapas._url(s)
