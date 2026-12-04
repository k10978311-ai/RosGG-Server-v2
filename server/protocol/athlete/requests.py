"""Client -> server Athlete base-method calls: decoding by name and lobby replies.

Message ids (fitted on logged traffic, every sample's argument sizes match its .def types):
the client's exposed base-method table has 1191 entries (extract/athlete_base_exposed.json,
read from client memory). Index i < 57 is sent as msg 0xC0 + i. Larger indices are sent as
msg 0xF9 + (k >> 8) followed by one sub byte k & 0xff, where k = i - 57.
"""
import os

from protocol.codecs.athlete import (
    DIRECT,
    Reader,
    _load_names,
    blob,
    decode,
    encode_call,
    game_now,
    py,
)

from modules.economy.wallet_service import Wallet  # single wallet impl

# Depot > Workshop planning lives in modules.workshop.cultivate. These names stay here
# so existing callers (ros_server, compatibility tests) do not change.
from modules.workshop.cultivate import (
    CULTIVATE_TIPS,
    CULTIVATE_USE_APPEARANCE,
    cultivate_chain,
    plan_cultivate_compound,
)

# Mall, supply, slot and convert tables live in modules.catalog.
# Re-imported so athlete_requests.mall_goods and athlete_requests.draw stay those objects.
from modules.catalog import (
    CLOTHING_CHIPS,
    COLOUR_DIAMOND,
    CONVERT_APPEARANCE_CLASSIFY,
    HONOR_CHIPS,
    STORED_CONVERT_CURRENCIES,
    TREASURE_MAP,
    GP,
    SupplyState,
    YUANBAO,
    appearance_mall_goods,
    appearance_slot,
    appearance_suit,
    appearance_type,
    box_currencies,
    build_classified_convert_catalog,
    convert_currency_rewards,
    convert_entry,
    current_looks_supply_id,
    draw,
    draw_price,
    hallprop_price,
    hallprop_quality,
    item_off_sale,
    mall_good_price,
    mall_good_prop,
    mall_goods,
    multi_count,
    plan_decompose,
    plan_item_convert,
    set_listing_source,
    supplement_info,
    supplement_info_client,
    supplement_prizes,
    supply_ticket_currencies,
    this_week_supply_id,
)
from modules.catalog.mall import _mall_table

# Requests the client repeats in the background; they are decoded but not logged.
QUIET = {"saLogFromClient", "saLogG89UIClickFromClient", "saLogUIEnterEventFromClient",
         "saLogUIClickFromClient", "saLogUITabEventFromClient", "doSaLogMallClick",
         "uploadGameNpkVersionInfo", "onResClientHeartbeat", "refreshMicroServiceToken"}

# Lobby START chain (athlete_base_exposed.json); used by compatibility tests.
HALL_START_SEQUENCE = (
    "getOpenMaintenanceFightTipFlag",
    "createHallTeam",
    "getReadyForBattleGround",
    "changeOccupation",
    "reqPayedPartnerRel",
    "matchBattleGround",
)


