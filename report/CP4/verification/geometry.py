def segments(points):
    return list(zip(points, points[1:]))


def crossing(p, q, a, b):
    if p[0] == q[0] and a[1] == b[1]:
        p, q, a, b = a, b, p, q
    if p[1] != q[1] or a[0] != b[0]:
        return None
    x, y = a[0], p[1]
    if min(p[0], q[0]) < x < max(p[0], q[0]) and min(a[1], b[1]) < y < max(a[1], b[1]):
        return x, y
    return None


def clearance_masks(nets):
    previous = []
    masks = {}
    for name, points in nets.items():
        current = segments(points)
        hits = {hit for u, v in current for p, q in previous
                if (hit := crossing(u, v, p, q))}
        if hits:
            masks[name] = sorted(hits)
        previous.extend(current)
    return masks

