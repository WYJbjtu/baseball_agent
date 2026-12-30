"""Inert JSON trees. Paths address content only, never a workspace envelope."""
from copy import deepcopy
from math import isfinite
import re

MAX_NODES = 8192
MAX_DEPTH = 16
MAX_BYTES = 98304
PAGE_BYTES = 6000


def validate(value):
    remaining = MAX_NODES

    def visit(node, depth):
        nonlocal remaining
        remaining -= 1
        if depth > MAX_DEPTH or remaining < 0:
            raise ValueError('research tree exceeds depth or node capacity')
        if type(node) is dict:
            for key, child in node.items():
                if type(key) is not str or len(key) > 128:
                    raise ValueError('expected short string key')
                key.encode()
                visit(child, depth + 1)
        elif type(node) is list:
            for child in node:
                visit(child, depth + 1)
        elif type(node) is str:
            if len(node.encode()) > 4096:
                raise ValueError('split long strings into smaller observations')
        elif node is None or type(node) is bool:
            return
        elif type(node) is int and node.bit_length() <= 256:
            return
        elif type(node) is not float or not isfinite(node):
            raise ValueError('expected finite JSON data')
    visit(value, 0)
    return value


def locate(root, path):
    for key in path:
        if isinstance(root, dict) and key in root:
            root = root[key]
        elif isinstance(root, list) and type(key) is int and 0 <= key < len(root):
            root = root[key]
        else:
            raise ValueError('unknown key or index')
    return root


def edit(old, change):
    """Return a fresh tree and paths whose reviews overlap the edit."""
    path, op = change.path, change.op
    value = deepcopy(change.content)
    if op != 'remove' and 'content' not in change.model_fields_set:
        raise ValueError('supply content, including explicit null')
    if op == 'set' and not path:
        return value, [[]]
    tree = deepcopy(old)
    if op in ('set', 'remove'):
        if not path:
            raise ValueError('use withdraw for the entire object')
        parent, key = locate(tree, path[:-1]), path[-1]
        if not (isinstance(parent, dict) and type(key) is str and op == 'set'):
            locate(parent, [key])
        if op == 'remove':
            if 'content' in change.model_fields_set:
                raise ValueError('remove takes no content')
            del parent[key]
            return tree, [path]
        parent[key] = value
        return tree, [path]
    part = locate(tree, path)
    if op == 'append' and isinstance(part, list):
        added = path + [len(part)]
        part.append(value)
        return tree, [added]
    if op == 'merge' and isinstance(part, dict) and isinstance(value, dict) and value:
        part.update(value)
        return tree, [path + [key] for key in value]
    raise ValueError('append needs a list, merge needs two objects')


def overlaps(left, right):
    n = min(len(left), len(right))
    return left[:n] == right[:n]


def leaves(node, path):
    if isinstance(node, (dict, list)) and node:
        for key, value in (node.items() if isinstance(node, dict) else enumerate(node)):
            yield from leaves(value, path + [key])
    else:
        yield dict(path=path, value=node)


def page(view, offset):
    from .artifacts import size
    if 'content' not in view or size(view['content']) <= PAGE_BYTES:
        return view if not offset else None
    body = view.pop('content')
    rows = []
    room = PAGE_BYTES
    for i, row in enumerate(leaves(body, [])):
        if i < offset:
            continue
        room -= size(row) + 1
        if room < 0 and rows:
            view['next_offset'] = i
            break
        rows.append(row)
    if rows:
        return dict(view, offset=offset, path_values=rows, partial_view=True)


def references(tree):
    """Recognize explicit native/object handles, never interpret arbitrary prose."""
    if isinstance(tree,dict):
        for key,value in tree.items():
            if key in ('ref','$ref') and isinstance(value,str) and re.fullmatch(r'[ftrp][0-9]{1,3}',value):
                yield value
            else:
                yield from references(value)
    elif isinstance(tree,list):
        for value in tree:
            yield from references(value)


def surviving_reviews(scopes, changed, removed):
    for address, review in scopes.items():
        if any(overlaps(address,tuple(path)) for path in changed):
            continue
        # Preserve the assessed element's identity across list compaction.
        # The original revision and coordinates remain in the assessment log.
        if removed and type(removed[-1]) is int:
            pos=len(removed)-1
            if (address[:pos]==tuple(removed[:pos]) and len(address)>pos
                    and address[pos]>removed[-1]):
                address=(*address[:pos],address[pos]-1,*address[pos+1:])
                review=dict(review,path=list(address))
        yield address, review
