"""Match end side effects shared by both finish paths (lane 3).

- ``match_exp``: queue the match exp for the lobby (profile_screens.grant_match_exp, 21.07/21.08) and
  return it for the result screen's ``"exp"`` row.
- ``post_match``: send one ``GatewayMatchReport`` to RoS_Server through ``account_link.record_match``
  (RO-070; POST /api/v1/gateway/accounts/{uid}/matches).

The POST never blocks the match loop: with the link on it runs on a daemon thread, bounded by the
api_client timeouts (ROS_API_TIMEOUT / ROS_API_CONNECT_TIMEOUT, one attempt for a POST). With the link
off ``record_match`` returns None without any I/O, so it is called inline. MATCH_REPORT_ASYNC=off forces
inline calls (tests); =on forces the thread.

The route has no match id, so a second POST counts a second match. ``Match.finish`` (legacy wire path)
and ``ResultsModule`` (session path) both end a match; a report for the same uid within
``MATCH_REPORT_DEDUPE_SECS`` (default 30; a real match is longer) is dropped so a debug ``finish``
during a session match does not double count.
"""

from __future__ import annotations

import os
import threading
import time

DEDUPE_SECS = 30.0
_last_post = {}            # uid -> monotonic time of the last report
_lock = threading.Lock()


def match_exp(gid, rank, total, kills=0, log=print):
    """Exp for this match, queued for the lobby's next profile sync. 0 on any error."""
    try:
        import lobby.profile_screens as profile_screens

        exp = int(profile_screens.grant_match_exp(gid, rank, total, kills))
    except Exception as e:                      # never break the result screen over exp
        log("      [BATTLE] match exp failed: %r" % (e,))
        return 0
    log("      [BATTLE] match exp +%d (gid %s, rank %s/%s, kills %s)" % (exp, gid, rank, total, kills))
    return exp


def _link():
    # Looked up per call: tests reload account_link and patch the module that end_match holds.
    import infrastructure.api.account_link as account_link

    return account_link


def _dedupe_secs():
    try:
        return float(os.environ.get("MATCH_REPORT_DEDUPE_SECS", DEDUPE_SECS))
    except ValueError:
        return DEDUPE_SECS


def _async():
    mode = os.environ.get("MATCH_REPORT_ASYNC", "auto").lower()
    if mode == "off":
        return False
    if mode == "on":
        return True
    return _link().enabled()


def _uid():
    link = _link()
    return str((link.current() or {}).get("external_uid") or link.current_gid())


def _send(report, log, on_result):
    try:
        profile = _link().record_match(report)
    except Exception as e:                      # record_match should not raise; keep the thread alive
        log("      [BATTLE] record_match failed: %r" % (e,))
        profile = None
    if profile is None:
        log("      [BATTLE] record_match skipped (not linked, down or refused)")
    else:
        log("      [BATTLE] record_match ok rank_score=%s" % profile.get("rank_score", "?"))
    if on_result is not None:
        try:
            on_result(profile)
        except Exception as e:
            log("      [BATTLE] record_match callback failed: %r" % (e,))
    return profile


def post_match(report, log=print, on_result=None, now=None):
    """Report one finished match. Returns the thread when sent in the background, True when sent
    inline, False when dropped as a duplicate. ``on_result(profile_or_None)`` runs after the call."""
    uid = _uid()
    now = time.monotonic() if now is None else now
    window = _dedupe_secs()
    with _lock:
        last = _last_post.get(uid)
        if last is not None and now - last < window:
            log("      [BATTLE] record_match: second report for %s within %.0fs dropped" % (uid, window))
            return False
        _last_post[uid] = now
    if not _async():
        _send(report, log, on_result)
        return True
    thread = threading.Thread(target=_send, args=(report, log, on_result), name="ros-match-report", daemon=True)
    thread.start()
    return thread


def reset():
    """Forget the dedupe history (tests)."""
    with _lock:
        _last_post.clear()
