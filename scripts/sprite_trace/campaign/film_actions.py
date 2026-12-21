"""Role-specific animation selections shared by the sprite and GLB comparison."""

ACTIONS = {
    "RobinHood": "WalkingUpright",
    "RobinTown": "WalkingUpright",
    "Longchamp Dead": "BeingDead",
    "Mendicant": "BeggarShowingFace",
    "MerryManA": "WalkingShield",
    "MerryManB": "WalkingCrouched",
    "MerryManC": "Provoking",
    "MerryManBow": "ShootingWithBow",
    "MerryManStaff": "StrikingRightSword",
    "PrinceJohn": "Pointing",
    "Guisbourne": "WalkingSword",
    "Sherif": "WaitingUprightBoredRandom",
    "sherif": "StrikingRightSword",
    "Longchamp": "Pointing",
    "Scatlock": "StrikingStraightSword",
    "Trainer": "Provoking",
    "TaxeCollector": "WalkingUpright",
    "Allan": "WaitingUprightBoredRandom",
    "Godwin": "Pointing",
    "Ranulph": "WalkingUpright",
    "Priest": "Special",
    "ManCivilianFriend": "WalkingUpright",
    "ManCivilianPoor": "Weeping",
    "ManCivilianRich": "Pointing",
    "ManCivilianOld": "WalkingUpright",
    "WomanCivilianFriend": "Pointing",
    "WomanCivilianPoor": "WaitingUprightBoredRandom",
    "WomanCivilianRich": "WalkingUpright",
    "Child": "RunningUpright",
    "MarianneWedding": "WalkingUpright",
    "Knight01": "WalkingUpright",
    "Knight02": "RunningUpright",
    "Knight03": "WalkingSword",
}
ROLES = {
    "Archer": [
        "AimingWithBow",
        "ShootingWithBow",
        "LookingRight",
        "WalkingAlerted",
        "ShootingWithBowUp",
        "Pointing",
    ],
    "Crossbowman": [
        "WalkingAlerted",
        "LookingLeftAlerted",
        "ShootingWithBow",
        "AimingWithBow",
        "Pointing",
        "ShootingWithBowUp",
    ],
    "Guard A": [
        "WalkingSword",
        "LookingRight",
        "Provoking",
        "DrinkingAle",
        "Pointing",
        "WaitingSword",
    ],
    "Guard B": [
        "StrikingRightSword",
        "WaitingSword",
        "LookingLeftAlerted",
        "WalkingSword",
        "Searching",
        "StrikingStraightSword",
    ],
    "Soldier A": [
        "WalkingSword",
        "StrikingStraightSword",
        "Pointing",
        "DrinkingAle",
        "WaitingSword",
        "StrikingRightSword",
    ],
    "Soldier B": [
        "WalkingSword",
        "Provoking",
        "StrikingRightSword",
        "WaitingSword",
        "LookingRight",
        "Searching",
    ],
    "Officer": [
        "GatheringSoldiers",
        "StrikingStraightSword",
        "WalkingSword",
        "Pointing",
    ],
    "Officier B": [
        "Pointing",
        "LookingRight",
        "StrikingRightSword",
        "WalkingSword",
        "GatheringSoldiers",
    ],
}
for role, actions in ROLES.items():
    for grade, action in enumerate(actions, start=2 if role == "Officer" else 0):
        ACTIONS[f"{role}{grade:02}"] = action


def roster_action(bank):
    return ACTIONS.get(bank, "WalkingUpright")


def facings(bank):
    if bank.startswith("Knight"):
        return (7, 6, 5, 4)
    return (8, 7, 6, 5)


LABELS = {
    "WalkingUpright": "Walk",
    "RunningUpright": "Run",
    "WalkingSword": "Advance",
    "WalkingShield": "Shield walk",
    "WalkingCrouched": "Crouch",
    "Provoking": "Provoke",
    "ShootingWithBow": "Shoot",
    "ShootingWithBowUp": "High shot",
    "StrikingRightSword": "Right strike",
    "StrikingStraightSword": "Thrust",
    "WaitingUprightBoredRandom": "Idle",
    "WaitingSword": "Guard",
    "LookingRight": "Look right",
    "LookingLeftAlerted": "Scan left",
    "AimingWithBow": "Aim",
    "Pointing": "Point",
    "Weeping": "Weep",
    "DrinkingAle": "Drink ale",
    "GatheringSoldiers": "Rally",
    "Special": "Gesture",
    "WalkingAlerted": "Patrol",
    "Searching": "Search",
    "BeggarShowingFace": "Reveal face",
    "BeingDead": "Fallen",
}
