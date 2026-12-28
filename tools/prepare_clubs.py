"""Project the existing dated club directory for the offline visual library."""
import json
from pathlib import Path

from ballagent import teams


OUTPUT = Path(__file__).resolve().parents[1] / 'ballagent/ui/assets/club-eras.json'


def periods():
    result = {}
    for code in teams.CLUBS:
        spans = result[code] = []
        for year in range(1915, 2027):
            try:
                _, abbreviation, name = teams.edition(code, year)
            except ValueError:
                continue
            if spans and spans[-1][1] == year-1 and spans[-1][2:] == [abbreviation, name]:
                spans[-1][1] = year
            else:
                spans.append([year, year, abbreviation, name])
    return result


if __name__ == '__main__':
    OUTPUT.write_text(json.dumps(periods(), ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
