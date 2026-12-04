"""Client currency ids used by lobby wallet / mall / supply."""

# Matches athlete_requests.GP / YUANBAO (kept here so economy does not import ros_server).
GP = 1          # gold coins
YUANBAO = 2     # diamonds


def as_int(cid) -> int:
    return int(cid)
