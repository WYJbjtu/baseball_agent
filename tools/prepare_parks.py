"""Build the dated, project-drawn ballpark atlas: python -m tools.prepare_parks."""
import argparse
import json
from math import sqrt
from pathlib import Path

from ballagent.teams import CLUBS


OUTPUT = Path(__file__).resolve().parents[1] / 'ballagent/ui/assets/parks.json'
AS_OF = '2025-09-28'
SEASON = int(AS_OF[:4])
TEAM_SOURCE = f'https://statsapi.mlb.com/api/v1/teams?sportId=1&season={SEASON}&hydrate=venue(fieldInfo,location)'

# Project palette, not official swatches. Stable club keys survive changes of abbreviation.
# Code: (MLBAM team, MLBAM venue, ink, accent)
CLUB_IDS = {
    'ARI': (109, 15, '8B2030', 'D8B983'),
    'ATL': (144, 4705, '182B4B', 'C22A3F'),
    'ATH': (133, 2529, '114F40', 'F4BA24'),
    'BAL': (110, 2, '272729', 'D45C23'),
    'BOS': (111, 3, '112943', 'B32B3E'),
    'CHC': (112, 17, '123F7A', 'CA3140'),
    'CIN': (113, 2602, 'AE1931', '282A2B'),
    'CLE': (114, 5, '152F50', 'C5373A'),
    'COL': (115, 19, '372968', 'B8BCCA'),
    'CWS': (145, 4, '24262A', 'A8ACB2'),
    'DET': (116, 2394, '122D4C', 'E46433'),
    'HOU': (117, 2392, '113050', 'E76C34'),
    'KC': (118, 7, '194683', 'B8A06E'),
    'LAA': (108, 1, 'A72337', '143251'),
    'LAD': (119, 22, '144F93', 'C72C39'),
    'MIA': (146, 4169, '173749', '09A3C6'),
    'MIL': (158, 32, '142E49', 'EAB338'),
    'MIN': (142, 3312, '132D49', 'C43341'),
    'NYM': (121, 3289, '194982', 'EB7230'),
    'NYY': (147, 3313, '182D48', 'A6ABB2'),
    'PHI': (143, 2681, 'B22839', '174C82'),
    'PIT': (134, 31, '282C2F', 'F0BB28'),
    'SD': (135, 2680, '392C21', 'F1BB31'),
    'SEA': (136, 680, '16334F', '0C837E'),
    'SF': (137, 2395, '2B2927', 'EC6C2B'),
    'STL': (138, 2889, 'AB223D', 'F2BE38'),
    'TB': (139, 2523, '15385F', '77BBDC'),
    'TEX': (140, 5325, '164686', 'C23942'),
    'TOR': (141, 14, '1D528E', 'CF3647'),
    'WSH': (120, 3309, 'A92339', '192F53'),
}

# Do not project these 2025 identities/fields backward through venue switches.
PRIOR_HOME = {
    'ATH': {'season': 2024, 'id': 10, 'name': 'Oakland Coliseum', 'teamName': 'Oakland Athletics'},
    'TB': {'season': 2024, 'id': 12, 'name': 'Tropicana Field', 'teamName': 'Tampa Bay Rays'},
}


def foul_line(lf, rf, shape):
    """Original schematic railings, clockwise from RF to LF. Widths are not measurements."""
    left, back, right = shape

    def side(depth, width, sign):
        corner = round(depth / sqrt(2))
        return [(sign * x, y) for x, y in [
            (corner + 1, corner - 16), (corner - 29, corner - 29 - width),
            (111, 111 - width), (49, 34 - round(back * .82)), (27, 8 - back),
        ]]

    return side(rf, right, 1) + [(0, -back)] + side(lf, left, -1)[::-1]


def park(code, name, city, bearing, depths, gaps, corners, rail, feature, reference=None):
    """Landmark distances are separate from our chosen angles and connecting corners."""
    venue = CLUB_IDS[code][1]
    angles = [-45, gaps[0], 0, gaps[1], 45]
    anchors = [(a, d) for a, d in zip(angles, depths, strict=True) if d is not None]
    primary = f'https://statsapi.mlb.com/api/v1/venues/{venue}?season={SEASON}&hydrate=location,fieldInfo'
    return {
        'id': venue, 'team': code, 'name': name, 'city': city,
        'period': f'{SEASON} regular season', 'season': SEASON,
        'dimensions': depths, 'landmarkAngles': angles, 'bearing': bearing,
        'wall': sorted(anchors + corners), 'foul': foul_line(depths[0], depths[-1], rail),
        'feature': feature, 'accuracy': 'schematic',
        'source': 'https://www.mlb.com/' + reference if reference else primary,
        'venueSource': primary,
    }


