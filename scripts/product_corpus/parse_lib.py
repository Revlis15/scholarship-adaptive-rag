"""RAW -> sanitized product JSON (same schema as the current product documents). Deterministic, no model, no network.
Every block keeps an exact locator (HTML: XPath of the element; PDF: page + bbox). Nothing is added to the source text."""
import re, unicodedata
from lxml import html
BLOCK={'p','li','h1','h2','h3','h4','h5','h6','tr','td','th','div','table','ul','ol','tbody','thead','section','article','blockquote','figure','figcaption','dd','dt','dl'}
URL=re.compile(r'(?:https?://|www\.)[^\s<>"\'，；]+|\b(?:[a-z0-9-]+\.)+(?:edu\.(?:vn|tw)|ac\.(?:uk|jp)|edu\.pl|gle|ly|com|org|tw|pl)(?:/[^\s<>"\']*)?\b',re.I)
MAIL=re.compile(r'[A-Za-z0-9._%+\'-]+\s?@\s?[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+')
PHONE=re.compile(r'(?<![\d/.,])(?:\(?\+?\d{1,3}\)?[\s.-]{0,2})?(?:\(?\d{2,5}\)?[\s.-]?){2,4}\d{2,4}(?:,?\s?(?:#|ext\.?|máy lẻ)\s?\d+(?:\s?(?:hoặc|or|,|/)\s?\d{3,5})*)?(?![\d/])',re.I)
PHONE_CUE=re.compile(r'(tel|phone|điện thoại|hotline|mobile|đt|sđt|zalo|whatsapp|line id|fax)\b[^\n]{0,60}',re.I)
CAP=r"[A-ZĐÀ-Ỹ][\w'’.-]*"
HON=re.compile(rf"(?:\b(?:Asst\.?|Assoc\.?|Associate|Assistant|Distinguished|Chair)\s+)*\b(?:Prof(?:essor)?\.?|Dr\.?|Mr\.?|Ms\.?|Mrs\.?|Miss)\s*(?:Dr\.?\s*)?{CAP}(?:[ -]{CAP}){{0,3}}|\b(?:PGS\.?\s*TS\.?|GS\.?\s*TS\.?|PGS\.?|GS\.?|TS\.?|ThS\.?|KS\.?|TSKH\.?)\s*{CAP}(?:\s+{CAP}){{1,4}}|\b(?:[Tt]hầy|[Cc]ô|Ông|Bà|ông|bà|Anh|Chị)\s+{CAP}(?:\s+{CAP}){{1,4}}")
def clean(s): return ' '.join(unicodedata.normalize('NFC',s).replace('\u200b','').replace('\ufeff','').replace('\xa0',' ').split())
SEEN=set()
def mask(s, extra=()):
    c={}
    def sub(rx,tag,s,test=None):
        def f(m):
            if test and not test(m.group(0)): return m.group(0)
            if 'NAME' in tag: SEEN.add(m.group(0))
            c[tag]=c.get(tag,0)+1; return f'[{tag}]'
        return rx.sub(f,s)
    s=sub(MAIL,'REDACTED_EMAILS',s); s=sub(URL,'REDACTED_URLS',s)
    for rx in extra: s=sub(re.compile(rx),'REDACTED_PERSON_NAME_CANDIDATES',s)
    s=sub(HON,'REDACTED_HONORIFIC_NAMES',s)
    if PHONE_CUE.search(s) or re.search(r'\(?\+\d{2}',s):
        s=sub(PHONE,'REDACTED_PHONE_CANDIDATE',s,lambda x:len(re.sub(r'\D','',x))>=8 and not re.fullmatch(r'\s*\d{1,2}[./-]\d{1,2}[./-]\d{4}\s*',x))
    return s,c
