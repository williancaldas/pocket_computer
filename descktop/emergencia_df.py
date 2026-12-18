#!/usr/bin/env python3
# /// script
# requires-python = ">=3.11"
# dependencies = ["openpyxl"]
# ///
# emergencia_df.py — prepara no PC os dados do app SOS DF do Mirim
#
#   uv run descktop/emergencia_df.py              gera os dois arquivos em sd/emergencia/
#   uv run descktop/emergencia_df.py --so ssp     so as ocorrencias (ou: --so locais)
#   uv run descktop/emergencia_df.py --osm x.json usa uma resposta do Overpass ja baixada
#
# locais.json      saude: API aberta do CNES (Ministerio da Saude); delegacias, PM e bombeiros: OpenStreetMap
# seguranca.json   planilhas do Balanco Criminal da SSP-DF, uma por regiao administrativa
# Depois copie a pasta para /sd/emergencia/ no cartao (ou pelo app Web, aba Arquivos).
#
# Dados do OpenStreetMap (c) colaboradores, licenca ODbL. Ocorrencias: CODAC/SGI/SSP-DF.

import argparse, datetime, io, json, os, re, sys, time, types
import urllib.parse, urllib.request

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(RAIZ, 'system'))
st = types.ModuleType('storage')                       # o do Mirim fala com o cartao SD
st.MOUNT = os.path.join(RAIZ, 'sd')
sys.modules['storage'] = st
import emergencia_dados as D  # noqa: E402
import mapas  # noqa: E402

SSP = 'https://www.ssp.df.gov.br'
OVERPASS = 'https://overpass-api.de/api/interpreter'
CAIXA = '(-16.05,-48.29,-15.5,-47.3)'


def pegar(url, dados=None, tentativas=6):
    for i in range(tentativas):
        try:
            rq = urllib.request.Request(url, data=dados, headers={'User-Agent': mapas.AGENTE})
            return urllib.request.urlopen(rq, timeout=90).read()
        except OSError as e:
            if i == tentativas - 1:
                raise
            print('  tentando de novo (%s)' % e)
            time.sleep(5 * (i + 1))


# ---------------- policia e bombeiros (OpenStreetMap) ----------------
def do_osm(el):
    """Elemento do OpenStreetMap -> registro, ou None. Ficam de fora os postos comunitarios (PCS), que em boa
    parte nao funcionam mais, os predios administrativos e o que nao tem nome."""
    t = el['tags']
    nome = mapas.sem_acento(re.sub('[ºª°]', 'a', t.get('name') or ''))
    u = nome.upper() + (' DCA' if 'DCA' in (t.get('short_name') or '') else '')
    p = el.get('center') or el
    if t['amenity'] == 'fire_station':
        if re.search('CAMINHOES|APROS|SAMU', u):
            return None
        tipo = 'bomb'
        m = re.search(r'(\d+)[AO]?\s*(?:GBM|GRUPAMENTO|BATALHAO|COMPANHIA|CRI)', u)
        nome = 'Bombeiros' + (' - %so GBM' % int(m[1]) if m else '')
    elif re.search(r'\bDEAM\b|ATENDIMENTO A MULHER', u):
        tipo, nome = 'dp', 'DEAM - Delegacia da Mulher'
    elif re.search(r'\bDCA\b|CRIANCA E DO ADOLESCENTE', u):
        tipo, nome = 'dp', 'DCA - Crianca e Adolescente'
    elif re.search(r'\d+[AO]?\s*(?:DP\b|DELEGACIA)', u):
        tipo, nome = 'dp', '%da Delegacia (DP)' % int(re.search(r'(\d+)[AO]?\s*(?:DP\b|DELEGACIA)', u)[1])
    elif u.startswith('DELEGACIA DE POLICIA'):
        tipo, nome = 'dp', 'Delegacia de Policia'
    elif 'PCS' not in u and re.search(r'BPM|BATALHAO|CPMIND|CIPM|COMPANHIA', u):
        tipo = 'pm'
        m = re.search(r'(\d+)[AO]?\s*(BPM|BATALHAO|CPMIND|CIPM|COMPANHIA)', u)
        nome = 'PM' + (' - %s%s %s' % (int(m[1]), 'a' if 'COMP' in m[2] or 'CP' in m[2] or 'CIP' in m[2] else 'o', {'BATALHAO': 'BPM', 'COMPANHIA': 'Companhia'}.get(m[2], m[2])) if m else
                       ' - BOPE' if 'BOPE' in u else ' - Batalhao do Guara' if 'GUARA' in u else '')
    else:
        return None
    fone = re.sub(r'^\+?55\s*', '', (t.get('phone') or t.get('contact:phone') or '').split(';')[0])
    end = D.titulo(t.get('addr:street'))
    return [tipo, nome[:60], end[:70], D.titulo(t.get('addr:suburb'))[:30], D.telefone(fone), round(p['lat'], 5),
            round(p['lon'], 5), 1 if t.get('opening_hours') == '24/7' else 0, '', 0]