# Each plan: reference distances (ft LF/LC/CF/RC/RF); approximate LC/RC angles;
# additional wall corners (angle/depth); illustrative rail widths; field notes.
# Never substitute an interpolated value for a missing reported dimension.
PARKS = [
    park('ARI', 'Chase Field', 'Phoenix', 0,
         [328, 412, 407, 414, 335], (-11, 11),
         [(-32, 376), (-17, 381), (-9, 401), (9, 401), (17, 382), (32, 376)],
         (57, 64, 57), 'A pair of deep shoulders flank center. The pool sits beyond right-center.'),
    park('ATL', 'Truist Park', 'Cumberland', 145,
         [335, 385, 400, 375, 325], (-19, 23),
         [(-33, 375), (-25, 377), (-10, 402), (7, 403), (14, 388), (36, 353)],
         (39, 52, 44), 'More depth in the left-center gap than in right-center.'),
    park('ATH', 'Sutter Health Park', 'West Sacramento', 46,
         [330, 380, 403, 380, 325], (-21, 21),
         [(-34, 359), (-9, 397), (-5, 404), (5, 404), (11, 395), (30, 365)],
         (45, 54, 47), 'The Athletics moved here from Oakland for 2025. Also home to the River Cats.',
         'news/athletics-west-sacramento-ballpark-frequently-asked-questions'),
    park('BAL', 'Oriole Park at Camden Yards', 'Baltimore', 31,
         [333, 376, 410, 373, 318], (-20, 22),
         [(-34, 373), (-33, 361), (-29, 374), (-14, 399), (-6, 412), (9, 406), (31, 353)],
         (42, 54, 40), 'The left-field wall moved closer for 2025, retaining a jog near the corner.',
         'news/orioles-camden-yards-left-field-wall-modifications'),
    park('BOS', 'Fenway Park', 'Boston', 45,
         [310, 379, 390, 380, 302], (-17, 23),
         [(-8, 388), (4, 391), (6, 420), (13, 391), (31, 371), (38, 350), (42, 334)],
         (27, 49, 31), 'Green Monster in left. The Triangle reaches 420 ft just right of straightaway center.',
         'redsox/ballpark/information/guide'),
    park('CHC', 'Wrigley Field', 'Chicago', 37,
         [355, 368, 400, 368, 353], (-25, 25),
         [(-38, 359), (-13, 394), (-8, 404), (8, 404), (13, 394), (38, 358)],
         (29, 52, 31), 'Ivy-covered brick walls and unusually deep foul poles on both lines.'),
    park('CIN', 'Great American Ball Park', 'Cincinnati', 122,
         [328, 379, 404, 370, 325], (-20, 23),
         [(-36, 362), (-31, 362), (-8, 401), (4, 405), (10, 394), (32, 354)],
         (46, 56, 43), 'A shallower gap on the Ohio River side in right-center.'),
    park('CLE', 'Progressive Field', 'Cleveland', 0,
         [325, 410, 405, 375, 325], (-10, 23),
         [(-29, 370), (-19, 377), (-7, 404), (7, 408), (16, 389), (38, 348)],
         (51, 59, 44), 'The high wall in left runs toward a deep pocket left of center.'),
    park('COL', 'Coors Field', 'Denver', 4,
         [347, 420, 415, 424, 350], (-12, 12),
         [(-27, 390), (-17, 402), (-8, 414), (8, 414), (19, 401), (29, 375)],
         (53, 59, 51), 'Both deep outfield pockets extend beyond the 415 ft center-field mark.'),
    park('CWS', 'Rate Field', 'Chicago', 127,
         [330, 377, 400, 372, 335], (-22, 23),
         [(-36, 352), (-16, 389), (-6, 402), (6, 402), (15, 390), (36, 355)],
         (58, 61, 59), 'Broad center field between two nearly level power alleys.'),
    park('DET', 'Comerica Park', 'Detroit', 150,
         [342, 370, 412, 365, 330], (-26, 28),
         [(-18, 390), (-16, 384), (-6, 414), (7, 415), (17, 388), (32, 364)],
         (48, 60, 52), 'Center moved in for 2023; the wall from center through right was lowered.',
         'news/tigers-changing-outfield-dimensions-at-comerica-park'),
    park('HOU', 'Daikin Park', 'Houston', 343,
         [315, 366, 409, 370, 326], (-24, 23),
         [(-33, 337), (-32, 354), (-13, 399), (-7, 412), (7, 412), (11, 390), (33, 348)],
         (34, 55, 38), 'The Crawford Boxes shorten left. Left-center ranges from 366 to 399 ft.',
         'astros/ballpark/information/facts-and-figures'),
    park('KC', 'Kauffman Stadium', 'Kansas City', 46,
         [330, 385, 410, 385, 330], (-22, 22),
         [(-37, 352), (-29, 371), (-14, 400), (-7, 408), (7, 408), (14, 400), (29, 371), (37, 352)],
         (64, 66, 64), 'A symmetric outfield arc with fountains beyond the fence.'),
    park('LAA', 'Angel Stadium', 'Anaheim', 44,
         [330, 389, 396, 365, 330], (-17, 25),
         [(-34, 347), (-20, 390), (-9, 400), (9, 400), (17, 373), (35, 348)],
         (57, 64, 50), 'The rock formation sits behind the deeper left-center alley.'),
    park('LAD', 'Dodger Stadium', 'Los Angeles', 26,
         [330, 385, 395, 385, 330], (-21, 21),
         [(-35, 354), (-29, 371), (-11, 394), (-5, 396), (5, 396), (11, 394), (29, 371), (35, 354)],
         (49, 56, 49), 'Mirror-image power alleys with pavilions beyond both corners.'),
    park('MIA', 'loanDepot park', 'Miami', 128,
         [344, 386, 407, 392, 335], (-20, 19),
         [(-34, 366), (-13, 398), (-6, 410), (8, 407), (26, 378), (32, 363)],
         (39, 54, 40), 'A broad right-center alley under a retractable roof.'),
    park('MIL', 'American Family Field', 'Milwaukee', 129,
         [344, 371, 400, 374, 345], (-24, 24),
         [(-35, 355), (-17, 390), (-8, 403), (8, 403), (17, 390), (35, 358)],
         (52, 58, 52), 'Nearly matched corners under a fan-shaped retractable roof.'),
    park('MIN', 'Target Field', 'Minneapolis', 129,
         [339, 377, 404, 367, 328], (-22, 24),
         [(-32, 360), (-15, 385), (-9, 409), (5, 406), (13, 380), (34, 352)],
         (43, 53, 37), 'High right-field wall below the overhanging seating section.'),
    park('NYM', 'Citi Field', 'Queens', 13,
         [335, 370, 408, 380, 330], (-23, 21),
         [(-32, 358), (-14, 385), (-8, 411), (8, 411), (15, 383), (30, 370), (36, 350)],
         (40, 55, 43), 'The right-center gap is deeper than its counterpart in left.',
         'mets/ballpark/information/guide'),
    park('NYY', 'Yankee Stadium', 'Bronx', 75,
         [318, 399, 408, 385, 314], (-17, 19),
         [(-31, 359), (-23, 382), (-7, 411), (7, 411), (26, 357), (35, 332)],
         (44, 54, 39), 'A short porch in right contrasts with the long reach to left-center.'),
    park('PHI', 'Citizens Bank Park', 'Philadelphia', 9,
         [329, 374, 401, 369, 330], (-26, 26),
         [(-21, 387), (-18, 381), (-11, 409), (-7, 404), (7, 404), (15, 390), (36, 350)],
         (41, 55, 41), 'Monty’s Angle makes a sharp change of depth to the left of center.',
         'phillies/ballpark/information/guide'),
    park('PIT', 'PNC Park', 'Pittsburgh', 116,
         [325, 389, 399, 375, 320], (-21, 23),
         [(-32, 362), (-11, 410), (-9, 398), (9, 403), (16, 389), (35, 349)],
         (38, 51, 38), 'A 410 ft notch in left-center, opposite the high Clemente Wall in right.',
         'pirates/ballpark/features'),
    park('SD', 'Petco Park', 'San Diego', 0,
         [336, 386, 396, 391, 322], (-20, 18),
         [(-39, 340), (-31, 370), (-8, 400), (8, 400), (23, 376), (29, 372), (34, 346)],
         (33, 54, 45), 'The Western Metal Supply Co. building forms the left-field corner.'),
    park('SEA', 'T-Mobile Park', 'Seattle', 49,
         [331, 390, 405, 387, 327], (-18, 19),
         [(-35, 354), (-28, 373), (-9, 402), (7, 406), (14, 393), (28, 367), (38, 345)],
         (51, 57, 44), 'A deep center-field backdrop beneath a sliding, open-sided roof.'),
    park('SF', 'Oracle Park', 'San Francisco', 85,
         [339, 399, 391, 415, 309], (-13, 13),
         [(-29, 354), (-7, 392), (7, 394), (22, 365), (34, 337)],
         (41, 52, 35), 'Triples Alley cuts deep into right-center before the wall runs toward McCovey Cove.',
         'giants/ballpark/information/guide'),
    park('STL', 'Busch Stadium', 'St. Louis', 62,
         [336, 375, 400, 375, 335], (-23, 23),
         [(-32, 362), (-13, 396), (-5, 401), (5, 401), (13, 396), (32, 362)],
         (47, 55, 48), 'Balanced power alleys, with the Gateway Arch visible beyond the outfield.'),
    park('TB', 'George M. Steinbrenner Field', 'Tampa', 60,
         [318, None, 408, None, 314], (None, None),
         [(-32, 355), (-18, 395), (-6, 410), (6, 410), (19, 382), (32, 342)],
         (55, 60, 52), 'Temporary 2025 home in Tampa. The two lines and center match Yankee Stadium.',
         'news/rays-2025-steinbrenner-field'),
    park('TEX', 'Globe Life Field', 'Arlington', 30,
         [329, 372, 407, 374, 326], (-25, 24),
         [(-34, 354), (-16, 383), (-10, 410), (-4, 408), (7, 410), (15, 387), (34, 349)],
         (48, 57, 48), 'Deep center opens up between two shallower alleys under a retractable roof.'),
    park('TOR', 'Rogers Centre', 'Toronto', 345,
         [328, 368, 400, 359, 328], (-27, 28),
         [(-32, 358), (-18, 381), (-12, 398), (-6, 402), (6, 402), (12, 392), (18, 372), (35, 352)],
         (45, 54, 45), 'Rebuilt in 2023 with unequal walls. The inner power alleys reach 381 and 372 ft.',
         'news/rogers-centre-s-new-outfield-dimensions-announced'),
    park('WSH', 'Nationals Park', 'Washington', 28,
         [336, 377, 402, 370, 335], (-22, 24),
         [(-35, 362), (-27, 367), (-14, 388), (-7, 405), (7, 405), (16, 380), (36, 353)],
         (42, 54, 42), 'Similar foul lines frame a slightly shorter alley toward right.'),
]


