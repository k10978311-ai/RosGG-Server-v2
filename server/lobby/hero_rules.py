"""Hall hero rules: a player is one of two normal heroes, male or female.

Evidence (client table ``properties.getCharactersData``, read on LDPlayer 2026-11-30 with
``client/frida/payloads/newhurtvo_probe.py`` and ``character_20001_fields.py``):

- 10002: dataosha_male, GENDER 1, dress 1101/2101/4101/5101, default appearance 111502/112502,
  ``newHurtVO`` Light/Heavy = vo_m_hurt_light/heavy. The normal male.
- 10006: dataosha_female, GENDER 2, dress 1001/2001/4001/5001, female hurt VO. The normal female.
- 20001 / 20002 are NAME "男性僵尸" / "女性僵尸" (male / female zombie): zombie dress 1109/2114/...,
  empty ``newHurtVO``. ``PlayerFPSound.setCharacter`` line 89 then reads ``self.hurtLight`` before it
  exists, the sound component never gets ``_jump_down_land``, and ``onJumpEnd`` raises on landing, so
  the skydive pose stays and the lobby hero has zombie skin. They were the gateway's heroes until
  2026-11-30 and are migrated by gender (LEGACY_HERO).
- 10001 (no model), 30001 (bot_base, the robot placeholder) are never player bodies.

Every character type that enters or leaves the gateway goes through normalize_hero().
"""

MALE_HERO = 10002      # dataosha_male, GENDER 1
FEMALE_HERO = 10006    # dataosha_female, GENDER 2
HERO_GENDER = {MALE_HERO: 1, FEMALE_HERO: 2}
GENDER_HERO = {1: MALE_HERO, 2: FEMALE_HERO}
# Saved accounts and env values from before 2026-11-30 (zombie types) keep their gender.
LEGACY_HERO = {20001: MALE_HERO, 20002: FEMALE_HERO}


def normalize_hero(char_type, gender=1):
    """A normal hero type. A type that is not one keeps the player's gender (1 male, 2 female)."""
    try:
        char_type = int(char_type)
    except (TypeError, ValueError):
        char_type = 0
    if char_type in HERO_GENDER:
        return char_type
    if char_type in LEGACY_HERO:
        return LEGACY_HERO[char_type]
    return GENDER_HERO.get(gender, MALE_HERO)


def hero_gender(char_type):
    """dtsAppearanceGender of a normal hero (1 male, 2 female)."""
    return HERO_GENDER[normalize_hero(char_type)]