def html_blocks(data, root_xpath, drop=()):
    doc=html.document_fromstring(data,parser=html.HTMLParser(encoding='utf-8')); tree=doc.getroottree()
    roots=doc.xpath(root_xpath); assert len(roots)==1,(root_xpath,len(roots)); root=roots[0]
    skip={e for x in drop for e in root.xpath(x)}|set(root.xpath('.//script|.//style|.//noscript|.//button|.//form|.//nav'))
    out=[]
    # inline content as (text, locator of its text node); a <br> ends a line
    def toks(e):
        n=0
        if e.text: n+=1; yield e.text,f'{tree.getpath(e)}/text()[{n}]'
        for k in e:
            if isinstance(k.tag,str) and k not in skip:
                if k.tag=='br': yield None,None
                else: yield from toks(k)
            if k.tail: n+=1; yield k.tail,f'{tree.getpath(e)}/text()[{n}]'
    def lines(tokens,kind,whole=None):
        ls=[[]]
        for t,l in tokens:
            if t is None: ls.append([])
            else: ls[-1].append((t,l))
        ls=[x for x in ls if clean(''.join(t for t,_ in x))]
        for x in ls: add(kind,''.join(t for t,_ in x),whole if whole and len(ls)==1 else next(l for t,l in x if clean(t)))
    def has_block(e): return any(isinstance(k.tag,str) and k.tag in BLOCK and k not in skip for k in e.iterdescendants())
    def add(kind,text,loc,cells=None):
        text=clean(text)
        if text: out.append({'kind':kind,'text':text,'locator':loc,**({'cells':cells} if cells else {})})
    def walk(e):
        if e in skip or not isinstance(e.tag,str): return
        if e.tag=='tr':
            cs=[];col=0
            for k in e:
                if k.tag in('td','th'):
                    span=k.get('colspan'); row=k.get('rowspan')
                    c={'text':clean(inline_all(k)),'locator':tree.getpath(k)}
                    if span and span.isdigit() and span!='1': c['colspan']=span
                    if row and row.isdigit() and row!='1': c['rowspan']=row
                    cs.append(c)
            add('tr',' | '.join(c['text'] for c in cs if c['text']),tree.getpath(e),cs); return
        if not has_block(e): lines(toks(e),e.tag if e.tag in BLOCK else 'text',tree.getpath(e)); return
        # mixed container: runs of direct inline content between child blocks
        run=[]; n=0
        def flush(): lines(list(run),'text'); run.clear()
        if e.text: n+=1; run.append((e.text,f'{tree.getpath(e)}/text()[{n}]'))
        for k in e:
            if isinstance(k.tag,str) and k not in skip:
                if k.tag=='br': run.append((None,None))
                elif k.tag in BLOCK or has_block(k): flush(); walk(k)
                else: run.extend(toks(k))
            if k.tail: n+=1; run.append((k.tail,f'{tree.getpath(e)}/text()[{n}]'))
        flush()
    def inline_all(e):
        t=[e.text or '']
        for k in e:
            if k in skip or not isinstance(k.tag,str): t.append(k.tail or ''); continue
            b=k.tag in BLOCK or k.tag=='br'; t+= [' ' if b else '',inline_all(k),' ' if b else '',k.tail or '']
        return ''.join(t)
    walk(root); return out,clean(inline_all(root))
# page edges can come out as -0.00006 pt by rounding; the locator contract needs values >= 0
def box(b): return [max(0.0,float(x)) for x in b]
def pdf_blocks(path,columns={}):
    # columns: {page: [(top, bottom, x_split)]} regions with two side-by-side columns, read left then right
    import pdfplumber
    out=[];raw=[]
    with pdfplumber.open(path) as pdf:
        for pn,page in enumerate(pdf.pages,1):
            raw.append(page.extract_text() or ''); items=[]
            tabs=[t for t in page.find_tables() if len(t.rows)>1 or len([c for c in t.rows[0].cells if c])>1]
            tabs=[t for t in tabs if not any(o is not t and o.bbox[0]<=t.bbox[0]+1 and o.bbox[1]<=t.bbox[1]+1 and o.bbox[2]>=t.bbox[2]-1 and o.bbox[3]>=t.bbox[3]-1 and (o.bbox!=t.bbox) for o in tabs)]
            for ti,t in enumerate(tabs,1):
                data=t.extract()
                for ri,(row,vals) in enumerate(zip(t.rows,data)):
                    cells=[]
                    for ci,(bb,v) in enumerate(zip(row.cells,vals)):
                        if bb is None or v is None: continue
                        cells.append({'text':clean(v),'locator':{'page':pn,'bbox':box(bb),'table':ti,'row':ri,'column':ci},'row':ri,'column':ci})
                    text=' | '.join(c['text'] for c in cells if c['text'])
                    if text:
                        bb=box(row.bbox); items.append((bb[1],{'page':pn,'kind':'tr','text':text,'locator':{'page':pn,'bbox':bb,'table':ti,'row':ri},'bbox':bb,'cells':cells}))
            def outside(o):
                y=(o['top']+o['bottom'])/2; x=(o['x0']+o['x1'])/2
                return not any(t.bbox[0]<=x<=t.bbox[2] and t.bbox[1]<=y<=t.bbox[3] for t in tabs)
            body=page.filter(lambda o: o['object_type']!='char' or outside(o)); reg0=columns.get(pn,[])
            side=lambda o:next((1 if (o['x0']+o['x1'])/2>=x else 0 for top,bot,x in reg0 if top<=o['top']<bot),0)
            parts=[body.filter(lambda o:o['object_type']!='char' or side(o)==0),body.filter(lambda o:o['object_type']!='char' or side(o)==1)] if reg0 else [body]
            for l in [l for part in parts for l in part.extract_text_lines(return_chars=False)]:
                if clean(l['text']):
                    bb=box([l[k] for k in('x0','top','x1','bottom')]); items.append((bb[1],{'page':pn,'kind':'line','text':clean(l['text']),'locator':{'page':pn,'bbox':bb,'unit':'pdf_points'},'bbox':bb}))
            reg=columns.get(pn,[])
            order=lambda y,b:next(((top,1 if b['bbox'][0]>=x else 0,y) for top,bot,x in reg if top<=y<bot),(y,0,y))
            out+= [b for _,b in sorted(items,key=lambda x:order(*x))]
    return out,raw