def catalog():
    teams = []
    for code, (team_id, venue_id, ink, accent) in CLUB_IDS.items():
        team = {
            'id': team_id, 'code': code, 'franchise': f'club:{team_id}', 'name': CLUBS[code],
            'color': '#' + ink, 'accent': '#' + accent, 'venue': venue_id, 'season': SEASON,
        }
        if code in PRIOR_HOME:
            team['priorHome'] = PRIOR_HOME[code]
        teams.append(team)
    return {
        'asOf': AS_OF, 'source': TEAM_SOURCE,
        'accuracy': 'Reported distances in feet. Approximate headings; schematic wall and foul territory, not surveyed.',
        'teams': teams, 'parks': PARKS,
    }


def serialize():
    # Keep geometry arrays inline so reviews show which outlines changed.
    data = catalog()
    prefix = {k: v for k, v in data.items() if k not in ('teams', 'parks')}
    parts = [json.dumps(prefix, ensure_ascii=False, indent=2)[:-2]]
    for key in ('teams', 'parks'):
        rows = ',\n    '.join(json.dumps(v, ensure_ascii=False) for v in data[key])
        parts.append(f'  "{key}": [\n    {rows}\n  ]')
    return ',\n'.join(parts) + '\n}\n'


def compare_venues(records):
    """Flag changes for human review; never apply upstream dimensions automatically."""
    parks = {p['team']: p for p in PARKS}
    by_id = {t['id']: t for t in records}
    if len(by_id) != len(records):
        raise ValueError('Use a single season with unique team IDs')
    fields = ('leftLine', 'leftCenter', 'center', 'rightCenter', 'rightLine')
    for code, (team_id, venue_id, _, _) in CLUB_IDS.items():
        team = by_id.pop(team_id, None)
        if team is None:
            yield f'{code}: missing team {team_id}'
            continue
        venue = team['venue']
        if venue['id'] != venue_id:
            yield f"{code}: venue {venue_id} -> {venue['id']}; new geometry required"
            continue
        p = parks[code]
        distances = [venue['fieldInfo'].get(k) for k in fields]
        angle = venue['location'].get('azimuthAngle')
        for key, incoming in [('name', venue['name']), ('dimensions', distances),
                              ('bearing', None if angle is None else round(angle))]:
            if incoming != p[key]:
                yield f"{code}: {key} {p[key]} -> {incoming}"
    for team_id in sorted(by_id):
        yield f'Unknown team ID: {team_id}'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument('--check', action='store_true', help='fail if the packaged atlas is stale')
    group.add_argument('--compare', type=Path, help='review a private venue reference JSON, without writing')
    args = parser.parse_args()
    if args.compare:
        records = json.loads(args.compare.read_text(encoding='utf-8'))['teams']
        for change in compare_venues(records):
            print(change)
        return
    content = serialize()
    if args.check:
        if not OUTPUT.exists() or OUTPUT.read_text(encoding='utf-8') != content:
            raise SystemExit('Run python -m tools.prepare_parks to update the packaged atlas')
    elif not OUTPUT.exists() or OUTPUT.read_text(encoding='utf-8') != content:
        OUTPUT.parent.mkdir(parents=True, exist_ok=True)
        OUTPUT.write_text(content, encoding='utf-8')
    print(f'{AS_OF}: {len(CLUB_IDS)} teams, {len(PARKS)} parks')


if __name__ == '__main__':
    main()
