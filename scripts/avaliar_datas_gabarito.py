from __future__ import annotations

import csv
import json
import os
import re
import sys
from datetime import date
from pathlib import Path, PureWindowsPath

os.environ.setdefault('OMP_THREAD_LIMIT', '1')

import cv2
import numpy as np
import pytesseract
from PIL import Image

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE))


def palavras(imagem, inicio, fim):
    largura, altura = imagem.size
    y0, y1 = int(altura * inicio), int(altura * fim)
    recorte = imagem.crop((0, y0, largura, y1)).convert('L')
    dados = pytesseract.image_to_data(
        recorte, lang='por', config='--psm 11',
        output_type=pytesseract.Output.DICT, timeout=30,
    )
    return [
        {
            't': re.sub(r'[^A-Z]', '', texto.upper()),
            'x': dados['left'][i], 'y': dados['top'][i] + y0,
            'w': dados['width'][i], 'h': dados['height'][i],
            'linha': tuple(dados[k][i] for k in (
                'block_num', 'par_num', 'line_num')),
        }
        for i, texto in enumerate(dados['text']) if texto.strip()
    ]


def regioes(imagem):
    largura, altura = imagem.size
    topo = palavras(imagem, 0, .30)
    titulos = []
    for a in topo:
        if a['t'] != 'DADOS':
            continue
        linha = sorted((b for b in topo if b['linha'] == a['linha']),
                       key=lambda b: b['x'])
        if [b['t'] for b in linha] == ['DADOS', 'DA', 'ENTREGA']:
            titulos.append((linha[0], linha[-1]))
    if len(titulos) != 1:
        return {}
    a, b = titulos[0]
    direita = b['x'] + b['w']
    escala = direita - a['x']
    base = max(a['y'] + a['h'], b['y'] + b['h'])
    assinaturas = [s for s in topo if s['t'] == 'ASSINATURA'
                   and s['x'] < a['x']
                   and .45 * escala < s['y'] - base < 1.2 * escala]
    if len(assinaturas) != 1:
        return {}
    gap = assinaturas[0]['y'] - base
    caixas = {'superior': (direita - .12 * escala, base + .40 * gap,
                           direita + 1.2 * escala, base + .90 * gap)}
    rodape = palavras(imagem, .70, 1)
    pares = [(s, f) for s in rodape if s['t'] == 'ASSINATURA'
             for f in rodape if f['t'] == 'FRETE'
             and abs(s['y'] - f['y']) < largura * .016
             and .27 * largura < f['x'] - s['x'] < .44 * largura]
    if len(pares) == 1:
        s, f = pares[0]
        escala = f['x'] - s['x']
        caixas['canhoto'] = (s['x'] - .90 * escala, s['y'] - .025 * escala,
                             s['x'] - .238 * escala, s['y'] + .135 * escala)
    resultado = {}
    for nome, (x0, y0, x1, y1) in caixas.items():
        bbox = (max(0, round(x0)), max(0, round(y0)),
                min(largura, round(x1)), min(altura, round(y1)))
        if bbox[2] > bbox[0] and bbox[3] > bbox[1]:
            resultado[nome] = bbox
    return resultado


def normalizar_data(texto):
    m = re.fullmatch(r'(\d{1,2})\s*[/.,-]\s*(\d{1,2})\s*[/.,-]\s*(\d{4})', texto.strip())
    if not m:
        return None
    dia, mes, ano = map(int, m.groups())
    try:
        return date(ano, mes, dia).isoformat()
    except ValueError:
        return None


def reconhecer(imagem):
    rgb = np.asarray(imagem).astype(np.int16)
    r, g, b = rgb.transpose(2, 0, 1)
    azul = np.where((b-r > 12) & (b-g > 8) & (r < 220), 0, 255).astype(np.uint8)
    azul = cv2.copyMakeBorder(azul, 20, 20, 20, 20, cv2.BORDER_CONSTANT, value=255)
    variacoes = {'cinza': np.asarray(imagem.convert('L')), 'azul': azul,
                 'azul_ampliada': cv2.resize(azul, None, fx=2, fy=2,
                                            interpolation=cv2.INTER_CUBIC)}
    leituras = []
    for nome, dados in variacoes.items():
        for psm in (7, 13):
            texto = pytesseract.image_to_string(
                dados, lang='por', timeout=15,
                config=f'--oem 3 --psm {psm} -c tessedit_char_whitelist=0123456789/.,-',
            ).strip()
            leituras.append({'tratamento': nome, 'psm': psm, 'texto': texto,
                             'data': normalizar_data(texto)})
    return leituras


def main():
    if os.name == 'nt':
        from services.ocr_engine import OCREngine
        OCREngine(language='por')._configure()
    cv2.setNumThreads(1)
    entrada = BASE / 'output' / 'date_regions_v3'
    saida = BASE / 'output' / 'date_benchmark'
    saida.mkdir(parents=True, exist_ok=True)
    relatorio = json.loads((entrada / 'relatorio_ocr_datas.json').read_text(encoding='utf-8'))
    mapa = {}
    for item in relatorio['resultados']:
        chave = (PureWindowsPath(item['arquivo']).name.casefold(), int(item['pagina']))
        if chave in mapa:
            raise ValueError(f'Nome e pagina ambiguos: {chave}')
        mapa[chave] = item
    resultados = []
    with (BASE / 'input' / 'gabarito_datas.csv').open(encoding='utf-8-sig', newline='') as arq:
        for linha in csv.DictReader(arq, delimiter=';'):
            arquivo, pagina = linha['arquivo'], int(linha['pagina'])
            esperada = date.fromisoformat(linha['data_real']).isoformat()
            registro = {'arquivo': arquivo, 'pagina': pagina, 'data_real': esperada,
                        'regioes': {}, 'candidatas': [], 'status': 'sem_regiao'}
            try:
                item = mapa[(arquivo.casefold(), pagina)]
                nome = PureWindowsPath(item['imagem_analisada']).name
                with Image.open(entrada / '_entrada_detector' / nome) as original:
                    imagem = original.convert('RGB')
                for tipo, bbox in regioes(imagem).items():
                    crop = imagem.crop(bbox)
                    destino = saida / f'{Path(nome).stem}_{tipo}.png'
                    crop.save(destino)
                    registro['regioes'][tipo] = {'bbox': bbox, 'imagem': str(destino),
                                                 'leituras': reconhecer(crop)}
                candidatas = sorted({l['data'] for r in registro['regioes'].values()
                                    for l in r['leituras'] if l['data']})
                registro['candidatas'] = candidatas
                if registro['regioes']:
                    if not candidatas:
                        registro['status'] = 'sem_data'
                    elif len(candidatas) > 1:
                        registro['status'] = 'ambiguo'
                    elif candidatas[0] == esperada:
                        registro['status'] = 'correto'
                    else:
                        registro['status'] = 'incorreto'
            except Exception as exc:
                registro['status'] = 'erro'
                registro['erro'] = str(exc)
            resultados.append(registro)
            print(f'Pagina {pagina}: {registro["status"]} | {registro["candidatas"]}')
    resumo = {'total': len(resultados), 'com_regiao': sum(bool(r['regioes']) for r in resultados),
              **{s: sum(r['status'] == s for r in resultados) for s in (
                  'correto', 'incorreto', 'ambiguo', 'sem_data', 'sem_regiao', 'erro')}}
    (saida / 'relatorio.json').write_text(json.dumps({'resumo': resumo, 'resultados': resultados},
                                                   ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(resumo, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
