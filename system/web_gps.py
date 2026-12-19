# web_gps.py — aba "GPS" do app Web: mapas, rotas, passeios e configuracao do modulo
#
# Carregado pelo web.py (extensoes(): todo web_*.py da flash com registrar(web)).
# Paginas:  /gps              mapas, rotas e passeios do cartao; baixar mapa novo (o Mirim baixa do OpenStreetMap)
#           /gps/mapa?m=      o mapa no navegador: clique para marcar partida, paradas e chegada; calcula a rota
#                             (no Mirim, sobre o grafo <mapa>.gra), mostra as curvas e salva <nome>_rota.json
#           /gps/config       comunicacao do modulo (Automatico, I2C ou UART), baud, pino, zoom, gravar passeios
#           /gps/passeio?p=   um passeio gravado: trajeto no mapa, velocidade, tempos por trecho da rota, GPX
#           /gps/voltas?r=    as voltas numa rota: tempo de cada uma, recorde, velocidade por trecho, mapa pintado
#           /gps/gpx?p= ?r= ?w=1  GPX do passeio, da rota ou dos pontos marcados (Strava, Komoot, OsmAnd...)
# Pontos marcados com a tecla D na navegacao (/sd/gps/pontos.json): lista, apagar, GPX e partida/chegada de rotas.
#           /api/gps          estado em JSON
# Dados dos mapas (c) colaboradores do OpenStreetMap, licenca ODbL.

import os, json, time
import storage

PASSEIOS = '/gps/passeios'
RAIOS = (1, 2, 3, 4)
_grafo = [None, None]            # (nome do mapa, mapas.Grafo) em cache
_ultima = [None, None]           # (chave do pedido, rota calculada) para salvar sem calcular de novo


def _pasta():
    return storage.MOUNT + '/mapas'


def _cfg():
    import gps
    return gps.ler_cfg()


def _passeios():
    """[(nome, resumo)] do mais novo para o mais velho."""
    p = storage.MOUNT + PASSEIOS
    try:
        fs = sorted([f[:-4] for f in os.listdir(p) if f.endswith('.csv')], reverse=True)
    except OSError:
        return []
    out = []
    for n in fs:
        r = {}
        try:
            with open(p + '/' + n + '.json') as f:
                r = json.load(f)
        except (OSError, ValueError):
            pass
        out.append((n, r))
    return out


def _nome_passeio(n):
    return len(n) == 15 and n[8] == '_' and (n[:8] + n[9:]).isdigit()


def _quando(n):
    return '%s/%s/%s %s:%s' % (n[6:8], n[4:6], n[:4], n[9:11], n[11:13])


