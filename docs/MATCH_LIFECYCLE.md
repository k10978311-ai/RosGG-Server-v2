# Match Lifecycle

```
Lobby → Solo START → MatchSession → Map load → Prep island (waiting)
  → Warmup countdown → Aircraft → Jump → Free fall → Parachute → Landing
  → Ground (loot / combat / zone) → Final circle
  → Victory | Elimination → Results → Lobby
```

Global stage: `battle/flow.py` `MatchFlow` — forward-only.  
Player lifecycle: `battle/player_entity.py` (separate from match stage).

Death bridges: zone poison, `suicideFromClient`, heal/fall/combat HP≤0 → `results.eliminate_player`.  
Victory: last eligible survivor (`combat.damage_bot` when bots cleared, or manual declare).

Statuses: see [GAMEPLAY_AUDIT.md](GAMEPLAY_AUDIT.md).
