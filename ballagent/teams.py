"""Project-authored MLB search vocabulary, not a roster or a time-series crosswalk."""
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
