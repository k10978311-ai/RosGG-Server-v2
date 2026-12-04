"""Re-export match session, flow, and timeline.

``battle`` itself only publishes session symbols, so flow and timeline are
imported as submodules when ``from battle import session, flow, timeline`` fails.
"""

try:
    from battle import session as session, flow as flow, timeline as timeline
except ImportError:
    import battle.session as session
    import battle.flow as flow
    import battle.timeline as timeline

__all__ = ("session", "flow", "timeline")