class Outfit:
    """Per-session equipped appearance lists and the shown lists (equipped + tried on), as the
    client's DtsAppearance types keep them: an item replaces whatever sits in the same slot of
    its list (clothes slot, body/decoration category, the same gun, the same vehicle);
    equipping an equipped item again takes it off. The lobby theme is a single id.
    hall_vehicle: vehicle skins ticked "Display" in Depot > Vehicles, shown in the lobby
    (Athlete.dtsHallVehicleAppearanceList)."""

    LISTS = ("body", "wear", "weapon", "vehicle", "bgprop")

    def __init__(self):
        for k in self.LISTS:
            setattr(self, k, [])
            setattr(self, "show_" + k, None)     # None: same as equipped
        self.theme = 0
        for k in self.SINGLES.values():
            setattr(self, k, 0)
        self.hall_vehicle = []
        self.out_weapon = {}      # Depot > Firearms > Display Firearm: {gender 1/2: (weapon skin, pose)}

    @staticmethod
    def kind(pid):
        s = appearance_slot(pid)
        return s[0] if s else None

    @staticmethod
    def _same_slot(a, b):
        sa, sb = appearance_slot(a), appearance_slot(b)
        if sa and sb and sa[0] == sb[0] == "bgprop":
            # BattleGroundPropAppearanceType.isForSameBattleGroundProp: the battle prop id sets overlap
            return bool(set(sa[1].split(",")) & set(sb[1].split(",")))
        return bool(sa and sb and sa[0] == sb[0] and sa[1] == sb[1])

    @classmethod
    def _swap(cls, items, pid):
        return [i for i in items if i != pid and not cls._same_slot(i, pid)] + [pid]

    def shown(self, kind):
        v = getattr(self, "show_" + kind)
        return list(getattr(self, kind) if v is None else v)

    def equip(self, pid):
        """Returns the list kind changed ("theme" too), or None for untracked types."""
        kind = self.kind(pid)
        if kind == "theme":
            self.theme = int(pid)
        elif kind == "bgprop":
            # item skins (backpack, helmet, vest, parachute ...): the client only swaps, never takes off
            self.bgprop = self._swap(self.bgprop, pid)
            self.show_bgprop = None
        elif kind:
            items = getattr(self, kind)
            setattr(self, kind, [i for i in items if i != pid] if pid in items else self._swap(items, pid))
            setattr(self, "show_" + kind, None)
        return kind

    def unequip(self, pid):
        """Take `pid` off (Depot unloadAppearance): out of its equipped list and its shown list.
        Returns the list kind changed, or None when it was not worn or is not a list item
        (theme and bgprop items are only ever swapped by the client, never taken off)."""
        kind = self.kind(pid)
        if kind not in ("body", "wear", "weapon", "vehicle"):
            return None
        pid = int(pid)
        items = getattr(self, kind)
        shown = getattr(self, "show_" + kind)
        if pid not in items and not (shown and pid in shown):
            return None
        setattr(self, kind, [i for i in items if i != pid])
        if shown is not None:
            setattr(self, "show_" + kind, [i for i in shown if i != pid] or None)
        return kind

    def try_on(self, pid):
        """Show `pid` without equipping it. Returns the kind or None."""
        kind = self.kind(pid)
        if kind and kind != "theme":
            setattr(self, "show_" + kind, self._swap(self.shown(kind), pid))
        return kind

    def try_off(self, pid):
        """Take a shown item off; the equipped item of that slot (if any) comes back."""
        kind = self.kind(pid)
        if kind and kind != "theme":
            shown = [i for i in self.shown(kind) if i != pid]
            back = [i for i in getattr(self, kind) if i != pid and self._same_slot(i, pid)]
            setattr(self, "show_" + kind, shown + [i for i in back if i not in shown])
        return kind

    def set_hall_vehicle(self, pid):
        """Display a vehicle skin in the lobby (setDtsHallVehicleAppearance). False if not a vehicle.
        One skin per vehicle, like equipping: a new skin replaces the displayed skin of the same
        vehicle (the lobby shows the first entry, and Depot ticks every entry)."""
        if self.kind(pid) != "vehicle":
            return False
        pid = int(pid)
        # A previous save stored the display car as the worn skin. Clear that copy
        # so the new display skin is the lobby car, not the character's clothing.
        if list(self.vehicle) == list(self.hall_vehicle):
            self.vehicle = []
        if list(self.show_vehicle or []) == list(self.hall_vehicle):
            self.show_vehicle = None
        self.hall_vehicle = [pid] + [i for i in self._swap(self.hall_vehicle, pid) if i != pid]   # newest first
        return True

    def cancel_hall_vehicle(self, pid):
        """Stop displaying a vehicle skin in the lobby (cancelDtsHallVehicleAppearance)."""
        self.hall_vehicle = [i for i in self.hall_vehicle if i != int(pid)]

    def sync_hall_vehicle_show(self):
        """The lobby display car is dtsHallVehicleAppearanceList only.

        Copying it into the worn vehicle list makes the character preview treat the
        car skin as clothing and the Depot vehicle screen fails to apply the skin.
        """
        return None

    def _filter_list(self, kind, gender):
        """Keep only ids of this list kind and the player's gender (0 = any)."""
        kept = []
        for pid in list(getattr(self, kind)):
            slot = appearance_slot(pid)
            if not slot or slot[0] != kind:
                continue
            if slot[2] not in (0, int(gender)):
                continue
            kept = [i for i in kept if not self._same_slot(i, pid)] + [int(pid)]
        setattr(self, kind, kept)

    def repair(self, gender):
        """Drop corrupt outfit rows before login (wrong kind/gender, hall car mirrored as worn)."""
        gender = int(gender)
        for kind in self.LISTS:
            self._filter_list(kind, gender)
        # Dev-only placeholder skin (jumprobot_3) breaks Depot > Vehicles 3D preview on device.
        ban = {int(x) for x in os.environ.get("BANNED_APPEARANCE_IDS", "888889").split(",") if x.strip()}
        for kind in self.LISTS:
            setattr(self, kind, [i for i in getattr(self, kind) if int(i) not in ban])
        self.hall_vehicle = [int(i) for i in self.hall_vehicle if self.kind(i) == "vehicle" and int(i) not in ban]
        # Older saves:auto-sync copied hall display cars into show_vehicle; the 3D lobby then
        # treats that list like clothing and crashes (CHARACTER_SCALE) or shows a bare car hero.
        if self.hall_vehicle and list(self.vehicle) == list(self.hall_vehicle):
            self.vehicle = []
        if list(self.show_vehicle or []) == list(self.hall_vehicle):
            self.show_vehicle = None
        for kind in self.LISTS:
            sk = "show_" + kind
            shown = getattr(self, sk)
            if shown is None:
                continue
            cleaned = []
            for pid in shown:
                slot = appearance_slot(pid)
                if not slot or slot[0] != kind or slot[2] not in (0, gender):
                    continue
                cleaned = [i for i in cleaned if not self._same_slot(i, pid)] + [int(pid)]
            setattr(self, sk, cleaned or None)
        for g in list(self.out_weapon.keys()):
            weapon, _pose = self.out_weapon[g]
            if weapon and self.kind(weapon) != "weapon":
                self.out_weapon.pop(g, None)
        type_for_key = {v: k for k, v in self.SINGLES.items()}
        for key in self.SINGLES.values():
            pid = int(getattr(self, key, 0) or 0)
            if not pid:
                continue
            if appearance_type(pid) != type_for_key.get(key):
                setattr(self, key, 0)
        # Drop legacy placeholder cloth ids (15-18): slots exist but hall ModelDisplayUtils
        # hangs forever creating their character_scene models on current clients.
        self.wear = [i for i in self.wear if int(i) not in (15, 16, 17, 18)]
        if not self.wear and not self.body:
            # Empty / "off" / "none" = bare hero (needed when worn skins hang hall load).
            # Default male/female cloth from hero_rules when unset.
            key = "STARTER_WEAR_MALE" if gender == 1 else "STARTER_WEAR_FEMALE"
            if key in os.environ:
                default = os.environ.get(key, "")
            else:
                default = "111502,112502" if gender == 1 else "111017,112017"
            if default.strip().lower() in ("", "off", "none", "-"):
                default = ""
            for part in default.split(","):
                part = part.strip()
                if part:
                    self.equip(int(part))

    def prepare_for_client(self, gender):
        """Sanitize and apply starter clothes; True if the saved dict should be written back."""
        before = self.to_dict()
        self.repair(gender)
        return self.to_dict() != before

    def set_out_weapon(self, gender, weapon, pose):
        """Athlete.setOutGameWeapon(charType, weapon, pose): the firearm skin the lobby hero holds
        (dtsOutGameWeapon / ...Male / ...Female). weapon 0 clears it. False if not a weapon skin."""
        weapon, pose = int(weapon), int(pose)
        if weapon and self.kind(weapon) != "weapon":
            return False
        if weapon:
            self.out_weapon[int(gender)] = (weapon, pose)
        else:
            self.out_weapon.pop(int(gender), None)
        return True

    def get_out_weapon(self, gender):
        """(weapon skin, pose) displayed for this gender, or (0, 0)."""
        return self.out_weapon.get(int(gender), (0, 0))

    def cancel_try_on(self):
        for k in self.LISTS:
            setattr(self, "show_" + k, None)

    # Single-id ITEMS-tab appearances: appearance type -> outfit key (DtsAppearance.<type>.
    # equipAppearanceRequestServer sets the host id, unload sets 0).
    SINGLES = {"JetWingsAppearanceType": "jetwings", "ShowAircraftAppearanceType": "aircraft"}

    def set_single(self, app_type, pid):
        """Equip (pid) or unload (0) a single-id appearance; returns its key or None."""
        key = self.SINGLES.get(app_type)
        if key:
            setattr(self, key, int(pid))
        return key

    def to_dict(self):
        d = {**{k: list(getattr(self, k)) for k in self.LISTS}, "theme": self.theme,
             **{k: int(getattr(self, k, 0)) for k in self.SINGLES.values()},
             "hall_vehicle": list(self.hall_vehicle),
             "out_weapon": {str(g): list(v) for g, v in self.out_weapon.items()}}
        for k in self.LISTS:
            show = getattr(self, "show_" + k)
            if show is not None:
                d["show_" + k] = list(show)
        return d

    @classmethod
    def from_dict(cls, d):
        o = cls()
        for k in cls.LISTS:
            setattr(o, k, [int(i) for i in (d or {}).get(k, [])])
        o.theme = int((d or {}).get("theme") or 0)
        for k in cls.SINGLES.values():
            setattr(o, k, int((d or {}).get(k) or 0))
        for i in (d or {}).get("hall_vehicle", []):      # older saves may hold two skins of one vehicle:
            o.hall_vehicle = o._swap(o.hall_vehicle, int(i))   # keep the last one set
        for g, v in ((d or {}).get("out_weapon") or {}).items():
            o.out_weapon[int(g)] = (int(v[0]), int(v[1]))

        for k in cls.LISTS:
            sk = "show_" + k
            if sk in (d or {}):
                setattr(o, sk, [int(i) for i in d[sk]])
        return o