def tipo_num(nome):
    return any(c.isdigit() for c in nome)


def policia_bombeiros(arquivo=None):
    q = '[out:json][timeout:60];(nwr[amenity=police]%s;nwr[amenity=fire_station]%s;);out tags center;' % (CAIXA, CAIXA)
    if arquivo:
        with open(arquivo, 'rb') as f:
            corpo = f.read()
    else:
        corpo = pegar(OVERPASS, urllib.parse.urlencode({'data': q}).encode())
    els = json.loads(corpo)['elements']
    out = []
    achados = [r for r in (do_osm(e) for e in els) if r]
    achados.sort(key=lambda r: -(2 * bool(r[4]) + bool(r[2])))            # o registro mais completo primeiro
    for r in achados:
        for o in out:                                                     # o mesmo lugar marcado duas vezes
            m = D.distancia(r[5], r[6], o[5], o[6])
            if r[0] == o[0] and (m < 150 or (r[1] == o[1] and m < 2500 and (tipo_num(r[1]) or 'DCA' in r[1]))):
                break
        else:
            out.append(r)
    return out


# ---------------- ocorrencias (SSP-DF) ----------------
NOMES = {'Homicídio Consumado': 'Homicidio', 'Feminicídio Consumado': 'Feminicidio',
         'Latrocínio (Roubo Seg. Morte)': 'Latrocinio', 'Lesão Corporal Seg. de Morte': 'Lesao seg. de morte',
         'Roubo a Transeunte': 'Roubo a pedestre', 'Roubo de Veículo': 'Roubo de veiculo',
         'Roubo em Transporte Coletivo': 'Roubo em onibus', 'Roubo em Comércio': 'Roubo em comercio',
         'Roubo em Residência': 'Roubo em casa', 'Furto em Veículo': 'Furto em veiculo',
         'Tentativa de Homicídio': 'Tent. homicidio', 'Tentativa de Feminicídio': 'Tent. feminicidio',
         'Tentativa de Latrocínio': 'Tent. latrocinio', 'Estupro de Vulnerável': 'Estupro vulneravel',
         'Tráfico de Drogas': 'Trafico de drogas', 'Uso e Porte de Drogas': 'Uso de drogas',
         'Posse/Porte de Arma de Fogo': 'Arma de fogo', 'Localização de Veículo': 'Veiculo localizado'}


def planilha(dados):
    """Uma planilha do Balanco Criminal -> (titulo, ano, data, meses, {natureza: [jan, fev, ...]})."""
    import openpyxl
    ws = openpyxl.load_workbook(io.BytesIO(dados), data_only=True).active
    ls = list(ws.iter_rows(values_only=True))
    nome = next(str(c) for r in ls for c in r if c and 'BALANÇO CRIMINAL' in str(c)).split('•')[1].strip()
    obs = ' '.join(str(c) for r in ls for c in r if c and 'Dados do ano' in str(c))
    ano, d, m, a = re.search(r'Dados do ano (\d{4}).*?(\d\d)/(\d\d)/(\d{4})', obs).groups()
    cab = next(i for i, r in enumerate(ls) if any(str(c).strip().upper() == 'JAN' for c in r if c))
    col = {str(c).strip().upper(): i for i, c in enumerate(ls[cab]) if c}
    meses = [k for k in ('JAN', 'FEV', 'MAR', 'ABR', 'MAI', 'JUN', 'JUL', 'AGO', 'SET', 'OUT', 'NOV', 'DEZ') if k in col]
    cn = next(i for k, i in col.items() if 'NATUREZA' in k)
    v = {}
    for r in ls[cab + 1:]:
        n = r[cn]
        if not n or r[col['TOTAL']] is None or 'TOTAL' in str(r[0] or '') or str(n).startswith('TOTAL'):
            continue
        q = [int(r[col[k]]) if isinstance(r[col[k]], (int, float)) else 0 for k in meses]
        if sum(q) != int(r[col['TOTAL']]):
            raise ValueError('%s, %s: os meses somam %d e o total diz %s' % (nome, n, sum(q), r[col['TOTAL']]))
        v[str(n).replace('*', '').strip()] = q
    return nome, int(ano), '%s-%s-%s' % (a, m, d), len(meses), v


