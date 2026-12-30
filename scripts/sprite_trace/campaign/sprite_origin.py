"""Keep a campaign sprite's registration independent of the model's floor.

In a standard viewer only the skeleton and props are visible. An animated
empty at scene level gives the sprite renderer an origin in world metres.
The shadow and the body must both use that origin before projection.
"""

NAME = "SpriteOrigin"
MAP = "MapOrigin"


def add_origin(doc):
    nodes = doc["nodes"]
    if any(
        n.get("name") == NAME or n.get("extras", {}).get("spriteOrigin") for n in nodes
    ):
        raise ValueError("Sprite origin already present")
    root = doc["scenes"][doc.get("scene", 0)]["nodes"]
    root.append(len(nodes))
    nodes.append({"name": NAME, "extras": {"spriteOrigin": True}})
    return len(nodes) - 1


def add_map_origin(doc, marker):
    """Keep a discrete map relocation separate from the continuous floor fit."""
    nodes = doc["nodes"]
    if any(n.get("name") == MAP or n.get("extras", {}).get("mapOrigin") for n in nodes):
        raise ValueError("Map origin already present")
    root = doc["scenes"][doc.get("scene", 0)]["nodes"]
    if nodes[marker].get("extras", {}).get("spriteOrigin") is not True:
        raise ValueError("Expected the sprite origin under the map origin")
    root[root.index(marker)] = len(nodes)
    nodes.append({"name": MAP, "extras": {"mapOrigin": True}, "children": [marker]})
    return len(nodes) - 1


def marker_index(actor, flag):
    """Fast's matrix array contains the skin palette, then all world matrices."""
    indices = [
        i
        for i, node in enumerate(actor.nodes)
        if (getattr(node, "extras", None) or {}).get(flag) is True
    ]
    if not indices:
        return None
    if len(indices) != 1 or actor.nodes[indices[0]].mesh is not None:
        raise ValueError(f"Expected a single empty {flag} marker")
    return len(actor.ids) + indices[0]


def origin_index(actor):
    return marker_index(actor, "spriteOrigin")


def relative(matrices, index):
    if index is None:
        return matrices
    origin = matrices[index, :3, 3]
    if not origin.any():
        return matrices
    result = matrices.copy()
    result[:, :3, 3] -= origin
    return result
