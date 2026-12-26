"""Project-authored MLB search vocabulary and bounded display editions."""
from .domain import normal
from .knowledge_query import matches_alias, research_terms

# These abbreviations identify search candidates. Engines can use other codes;
# verify actual values and the period before applying a filter.
CLUBS = {
    'ARI':'Arizona Diamondbacks', 'ATL':'Atlanta Braves', 'BAL':'Baltimore Orioles',
    'BOS':'Boston Red Sox', 'CHC':'Chicago Cubs', 'CWS':'Chicago White Sox',
    'CIN':'Cincinnati Reds', 'CLE':'Cleveland Guardians', 'COL':'Colorado Rockies',
    'DET':'Detroit Tigers', 'HOU':'Houston Astros', 'KC':'Kansas City Royals',
    'LAA':'Los Angeles Angels', 'LAD':'Los Angeles Dodgers', 'MIA':'Miami Marlins',
    'MIL':'Milwaukee Brewers', 'MIN':'Minnesota Twins', 'NYM':'New York Mets',
    'NYY':'New York Yankees', 'ATH':'Athletics', 'PHI':'Philadelphia Phillies',
    'PIT':'Pittsburgh Pirates', 'SD':'San Diego Padres', 'SF':'San Francisco Giants',
    'SEA':'Seattle Mariners', 'STL':'St. Louis Cardinals', 'TB':'Tampa Bay Rays',
    'TEX':'Texas Rangers', 'TOR':'Toronto Blue Jays', 'WSH':'Washington Nationals',
}
ALIASES = {'CHW':'CWS', 'KCR':'KC', 'SDP':'SD', 'SFG':'SF', 'TBR':'TB', 'WSN':'WSH', 'AZ':'ARI'}


def candidates(query):
    words=normal(query).replace('.','').split()
    if not words:return []
    code=ALIASES.get(query.strip().upper(),query.strip().upper())
    result=[]
    for key,name in CLUBS.items():
        label=normal(name).replace('.','').split()
        if (code==key or words==label[:len(words)] or words==label[-len(words):]
                or any(normal(query)==normal(alias) for alias in research_terms()['clubs'][key].split())):
            result.append({'name':name,'abbreviation':key})
    return result


def vocabulary(text):
    q=normal(text);terms=research_terms()
    clubs={}
    for code,aliases in terms['clubs'].items():
        codes=[code,*(short for short,key in ALIASES.items() if key==code)]
        labels=aliases.split()
        if any(matches_alias(q,a) for a in [CLUBS[code],*codes,*labels,*(a.replace('-',' ') for a in labels if '-' in a)]):
            clubs[code]=CLUBS[code]
    concepts=[hint for aliases,hint in terms['concepts'] if any(matches_alias(q,a) for a in aliases.split())]
    return {k:v for k,v in [('possible_MLB_clubs',dict(list(clubs.items())[:6])),('terms',concepts[:5])] if v}


# Contemporary directory keys stay fixed. A dated name and its display
# abbreviation belong to one edition, independent of park or roster claims.
# See docs/visual/LINEUPS.md for the period and sources.
HISTORICAL = {
    'ATH': ((2024, 'OAK', 'Oakland Athletics'),),
    'CLE': ((2021, 'CLE', 'Cleveland Indians'),),
    'MIA': ((2011, 'FLA', 'Florida Marlins'),),
    'LAA': ((1996, 'CAL', 'California Angels'), (2004, 'ANA', 'Anaheim Angels'),
            (2015, 'LAA', 'Los Angeles Angels of Anaheim')),
    'TB': ((2007, 'TB', 'Tampa Bay Devil Rays'),),
    'WSH': ((2004, 'MON', 'Montreal Expos'),),
}
PAST_CODES = {abbr:club for club, spans in HISTORICAL.items() for _,abbr,_ in spans if abbr != club}

