"""Search-side signals. No translations of questions, answer keys or confidence scores."""
from collections import Counter
from functools import lru_cache
import hashlib
import json
from math import log
from pathlib import Path
import re

from .domain import normal

# Use the same typed literal parsers at candidate selection and when checking
# a model-rewritten query against the *original* user's constraints.
GAME_ID = re.compile(r'(?:games?(?:[_ ]?(?:pks?|ids?|numbers?|nos?\.?))?|比赛(?:编号)?|球赛编号)\s*[:#=]?\s*(\d{5,9})(?!\d)')
PLAYER_ID = re.compile(r'(?:mlbam(?:\s*ids?)?|(?:pitcher|player)[_ ]?(?:ids?|nos?\.?|numbers?)|球员编号|投手编号)\s*[:#=]?\s*(\d{4,9})(?!\d)')


def literal_ids(pattern,text):
    """Typed literals, including coordinated lists under one label. No inferred pairing."""
    q=query_form(text);ids=set()
    for m in pattern.finditer(q):
        ids.add(int(m[1]));pos=m.end()
        # Require the same ID width in an unlabeled tail: a season following a
        # six-digit game/MLBAM reference isn't another six-digit identifier.
        tail=re.compile(r'\s*(?:[,、，/&]|\band\b|和|与)\s*#?(\d{'+str(len(m[1]))+r'})(?!\d)')
        while item:=tail.match(q,pos):ids.add(int(item[1]));pos=item.end()
    return ids

# Common traditional/simplified character forms. Native text stays unchanged.
_SIMPLIFY = str.maketrans(
    '壘賽擊揮飛犧觸場盜雙殺數據檔欄編號區帶隊員聯獎勝負會揚術規則記錄資職傳種輪關係總計轉單庫標準點強樣屬側終結過濾測選類別導覽閱對應與為發動態幾個實際後進離頭時無測門長壓觀劃組間紀義稱獲屆於',
    '垒赛击挥飞牺触场盗双杀数据档栏编号区带队员联奖胜负会扬术规则记录资职传种轮关系总计转单库标准点强样属侧终结过滤测选类别导览阅对应与为发动态几个实际后进离头时无测门长压观划组间纪义称获届于')


def query_form(text):
    return normal(text).translate(_SIMPLIFY)


@lru_cache(maxsize=512)
def cjk_terms(text):
    return frozenset(span[i:i+2] for span in re.findall(r'[\u3400-\u9fff]+', query_form(text)) for i in range(len(span)-1))


@lru_cache(maxsize=1)
def research_terms():
    return json.loads((Path(__file__).with_name('knowledge_assets')/'research_terms.json').read_bytes())


def matches_alias(query,alias):
    # ASCII abbreviations are words, not substrings. CJK forms can occur in
    # an unsegmented sentence. A match suggests vocabulary, never identity.
    if not alias.isascii() and re.search(r'[\u3040-\u9fff]',alias):return normal(alias) in query
    return bool(re.search(r'(?<![a-z0-9])'+re.escape(normal(alias))+r'(?![a-z0-9])',query))


@lru_cache(maxsize=1)
def playbook():
    """Versioned method guidance, like the research vocabulary, not evidence rows."""
    raw=(Path(__file__).with_name('knowledge_assets')/'playbook.json').read_bytes()
    guide=json.loads(raw)
    return guide['edition']+':'+hashlib.sha256(raw).hexdigest()[:12],guide['methods']


def methods(query, *, field_sets=(), limit=2):
    """Rank concepts, not questions. Never form a field combination across tables."""
    edition,rows=playbook()
    def key(s):return re.sub(r'[-‐‑–]+',' ',query_form(s))
    q=key(query[:6000]);ranked=[]
    for row in rows:
        terms={key(alias) for alias in [row['title'],*row['aliases']]}
        lexical=sum(1+int(' ' in term) for term in terms if matches_alias(q,term))
        # Give relationships in a visible method a vote, especially at review
        # when the user didn't specify how to construct the population.
        structural=max((len(signal) for signal in row['signals'] if any(set(signal)<=fields for fields in field_sets)),default=0)
        score=2*min(lexical,4)+structural+10*(q==key(row['id']))
        if score:ranked.append((score,row))
    ranked.sort(key=lambda pair:-pair[0])
    return edition,[row for _,row in ranked[:limit]]


@lru_cache(maxsize=1)
def search_glosses():
    return json.loads((Path(__file__).with_name('search_assets')/'zh_sections.json').read_bytes())


def chinese_rank(query, records):
    """A parallel lexical field for a bounded set of sections in the same scope.

    An edited English body stops matching its parallel text automatically. Only
    native refs (never the gloss as a fact) travel to callers. No new encoder.
    """
    terms=cjk_terms(query);docs=[];glosses=search_glosses()
    for r in records:
        zh=glosses.get(hashlib.sha256(r['text'].encode()).hexdigest(),'')
        words=cjk_terms(' '.join([zh,r.get('zh',''),*r['aliases']]))
        if words:docs.append((r['id'],words))
    df=Counter(word for _,words in docs for word in words & terms)
    scored=[(sum(log((len(docs)+1)/(df[w]+.5)) for w in sorted(words & terms))/(1+len(words))**.25,key)
            for key,words in docs if words & terms]
    return [key for _,key in sorted(scored,key=lambda x:(-x[0],x[1]))]


# Search labels of the native observational projections, independent of any
# question. Exclude bound join slots from the residual match. In particular
# an MLBAM or game number is not support for an arbitrary property of it.
_SLOTS = {
    'years':'year years season seasons 年份 赛季 球季',
    'people':'participant pitcher player name identity 姓名 名字 投手 球员',
    'pid':'mlbam id identifier number player_id 编号 号码 标识符',
    'date':'date day when 日期 哪天',
    'game_pk':'game identifier game_pk gamepk 比赛编号 场次',
    'game_type':'competition series postseason stage round 阶段 轮次 季后赛',
    'club':'club team 球队 球团',
}


def anchor_only(query, row, *, game, pid, tokens):
    """An IR distinction, not an entailment veto. With a typed observation,
    rank the *unbound* property separately from the high-scoring join keys.
    Preserve a row matching only the latter as an inspectable research lead.
    """
    a=row['attributes']
    # Both observational projections have typed join keys. A key alone is
    # a legitimate directory lookup; a key plus an unmatched property is a lead.
    if not (a.get('game_pk') or a.get('name_seasons')):return False
    q=query_form(query);bound=set()
    if game:q=q.replace(game[0],' ');bound.add('game_pk')
    if pid:q=q.replace(pid[0],' ');bound.add('pid')
    for _,name in row['people']:
        n=normal(name)
        if n in q:q=q.replace(n,' ');bound.add('people')
    if not bound:return False
    labels={k:v for k,v in _SLOTS.items() if k in ('years','people','pid') or k in a}
    words=lambda s:{t for t in tokens(query_form(s)) if len(t)>1 and not t.isdecimal()}
    residual=words(q)
    if not residual:return False
    # 'when' is a stopword for BM25 but a field label for a dated join.
    if a.get('date') and re.search(r'\bwhen\b',q):return False
    projection=' '.join(v for k,v in labels.items() if k not in bound)+' '+a.get('relation','')
    if a.get('game_type'):projection+=' '+' '.join(v for v in row['aliases'] if not re.search(r'\d',v))
    return residual.isdisjoint(words(projection))
