batches = [
    ["Archer03", "Crossbowman03", "Guard A03"],
    ["Guard B03", "Soldier A03", "Soldier B03"],
    ["Officer03", "Officier B03", "Trainer"],
    ["ManCivilianFriend", "ManCivilianPoor", "ManCivilianRich"],
    ["WomanCivilianFriend", "WomanCivilianPoor", "WomanCivilianRich"],
    ["ManCivilianOld", "Child", "Mendicant"],
    ["MerryManA", "MerryManB", "MerryManC"],
    ["RobinTown", "MerryManBow", "MerryManStaff"],
    ["Guisbourne", "Sherif", "Scatlock"],
    ["Longchamp", "PrinceJohn", "Ranulph"],
    ["Godwin", "Allan", "TaxeCollector"],
    ["MarianneWedding", "Priest", "Longchamp Dead"],
]
heights = [
    1.78,
    1.76,
    1.84,
    1.77,
    1.8,
    1.78,
    1.89,
    1.85,
    1.79,
    1.78,
    1.72,
    1.74,
    1.67,
    1.63,
    1.68,
    1.66,
    1.22,
    1.64,
    1.76,
    1.55,
    1.88,
    1.79,
    1.71,
    1.7,
    1.86,
    1.79,
    1.93,
    1.77,
    1.75,
    1.78,
    1.81,
    1.79,
    1.69,
    1.68,
    1.76,
    1.77,
]
actors = dict(zip([name for batch in batches for name in batch], heights, strict=True))


sprite_heights = {name: round(32 * size) for name, size in actors.items()}
sprite_heights.update(
    {
        "Knight01": 80,
        "Knight02": 80,
        "Knight03": 80,
        "LadyMarian": 54,
        "Friar Tuck": 47,
        "Child": 43,
        "RobinHood": 63,
        "LittleJohn": 72,
        "Stuteley": 49,
        "WillScarlet": 56,
        "sherif": sprite_heights["Sherif"],
    }
)


def height(name):
    if name in sprite_heights:
        return sprite_heights[name]
    template = name[:-2] + "03" if name[-2:].isdigit() else name
    return sprite_heights[template]


def reference_height(extras, measured):
    """Keep character scale fixed when a headpiece changes the mesh bounds."""
    import math

    if not extras or "spriteReferenceHeight" not in extras:
        return measured
    h = extras["spriteReferenceHeight"]
    if type(h) not in (int, float) or not math.isfinite(h) or h <= 0:
        raise ValueError("Invalid spriteReferenceHeight")
    return h
