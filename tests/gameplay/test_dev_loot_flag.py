"""BATTLE_DEV_LOOT=off must remove every gateway-authored loot source."""
from server.battle.loot import props


def test_dev_loot_on_by_default(monkeypatch):
    monkeypatch.delenv("BATTLE_DEV_LOOT", raising=False)
    cfg = props.load_loot_config()
    assert cfg["entries"] and cfg["building_kit"]


def test_dev_loot_off_clears_all_sources(monkeypatch):
    monkeypatch.setenv("BATTLE_DEV_LOOT", "off")
    cfg = props.load_loot_config()
    assert cfg["entries"] == [] and cfg["building_kit"] == []
    assert cfg["generated"] == {"enabled": False}
