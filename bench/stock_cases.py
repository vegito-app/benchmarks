import json
def reservations():
    def reserve(label, key, items, status=400, expected=None):
        body = json.dumps(dict(id=key, items=items)).encode()
        return label, 'POST', '/reserve', body, status, expected

    def stock(label, a, b):
        return label, 'GET', '/stock', None, 200, {'A': a, 'B': b}

    return [
        stock('initial', 5, 3),
        ('malformed', 'POST', '/reserve', b'{', 400, None),
        ('extra', 'POST', '/reserve', b'{"id":"x","items":{"A":1},"z":1}', 400, None),
        reserve('empty_id', '', {'A': 1}),
        reserve('empty_items', 'x', {}),
        reserve('boolean', 'x', {'A': True}),
        reserve('float', 'x', {'B': 1.0}),
        reserve('negative', 'x', {'B': -1}),
        reserve('zero', 'x', {'B': 0}),
        reserve('unknown_item', 'x', {'C': 1}),
        reserve('shortage', 'x', {'A': 1, 'B': 4}, 409),
        stock('atomic', 5, 3),
        reserve('retry', 'x', {'A': 3, 'B': 1}, 201, {'A': 2, 'B': 2}),
        reserve('exact', 'y', {'A': 2}, 201, {'A': 0, 'B': 2}),
        reserve('snapshot', 'x', {'B': 1, 'A': 3}, 200, {'A': 2, 'B': 2}),
        reserve('conflict', 'x', {'B': 1}, 409),
        reserve('validation_first', 'x', {'A': 3, 'B': True}),
        stock('unchanged', 0, 2),
    ]
