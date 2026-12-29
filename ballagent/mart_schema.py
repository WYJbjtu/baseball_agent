"""Single curated field contract used at materialization, query and publication."""
from hashlib import sha256
import json
from . import mart_catalog, mart_identity

FIELDS = mart_catalog.FIELDS | mart_identity.FIELDS
GRAINS = mart_catalog.GRAINS | mart_identity.GRAINS
JOINS = mart_catalog.JOINS | mart_identity.JOINS
ORDER = mart_catalog.ORDER | mart_identity.ORDER
VERSION = 'mart-1'
SCHEMA = sha256(json.dumps([FIELDS, GRAINS, JOINS, ORDER], separators=(',', ':')).encode()).hexdigest()


def schema(name):
    import pyarrow as pa
    types = {'VARCHAR': pa.string(), 'BOOLEAN': pa.bool_(), 'DATE': pa.date32(),
             'BIGINT': pa.int64(), 'DOUBLE': pa.float64(), 'SMALLINT': pa.int16(), 'INTEGER': pa.int32()}
    return pa.schema([(k, types[field[0]]) for k, field in FIELDS[name].items()])


def pin(report, name):
    """Season-local dependencies, except the identity dimension's edition-wide spans."""
    inputs = [VERSION, SCHEMA, report['partition'], report['logs'],
              [v for k,v in sorted(report['files'].items()) if k.startswith(('logs_', 'fielding_', 'player_seasons_'))]]
    if name == mart_identity.NAME:
        inputs.append(report['identity_digest'])
    return sha256(json.dumps(inputs, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