# Editorial location aliases. Shared markets need a club-specific name.
# These are display keys, never permission to filter an analytical source.
LOCATIONS = {
    'ARI':'亚利桑那 亞利桑那 凤凰城 鳳凰城', 'ATL':'亚特兰大 亞特蘭大', 'BAL':'巴尔的摩 巴爾的摩',
    'BOS':'波士顿 波士頓', 'CIN':'辛辛那提', 'CLE':'克利夫兰 克利夫蘭',
    'COL':'科罗拉多 科羅拉多 丹佛', 'DET':'底特律', 'HOU':'休斯顿 休斯頓 休士顿 休士頓 休斯敦',
    'KC':'堪萨斯城 堪薩斯城 堪萨斯市 堪薩斯市', 'LAA':'Anaheim 安纳海姆 安納海姆 安那罕',
    'MIA':'Miami 迈阿密 邁阿密 迈阿密地区 邁阿密地區', 'MIL':'密尔沃基 密爾沃基 密爾瓦基',
    'MIN':'明尼苏达 明尼蘇達 明尼阿波利斯', 'PHI':'费城 費城', 'PIT':'匹兹堡 匹茲堡',
    'SD':'圣迭戈 聖地牙哥 圣地亚哥', 'SF':'旧金山 舊金山 三藩市', 'SEA':'西雅图 西雅圖',
    'STL':'圣路易斯 聖路易斯 聖路易', 'TB':'坦帕湾 坦帕灣 坦帕湾区 坦帕灣區',
    'TEX':'德克萨斯 德克薩斯 德州', 'TOR':'多伦多 多倫多',
}
ERA_NAMES = {
    'Oakland Athletics':'奥克兰 奧克蘭 屋仑 屋崙',
    'Montreal Expos':'蒙特利尔 蒙特利爾 蒙特婁 博览会 博覽會',
    'Washington Nationals':'华盛顿 華盛頓',
    'Florida Marlins':'佛罗里达 佛羅里達 佛州',
    'Cleveland Indians':'印第安人',
    'Tampa Bay Devil Rays':'魔鬼鱼 魔鬼魚',
    'California Angels':'加利福尼亚 加利福尼亞 加州',
}


def canonical(code):
    return PAST_CODES.get(code, ALIASES.get(code, code))


def edition(code, year=None):
    """Modern crosswalk. Unsupported years must not acquire a modern label."""
    key = canonical(code)
    if year is not None:
        start = {'MIA':1993, 'COL':1993, 'ARI':1998, 'TB':1998, 'CLE':1915, 'ATH':1968}.get(key, 1977)
        if not start <= year <= 2026:
            raise ValueError('unsupported team season')
        for last, abbr, name in HISTORICAL.get(key, ()):
            if year <= last:
                return key, abbr, name
    return key, key, CLUBS[key]


def display_labels(code, year):
    """Exact names, era-specific nicknames and unambiguous locations only."""
    key, abbr, name = edition(code, year)
    labels = [name, abbr]
    shortened = name.split(' of Anaheim')[0]
    parts = shortened.split()
    if len(parts)>1:
        words = 2 if shortened.endswith((' Sox',' Jays',' Devil Rays')) else 1
        place = ' '.join(parts[:-words])
        labels.append(' '.join(parts[-words:]))
        if place not in ('New York','Los Angeles','Chicago'):
            labels.append(place)
    if name==CLUBS[key]:
        labels.extend(k for k,v in ALIASES.items() if v==key)
    labels.extend(LOCATIONS.get(key,'').split())
    labels.extend(ERA_NAMES.get(name,'').split())
    aliases=[a for a in research_terms()['clubs'][key].split() if any('ぁ'<=c<='鿿' for c in a)]
    if name==CLUBS[key] or key in ('MIA','ATH','LAA'):
        labels.extend(a for a in aliases if key!='TB' or a not in ('魔鬼鱼','魔鬼魚'))
        place=shortened.rsplit(' ',words)[0] if len(parts)>1 else ''
        if place in ('New York','Chicago','Los Angeles'):
            cities={'New York':'纽约 紐約','Chicago':'芝加哥','Los Angeles':'洛杉矶 洛杉磯'}[place]
            labels.extend(c+a for c in cities.split() for a in aliases)
    return list(dict.fromkeys(labels))


def badge_options(question, needs=None):
    """Match labeled presentation assets to explicit user scope, without inferring a club."""
    import re
    if needs is not None and not any(v.get('kind') in ('identity','team') for v in needs):
        return []
    years = sorted({int(y) for y in re.findall(r'(?<!\d)(?:19|20)\d{2}(?!\d)',question)})
    if needs is None and not years:
        return []
    query=normal(question)
    matches = []
    for year in years[:6] or [None]:
        for code in CLUBS:
            try:
                labels = display_labels(code,year)
            except ValueError:
                continue
            if alias:=next((label for label in sorted(labels,key=len,reverse=True)
                            if matches_alias(query,label)),None):
                matches.append(dict(team=code,year=year,label=labels[0],abbreviation=labels[1],alias=alias))
    return sorted(matches,key=lambda m:query.find(normal(m['alias'])))[:30]
