#!/usr/bin/env python3
# metricas_claude.py — resume o uso do Claude Code (tokens, mensagens, sessoes, custo estimado)
# a partir dos registros locais em ~/.claude/projects/**/*.jsonl e manda para o Mirim.
#
# Uso:
#   python3 metricas_claude.py                      # mostra o resumo no terminal e grava metricas.json
#   python3 metricas_claude.py --mirim 192.168.1.50 # tambem envia para o cartao SD do Mirim (app Web no ar)
#   python3 metricas_claude.py --mirim 192.168.1.50 --cada 10   # reenvia a cada 10 minutos
#
# No Mirim, abra o app "Metricas" (ou ele le /sd/metricas.json automaticamente).
# Precos por milhao de tokens (editaveis): usados so para a ESTIMATIVA de custo.

import json, glob, os, sys, time, argparse
from datetime import datetime, timedelta, timezone
from collections import defaultdict

PRECOS = {   # (entrada, saida, leitura de cache, escrita de cache) em US$ por 1M tokens
    'opus':   (15.0, 75.0, 1.5, 18.75),
    'sonnet': (3.0, 15.0, 0.3, 3.75),
    'haiku':  (0.8, 4.0, 0.08, 1.0),
    'fable':  (15.0, 75.0, 1.5, 18.75),
    'mythos': (15.0, 75.0, 1.5, 18.75),
}
DIAS = 30


def preco(modelo):
    m = (modelo or '').lower()
    for k, v in PRECOS.items():
        if k in m:
            return v
    return (3.0, 15.0, 0.3, 3.75)


def coletar(raiz):
    por_dia = defaultdict(lambda: {'in': 0, 'out': 0, 'cr': 0, 'cw': 0, 'msgs': 0, 'custo': 0.0, 'sessoes': set()})
    por_modelo = defaultdict(lambda: {'in': 0, 'out': 0, 'cr': 0, 'cw': 0, 'msgs': 0, 'custo': 0.0})
    por_hora = [0] * 24
    limite = datetime.now(timezone.utc) - timedelta(days=DIAS)
    arquivos = glob.glob(os.path.join(raiz, 'projects', '**', '*.jsonl'), recursive=True)
    for arq in arquivos:
        sessao = os.path.basename(arq)[:8]
        try:
            with open(arq, encoding='utf-8', errors='replace') as f:
                for linha in f:
                    if '"usage"' not in linha:
                        continue
                    try:
                        j = json.loads(linha)
                    except ValueError:
                        continue
                    if j.get('type') != 'assistant':
                        continue
                    u = j.get('message', {}).get('usage')
                    if not u:
                        continue
                    ts = j.get('timestamp', '')
                    try:
                        quando = datetime.fromisoformat(ts.replace('Z', '+00:00'))
                    except ValueError:
                        continue
                    if quando < limite:
                        continue
                    local = quando.astimezone()
                    dia = local.strftime('%Y-%m-%d')
                    modelo = j.get('message', {}).get('model') or '?'
                    i, o = u.get('input_tokens', 0), u.get('output_tokens', 0)
                    cr, cw = u.get('cache_read_input_tokens', 0), u.get('cache_creation_input_tokens', 0)
                    pi, po, pcr, pcw = preco(modelo)
                    custo = (i * pi + o * po + cr * pcr + cw * pcw) / 1e6
                    for d in (por_dia[dia], por_modelo[modelo]):
                        d['in'] += i; d['out'] += o; d['cr'] += cr; d['cw'] += cw; d['msgs'] += 1; d['custo'] += custo
                    por_dia[dia]['sessoes'].add(sessao)
                    por_hora[local.hour] += o
        except OSError:
            pass
    dias = []
    hoje = datetime.now().date()
    for n in range(DIAS - 1, -1, -1):
        d = (hoje - timedelta(days=n)).strftime('%Y-%m-%d')
        v = por_dia.get(d, {'in': 0, 'out': 0, 'cr': 0, 'cw': 0, 'msgs': 0, 'custo': 0.0, 'sessoes': set()})
        dias.append({'dia': d, 'in': v['in'], 'out': v['out'], 'cr': v['cr'], 'cw': v['cw'], 'msgs': v['msgs'],
                     'sessoes': len(v['sessoes']), 'custo': round(v['custo'], 2)})
    modelos = [{'modelo': m.replace('claude-', ''), **{k: (round(v, 2) if k == 'custo' else v) for k, v in d.items()}}
               for m, d in sorted(por_modelo.items(), key=lambda kv: -kv[1]['out'])]
    return {'gerado': datetime.now().strftime('%Y-%m-%d %H:%M'), 'dias': dias, 'modelos': modelos, 'horas': por_hora,
            'arquivos': len(arquivos)}


def resumo(m):
    def soma(ds, k):
        return sum(d[k] for d in ds)
    for rot, n in (('Hoje', 1), ('7 dias', 7), ('30 dias', 30)):
        ds = m['dias'][-n:]
        print('%-8s msgs %6d  sessoes %3d  entrada %10s  saida %9s  cache %10s  ~US$ %.2f' % (
            rot, soma(ds, 'msgs'), soma(ds, 'sessoes'), f"{soma(ds, 'in') + soma(ds, 'cw'):,}", f"{soma(ds, 'out'):,}",
            f"{soma(ds, 'cr'):,}", soma(ds, 'custo')))
    print('Modelos:', ', '.join('%s (%d msgs, ~US$ %.2f)' % (x['modelo'], x['msgs'], x['custo']) for x in m['modelos']) or '-')


def enviar(m, host):
    import urllib.request
    dados = json.dumps(m).encode()
    url = 'http://%s/api/upload?p=/sd&name=metricas.json' % host
    req = urllib.request.Request(url, data=dados, method='PUT', headers={'Content-Type': 'application/octet-stream'})
    with urllib.request.urlopen(req, timeout=20) as r:
        print('Enviado para o Mirim:', r.read().decode()[:80])


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('--raiz', default=os.path.expanduser('~/.claude'), help='pasta .claude (padrao ~/.claude)')
    ap.add_argument('--mirim', help='IP do Mirim com o app Web aberto, para enviar o metricas.json')
    ap.add_argument('--cada', type=int, default=0, help='reenviar a cada N minutos')
    ap.add_argument('--saida', default='metricas.json')
    a = ap.parse_args()
    while True:
        m = coletar(a.raiz)
        with open(a.saida, 'w') as f:
            json.dump(m, f)
        print('%s  (%d arquivos de sessao lidos)' % (m['gerado'], m['arquivos']))
        resumo(m)
        if a.mirim:
            try:
                enviar(m, a.mirim)
            except Exception as e:
                print('Nao consegui enviar ao Mirim:', e)
        if not a.cada:
            break
        time.sleep(a.cada * 60)