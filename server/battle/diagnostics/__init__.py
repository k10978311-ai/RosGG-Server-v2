"""Observe-only checks for one match. Nothing here changes gameplay."""

from battle.diagnostics.error_collector import ErrorCollector
from battle.diagnostics.entity_validator import EntityValidator
from battle.diagnostics.inventory_validator import InventoryValidator
from battle.diagnostics.match_inspector import inspect_match
from battle.diagnostics.packet_tracker import PacketTracker
from battle.diagnostics.physics_validator import PhysicsValidator
from battle.diagnostics.position_validator import PositionValidator
from battle.diagnostics.state_validator import StateValidator
from battle.diagnostics.sync_validator import SyncValidator
from battle.diagnostics.tick_profiler import TickProfiler
from battle.diagnostics.transition_tracker import TransitionTracker


class MatchDiagnostics:
    def __init__(self, session):
        self.session = session
        self.errors = ErrorCollector()
        self.transitions = TransitionTracker()
        self.entities = EntityValidator()
        self.positions = PositionValidator()
        self.physics = PhysicsValidator()
        self.packets = PacketTracker()
        self.sync = SyncValidator()
        self.inventory = InventoryValidator()
        self.profiler = TickProfiler()
        self.states = StateValidator()

    def _issue(self, kind, detail):
        if not self.errors.add(kind, detail):
            return
        log = getattr(self.session, "_log", None)
        if callable(log):
            log("      [DEBUG] %s: %s" % (kind, detail))

    def on_stage(self, stage, reason, at):
        self.transitions.record(stage, reason, at)
        for issue in self.states.check(self.session):
            self._issue("state", issue)
        for issue in self.entities.check(self.session):
            self._issue("entity", issue)
        for issue in self.inventory.check(self.session):
            self._issue("inventory", issue)
        for issue in self.physics.check(self.session):
            self._issue("physics", issue)

    def on_outbound(self, body: bytes):
        self.packets.note_out(body)
        self.entities.note_out(body)

    def on_inbound(self, msgid: int, payload):
        self.packets.note_in(int(msgid), len(payload or b""))

    def on_position(self, x, y, z):
        for issue in self.positions.check(x, y, z, client_ready=bool(getattr(self.session, "client_ready", False))):
            self._issue("position", issue)
        self.sync.note(x, y, z)

    def on_close(self):
        for issue in self.entities.unreleased(self.session):
            self._issue("cleanup", issue)

    def snapshot(self):
        return inspect_match(self.session, self)


def attach(session):
    """Hang diagnostics on a MatchSession. Failures here must not stop the match."""
    if getattr(session, "diagnostics", None) is not None:
        return session.diagnostics
    diag = MatchDiagnostics(session)
    session.diagnostics = diag
    return diag
