import json
from pathlib import Path
W=Path(__file__).resolve().parents[2]/'work/literature_seoul_modu_20261024'
p=W/'external_seed.json'; rows=json.loads(p.read_text(encoding='utf-8')); by={r['key']:r for r in rows}
by['X02']['pdf_url']='https://nvfw.org/sites/nvfw.org/files/Abstract_DvdF2024_Hrabanek_Hamann.pdf'
by['X06'].update(authors='Juyeon Cho;Rebecca Tollan',result='실험에서 주격 목적어 구문은 대격 목적어 구문보다 수용성이 낮았다. 코퍼스의 주격 목적어는 주제 표지 주어와 주로 결합하여, 실험과 실제 사용의 맥락 차이를 드러냈다.',evidence='출판사 본문·초록')
by['R04'].update(authors='Daniel Schweizer;Suzy Ahn;Harim Kwon',result='어두에서는 파열과 F0·H1–H2, 어중에서는 폐쇄 유성성과 파열 길이가 대조에 기여했다. 위치별로 단서의 상대적 역할이 달랐다.')
by['G01']['pdf_url']='https://web.stanford.edu/~jurafsky/bell09.pdf'
by['G03'].update(pdf_url='https://sites.socsci.uci.edu/~rfutrell/teaching/itl-davis/readings/jaeger2010redundancy.pdf',evidence='출판사 초록·저자 논문 본문',result='정보량이 큰 보문 시작부에서 that을 남기는 경향이 나타나 정보밀도 균등화 가설을 지지했다.')
by['G06'].update(pdf_url='https://www.stgries.info/research/2006_DivjakGries_WaysOfTrying_CLLT.pdf',corpus='Amsterdam Corpus;Russian National Corpus;웹 보완',evidence='저자 공개 논문 서지·초록')
by['G13']['authors']='大村舞;若狭絢;松田寛;浅原正幸'
by['G16']['pdf_url']='https://ojs.ual.es/ojs/index.php/ORALIA/article/download/8333/7165/30100'
by['G17'].update(title='Variantes léxicas del español hablado en Tunja dentro del marco del proyecto Preseea: una muestra',authors='Donald Freddy Calderón Noguera;Marcelo Sibel Salcedo Cely',pdf_url='https://www.redalyc.org/pdf/3222/322227522002.pdf',url='https://revistas.uptc.edu.co/index.php/linguistica_hispanica/article/view/410')
if 'G21' not in by:rows.append(dict(key='G21',authors='Arnulf Deppermann;Thomas Schmidt',year=2014,title='Gesprächsdatenbanken als methodisches Instrument der Interaktionalen Linguistik – Eine exemplarische Untersuchung auf Basis des Korpus FOLK in der Datenbank für Gesprochenes Deutsch (DGD2)',language='독일어',target_language='독일어',corpus='FOLK;DGD2',topic='담화·상호작용·코퍼스 방법',method='대화 코퍼스 검색과 상호작용 사례의 순차적 분석을 연결',result='코퍼스의 변이·조건 검색을 개별 사례 분석과 연결해 가설과 증거 묶음을 단계적으로 다듬는 방법을 제시했다.',url='https://ids-pub.bsz-bw.de/files/2222/Deppermann_Schmidt_Gespr%C3%A4chsdatenbanken_als_methodisches_Instrument_2014.pdf',pdf_url='https://ids-pub.bsz-bw.de/files/2222/Deppermann_Schmidt_Gespr%C3%A4chsdatenbanken_als_methodisches_Instrument_2014.pdf',group='다른 언어권',application='발화·대화 단위와 앞뒤 맥락을 보존하여 정량 검색과 질적 검수를 연결',evidence='기관 저장소 논문·결론'))
p.write_text(json.dumps(rows,ensure_ascii=False,indent=2),encoding='utf-8')
print(len(rows))