def ocorrencias():
    pag = pegar(SSP + '/dados-por-regiao-administrativa/').decode()
    links = dict.fromkeys(re.findall(r'/documents/d/ssp/(?:[a-z]+-ra_\d+_|00_distrito_federal_balanco_criminal_oficial_)'
                                     r'[^"]*xlsx[^"]*', pag))
    por = {}                                                              # ano -> {regiao: dados}
    info = {}
    for i, l in enumerate(links):
        nome, ano, data, n, v = planilha(pegar(SSP + l))
        print('  %d/%d %s %d (%d meses)' % (i + 1, len(links), nome, ano, n))
        if nome in por.setdefault(ano, {}):
            raise ValueError('%s %d aparece duas vezes' % (nome, ano))
        por[ano][nome] = v
        if info.setdefault(ano, (data, n)) != (data, n):
            raise ValueError('%s %d tem outra data ou outros meses: %s' % (nome, ano, (data, n)))
    ano = max(por)
    ant = por.get(ano - 1, {})
    if set(por[ano]) != set(ant):
        raise ValueError('regioes diferentes nos dois anos: %s' % (set(por[ano]) ^ set(ant)))
    df = next(k for k in por[ano] if 'DISTRITO FEDERAL' in k)
    nat = list(por[ano][df])

    def curto(k):
        m = re.match(r'RA\s+[IVXLC]+\s*[-–]\s*(.*)', k)
        if k == df:
            return 'Distrito Federal'
        n = m[1] if m else k
        return 'Plano Piloto' if 'PLANO PILOTO' in n else D.titulo(n).replace('Scia', 'SCIA')
    regs = {curto(k): [[v[n] for n in nat], [ant[k][n] for n in nat]] for k, v in por[ano].items()}
    for a, i in ((ano, 0), (ano - 1, 1)):                                 # confere: regioes x total do DF
        for j, n in enumerate(nat):
            s = sum(sum(v[i][j]) for k, v in regs.items() if k != 'Distrito Federal')
            t = sum(regs['Distrito Federal'][i][j])
            if s != t:
                print('  aviso: %s em %d: regioes somam %d, DF %d' % (n, a, s, t))
    return {'ano': ano, 'meses': info[ano][1], 'extraido': info[ano][0], 'naturezas': [NOMES.get(n) or mapas.sem_acento(n) for n in nat],
            'regioes': regs}


def main():
    ap = argparse.ArgumentParser(description='Prepara os dados do app SOS DF')
    ap.add_argument('--so', choices=('ssp', 'locais'))
    ap.add_argument('--osm', help='resposta do Overpass ja baixada (o servidor publico vive cheio)')
    a = ap.parse_args()
    if a.so != 'ssp':
        pb = policia_bombeiros(a.osm)
        sd = D.baixar_saude(lambda t: print('  ' + t))
        hoje = datetime.date.today().isoformat()
        D.gravar('locais.json', {'saude': hoje, 'osm': hoje, 'locais': sd + pb})
        print('locais.json: %d de saude, %d de policia e bombeiros' % (len(sd), len(pb)))
    if a.so != 'locais':
        d = ocorrencias()
        D.gravar('seguranca.json', d)
        print('seguranca.json: %d regioes, %d naturezas, %d (%d meses)' % (len(d['regioes']) - 1, len(d['naturezas']), d['ano'], d['meses']))


if __name__ == '__main__':
    main()