def _dur(s):
    s = int(s + 0.5)
    return '%d:%02d:%02d' % (s // 3600, s // 60 % 60, s % 60) if s >= 3600 else '%d:%02d' % (s // 60, s % 60)


def _voltas_resumo(pss):
    """{rota: (passeios nela, melhor tempo completo ou None)} a partir dos resumos ja lidos."""
    out = {}
    for _, r in pss:
        rt = r.get('rota')
        if not rt:
            continue
        q, rec = out.get(rt, (0, None))
        dp = r.get('desempenho') or {}
        if dp.get('completo') and (rec is None or dp['tempo_s'] < rec):
            rec = dp['tempo_s']
        out[rt] = (q + 1, rec)
    return out


def _nome_ok(n):
    return 0 < len(n) <= 40 and all(c.isalpha() or c.isdigit() or c in '-_' for c in n)


def _apagar(*arqs):
    for a in arqs:
        try:
            os.remove(a)
        except OSError:
            pass


def _grafo_de(mapa):
    import mapas
    if _grafo[0] != mapa:
        _grafo[0] = _grafo[1] = None
        import gc
        gc.collect()
        _grafo[1] = mapas.Grafo(_pasta() + '/' + mapa + '.gra')
        _grafo[0] = mapa
    return _grafo[1]


def _calcular(d):
    """d = {'mapa', 'pontos': [[lat, lon], ...], 'perfil'} -> rota (dict)."""
    import mapas
    mapa = d.get('mapa', '')
    if not mapas.nome_valido(mapa):
        raise ValueError('mapa invalido')
    pts = [(float(a), float(b)) for a, b in d.get('pontos', [])][:12]
    perfil = d.get('perfil', 'bike')
    if perfil not in mapas.PERFIS:
        perfil = 'bike'
    chave = json.dumps([mapa, pts, perfil])
    if _ultima[0] == chave:
        return _ultima[1]
    try:
        g = _grafo_de(mapa)
    except OSError:
        raise ValueError('este mapa nao tem o grafo de rotas (%s.gra): baixe o mapa de novo' % mapa)
    r = g.rota(pts, perfil, mapa)
    _ultima[0], _ultima[1] = chave, r
    return r


def _gpx(nome, pontos, tipo='trk', tempos=None):
    out = ['<?xml version="1.0" encoding="UTF-8"?>\n<gpx version="1.1" creator="Mirim" xmlns="http://www.topografix.com/GPX/1/1">\n'
           '<metadata><name>%s</name><desc>Dados do mapa (c) colaboradores do OpenStreetMap</desc></metadata>\n' % nome]
    if tipo == 'wpt':
        for p in pontos:
            out.append('<wpt lat="%.6f" lon="%.6f"><name>%s</name>%s</wpt>\n' % (
                p['lat'], p['lon'], _xml(p.get('nome', '')), ('<desc>%s</desc>' % _xml(p['quando'])) if p.get('quando') else ''))
    elif tipo == 'rte':
        out.append('<rte><name>%s</name>\n' % nome)
        for la, lo in pontos:
            out.append('<rtept lat="%.6f" lon="%.6f"/>\n' % (la, lo))
        out.append('</rte>\n')
    else:
        out.append('<trk><name>%s</name><trkseg>\n' % nome)
        for i, p in enumerate(pontos):
            t = ('<time>%s</time>' % tempos[i]) if tempos else ''
            ele = ('<ele>%s</ele>' % p[2]) if len(p) > 2 else ''
            out.append('<trkpt lat="%.6f" lon="%.6f">%s%s</trkpt>\n' % (p[0], p[1], ele, t))
        out.append('</trkseg></trk>\n')
    out.append('</gpx>\n')
    return ''.join(out)


CSS = r'''<style>
.g-k{display:grid;grid-template-columns:repeat(auto-fill,minmax(150px,1fr));gap:10px;margin-bottom:12px}
.g-k div{background:var(--painel);border:1px solid var(--linha);padding:12px}
.g-k small{display:block;color:var(--dim);text-transform:uppercase;letter-spacing:1px;font-size:11px}
.g-k b{display:block;font:700 22px/1.2 var(--mono);margin-top:2px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.g-k span{font-size:12px;color:var(--dim)}
.am{color:var(--laranja)}.vd{color:var(--verde)}.az{color:var(--azul)}
.ativo{font-size:11px;padding:2px 7px;border:1px solid var(--verde);color:var(--verde);margin-left:6px}
.tbl{overflow-x:auto}.tbl table{white-space:nowrap}
#cv{width:100%;display:block;background:var(--painel);touch-action:none;cursor:crosshair}
.mapa-wrap{position:relative}.zoom{position:absolute;right:8px;top:8px;display:flex;flex-direction:column;gap:6px}
.zoom button{width:38px;height:38px;padding:0;font-size:20px;background:var(--painel)}
.modos{display:inline-flex;border:1px solid var(--linha);overflow:hidden}.modos button{border:0;background:transparent}
.modos button.on{box-shadow:inset 0 -2px var(--verde);background:var(--sel);color:var(--verde)}
.lista-c{max-height:260px;overflow:auto;font-size:14px}.lista-c div{padding:5px 4px;border-bottom:1px solid var(--linha);cursor:pointer}
.lista-c div:hover{background:var(--sel)}.seta{display:inline-block;width:22px;text-align:center}
#st{min-height:1.4em}.dica{font-size:13px;color:var(--dim)}
.prog{height:8px;background:var(--grade);overflow:hidden;margin-top:8px}.prog i{display:block;height:100%;width:30%;background:var(--verde);animation:vai 1.4s infinite ease-in-out}
@keyframes vai{0%{margin-left:-30%}100%{margin-left:100%}}
</style>'''

# desenho do .map no navegador: leitura do MIRIMAP1, projecao, arrastar, zoom com roda e pinca
JS_MAPA = r'''<script>
const GM={cores:[COR.txt,COR.dim,COR.cinza,COR.azul],larg:[3,2.2,1.2,1.6]};
function lerMapa(buf){const d=new DataView(buf),mg=new TextDecoder().decode(new Uint8Array(buf,0,8));
 if(mg!='MIRIMAP1')throw 'arquivo de mapa invalido';
 const lat0=d.getFloat64(8,true),lon0=d.getFloat64(16,true),n=d.getUint16(24,true);let o=26;const vias=[];
 let x0=1e9,y0=1e9,x1=-1e9,y1=-1e9;
 for(let i=0;i<n;i++){const t=d.getUint8(o),ln=d.getUint8(o+1),np=d.getUint16(o+2,true);
  const bb=[d.getInt16(o+4,true),d.getInt16(o+6,true),d.getInt16(o+8,true),d.getInt16(o+10,true)];o+=12;
  const nome=new TextDecoder().decode(new Uint8Array(buf,o,ln));o+=ln;const p=new Int16Array(np*2);
  for(let k=0;k<np*2;k++){p[k]=d.getInt16(o,true);o+=2}
  vias.push({t,nome,p,bb});x0=Math.min(x0,bb[0]);y0=Math.min(y0,bb[1]);x1=Math.max(x1,bb[2]);y1=Math.max(y1,bb[3])}
 vias.sort((a,b)=>({2:0,3:1,1:2,0:3}[a.t]-{2:0,3:1,1:2,0:3}[b.t]));
 return {lat0,lon0,kx:111320*Math.cos(lat0*Math.PI/180),ky:110540,vias,caixa:[x0,y0,x1,y1]}}
function projXY(m,la,lo){return [(lo-m.lon0)*m.kx,(la-m.lat0)*m.ky]}
function projLL(m,x,y){return [m.lat0+y/m.ky,m.lon0+x/m.kx]}
class Visor{
 constructor(cv,m,desenhaExtra,clique){this.cv=cv;this.m=m;this.extra=desenhaExtra;this.clique=clique;this.cx=0;this.cy=0;this.s=0.2;
  this.ptr=new Map();this.ajusta();this.liga();addEventListener('resize',()=>this.ajusta())}
 ajusta(){const r=this.cv.getBoundingClientRect(),dp=devicePixelRatio||1;this.W=r.width;this.H=Math.max(300,Math.min(innerHeight*0.68,r.width*0.85));
  this.cv.style.height=this.H+'px';this.cv.width=this.W*dp;this.cv.height=this.H*dp;this.g=this.cv.getContext('2d');this.g.setTransform(dp,0,0,dp,0,0);this.desenha()}
 enquadra(cx){const [x0,y0,x1,y1]=cx;this.cx=(x0+x1)/2;this.cy=(y0+y1)/2;this.s=Math.min(this.W/Math.max(50,x1-x0),this.H/Math.max(50,y1-y0))*0.92;this.desenha()}
 tela(x,y){return [this.W/2+(x-this.cx)*this.s,this.H/2-(y-this.cy)*this.s]}
 mundo(px,py){return [this.cx+(px-this.W/2)/this.s,this.cy-(py-this.H/2)/this.s]}
 zoom(f,px,py){px=px??this.W/2;py=py??this.H/2;const [mx,my]=this.mundo(px,py);this.s=Math.max(0.01,Math.min(12,this.s*f));
  const [nx,ny]=this.mundo(px,py);this.cx+=mx-nx;this.cy+=my-ny;this.desenha()}
 desenha(){const g=this.g;if(!g)return;g.fillStyle=COR.painel;g.fillRect(0,0,this.W,this.H);
  const m=this.m;if(m){const [ax,ay]=this.mundo(0,this.H),[bx,by]=this.mundo(this.W,0);g.lineCap='round';g.lineJoin='round';
   for(const v of m.vias){if(v.bb[2]<ax||v.bb[0]>bx||v.bb[3]<ay||v.bb[1]>by)continue;g.strokeStyle=GM.cores[v.t];
    g.lineWidth=Math.max(0.6,Math.min(GM.larg[v.t]*Math.sqrt(this.s*4),GM.larg[v.t]*3));g.beginPath();
    for(let k=0;k<v.p.length;k+=2){const [x,y]=this.tela(v.p[k],v.p[k+1]);k?g.lineTo(x,y):g.moveTo(x,y)}g.stroke()}
   if(this.s>0.9){g.fillStyle=COR.txt;g.font='11px ui-monospace,Menlo,monospace';const vistos=new Set();
    for(const v of m.vias){if(!v.nome||v.t>2||vistos.has(v.nome)||v.p.length<4)continue;const h=v.p.length/2|0,i=(h-(h%2))|0;
     const [x,y]=this.tela(v.p[i],v.p[i+1]);if(x<0||y<0||x>this.W||y>this.H)continue;vistos.add(v.nome);g.fillText(v.nome,x+3,y-3)}}}
  if(this.extra)this.extra(g,this);
  const L=[25,50,100,200,500,1000,2000,5000].find(v=>v*this.s>=60)||5000,lw=L*this.s;g.strokeStyle=COR.dim;g.lineWidth=1.5;
  g.beginPath();g.moveTo(10,this.H-12);g.lineTo(10+lw,this.H-12);g.stroke();g.fillStyle=COR.dim;g.font='11px ui-monospace,Menlo,monospace';
  g.fillText(L>=1000?(L/1000)+' km':L+' m',12,this.H-17);g.fillText('(c) OpenStreetMap',this.W-126,this.H-6)}
 liga(){const c=this.cv;let ini=null,mov=0,dist0=0,s0=0;
  c.addEventListener('wheel',e=>{e.preventDefault();const r=c.getBoundingClientRect();this.zoom(e.deltaY<0?1.25:0.8,e.clientX-r.left,e.clientY-r.top)},{passive:false});
  c.addEventListener('pointerdown',e=>{c.setPointerCapture(e.pointerId);this.ptr.set(e.pointerId,[e.clientX,e.clientY]);mov=0;ini=[e.clientX,e.clientY,this.cx,this.cy];
   if(this.ptr.size==2){const [a,b]=[...this.ptr.values()];dist0=Math.hypot(a[0]-b[0],a[1]-b[1]);s0=this.s}});
  c.addEventListener('pointermove',e=>{if(!this.ptr.has(e.pointerId))return;this.ptr.set(e.pointerId,[e.clientX,e.clientY]);
   if(this.ptr.size==2){const [a,b]=[...this.ptr.values()],d=Math.hypot(a[0]-b[0],a[1]-b[1]);if(dist0){const r=c.getBoundingClientRect();
     const f=s0*d/dist0/this.s;this.zoom(f,(a[0]+b[0])/2-r.left,(a[1]+b[1])/2-r.top)}mov=99;return}
   if(!ini)return;const dx=e.clientX-ini[0],dy=e.clientY-ini[1];mov=Math.max(mov,Math.hypot(dx,dy));
   if(mov>5){this.cx=ini[2]-dx/this.s;this.cy=ini[3]+dy/this.s;this.desenha()}});
  const fim=e=>{const era=this.ptr.size;this.ptr.delete(e.pointerId);if(this.ptr.size)return;
   if(era==1&&mov<=5&&this.clique&&e.type=='pointerup'){const r=c.getBoundingClientRect();const [x,y]=this.mundo(e.clientX-r.left,e.clientY-r.top);this.clique(x,y)}ini=null;dist0=0};
  c.addEventListener('pointerup',fim);c.addEventListener('pointercancel',fim)}}
function linha(g,v,xs,cor,larg){g.strokeStyle=cor;g.lineWidth=larg;g.lineCap='round';g.lineJoin='round';g.beginPath();
 xs.forEach((p,i)=>{const [x,y]=v.tela(p[0],p[1]);i?g.lineTo(x,y):g.moveTo(x,y)});g.stroke()}
function pino(g,v,p,cor,txt){const [x,y]=v.tela(p[0],p[1]);g.fillStyle=cor;g.beginPath();g.arc(x,y,9,0,7);g.fill();
 g.strokeStyle=COR.painel;g.lineWidth=2;g.stroke();g.fillStyle=COR.fundo;g.font='bold 11px ui-monospace,Menlo,monospace';g.textAlign='center';g.fillText(txt,x,y+4);g.textAlign='left'}
const E=s=>String(s==null?'':s).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const fmtKm=m=>m>=1000?(m/1000).toFixed(2)+' km':Math.round(m)+' m';
</script>'''

JS_VENTO = r'''<script>(async()=>{const d=document.getElementById('vento');const P=['N','NE','L','SE','S','SO','O','NO'];
try{const j=await (await fetch(`https://api.open-meteo.com/v1/forecast?latitude=${d.dataset.lat}&longitude=${d.dataset.lon}`+
 '&current=wind_speed_10m,wind_direction_10m,wind_gusts_10m,temperature_2m&minutely_15=precipitation&forecast_minutely_15=8'+
 '&hourly=precipitation_probability&forecast_hours=3&timezone=UTC')).json();const c=j.current;
 const m=(j.minutely_15&&j.minutely_15.precipitation||[]).findIndex(x=>x>=0.2);const pr=Math.max(0,...(j.hourly.precipitation_probability||[0]));
 d.innerHTML=`<div class="row" style="gap:18px"><span style="font-size:34px;display:inline-block;transform:rotate(${c.wind_direction_10m+180}deg)">&#8593;</span>
 <div><b style="font-size:20px">${Math.round(c.wind_speed_10m)} km/h</b> <span class="k">vindo de ${P[Math.round(c.wind_direction_10m/45)%8]} (${c.wind_direction_10m}&deg;) &middot; rajadas ${Math.round(c.wind_gusts_10m)} km/h &middot; ${c.temperature_2m}&deg;C</span><br>
 <span class="${m>=0||pr>=60?'am':'vd'}">${m>=0?`chuva em ~${m*15} min`:pr>=60?`chance de chuva de ${pr}% nas proximas 3 h`:'sem chuva nas proximas 2 h'}</span></div></div>`}
catch(e){d.innerHTML='<span class="k">sem internet neste aparelho para consultar o vento.</span>'}})();</script>'''

JS_PLANO = r'''<script>
const $=id=>document.getElementById(id);let M=null,V=null,P=[],R=null,modo='partida',perfil=PERFIL0,timer=null,seq=0;
const SETA={'direita':'&#8618;','esquerda':'&#8617;','leve direita':'&#8599;','leve esquerda':'&#8598;','retorno':'&#8630;'};
function aviso(t,cor){$('st').innerHTML=t?`<span class="${cor||'k'}">${t}</span>`:''}
function desenhaRota(g,v){if(R){const xs=R.pontos.map(p=>projXY(M,p[0],p[1]));linha(g,v,xs,COR.fundo,8);linha(g,v,xs,COR.verde,4.5);
  R.curvas.forEach((c,i)=>{const p=R.pontos[c.i];const [x,y]=v.tela(...projXY(M,p[0],p[1]));g.fillStyle=COR.laranja;g.beginPath();g.arc(x,y,4,0,7);g.fill()})}
 PONTOS.forEach(p=>{const [x,y]=v.tela(...projXY(M,p[1],p[2]));if(x<-20||y<-20||x>v.W+20||y>v.H+20)return;
  g.fillStyle=COR.laranja;g.beginPath();g.moveTo(x,y-7);g.lineTo(x+6,y);g.lineTo(x,y+7);g.lineTo(x-6,y);g.fill();
  g.fillStyle=COR.laranja;g.font='12px ui-monospace,Menlo,monospace';g.fillText(p[0],x+9,y+4)});
 P.forEach((p,i)=>{const xy=projXY(M,p[0],p[1]);pino(g,v,xy,i==0?COR.verde:(i==P.length-1&&P.length>1?COR.laranja:COR.azul),i==0?'A':(i==P.length-1&&P.length>1?'B':String(i)))})}
function botoes(){document.querySelectorAll('#modos button').forEach(b=>b.classList.toggle('on',b.dataset.m==modo))}
function clique(x,y){const ll=projLL(M,x,y);
 if(modo=='partida'){if(P.length)P[0]=ll;else P.push(ll);modo=P.length>1?'parada':'chegada'}
 else if(modo=='chegada'){if(P.length<2)P.push(ll);else P[P.length-1]=ll;modo='parada'}
 else{if(P.length<2)P.push(ll);else P.splice(P.length-1,0,ll)}
 botoes();V.desenha();agenda()}
function agenda(){clearTimeout(timer);if(P.length<2){R=null;info();V.desenha();return}timer=setTimeout(calcular,250)}
async function calcular(){const meu=++seq;aviso(ESP+'calculando a rota no Mirim','am');
 try{const r=await fetch('/gps/rota/calcular',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({mapa:MAPA,pontos:P,perfil})});
  const j=await r.json();if(meu!=seq)return;if(j.erro){R=null;aviso(E(j.erro),'am')}else{R=j;aviso('');altitudes();ventoAgora().then(()=>info())}}
 catch(e){if(meu==seq)aviso('sem resposta do Mirim: '+e,'am')}info();V.desenha()}
let VENTO=null;
async function ventoAgora(){if(VENTO!==null)return VENTO;try{const c=projLL(M,(M.caixa[0]+M.caixa[2])/2,(M.caixa[1]+M.caixa[3])/2);
 const j=await (await fetch(`https://api.open-meteo.com/v1/forecast?latitude=${c[0].toFixed(4)}&longitude=${c[1].toFixed(4)}&current=wind_speed_10m,wind_direction_10m,wind_gusts_10m&timezone=UTC`)).json();
 VENTO={v:j.current.wind_speed_10m,dir:j.current.wind_direction_10m,raj:j.current.wind_gusts_10m}}catch(e){VENTO=false}return VENTO}
function amostra(p,n){const acc=[0];for(let i=1;i<p.length;i++){const dy=(p[i][0]-p[i-1][0])*110540,dx=(p[i][1]-p[i-1][1])*111320*Math.cos(p[i][0]*Math.PI/180);acc.push(acc[i-1]+Math.hypot(dx,dy))}
 const T=acc[acc.length-1]||1,d=[],ll=[];let k=0;for(let j=0;j<n;j++){const s=T*j/(n-1);while(k<p.length-2&&acc[k+1]<s)k++;const f=(s-acc[k])/((acc[k+1]-acc[k])||1);
  d.push(Math.round(s));ll.push([p[k][0]+(p[k+1][0]-p[k][0])*f,p[k][1]+(p[k+1][1]-p[k][1])*f])}return {d,ll}}
async function altitudes(){const r=R;if(!r||r.alt)return;const a=amostra(r.pontos,80);
 try{const j=await (await fetch('https://api.open-meteo.com/v1/elevation?latitude='+a.ll.map(p=>p[0].toFixed(5)).join(',')+'&longitude='+a.ll.map(p=>p[1].toFixed(5)).join(','))).json();
  if(R!==r||!j.elevation)return;r.alt=j.elevation;r.alt_d=a.d}catch(e){return}info()}
function subidas(d,z){let s=0,de=0,r=0;for(let i=1;i<z.length;i++){const dz=z[i]-z[i-1];if(dz>0)s+=dz;else de-=dz;const dd=d[i]-d[i-1];if(dd>=40)r=Math.max(r,dz/dd*100)}return {s:Math.round(s),de:Math.round(de),r}}
function ventoRota(){if(!VENTO||!R)return null;let c=0,f=0,t=0;const p=R.pontos.map(q=>projXY(M,q[0],q[1]));
 for(let i=1;i<p.length;i++){const dx=p[i][0]-p[i-1][0],dy=p[i][1]-p[i-1][1],L=Math.hypot(dx,dy);if(!L)continue;const b=Math.atan2(dx,dy);
  const k=Math.cos(VENTO.dir*Math.PI/180-b);t+=L;if(k>0.35)c+=L;else if(k<-0.35)f+=L}return t?{c:c/t,f:f/t}:null}
function desenhaPerfil(){const cv=$('cvperfil'),box=$('cperfil');if(!R||!R.alt){box.style.display='none';return}box.style.display='';
 const w=cv.clientWidth,h=120,dpr=devicePixelRatio||1;cv.width=w*dpr;cv.height=h*dpr;const g=cv.getContext('2d');g.scale(dpr,dpr);g.clearRect(0,0,w,h);
 const z=R.alt,d=R.alt_d,T=d[d.length-1]||1,lo=Math.min(...z),hi=Math.max(...z),rg=Math.max(hi-lo,15),X=v=>34+v/T*(w-40),Y=v=>h-16-(v-lo)/rg*(h-30);
 g.fillStyle=COR.linha;g.beginPath();g.moveTo(X(0),h-16);z.forEach((v,i)=>g.lineTo(X(d[i]),Y(v)));g.lineTo(X(T),h-16);g.fill();
 for(let i=1;i<z.length;i++){const dd=d[i]-d[i-1],r=dd?(z[i]-z[i-1])/dd*100:0;g.strokeStyle=r>6?COR.vermelho:r>3?COR.laranja:COR.verde;g.lineWidth=2.5;
  g.beginPath();g.moveTo(X(d[i-1]),Y(z[i-1]));g.lineTo(X(d[i]),Y(z[i]));g.stroke()}
 g.fillStyle=COR.dim;g.font='11px ui-monospace,Menlo,monospace';g.fillText(Math.round(hi)+' m',2,Y(hi)+4);g.fillText(Math.round(lo)+' m',2,Y(lo)+4);
 g.fillText('0',X(0),h-3);g.fillText(fmtKm(T),X(T)-30,h-3);
 const sb=subidas(d,z);$('tperfil').textContent=`sobe ${sb.s} m, desce ${sb.de} m, rampa maxima ${sb.r.toFixed(1)}% (verde ate 3%, laranja ate 6%, vermelho acima)`}
function info(){const ok=!!R;$('salvar').disabled=!ok;
 if(!R){$('res').innerHTML='<div><small>distancia</small><b>-</b></div>';$('curvas').innerHTML='<div class="k">Marque a partida e a chegada no mapa.</div>';return}
 const min=R.metros/1000/18*60;
 $('res').innerHTML=`<div><small>distancia</small><b class="vd">${fmtKm(R.metros)}</b></div><div><small>tempo a 18 km/h</small><b>${Math.round(min)} min</b></div>
  <div><small>curvas</small><b class="am">${R.curvas.length}</b></div><div><small>paradas</small><b>${Math.max(0,P.length-2)}</b></div>`+
  (R.alt?(sb=>`<div><small>subida</small><b class="${sb.s>60?'am':'vd'}">+${sb.s} m</b><span>desce ${sb.de} m</span></div>`)(subidas(R.alt_d,R.alt)):'')+
  (vr=>vr?`<div><small>vento agora</small><b class="${vr.c>0.5&&VENTO.v>=8?'am':'vd'}">${Math.round(VENTO.v)} km/h</b><span>contra em ${Math.round(vr.c*100)}%, a favor em ${Math.round(vr.f*100)}%</span></div>`:'')(ventoRota());
 desenhaPerfil();
 let h=`<div data-k="0"><span class="seta">A</span> saida ${E(R.ruas[0]||'')}</div>`;
 R.curvas.forEach((c,i)=>{h+=`<div data-k="${c.i}"><span class="seta">${SETA[c.dir]||'&#8593;'}</span> <b>${c.km.toFixed(2)} km</b> ${E(c.dir)} ${c.rua?'&middot; '+E(c.rua):''}</div>`});
 h+=`<div data-k="${R.pontos.length-1}"><span class="seta">B</span> chegada em ${fmtKm(R.metros)}</div>`;$('curvas').innerHTML=h;
 document.querySelectorAll('#curvas div').forEach(d=>d.onclick=()=>{const p=R.pontos[+d.dataset.k];[V.cx,V.cy]=projXY(M,p[0],p[1]);if(V.s<1.5)V.s=1.5;V.desenha()})}
async function salvar(){const nome=$('nome').value.trim();if(!/^[A-Za-z0-9_-]{1,24}$/.test(nome)){aviso('Nome: letras sem acento, numeros, - e _ (ate 24).','am');return}
 aviso('salvando...','am');try{const r=await fetch('/gps/rota/salvar',{method:'POST',headers:{'Content-Type':'application/json'},
  body:JSON.stringify({mapa:MAPA,pontos:P,perfil,nome,ativar:$('ativar').checked,alt:R&&R.alt,alt_d:R&&R.alt_d})});const j=await r.json();
  aviso(j.erro?E(j.erro):`Rota <b>${E(nome)}</b> salva${j.mirim_abre?' e enviada: ela abre agora na tela do Mirim':$('ativar').checked?' e escolhida no Mirim':''}. <a href="/gps">voltar</a> &middot; <a href="/gps/gpx?r=${encodeURIComponent(nome)}">GPX</a>`,j.erro?'am':'vd')}
 catch(e){aviso('falhou: '+e,'am')}}
async function abrir(nome){if(!nome)return;try{const j=await (await fetch('/baixar?f='+encodeURIComponent(PASTA+'/'+nome+'_rota.json'))).json();
  P=(j.paradas&&j.paradas.length>1)?j.paradas:[j.pontos[0],j.pontos[j.pontos.length-1]];perfil=j.perfil||'bike';$('perfil').value=perfil;
  R=j.curvas&&j.curvas[0]&&j.curvas[0].km!=null?j:null;$('nome').value=nome;modo='parada';botoes();
  if(!R)agenda();else{info();aviso('');altitudes();ventoAgora().then(()=>info())}const xs=j.pontos.map(p=>projXY(M,p[0],p[1]));
  V.enquadra([Math.min(...xs.map(p=>p[0])),Math.min(...xs.map(p=>p[1])),Math.max(...xs.map(p=>p[0])),Math.max(...xs.map(p=>p[1]))])}
 catch(e){aviso('nao abri a rota: '+e,'am')}}
(async()=>{aviso(ESP+'carregando o mapa','am');
 try{M=lerMapa(await (await fetch('/baixar?f='+encodeURIComponent(PASTA+'/'+MAPA+'.map'))).arrayBuffer())}catch(e){aviso('nao li o mapa: '+e,'am');return}
 V=new Visor($('cv'),M,desenhaRota,clique);V.enquadra(M.caixa);aviso(TEM_GRAFO?'':'Este mapa nao tem o grafo de rotas: baixe-o de novo pelo Mirim ou pela pagina GPS.','am');
 $('zi').onclick=()=>V.zoom(1.5);$('zo').onclick=()=>V.zoom(1/1.5);$('zf').onclick=()=>V.enquadra(M.caixa);
 document.querySelectorAll('#modos button').forEach(b=>b.onclick=()=>{modo=b.dataset.m;botoes()});botoes();
 $('perfil').onchange=()=>{perfil=$('perfil').value;agenda()};
 $('inv').onclick=()=>{P.reverse();agenda();V.desenha()};$('desf').onclick=()=>{if(P.length>2)P.splice(P.length-2,1);else P.pop();modo=P.length?(P.length>1?'parada':'chegada'):'partida';botoes();agenda();V.desenha()};
 $('limpa').onclick=()=>{P=[];R=null;modo='partida';botoes();info();V.desenha();aviso('')};$('salvar').onclick=salvar;
 $('abrir').onchange=()=>abrir($('abrir').value);
 const pm=$('pmarc');PONTOS.forEach((p,i)=>{const o=document.createElement('option');o.value=i;o.textContent=p[0];pm.appendChild(o)});
 if(!PONTOS.length)pm.style.display='none';
 pm.onchange=()=>{if(pm.value==='')return;const p=PONTOS[+pm.value];pm.value='';clique(...projXY(M,p[1],p[2]))};
 if(ULT){$('eu').style.display='';$('eu').onclick=()=>{modo='partida';clique(...projXY(M,ULT[0],ULT[1]))}}
 $('bbtn').onclick=buscar;$('busca').onkeydown=e=>{if(e.key=='Enter')buscar()};
 info();if(ABRIR)abrir(ABRIR)})();
async function buscar(){const q=$('busca').value.trim(),b=$('bres');if(!q)return;b.innerHTML='<div class="k">'+ESP+'buscando</div>';
 const IC={ponto:'&#9670;',rua:'&#9776;',web:'@'};let lista=[];
 const loc=fetch('/gps/buscar?m='+encodeURIComponent(MAPA)+'&q='+encodeURIComponent(q)).then(r=>r.json()).then(j=>j.res||[]).catch(()=>[]);
 const a=projLL(M,M.caixa[0],M.caixa[1]),z=projLL(M,M.caixa[2],M.caixa[3]);
 const ctl=new AbortController();setTimeout(()=>ctl.abort(),8000);
 const web=fetch('https://nominatim.openstreetmap.org/search?format=jsonv2&limit=6&accept-language=pt-BR&bounded=1&viewbox='+
   [a[1],z[0],z[1],a[0]].map(v=>v.toFixed(5)).join(',')+'&q='+encodeURIComponent(q),{signal:ctl.signal})
  .then(r=>r.json()).then(j=>j.map(r=>['web',r.name||r.display_name.split(',')[0],+r.lat,+r.lon,r.display_name])).catch(()=>null);
 const [l,w]=await Promise.all([loc,web]);lista=(w||[]).concat(l);
 if(!lista.length){b.innerHTML=`<div class="k">nada com "${E(q)}" neste mapa${w===null?' (sem internet: so pontos e ruas)':''}.</div>`;return}
 b.innerHTML=lista.map((r,i)=>`<div data-i="${i}"><span class="seta">${IC[r[0]]}</span> <b>${E(r[1])}</b> <small class="k">${E((r[4]||r[0]).split(',').slice(1,3).join(','))}</small></div>`).join('')+
  (w===null?'<div class="k">sem internet no aparelho: so pontos marcados e ruas</div>':'');
 b.querySelectorAll('div[data-i]').forEach(d=>d.onclick=()=>{const r=lista[+d.dataset.i];const xy=projXY(M,r[2],r[3]);
  [V.cx,V.cy]=xy;if(V.s<1)V.s=1;clique(...xy);b.innerHTML=`<div class="k">${E(r[1])} marcado como ${P.length<2?'partida':'chegada/parada'}.</div>`})}
</script>'''

JS_PASSEIO = r'''<script>
const $=id=>document.getElementById(id);
(async()=>{const t=await (await fetch(CSV)).text();const L=t.trim().split('\n').slice(1).map(l=>l.split(',')).filter(v=>v.length>=5);
 if(!L.length){$('st').textContent='Passeio sem pontos.';return}
 const pts=L.map(v=>({h:v[0],la:+v[1],lo:+v[2],v:+v[3],alt:+v[4]}));let M=null;
 if(MAPA){try{M=lerMapa(await (await fetch('/baixar?f='+encodeURIComponent(PASTA+'/'+MAPA+'.map'))).arrayBuffer())}catch(e){}}
 if(!M){const la=pts[0].la,lo=pts[0].lo;M={lat0:la,lon0:lo,kx:111320*Math.cos(la*Math.PI/180),ky:110540,vias:[],caixa:[0,0,1,1]}}
 const xs=pts.map(p=>projXY(M,p.la,p.lo)),vmax=Math.max(1,...pts.map(p=>p.v));
 const V=new Visor($('cv'),M,(g,v)=>{for(let i=1;i<xs.length;i++){const f=pts[i].v/vmax;
   linha(g,v,[xs[i-1],xs[i]],`hsl(${30+f*120},80%,58%)`,4)}pino(g,v,xs[0],COR.verde,'A');pino(g,v,xs[xs.length-1],COR.laranja,'B')},null);
 V.enquadra([Math.min(...xs.map(p=>p[0]))-50,Math.min(...xs.map(p=>p[1]))-50,Math.max(...xs.map(p=>p[0]))+50,Math.max(...xs.map(p=>p[1]))+50]);
 $('zi').onclick=()=>V.zoom(1.5);$('zo').onclick=()=>V.zoom(1/1.5);
 const W=640,H=170,X0=30,GW=W-X0-8,GH=H-30,n=pts.length,sx=i=>X0+(n<2?0:i*GW/(n-1)),sy=v=>8+GH-v/vmax*GH;
 let s='';for(let k=0;k<=4;k++){const v=Math.round(vmax*k/4),y=sy(v);s+=`<line x1="${X0}" x2="${W-8}" y1="${y}" y2="${y}" stroke="var(--linha)"/><text x="${X0-5}" y="${y+4}" fill="var(--dim)" font-size="11" text-anchor="end">${v}</text>`}
 for(let k=0;k<5;k++){const i=Math.round(k*(n-1)/4);s+=`<text x="${sx(i)}" y="${H-4}" fill="var(--dim)" font-size="11" text-anchor="${k==0?'start':k==4?'end':'middle'}">${pts[i].h.slice(0,5)}</text>`}
 s+=`<path d="M${pts.map((p,i)=>sx(i)+','+sy(p.v)).join('L')}L${sx(n-1)},${sy(0)}L${sx(0)},${sy(0)}Z" fill="var(--verde)" fill-opacity=".2"/>`;
 s+=`<path d="M${pts.map((p,i)=>sx(i)+','+sy(p.v)).join('L')}" fill="none" stroke="var(--verde)" stroke-width="1.6"/>`;
 $('vel').innerHTML=s;$('st').textContent=''})();
</script>'''


# comparacao das voltas numa rota: tempos, velocidade por trecho e mapa pintado pelo trecho
JS_VOLTAS = r'''<script>
const $=id=>document.getElementById(id);
const CORES=[COR.verde,COR.azul,COR.laranja,COR.roxo,COR.amarelo,COR.vermelho,COR.txt,COR.dim];
const fmtT=s=>{s=Math.round(s);return s>=3600?`${s/3600|0}:${String((s/60|0)%60).padStart(2,'0')}:${String(s%60).padStart(2,'0')}`:`${s/60|0}:${String(s%60).padStart(2,'0')}`};
const dataC=h=>h.inicio.slice(8,10)+'/'+h.inicio.slice(5,7)+' '+h.inicio.slice(11,16);
const dif=d=>(d>=0?'+':'-')+fmtT(Math.abs(d));
// cor de uma velocidade entre a mais lenta (laranja) e a mais rapida (verde)
const corV=(v,a,b)=>`hsl(${30+(b>a?(v-a)/(b-a):1)*120},80%,55%)`;
const ordem=H.slice().reverse();                                  // da mais velha para a mais nova
let sel=0;                                                        // indice em H (0 = mais nova)
function tempos(){const W=640,Hh=190,X0=44,GW=W-X0-10,GH=Hh-44;
 const cs=ordem.filter(h=>h.desempenho.completo);if(!cs.length){$('gt').innerHTML='<text x="10" y="30" fill="var(--dim)" font-size="13">Nenhuma volta completa ainda.</text>';return}
 const ts=cs.map(h=>h.desempenho.tempo_s),mx=Math.max(...ts)*1.08,mn=Math.min(...ts),bw=Math.min(46,GW/cs.length*0.7),
  sx=i=>X0+GW*(i+0.5)/cs.length,sy=t=>10+GH-t/mx*GH;let s='';
 for(let k=0;k<=4;k++){const t=mx*k/4,y=sy(t);s+=`<line x1="${X0}" x2="${W-6}" y1="${y}" y2="${y}" stroke="var(--linha)"/><text x="${X0-5}" y="${y+4}" fill="var(--dim)" font-size="11" text-anchor="end">${fmtT(t)}</text>`}
 cs.forEach((h,i)=>{const t=h.desempenho.tempo_s,x=sx(i),y=sy(t),rec=t==mn,e=H.indexOf(h)==sel;
  s+=`<rect x="${x-bw/2}" y="${y}" width="${bw}" height="${sy(0)-y}" fill="${rec?COR.verde:COR.verde_esc}" stroke="${e?COR.branco:'none'}" stroke-width="2" style="cursor:pointer" onclick="escolhe(${H.indexOf(h)})"/>`;
  s+=`<text x="${x}" y="${y-5}" fill="${rec?COR.verde:COR.txt}" font-size="11" text-anchor="middle">${fmtT(t)}</text>`;
  s+=`<text x="${x}" y="${Hh-18}" fill="var(--dim)" font-size="10.5" text-anchor="middle">${h.inicio.slice(8,10)}/${h.inicio.slice(5,7)}</text>`;
  s+=`<text x="${x}" y="${Hh-5}" fill="var(--dim)" font-size="10.5" text-anchor="middle">${h.desempenho.media} km/h</text>`});
 $('gt').innerHTML=s}
function trechos(){const W=640,Hh=220,X0=36,GW=W-X0-12,GH=Hh-40;const vs=H.flatMap(h=>h.desempenho.kmh.filter(v=>v!=null));
 const mx=Math.max(5,...vs)*1.1,sx=i=>X0+(N<2?GW/2:GW*i/(N-1)),sy=v=>8+GH-v/mx*GH;let s='';
 for(let k=0;k<=4;k++){const v=mx*k/4,y=sy(v);s+=`<line x1="${X0}" x2="${W-6}" y1="${y}" y2="${y}" stroke="var(--linha)"/><text x="${X0-5}" y="${y+4}" fill="var(--dim)" font-size="11" text-anchor="end">${Math.round(v)}</text>`}
 for(let i=0;i<N;i++)s+=`<text x="${sx(i)}" y="${Hh-14}" fill="var(--dim)" font-size="11" text-anchor="middle">${i+1}</text>`;
 s+=`<text x="${X0+GW/2}" y="${Hh-1}" fill="var(--dim)" font-size="11" text-anchor="middle">trecho (${Math.round(LT)} m cada)</text>`;
 const lin=(h,cor,larg,tr)=>{const v=h.desempenho.kmh;let d='',p=false;v.forEach((x,i)=>{if(x==null){p=false;return}d+=(p?'L':'M')+sx(i)+','+sy(x);p=true});
  return `<path d="${d}" fill="none" stroke="${cor}" stroke-width="${larg}" ${tr?'stroke-dasharray="5 4"':''} stroke-linejoin="round"/>`};
 const vis=[...document.querySelectorAll('#leg input')].filter(c=>c.checked).map(c=>+c.value);
 if(BEST.some(b=>b)){let d='',p=false;BEST.forEach((t,i)=>{if(!t){p=false;return}d+=(p?'L':'M')+sx(i)+','+sy(LT/t*3.6);p=true});
  s+=`<path d="${d}" fill="none" stroke="#ffffff55" stroke-width="2" stroke-dasharray="2 4"/>`}
 vis.forEach(k=>{const h=H[k];if(h.desempenho.n==N)s+=lin(h,CORES[k%CORES.length],k==sel?3.2:1.6,false)});
 const h=H[sel];if(h.desempenho.n==N)h.desempenho.kmh.forEach((v,i)=>{if(v==null)return;const r=i==h.desempenho.rapido,l=i==h.desempenho.lento;
  if(r||l)s+=`<circle cx="${sx(i)}" cy="${sy(v)}" r="6" fill="${r?COR.verde:COR.laranja}" stroke="var(--painel)" stroke-width="2"/>`});
 $('gv').innerHTML=s}
function legenda(){$('leg').innerHTML=H.map((h,k)=>`<label style="display:inline-flex;gap:5px;align-items:center;margin:0 12px 6px 0">`+
  `<input type="checkbox" value="${k}" ${k<4?'checked':''} onchange="trechos()"><i style="display:inline-block;width:16px;height:3px;background:${CORES[k%CORES.length]}"></i>${dataC(h)}</label>`).join('')+
  '<span class="k" style="font-size:12px">pontilhado branco: melhor tempo de cada trecho</span>'}
function matriz(){const cols=H.slice(0,8);let s='<table><tr><th>Trecho</th><th>Rua</th><th>Melhor</th>'+cols.map((h,k)=>`<th style="cursor:pointer;${H.indexOf(h)==sel?'color:var(--branco)':''}" onclick="escolhe(${k})">${dataC(h)}</th>`).join('')+'</tr>';
 for(let i=0;i<N;i++){s+=`<tr><td>${i+1}</td><td class="k" style="max-width:170px;overflow:hidden;text-overflow:ellipsis">${E(RUAS[i]||'')}</td><td class="vd">${BEST[i]?fmtT(BEST[i])+' <span class="k">'+(LT/BEST[i]*3.6).toFixed(1)+'</span>':'-'}</td>`;
  for(const h of cols){const d=h.desempenho;if(d.n!=N||d.t[i]==null){s+='<td class="k">-</td>';continue}
   const t=d.t[i],b=BEST[i],x=b?t-b:0,mk=i==d.rapido?' &#9650;':i==d.lento?' &#9660;':'';
   s+=`<td style="background:${x<0.5?COR.sel:x<10?COR.verde_esc+'33':x<30?COR.laranja+'22':COR.vermelho+'33'}">${fmtT(t)} <span class="k">${d.kmh[i]}</span>${mk}`+
    (x>=0.5?` <span class="am" style="font-size:12px">+${Math.round(x)}s</span>`:' <span class="vd" style="font-size:12px">&#9733;</span>')+'</td>'}
  s+='</tr>'}
 const tot=cols.map(h=>h.desempenho.completo?`<td><b>${fmtT(h.desempenho.tempo_s)}</b></td>`:'<td class="k">incompleta</td>').join('');
 s+=`<tr><td colspan="2"><b>Total</b></td><td class="vd"><b>${REC?fmtT(REC):'-'}</b></td>${tot}</tr></table>`;
 $('mz').innerHTML=s+'<p class="k" style="margin:6px 0 0;font-size:12px">&#9650; trecho mais rapido da volta &middot; &#9660; mais lento &middot; &#9733; melhor tempo do trecho &middot; '+
  'cor: quanto perdeu para o melhor tempo do trecho. Clique na data para ver a volta no mapa.</p>'}
let V=null,XS=[],SS=[];
function pintar(g,v){const h=H[sel].desempenho;if(!XS.length)return;const vs=h.kmh.filter(x=>x!=null),a=Math.min(...vs),b=Math.max(...vs);
 linha(g,v,XS,COR.grade,9);
 for(let i=0;i<N;i++){const p=[];for(let k=0;k<XS.length;k++){if(SS[k]>=i*LT&&SS[k]<=(i+1)*LT)p.push(XS[k])}
  const ini=pontoEm(i*LT),fim=pontoEm((i+1)*LT);const seg=[ini,...p,fim];
  linha(g,v,seg,h.kmh[i]==null?COR.cinza:corV(h.kmh[i],a,b),i==h.rapido||i==h.lento?7:5)}
 for(let i=0;i<N;i++){const m=pontoEm((i+0.5)*LT),[x,y]=v.tela(m[0],m[1]);g.fillStyle='#060d0fcc';g.beginPath();g.arc(x,y,9,0,7);g.fill();
  g.fillStyle=i==h.rapido?COR.verde:i==h.lento?COR.laranja:COR.txt;g.font='bold 11px ui-monospace,Menlo,monospace';g.textAlign='center';g.fillText(i+1,x,y+4);g.textAlign='left'}
 pino(g,v,XS[0],COR.verde,'A');pino(g,v,XS[XS.length-1],COR.laranja,'B')}
function pontoEm(s){let k=0;while(k<SS.length-2&&SS[k+1]<s)k++;const f=Math.max(0,Math.min(1,(s-SS[k])/((SS[k+1]-SS[k])||1)));
 return [XS[k][0]+(XS[k+1][0]-XS[k][0])*f,XS[k][1]+(XS[k+1][1]-XS[k][1])*f]}
function resumo(){const h=H[sel],d=h.desempenho,r=d.rapido,l=d.lento;
 $('sel').innerHTML=`<b>${dataC(h)}</b> &middot; ${d.completo?fmtT(d.tempo_s)+' &middot; '+d.media+' km/h'+(REC&&d.tempo_s>REC+0.5?' &middot; <span class="am">'+dif(d.tempo_s-REC)+' do recorde</span>':' &middot; <span class="vd">recorde</span>'):'<span class="am">incompleta: '+d.feitos+' de '+d.n+' trechos</span>'}`+
  (r!=null?`<br><span class="vd">&#9650; mais rapido: trecho ${r+1} &middot; ${d.kmh[r]} km/h &middot; ${E(d.ruas[r]||'')}</span><br><span class="am">&#9660; mais lento: trecho ${l+1} &middot; ${d.kmh[l]} km/h &middot; ${E(d.ruas[l]||'')}</span>`:'')+
  ` &middot; <a href="/gps/passeio?p=${h.arquivo}">abrir o passeio</a>`}
function escolhe(k){sel=k;$('qual').value=k;tempos();trechos();matriz();resumo();if(V)V.desenha()}
(async()=>{if(!H.length)return;$('qual').innerHTML=H.map((h,k)=>`<option value="${k}">${dataC(h)} ${h.desempenho.completo?fmtT(h.desempenho.tempo_s):'(incompleta)'}</option>`).join('');
 $('qual').onchange=e=>escolhe(+e.target.value);legenda();escolhe(0);
 let M=null;if(MAPA){try{M=lerMapa(await (await fetch('/baixar?f='+encodeURIComponent(PASTA+'/'+MAPA+'.map'))).arrayBuffer())}catch(e){}}
 const R=await (await fetch('/baixar?f='+encodeURIComponent(PASTA+'/'+ROTA+'_rota.json'))).json();
 if(!M){const la=R.pontos[0][0],lo=R.pontos[0][1];M={lat0:la,lon0:lo,kx:111320*Math.cos(la*Math.PI/180),ky:110540,vias:[],caixa:[0,0,1,1]}}
 XS=R.pontos.map(p=>projXY(M,p[0],p[1]));SS=[0];for(let k=1;k<XS.length;k++)SS.push(SS[k-1]+Math.hypot(XS[k][0]-XS[k-1][0],XS[k][1]-XS[k-1][1]));
 const f=TOTAL/SS[SS.length-1];SS=SS.map(s=>s*f);
 V=new Visor($('cv'),M,pintar,null);V.enquadra([Math.min(...XS.map(p=>p[0]))-60,Math.min(...XS.map(p=>p[1]))-60,Math.max(...XS.map(p=>p[0]))+60,Math.max(...XS.map(p=>p[1]))+60]);
 $('zi').onclick=()=>V.zoom(1.5);$('zo').onclick=()=>V.zoom(1/1.5)})();
</script>'''


def registrar(web):
    app, pagina, esc, msg_html, redirect = web.app, web.pagina, web.esc, web.msg_html, web.redirect
    Response = web.Response
    nav = list(web.NAV)
    if ('/gps', 'GPS') not in nav:
        hs = [h for h, _ in nav]
        nav.insert(hs.index('/tela') if '/tela' in hs else len(nav), ('/gps', 'GPS'))
        web.NAV = tuple(nav)
    if hasattr(web, 'TILES_EXTRA'):
        web.TILES_EXTRA.append(('/gps', 'gps', 'GPS', 'mapas, rotas e passeios'))

    def cartao(rot, val, cor='', sub=''):
        return '<div><small>%s</small><b class="%s">%s</b>%s</div>' % (rot, cor, esc(val), ('<span>%s</span>' % sub) if sub else '')

    def form_acao(acao, alvo, rotulo, classe='s', confirma=''):
        return ('<form method="post" action="/gps/acao" style="display:inline"%s><input type="hidden" name="acao" value="%s">'
                '<input type="hidden" name="alvo" value="%s"><button class="%s">%s</button></form>' % (
                    (' onsubmit="return confirm(\'%s\')"' % confirma) if confirma else '', acao, esc(alvo), classe, rotulo))

    @app.route('/gps')
    def gps_inicio(req):
        import mapas
        cfg = _cfg()
        mps, rts = mapas.lista(_pasta()) if storage.mounted() else ([], [])
        pss = _passeios()
        msg = req.args.get('msg', '')
        corpo = CSS + msg_html(msg, req.args.get('e') == '1')
        if not storage.mounted():
            corpo += msg_html('Sem cartao SD: os mapas, rotas e passeios ficam em /sd.', True)
        ativo = [m for m in mps if m['nome'] == cfg.get('mapa')]
        rota = [r for r in rts if r['nome'] == cfg.get('rota')]
        km = sum(r.get('metros', 0) for _, r in pss) / 1000
        modo = {'auto': 'Automatico', 'i2c': 'I2C', 'uart': 'UART'}.get(cfg['modo'], cfg['modo'])
        corpo += '<div class="g-k">%s%s%s%s</div>' % (
            cartao('mapa no Mirim', cfg.get('mapa') if ativo else 'nenhum', 'vd' if ativo else 'am',
                   '%d vias' % ativo[0].get('vias', 0) if ativo and ativo[0].get('vias') else ''),
            cartao('rota no Mirim', cfg.get('rota') if rota else 'livre', 'vd' if rota else 'k',
                   '%.2f km, %d curvas' % (rota[0]['metros'] / 1000, rota[0]['curvas']) if rota else 'sem rota'),
            cartao('comunicacao', modo, 'az', ('UART %d baud' % cfg['baud']) if cfg['modo'] != 'i2c' else 'I2C 0x%02X' % cfg['i2c_end']),
            cartao('passeios', str(len(pss)), '', '%.1f km no total' % km))
        # mapas
        corpo += '<h2>Mapas</h2><div class="card tbl">'
        if mps:
            corpo += '<table><tr><th>Mapa</th><th>Ruas</th><th>Area</th><th>Tamanho</th><th>Baixado</th><th></th></tr>'
            for m in mps:
                n = m['nome']
                area = ('%dx%d km' % (2 * m['raio_m'] // 1000, 2 * m['raio_m'] // 1000)) if m.get('raio_m') else '-'
                corpo += ('<tr><td><a href="/gps/mapa?m=%s"><b>%s</b></a>%s%s</td><td>%s</td><td>%s</td><td class="k">%d KB</td><td class="k">%s</td>'
                          '<td><a class="s" href="/gps/mapa?m=%s">rotas</a> %s %s</td></tr>' % (
                              esc(n), esc(n), '<span class="ativo">no Mirim</span>' if n == cfg.get('mapa') else '',
                              '' if m.get('tem_grafo') else ' <small class="am">sem grafo</small>',
                              m.get('vias', '-'), area, m.get('bytes', 0) // 1024, esc(m.get('quando', '-')), esc(n),
                              form_acao('usar_mapa', n, 'usar') if n != cfg.get('mapa') else '',
                              form_acao('apagar_mapa', n, 'apagar', 's d', 'Apagar o mapa %s e as rotas dele?' % n)))
            corpo += '</table>'
        else:
            corpo += '<p class="k" style="margin:0">Nenhum mapa no cartao ainda. Baixe um abaixo.</p>'
        corpo += '</div>'
        # baixar
        centros = ''.join('<button type="button" class="s" onclick="document.getElementById(\'ll\').value=\'%.5f, %.5f\'">%s</button> ' % (
            m['centro'][0], m['centro'][1], esc(m['nome'])) for m in mps if m.get('centro'))
        corpo += ('<div class="card"><b>Baixar mapa novo</b><p class="dica" style="margin:4px 0 10px">O Mirim baixa as ruas do OpenStreetMap '
                  'e monta o mapa e o grafo de rotas. Precisa estar conectado numa rede <b>com internet</b> (nao funciona no modo '
                  'offline). Leva de 1 a 4 minutos; a pagina espera.</p>'
                  '<div class="row"><input id="nm" placeholder="nome (ex.: casa)" maxlength="24" style="width:150px">'
                  '<input id="ll" placeholder="centro: -15.7942, -47.8822" style="flex:1;min-width:200px">'
                  '<select id="rk">%s</select><button class="p" id="bx">Baixar</button></div>'
                  '<p class="dica" style="margin:8px 0 0">No Google Maps, toque e segure num ponto: as coordenadas aparecem para copiar. %s</p>'
                  '<div id="bxst" class="dica"></div></div>' % (
                      ''.join('<option value="%d"%s>%dx%d km</option>' % (k, ' selected' if k == cfg.get('raio_km', 2) else '', 2 * k, 2 * k)
                              for k in RAIOS),
                      ('Centro de um mapa existente: ' + centros) if centros else ''))
        # vento agora (o navegador pergunta a Open-Meteo; o Mirim guarda o que baixou ao navegar)
        cen = None
        for x in mps:
            if x['nome'] == cfg.get('mapa') and x.get('centro'):
                cen = x['centro']
        if cen:
            cl = cfg.get('clima')
            corpo += ('<h2>Vento e chuva</h2><div class="card" id="vento" data-lat="%.4f" data-lon="%.4f">'
                      '<span class="k"><span class="esp"><i></i><i></i><i></i></span>consultando a Open-Meteo</span></div>' % (cen[0], cen[1]))
            corpo += JS_VENTO
            if cl:
                corpo += '<p class="k" style="margin:-6px 0 12px">No Mirim: %d km/h vindo de %d graus%s (baixado na ultima navegacao).</p>' % (
                    cl['v'], cl['dir'], (', chuva em %d min' % cl['chuva_min']) if cl.get('chuva_min') is not None else '')
        # rotas
        corpo += '<h2>Rotas</h2><div class="card tbl">'
        if rts:
            corpo += '<table><tr><th>Rota</th><th>Mapa</th><th>Distancia</th><th>Curvas</th><th>Subida</th><th>Voltas</th><th></th></tr>'
            vt = _voltas_resumo(pss)
            for r in rts:
                n = r['nome']
                q, rec = vt.get(n, (0, None))
                cel_v = ('<a href="/gps/voltas?r=%s">%d%s</a>' % (esc(n), q, (' &middot; ' + _dur(rec)) if rec else '')) if q else '<span class="k">-</span>'
                corpo += ('<tr><td><a href="/gps/mapa?m=%s&r=%s"><b>%s</b></a>%s</td><td class="k">%s</td><td>%.2f km</td><td>%d</td>'
                          '<td>%s</td><td>%s</td><td><a class="s" href="/gps/gpx?r=%s">GPX</a> %s %s</td></tr>' % (
                              esc(r['mapa']), esc(n), esc(n), '<span class="ativo">no Mirim</span>' if n == cfg.get('rota') else '',
                              esc(r['mapa']), r['metros'] / 1000, r['curvas'],
                              ('+%d m' % r['sobe']) if r.get('sobe') is not None else '<span class="k">-</span>', cel_v, esc(n),
                              form_acao('usar_rota', n, 'usar') if n != cfg.get('rota') else form_acao('usar_rota', '', 'livre'),
                              form_acao('apagar_rota', n, 'apagar', 's d', 'Apagar a rota %s?' % n)))
            corpo += '</table>'
        else:
            corpo += '<p class="k" style="margin:0">Nenhuma rota. Abra um mapa e clique na partida e na chegada.</p>'
        corpo += '</div>'
        # pontos marcados
        import gps as G
        pts = G.ler_pontos() if storage.mounted() else []
        corpo += '<h2>Pontos marcados</h2><div class="card tbl">'
        if pts:
            corpo += '<table><tr><th>Ponto</th><th>Quando</th><th>Posicao</th><th>Mapa</th><th></th></tr>'
            for i in range(len(pts) - 1, -1, -1):
                pt = pts[i]
                corpo += ('<tr><td><b>%s</b></td><td class="k">%s</td><td><a target="_blank" rel="noopener" '
                          'href="https://www.openstreetmap.org/?mlat=%.6f&mlon=%.6f#map=18/%.6f/%.6f">%.5f, %.5f</a></td><td class="k">%s</td>'
                          '<td>%s</td></tr>' % (
                              esc(pt.get('nome', '')), esc(pt.get('quando', '')), pt['lat'], pt['lon'], pt['lat'], pt['lon'],
                              pt['lat'], pt['lon'], esc(pt.get('mapa', '')),
                              form_acao('apagar_ponto', '%d:%s' % (i, pt.get('nome', '')), 'apagar', 's d',
                                        'Apagar o ponto %s?' % esc(pt.get('nome', '')).replace("'", ''))))
            corpo += '</table><p class="k" style="margin-bottom:0"><a href="/gps/gpx?w=1">&#8595; GPX com todos os pontos</a> &middot; ' \
                     'no mapa, os pontos viram partida ou chegada de rotas.</p>'
        else:
            corpo += ('<p class="k" style="margin:0">Nenhum ponto ainda. Navegando no Mirim, aperte <b>D</b> para marcar onde '
                      'voce esta e dar um nome.</p>')
        corpo += '</div>'
        # passeios
        corpo += '<h2>Passeios gravados</h2><div class="card tbl">'
        if pss:
            corpo += '<table><tr><th>Quando</th><th>Rota</th><th>Distancia</th><th>Tempo</th><th>Media</th><th>Max</th><th></th></tr>'
            for n, r in pss[:60]:
                rt = r.get('rota') or ''
                dp = r.get('desempenho') or {}
                cel_r = ('<a href="/gps/voltas?r=%s">%s</a>%s' % (esc(rt), esc(rt), (' <span class="k">%s</span>' % _dur(dp['tempo_s']))
                         if dp.get('completo') else '')) if rt else '<span class="k">livre</span>'
                corpo += ('<tr><td><a href="/gps/passeio?p=%s">%s</a></td><td>%s</td><td>%s</td><td class="k">%s</td><td>%s</td><td class="am">%s</td>'
                          '<td><a class="s" href="/gps/gpx?p=%s">GPX</a> %s</td></tr>' % (
                              n, _quando(n), cel_r, ('%.2f km' % (r['metros'] / 1000)) if r else '-', _dur(r['tempo_s']) if r else '-',
                              ('%.1f' % r['media']) if r else '-', ('%.1f' % r['max']) if r else '-', n,
                              form_acao('apagar_passeio', n, 'apagar', 's d', 'Apagar o passeio de %s?' % _quando(n))))
            corpo += '</table>'
        else:
            corpo += ('<p class="k" style="margin:0">Nenhum passeio ainda. Com "Gravar passeios" ligado, cada navegacao com o GPS de '
                      'verdade fica salva em /sd/gps/passeios.</p>')
        corpo += '</div><p class="k"><a href="/gps/config">Configurar o modulo GPS</a> &middot; Dados dos mapas &copy; colaboradores do OpenStreetMap (ODbL).</p>'
        script = r'''<script>
const b=document.getElementById('bx'),st=document.getElementById('bxst');
b.onclick=async()=>{const nome=document.getElementById('nm').value.trim(),ll=document.getElementById('ll').value.split(/[,; ]+/).filter(x=>x).map(Number);
 if(!/^[A-Za-z0-9_-]{1,24}$/.test(nome)){st.innerHTML='<span class="am">Nome: letras sem acento, numeros, - e _.</span>';return}
 if(ll.length!=2||ll.some(isNaN)||Math.abs(ll[0])>90||Math.abs(ll[1])>180){st.innerHTML='<span class="am">Centro: latitude, longitude (ex.: -15.7942, -47.8822).</span>';return}
 b.disabled=true;const t0=Date.now();const tk=setInterval(()=>{st.innerHTML=`${ESP}Baixando no Mirim: ${Math.round((Date.now()-t0)/1000)} s (a tela do Mirim mostra o progresso)<div class="prog"><i></i></div>`},500);
 try{const r=await fetch('/gps/baixar',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({nome,lat:ll[0],lon:ll[1],raio_km:+document.getElementById('rk').value})});
  const j=await r.json();clearInterval(tk);
  if(j.erro){st.innerHTML='<span class="am">Nao baixou: '+j.erro.replace(/</g,'&lt;')+'</span>';b.disabled=false;return}
  location.href='/gps?msg='+encodeURIComponent(`Mapa ${j.nome} pronto: ${j.vias} ruas, ${j.kb} KB, ${j.vertices} cruzamentos. Ele ja esta escolhido no Mirim.`)}
 catch(e){clearInterval(tk);st.innerHTML='<span class="am">Sem resposta do Mirim: '+e+'</span>';b.disabled=false}};
</script>'''
        return pagina('GPS', corpo, '/gps', script)

    @app.route('/gps/acao', methods=['POST'])
    def gps_acao(req):
        import mapas, gps
        f = req.form or {}
        acao, alvo = f.get('acao', ''), f.get('alvo', '')
        cfg = gps.ler_cfg()
        p = _pasta()
        msg, erro = '', False
        if acao == 'apagar_ponto':
            pts = gps.ler_pontos()
            i, _, nome = alvo.partition(':')
            try:
                i = int(i)
                if not (0 <= i < len(pts)) or pts[i].get('nome', '') != nome:
                    raise ValueError
                del pts[i]
                gps.salvar_pontos(pts)
                msg = 'Ponto %s apagado.' % nome
            except (ValueError, OSError):
                msg, erro = 'Ponto nao encontrado (a lista mudou?).', True
        elif acao == 'apagar_passeio':
            if _nome_passeio(alvo):
                base = storage.MOUNT + PASSEIOS + '/' + alvo
                _apagar(base + '.csv', base + '.json')
                msg = 'Passeio apagado.'
            else:
                msg, erro = 'Passeio invalido.', True
        elif alvo and not mapas.nome_valido(alvo):
            msg, erro = 'Nome invalido.', True
        elif acao == 'usar_mapa':
            cfg['mapa'] = alvo
            if cfg.get('rota'):
                _, rts = mapas.lista(p)
                if not [r for r in rts if r['nome'] == cfg['rota'] and r['mapa'] == alvo]:
                    cfg['rota'] = ''
            gps.salvar_cfg(cfg)
            msg = 'O Mirim vai abrir o mapa %s.' % alvo
        elif acao == 'usar_rota':
            if alvo:
                _, rts = mapas.lista(p)
                r = [x for x in rts if x['nome'] == alvo]
                if r:
                    cfg['rota'] = alvo
                    cfg['mapa'] = r[0]['mapa'] or cfg['mapa']
            else:
                cfg['rota'] = ''
            gps.salvar_cfg(cfg)
            msg = ('O Mirim vai navegar pela rota %s.' % alvo) if alvo else 'O Mirim vai pedalar livre (sem rota).'
        elif acao == 'apagar_mapa' and alvo:
            _, rts = mapas.lista(p)
            _apagar(p + '/' + alvo + '.map', p + '/' + alvo + '.gra', p + '/' + alvo + '.info.json')
            for r in rts:
                if r['mapa'] == alvo:
                    _apagar(p + '/' + r['arquivo'])
            if cfg.get('mapa') == alvo:
                cfg['mapa'], cfg['rota'] = '', ''
                gps.salvar_cfg(cfg)
            if _grafo[0] == alvo:
                _grafo[0] = _grafo[1] = None
            msg = 'Mapa %s apagado (com as rotas dele).' % alvo
        elif acao == 'apagar_rota' and alvo:
            _apagar(p + '/' + alvo + '_rota.json')
            if cfg.get('rota') == alvo:
                cfg['rota'] = ''
                gps.salvar_cfg(cfg)
            msg = 'Rota %s apagada.' % alvo
        else:
            msg, erro = 'Acao invalida.', True
        return redirect('/gps?msg=%s%s' % (_q(msg), '&e=1' if erro else ''))

    @app.route('/gps/baixar', methods=['POST'])
    def gps_baixar(req):
        import mapas, gps, network
        d = req.json or {}
        nome = str(d.get('nome', ''))
        if not mapas.nome_valido(nome):
            return {'erro': 'nome invalido'}
        try:
            lat, lon, raio = float(d['lat']), float(d['lon']), int(d.get('raio_km', 2))
        except (KeyError, ValueError, TypeError):
            return {'erro': 'centro invalido'}
        if raio not in RAIOS:
            raio = 2
        if not storage.mounted():
            return {'erro': 'sem cartao SD'}
        if not network.WLAN(network.STA_IF).isconnected():
            return {'erro': 'o Mirim esta no modo offline (rede propria), sem internet. Conecte-o na rede Wi-Fi da casa.'}
        web.log('GPS: baixando mapa ' + nome)
        ult = [0]

        def aviso(s):
            t = time.ticks_ms()
            if time.ticks_diff(t, ult[0]) > 1500 or not s[0].isdigit():
                ult[0] = t
                web.log('GPS ' + s[:30])
        try:
            import gc
            _grafo[0] = _grafo[1] = None
            gc.collect()
            info = mapas.baixar(_pasta(), nome, lat, lon, raio * 1000, aviso)
        except MemoryError:
            return {'erro': 'sem memoria para esse tamanho; tente menor'}
        except Exception as e:
            web.log('GPS erro: ' + str(e)[:24])
            return {'erro': str(e)[:160]}
        cfg = gps.ler_cfg()
        cfg['mapa'], cfg['rota'], cfg['raio_km'] = nome, '', raio
        gps.salvar_cfg(cfg)
        web.log('GPS: mapa %s pronto' % nome)
        return info

    @app.route('/gps/mapa')
    def gps_mapa(req):
        import mapas
        m = req.args.get('m', '')
        if not mapas.nome_valido(m):
            return redirect('/gps')
        mps, rts = mapas.lista(_pasta())
        info = [x for x in mps if x['nome'] == m]
        if not info:
            return redirect('/gps?msg=%s&e=1' % _q('Mapa nao encontrado: ' + m))
        info = info[0]
        cfg = _cfg()
        minhas = [r for r in rts if r['mapa'] == m]
        abrir = req.args.get('r', '')
        corpo = CSS + '<p class="crumb"><a href="/gps">GPS</a> / <b>%s</b></p>' % esc(m)
        corpo += ('<div class="card" style="padding:10px"><div class="row" style="margin-bottom:8px">'
                  '<span class="modos" id="modos"><button data-m="partida">A partida</button><button data-m="parada">+ parada</button>'
                  '<button data-m="chegada">B chegada</button></span>'
                  '<select id="perfil">%s</select><button class="s" id="desf">desfazer</button><button class="s" id="inv">inverter</button>'
                  '<button class="s d" id="limpa">limpar</button>'
                  '<select id="pmarc"><option value="">ponto marcado...</option></select>'
                  '<button class="s" id="eu" style="display:none">&#9678; onde o Mirim estava</button>'
                  '<select id="abrir" style="margin-left:auto"><option value="">abrir rota salva...</option>%s</select></div>'
                  '<div class="row" style="margin-bottom:8px"><input id="busca" placeholder="buscar lugar, rua ou ponto" '
                  'style="flex:1;min-width:160px"><button class="s" id="bbtn">buscar</button></div>'
                  '<div id="bres" class="lista-c" style="margin-bottom:8px"></div>'
                  '<div class="mapa-wrap"><canvas id="cv"></canvas><div class="zoom"><button id="zi">+</button><button id="zo">&minus;</button>'
                  '<button id="zf" title="mapa inteiro">&#9635;</button></div></div>'
                  '<div id="st" class="dica" style="margin-top:6px"></div>'
                  '<p class="dica" style="margin:4px 0 0">Toque no mapa para marcar a partida (A), a chegada (B) e paradas no meio. '
                  'Arraste para mover, roda do mouse ou pinca para zoom.</p></div>' % (
                      ''.join('<option value="%s"%s>%s</option>' % (k, ' selected' if k == cfg.get('perfil', 'bike') else '', v)
                              for k, v in mapas.NOME_PERFIL.items()),
                      ''.join('<option%s>%s</option>' % (' selected' if r['nome'] == abrir else '', esc(r['nome'])) for r in minhas)))
        corpo += ('<div class="g-k" id="res"></div>'
                  '<div class="card" id="cperfil" style="display:none"><b>Subidas</b> <span class="k" id="tperfil"></span>'
                  '<canvas id="cvperfil" style="width:100%%;height:120px;display:block;margin-top:6px"></canvas></div>'
                  '<div class="card"><b>Curvas</b><div class="lista-c" id="curvas" style="margin-top:6px"></div></div>'
                  '<div class="card row"><input id="nome" placeholder="nome da rota" maxlength="24" value="%s" style="width:180px">'
                  '<label class="row"><input type="checkbox" id="ativar" checked> usar no Mirim</label>'
                  '<button class="p" id="salvar" disabled>Salvar rota</button></div>' % esc(abrir or (m + '1')))
        import gps as G
        dados = '<script>const ULT=%s,MAPA=%s,PASTA=%s,PERFIL0=%s,ABRIR=%s,TEM_GRAFO=%s,PONTOS=%s;</script>' % (
            json.dumps(cfg.get('ult_pos')),
            json.dumps(m), json.dumps(_pasta()), json.dumps(cfg.get('perfil', 'bike')), json.dumps(abrir),
            'true' if info.get('tem_grafo') else 'false',
            json.dumps([[p.get('nome', ''), p['lat'], p['lon']] for p in G.ler_pontos() if 'lat' in p]))
        return pagina('Mapa ' + m, corpo, '/gps', dados + JS_MAPA + JS_PLANO)

    @app.route('/gps/rota/calcular', methods=['POST'])
    def gps_calcular(req):
        try:
            t = time.ticks_ms()
            r = _calcular(req.json or {})
            web.log('GPS rota %.1f km em %d ms' % (r['metros'] / 1000, time.ticks_diff(time.ticks_ms(), t)))
            return r
        except MemoryError:
            return {'erro': 'sem memoria para calcular neste mapa'}
        except (ValueError, KeyError, TypeError) as e:
            return {'erro': str(e)}

    @app.route('/gps/rota/salvar', methods=['POST'])
    def gps_salvar(req):
        import mapas, gps
        d = req.json or {}
        nome = str(d.get('nome', ''))
        if not mapas.nome_valido(nome):
            return {'erro': 'nome invalido'}
        try:
            r = _calcular(d)
        except (ValueError, KeyError, TypeError, MemoryError) as e:
            return {'erro': str(e) or 'sem memoria'}
        import gps_online
        alt, ad = d.get('alt'), d.get('alt_d')
        ok = isinstance(alt, list) and isinstance(ad, list) and 1 < len(alt) == len(ad) <= 120
        if ok:
            try:
                alt, ad = [round(float(z), 1) for z in alt], [int(v) for v in ad]
            except (TypeError, ValueError):
                ok = False
        if not ok and gps_online.conectado():              # o navegador nao mandou: o Mirim pergunta, se tiver internet
            try:
                ad, ll = gps_online.perfil(r, 80)
                alt, ok = gps_online.elevacao(ll), True
            except Exception:
                ok = False
        if ok:
            r['alt'], r['alt_d'] = alt, ad
            r['sobe'], r['desce'], r['rampa'] = gps_online.subidas(ad, alt)
        try:
            with open(_pasta() + '/' + nome + '_rota.json', 'w') as f:
                json.dump(r, f)
        except OSError as e:
            return {'erro': 'nao gravou: %s' % e}
        if d.get('ativar'):
            cfg = gps.ler_cfg()
            cfg['mapa'], cfg['rota'] = r['mapa'], nome
            if d.get('perfil') in mapas.PERFIS:
                cfg['perfil'] = d['perfil']
            gps.salvar_cfg(cfg)
            if AO_SALVAR:                    # o app GPS esta em "Receber rota do celular": ele abre a rota
                AO_SALVAR(nome)
        return {'ok': True, 'nome': nome, 'metros': r['metros'], 'mirim_abre': bool(d.get('ativar') and AO_SALVAR)}

    @app.route('/gps/buscar')
    def gps_buscar(req):
        """Busca sem internet: pontos marcados e ruas do mapa (o navegador junta o OpenStreetMap)."""
        import gps_online, mapas
        q = req.args.get('q', '')[:40]
        m = req.args.get('m', '')
        cfg = _cfg()
        cfg['mapa'] = m if mapas.nome_valido(m) else cfg.get('mapa', '')
        try:
            res = gps_online.locais(q, cfg, _pasta())
        except Exception as e:
            return {'erro': str(e)}
        return {'res': [[t, n, la, lo] for t, n, la, lo in res]}

    @app.route('/gps/config', methods=['GET', 'POST'])
    def gps_config(req):
        import gps
        cfg = gps.ler_cfg()
        msg, erro = '', False
        if req.method == 'POST':
            f = req.form or {}
            try:
                modo = f.get('modo', 'auto')
                if modo not in [k for k, _ in gps.MODOS]:
                    raise ValueError('modo')
                cfg['modo'] = modo
                cfg['baud'] = int(f.get('baud', 9600))
                cfg['uart_rx'] = int(f.get('uart_rx', 43))
                cfg['i2c_end'] = int(f.get('i2c_end', '0x42'), 16)
                cfg['zoom'] = max(0, min(7, int(f.get('zoom', 2))))
                cfg['norte'] = f.get('norte') == '1'
                cfg['gravar'] = bool(f.get('gravar'))
                cfg['perfil'] = f.get('perfil', 'bike') if f.get('perfil') in ('bike', 'curta') else 'bike'
                if f.get('chip') in [k for k, _ in gps.CHIPS]:
                    cfg['chip'] = f['chip']
                cfg['tx_fio'] = bool(f.get('tx_fio'))
                cfg['hz'] = int(f.get('hz', 1)) if int(f.get('hz', 1)) in gps.HZ else 1
                cfg['agps'] = bool(f.get('agps'))
                cfg['recalcular'] = bool(f.get('recalcular'))
                cfg['bussola'] = bool(f.get('bussola'))
                cfg['bussola_inv'] = bool(f.get('bussola_inv'))
                cfg['declinacao'] = max(-60.0, min(60.0, float(f.get('declinacao', -22) or -22)))
                if f.get('apagar_token'):
                    cfg['agps_token'] = ''
                elif f.get('agps_token', '').strip():
                    cfg['agps_token'] = f['agps_token'].strip()[:80]
                cfg['hotspot_ssid'] = f.get('hotspot_ssid', '').strip()[:32]
                if not cfg['hotspot_ssid']:
                    cfg['hotspot_senha'] = ''
                elif f.get('hotspot_senha', ''):
                    cfg['hotspot_senha'] = f['hotspot_senha'][:64]
                gps.salvar_cfg(cfg)
                msg = 'Configuracao salva. Vale na proxima vez que o app Rotas abrir.'
            except ValueError:
                msg, erro = 'Valor invalido.', True

        def sel(nome, opcoes, atual):
            return '<select name="%s">%s</select>' % (nome, ''.join(
                '<option value="%s"%s>%s</option>' % (v, ' selected' if str(v) == str(atual) else '', r) for v, r in opcoes))

        def campo(rot, html, dica=''):
            return '<label style="display:block;margin:10px 0"><span class="k">%s</span><br>%s%s</label>' % (
                rot, html, ('<br><small class="k">%s</small>' % dica) if dica else '')
        corpo = CSS + '<p class="crumb"><a href="/gps">GPS</a> / <b>Configuracao</b></p>' + msg_html(msg, erro)
        corpo += ('<form method="post" class="card"><b>Modulo GPS</b>' +
                  campo('Comunicacao', sel('modo', gps.MODOS, cfg['modo']),
                        'Automatico procura o u-blox no I2C e, se nao achar, le a UART. I2C: modulos com SDA/SCL (M8, M9, M10). '
                        'UART: modulos so com TX/RX, como o GY-GPS6MU2 (NEO-6M). O BZ-251 (M10) usa a UART; o I2C dele e da bussola.') +
                  campo('Baud da UART', sel('baud', [(b, '%d' % b) for b in gps.BAUDS], cfg['baud']),
                        'NEO-6M: 9600. M10 (BZ-251): costuma vir em 38400. No Mirim: Configurar o GPS > Detectar o baud.') +
                  campo('Pino que recebe o TX do modulo (UART)', sel('uart_rx', [(g, '%s (GPIO%d)' % (d, g)) for g, d in gps.PINOS_RX],
                                                                      cfg['uart_rx']), 'O unico livre: D7 e o MISO do cartao, D0-D3 ja tem uso. '
                                                                      'Resistor de 1 kOhm em serie.') +
                  campo('Endereco I2C', sel('i2c_end', [('0x42', '0x42 (padrao u-blox)'), ('0x43', '0x43')], '0x%02X' % cfg['i2c_end'])) +
                  campo('Chip do modulo', sel('chip', gps.CHIPS, cfg.get('chip', 'auto')),
                        'Automatico reconhece pelas frases: $GP = NEO-6M (GY-GPS6MU2), $GN = M8/M10 (BZ-251).') +
                  '<label class="row" style="margin:10px 0"><input type="checkbox" name="tx_fio"%s> o pad GPIO 42 (atras do XIAO) esta '
                  'ligado ao RX do modulo <span class="k">(para o A-GPS e mais Hz pela UART; no I2C nao precisa)</span></label>' % (
                      ' checked' if cfg.get('tx_fio') else '') +
                  campo('Posicoes por segundo', sel('hz', [(h, '%d Hz' % h) for h in gps.HZ], cfg.get('hz', 1)),
                        'Mais Hz = mapa mais liso. Pela UART precisa de 38400 baud; o NEO-6 vai ate 5 Hz.') +
                  '<b style="display:block;margin-top:18px">A-GPS e rede do celular</b>' +
                  '<label class="row" style="margin:10px 0"><input type="checkbox" name="agps"%s> antes de navegar, mandar hora, '
                  'posicao e (com token) o AssistNow ao modulo <span class="k">(fix em segundos)</span></label>' % (
                      ' checked' if cfg.get('agps', True) else '') +
                  campo('Token AssistNow Online', '<input type="password" name="agps_token" autocomplete="off" placeholder="%s" style="width:260px">'
                        ' <label class="row" style="display:inline-flex"><input type="checkbox" name="apagar_token"> apagar</label>' % (
                            'salvo (deixe vazio para manter)' if cfg.get('agps_token') else 'nenhum'),
                        'Gratis no portal Thingstream da u-blox (servico AssistNow). Sem token, o Mirim manda so a hora e a '
                        'posicao aproximada, que ja ajudam.') +
                  campo('Hotspot do celular (nome da rede)', '<input name="hotspot_ssid" maxlength="32" value="%s" style="width:220px">' % esc(
                      cfg.get('hotspot_ssid', '')), 'O Mirim tenta essa rede antes da do wifi.json.') +
                  campo('Senha do hotspot', '<input type="password" name="hotspot_senha" autocomplete="off" placeholder="%s" style="width:220px">' % (
                      'salva (deixe vazio para manter)' if cfg.get('hotspot_senha') else '')) +
                  '<b style="display:block;margin-top:18px">Bussola (QMC5883, como a do BZ-251)</b>' +
                  '<label class="row" style="margin:10px 0"><input type="checkbox" name="bussola"%s> usar a bussola, se estiver no I2C '
                  '<span class="k">(rumo certo mesmo parado)</span></label>' % (' checked' if cfg.get('bussola', True) else '') +
                  '<label class="row" style="margin:10px 0"><input type="checkbox" name="bussola_inv"%s> modulo preso de cabeca para baixo</label>' % (
                      ' checked' if cfg.get('bussola_inv') else '') +
                  campo('Declinacao magnetica (graus)', '<input name="declinacao" value="%s" style="width:90px">' % cfg.get('declinacao', -22.0),
                        'Brasilia: cerca de -22. Calibre no Mirim em Configurar o GPS > Calibrar a bussola.') +
                  '<b style="display:block;margin-top:18px">Navegacao</b>' +
                  campo('O mapa abre com', sel('norte', [('0', 'a direcao da bike para cima'), ('1', 'o norte para cima')],
                                               '1' if cfg['norte'] else '0'), 'No Mirim, a tecla N troca durante o passeio.') +
                  campo('Zoom inicial', sel('zoom', [(i, '%d%s' % (i, {0: ' (mais perto)', 2: ' (padrao)', 7: ' (mais longe)'}.get(i, '')))
                                                     for i in range(8)], cfg['zoom'])) +
                  campo('Rotas novas preferem', sel('perfil', [(k, v) for k, v in __import__('mapas').NOME_PERFIL.items()], cfg['perfil'])) +
                  '<label class="row" style="margin:12px 0"><input type="checkbox" name="recalcular"%s> saiu da rota: calcular de novo '
                  'ate o destino</label>' % (' checked' if cfg.get('recalcular', True) else '') +
                  '<label class="row" style="margin:12px 0"><input type="checkbox" name="gravar"%s> gravar os passeios no cartao '
                  '<span class="k">(para ver aqui e exportar em GPX)</span></label>'
                  '<div class="row"><button class="p">Salvar</button><a href="/gps">voltar</a></div></form>' % (' checked' if cfg['gravar'] else ''))
        corpo += ('<div class="card"><b>Testar o modulo</b><p class="dica" style="margin:4px 0 8px">Le o GPS por 5 segundos com a '
                  'configuracao salva e mostra o que chegou.</p><button id="tt">Testar agora</button><pre id="tr" style="display:none;margin-top:10px"></pre></div>')
        script = r'''<script>
const b=document.getElementById('tt'),o=document.getElementById('tr');
b.onclick=async()=>{b.disabled=true;o.style.display='block';o.textContent='lendo o GPS por 5 s...';
 try{const j=await (await fetch('/gps/testar',{method:'POST'})).json();
  o.textContent=j.erro?'ERRO: '+j.erro:`modulo: ${j.desc}\nbytes recebidos: ${j.bytes}   frases validas: ${j.frases}\nfix: ${j.fix?'sim':'nao'}   satelites: ${j.sats}   hdop: ${j.hdop}\n`+
   (j.lat!=null?`posicao: ${j.lat.toFixed(6)}, ${j.lon.toFixed(6)}   ${j.vel.toFixed(1)} km/h\n`:'')+(j.dica?'\n'+j.dica+'\n':'')+'\n'+j.ultimas.join('\n')}
 catch(e){o.textContent='sem resposta: '+e}b.disabled=false};
</script>'''
        return pagina('GPS: configuracao', corpo, '/gps', script)

    @app.route('/gps/testar', methods=['POST'])
    def gps_testar(req):
        import gps
        try:
            g = gps.GPS(None, gps.ler_cfg())
        except Exception as e:
            return {'erro': str(e)}
        frases = [0]
        orig = g._frase

        def conta(ln):
            antes = g.ultimas
            orig(ln)
            if g.ultimas is not antes:          # so as frases com checksum certo entram em ultimas
                frases[0] += 1
        g._frase = conta
        try:
            t0 = time.ticks_ms()
            while time.ticks_diff(time.ticks_ms(), t0) < 5000:
                g.atualizar()
                time.sleep_ms(100)
        finally:
            g.fechar()
        dica = ''
        if not g.bytes:
            dica = ('Nada chegou. Confira SDA/SCL e o endereco.' if g.i2c else
                    'Nada chegou. Confira o TX do modulo no pino escolhido, o GND e a alimentacao.')
        elif not frases[0]:
            dica = 'Chegam bytes, mas nenhuma frase valida: o baud deve estar errado.'
        elif not g.fix:
            dica = 'O modulo responde, mas ainda sem fix: leve a antena para o ceu aberto e espere alguns minutos.'
        return {'desc': g.desc, 'bytes': g.bytes, 'frases': frases[0], 'fix': g.fix, 'sats': g.sats, 'hdop': g.hdop,
                'lat': g.lat, 'lon': g.lon, 'vel': g.vel, 'ultimas': g.ultimas, 'dica': dica}

    @app.route('/gps/voltas')
    def gps_voltas(req):
        import mapas as M
        nome = req.args.get('r', '')
        if not _nome_ok(nome):
            return redirect('/gps')
        try:
            with open(_pasta() + '/' + nome + '_rota.json') as f:
                rj = json.load(f)
        except (OSError, ValueError):
            return redirect('/gps?msg=' + _q('A rota %s nao esta mais no cartao.' % nome))
        tr = M.Trilho(rj)
        n, L = M.trechos(tr.total)
        hist = M.historico(storage.MOUNT + PASSEIOS, nome, rj)
        best, rec = M.melhores(hist, n)
        ruas = tr.rua_de_cada(n, L)
        mapa = rj.get('mapa', '')
        try:
            os.stat(_pasta() + '/' + mapa + '.map')
        except OSError:
            mapa = ''
        corpo = CSS + '<p class="crumb"><a href="/gps">GPS</a> / <b>voltas na rota %s</b></p>' % esc(nome)
        comp = [h for h in hist if h['desempenho'].get('completo')]
        if not hist:
            corpo += ('<div class="card"><p style="margin:0">Nenhuma volta gravada nesta rota ainda.</p><p class="k" style="margin:6px 0 0">'
                      'No Mirim: GPS &rarr; Mapa e rota &rarr; escolha <b>%s</b> &rarr; <b>Pedalar e cronometrar</b>. A rota e dividida em '
                      '%d trechos de %d m e o Mirim marca o tempo de cada um. Passeios antigos feitos com esta rota escolhida '
                      'tambem aparecem aqui.</p></div>' % (esc(nome), n, L))
            return pagina('Voltas', corpo, '/gps')
        ult = hist[0]['desempenho']
        sub_ult = ''
        if ult.get('completo') and rec:
            sub_ult = 'recorde!' if ult['tempo_s'] <= rec + 0.5 else '+%s do recorde' % _dur(ult['tempo_s'] - rec)
        vs = [h['desempenho']['kmh'] for h in hist if h['desempenho'].get('n') == n]
        med_tr = []
        for i in range(n):
            xs = [v[i] for v in vs if v[i] is not None]
            med_tr.append(sum(xs) / len(xs) if xs else None)
        ok = [i for i in range(n) if med_tr[i] is not None]
        dificil = min(ok, key=lambda i: med_tr[i]) if ok else None
        facil = max(ok, key=lambda i: med_tr[i]) if ok else None
        dh = lambda h: h['inicio'][8:10] + '/' + h['inicio'][5:7]
        corpo += '<div class="g-k">%s%s%s%s%s</div>' % (
            cartao('voltas', '%d' % len(hist), '', '%d completas &middot; %.2f km' % (len(comp), tr.total / 1000)),
            cartao('recorde', _dur(rec) if rec else '-', 'vd', ('%.1f km/h &middot; %s' % (
                min(comp, key=lambda h: h['desempenho']['tempo_s'])['desempenho']['media'],
                dh(min(comp, key=lambda h: h['desempenho']['tempo_s'])))) if comp else ''),
            cartao('ultima', _dur(ult['tempo_s']) if ult.get('completo') else 'incompleta', 'am' if sub_ult.startswith('+') else 'vd', sub_ult),
            cartao('trecho mais lento', ('%d' % (dificil + 1)) if dificil is not None else '-', 'am',
                   ('%.1f km/h em media &middot; %s' % (med_tr[dificil], esc(ruas[dificil] or ''))) if dificil is not None else ''),
            cartao('trecho mais rapido', ('%d' % (facil + 1)) if facil is not None else '-', 'vd',
                   ('%.1f km/h em media &middot; %s' % (med_tr[facil], esc(ruas[facil] or ''))) if facil is not None else ''))
        corpo += ('<div class="card"><b>Tempo de cada volta</b> <span class="k" style="font-size:13px">(completas; clique numa barra)</span>'
                  '<svg id="gt" viewBox="0 0 640 190" style="width:100%%;display:block;margin-top:6px"></svg></div>'
                  '<div class="card"><div class="row" style="justify-content:space-between;align-items:center"><b>Volta no mapa</b>'
                  '<select id="qual"></select></div><p id="sel" style="margin:6px 0 8px"></p>'
                  '<div class="mapa-wrap"><canvas id="cv" style="cursor:grab"></canvas>'
                  '<div class="zoom"><button id="zi">+</button><button id="zo">&minus;</button></div></div>'
                  '<p class="dica" style="margin:6px 0 0">Cada trecho pintado pela velocidade da volta: laranja o mais lento, verde o mais rapido.</p></div>'
                  '<div class="card"><b>Velocidade por trecho (km/h)</b><div id="leg" style="margin-top:8px;font-size:13px"></div>'
                  '<svg id="gv" viewBox="0 0 640 220" style="width:100%%;display:block"></svg></div>'
                  '<h2>Trecho a trecho</h2><div class="card tbl" id="mz"></div>'
                  '<p class="k">%d trechos de %d m. Um trecho so conta quando a bike passa pelo comeco e pelo fim dele na rota; '
                  'se sair da rota, aquele trecho fica sem tempo.</p>' % (n, L))
        dados = '<script>const H=%s,BEST=%s,REC=%s,RUAS=%s,N=%d,LT=%.2f,TOTAL=%.1f,MAPA=%s,PASTA=%s,ROTA=%s;</script>' % (
            json.dumps(hist), json.dumps(best), json.dumps(rec), json.dumps(ruas), n, L, tr.total,
            json.dumps(mapa), json.dumps(_pasta()), json.dumps(nome))
        return pagina('Voltas', corpo, '/gps', dados + JS_MAPA + JS_VOLTAS)

    @app.route('/gps/passeio')
    def gps_passeio(req):
        n = req.args.get('p', '')
        if not _nome_passeio(n):
            return redirect('/gps')
        base = storage.MOUNT + PASSEIOS + '/' + n
        r = {}
        try:
            with open(base + '.json') as f:
                r = json.load(f)
        except (OSError, ValueError):
            pass
        mapa = r.get('mapa', '')
        try:
            os.stat(_pasta() + '/' + mapa + '.map')
        except OSError:
            mapa = ''
        corpo = CSS + '<p class="crumb"><a href="/gps">GPS</a> / <b>passeio %s</b></p>' % _quando(n)
        if r:
            corpo += '<div class="g-k">%s%s%s%s%s</div>' % (
                cartao('distancia', '%.2f km' % (r.get('metros', 0) / 1000), 'vd'),
                cartao('tempo', _dur(r.get('tempo_s', 0)), '', 'pedalando ' + _dur(r.get('mov_s', 0))),
                cartao('media', '%.1f km/h' % r.get('media', 0)), cartao('maxima', '%.1f km/h' % r.get('max', 0), 'am'),
                cartao('rota', r.get('rota') or 'livre', 'k'))
        dp = r.get('desempenho') or {}
        if dp.get('feitos'):
            ruas = dp.get('ruas') or [''] * dp['n']
            linhas = ''
            for i in range(dp['n']):
                t = dp['t'][i]
                mk = ' <span class="vd">&#9650; mais rapido</span>' if i == dp.get('rapido') else (
                    ' <span class="am">&#9660; mais lento</span>' if i == dp.get('lento') else '')
                linhas += '<tr><td>%d</td><td class="k">%s</td><td>%s</td><td>%s</td><td>%s</td></tr>' % (
                    i + 1, esc(ruas[i] if i < len(ruas) else ''), _dur(t) if t is not None else '-',
                    ('%.1f km/h' % dp['kmh'][i]) if dp['kmh'][i] is not None else '-', mk)
            corpo += ('<div class="card tbl"><div class="row" style="justify-content:space-between"><b>Trechos da rota %s</b>'
                      '<a href="/gps/voltas?r=%s">comparar com as outras voltas &rarr;</a></div>'
                      '<p class="k" style="margin:4px 0">%s &middot; %d trechos de %d m</p>'
                      '<table><tr><th>#</th><th>Rua</th><th>Tempo</th><th>Velocidade</th><th></th></tr>%s</table></div>') % (
                esc(r.get('rota', '')), esc(r.get('rota', '')),
                ('volta completa em %s, media %.1f km/h' % (_dur(dp['tempo_s']), dp['media'])) if dp.get('completo')
                else 'volta incompleta: %d de %d trechos' % (dp['feitos'], dp['n']), dp['n'], dp['L'], linhas)
        corpo += ('<div class="card" style="padding:10px"><div class="mapa-wrap"><canvas id="cv" style="cursor:grab"></canvas>'
                  '<div class="zoom"><button id="zi">+</button><button id="zo">&minus;</button></div></div>'
                  '<p class="dica" style="margin:6px 0 0">Cor da linha: laranja devagar, verde rapido.</p></div>'
                  '<div class="card"><b>Velocidade (km/h)</b><svg id="vel" viewBox="0 0 640 170" style="width:100%%;display:block;margin-top:6px"></svg></div>'
                  '<p id="st" class="k"><span class="esp"><i></i><i></i><i></i></span>carregando</p><p><a href="/gps/gpx?p=%s">&#8595; GPX</a> &middot; '
                  '<a href="/baixar?f=%s.csv">&#8595; CSV</a></p>' % (n, esc(base)))
        dados = '<script>const CSV=%s,MAPA=%s,PASTA=%s;</script>' % (
            json.dumps('/baixar?f=' + base + '.csv'), json.dumps(mapa), json.dumps(_pasta()))
        return pagina('Passeio', corpo, '/gps', dados + JS_MAPA + JS_PASSEIO)

    @app.route('/gps/gpx')
    def gps_gpx(req):
        import mapas, gps
        p, r = req.args.get('p', ''), req.args.get('r', '')
        try:
            if _nome_passeio(p):
                pts, tempos = [], []
                ano, mes, dia = int(p[:4]), int(p[4:6]), int(p[6:8])
                ant = -1
                fuso = int(gps.FUSO_H)
                with open(storage.MOUNT + PASSEIOS + '/' + p + '.csv') as f:
                    f.readline()
                    for ln in f:
                        v = ln.strip().split(',')
                        if len(v) < 5:
                            continue
                        h, mi, s = [int(x) for x in v[0].split(':')]
                        seg = h * 3600 + mi * 60 + s
                        if seg < ant:                                   # passou da meia-noite
                            dia += 1
                            a2, m2, d2 = gps._civil(gps._dias(ano, mes, dia - 1) + 1)
                            ano, mes, dia = a2, m2, d2
                        ant = seg
                        pts.append((float(v[1]), float(v[2]), v[4]))
                        tempos.append('%04d-%02d-%02dT%s%s%02d:00' % (ano, mes, dia, v[0], '-' if fuso < 0 else '+', abs(fuso)))
                corpo, nome = _gpx('Mirim ' + _quando(p), pts, 'trk', tempos), 'passeio_' + p + '.gpx'
            elif req.args.get('w'):
                pts = gps.ler_pontos()
                if not pts:
                    return redirect('/gps?msg=%s&e=1' % _q('Nenhum ponto marcado.'))
                corpo, nome = _gpx('Pontos do Mirim', pts, 'wpt'), 'pontos_mirim.gpx'
            elif mapas.nome_valido(r):
                with open(_pasta() + '/' + r + '_rota.json') as f:
                    d = json.load(f)
                corpo, nome = _gpx(r, [tuple(x) for x in d['pontos']], 'trk'), r + '.gpx'
            else:
                return redirect('/gps')
        except (OSError, ValueError, KeyError):
            return redirect('/gps?msg=%s&e=1' % _q('Arquivo nao encontrado.'))
        return Response(body=corpo, headers={'Content-Type': 'application/gpx+xml',
                                             'Content-Disposition': 'attachment; filename="%s"' % nome})

    @app.route('/api/gps')
    def gps_api(req):
        import mapas
        mps, rts = mapas.lista(_pasta()) if storage.mounted() else ([], [])
        return {'config': _cfg(), 'mapas': mps, 'rotas': rts,
                'passeios': [dict(r, nome=n) for n, r in _passeios()]}


def _xml(s):
    return str(s).replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;').replace('"', '&quot;')


AO_SALVAR = None      # o app GPS (Receber rota do celular) poe aqui uma funcao(nome) e fecha o servidor


def _q(s):
    out = []
    for ch in s.encode():
        c = chr(ch)
        out.append(c if (c.isalpha() and ch < 128) or c.isdigit() or c in '-_.~' else '%%%02X' % ch)
    return ''.join(out)
