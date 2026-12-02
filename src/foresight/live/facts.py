"""Phase 10: the live line's numbers as a short Markdown sheet, for Ask Foresight's "The line
now" scope. The chat answers only from this sheet and cites its sections, like a run's
reports; every number a question may need is written out (shares as percentages too), so the
answer never has to compute one. Times are the viewer's clock time."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta, tzinfo

from foresight.live import store
from foresight.live.learner import FAMILY_NAMES
from foresight.live.process import N_STEPS

SOURCE = "live_line.md"
SOURCES = {"secom": "real SECOM runs",
           "synthetic": "SYNTHETIC runs (made from SECOM's statistics)"}
HOURS = 24  # clock hours listed


def _pct(part: int, whole: int) -> str:
    return f"{100 * part / whole:.1f}%" if whole else "no runs yet"


def when(value, zone: tzinfo, fmt: str = "%H:%M") -> str:
    """A stored UTC time (datetime or ISO text) as the viewer's clock time."""
    if value is None:
        return ""
    moment = datetime.fromisoformat(str(value).replace(" ", "T")) \
        if not isinstance(value, datetime) else value
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=UTC)
    return moment.astimezone(zone).strftime(fmt)


def hour_label(hour: str, zone: tzinfo, today: datetime | None = None) -> str:
    """A statistics hour ("2026-12-02T18", UTC) as the viewer's "20:00–21:00", with the date
    when it isn't today."""
    start = datetime.strptime(hour, "%Y-%m-%dT%H").replace(tzinfo=UTC).astimezone(zone)
    end = start + timedelta(hours=1)
    today = (today or datetime.now(UTC)).astimezone(zone).date()
    day = "" if start.date() == today else f"{start:%d %b} "
    return f"{day}{start:%H:%M}–{end:%H:%M}"


def line_facts(url: str, environment: str, zone: tzinfo = UTC) -> str | None:
    """The current session's numbers; None before the line has started."""
    session = store.current_session(url, environment)
    if not session:
        return None
    sid = session["session_id"]
    stats = store.stats(url, sid)
    total, summary = stats["total"], session.get("summary") or {}
    now = datetime.now(UTC)
    current = now.strftime("%Y-%m-%dT%H")
    carried = summary.get("carried")
    parts = [
        "# The live line",
        "## Session",
        f"Session {sid} runs {SOURCES.get(session['source'], session['source'])} through a "
        f"simulated line of {N_STEPS} steps and a final test. Status: {session['status']}. "
        f"Started at {when(session.get('started_at'), zone, '%d %b %H:%M')}; the time now is "
        f"{when(now, zone)} (all times are the viewer's clock time). Speed: "
        f"x{float(session['speed']):g} (the simulated line runs that many times faster than "
        f"real time). On the line now: {summary.get('on_line', 0)} runs, "
        f"{summary.get('testing', 0)} of them in the final test. "
        + (f"Its model carried on from session {carried['session']} (model "
           f"v{carried['version']}, which had learned from {carried['runs']} finished runs)."
           if carried else "It started with new models."),
        "## Totals this session",
        f"Runs started: {total['started']}. Runs finished (through the final test): "
        f"{total['finished']}. Failed: {total['failed']} "
        f"({_pct(total['failed'], total['finished'])} of finished runs). "
        "Failures caught early (alarmed before the final test): "
        f"{total['caught']} of {total['failed']} ({_pct(total['caught'], total['failed'])}). "
        f"Failures missed: {total['missed']}. False alarms (passing runs that alarmed): "
        f"{total['false_alarms']}. Runs with a data alarm (a data problem, not a failure "
        f"prediction): {total['data_alarm_runs_all']} of {total['measured']} runs measured.",
        "## Failures caught by step",
        "Cumulative: a failure caught at step 2 counts from step 2 on. " + " ".join(
            f"By step {s}: {n} of {total['failed']} ({_pct(n, total['failed'])})."
            for s, n in total["caught_by_step"].items()),
        "## Per hour",
    ]
    rows = stats["hours"][-HOURS:]
    if not rows or rows[-1]["hour"] < current:  # nothing has happened yet this hour
        rows = [*rows, {"hour": current, "started": 0, "finished": 0, "failed": 0, "caught": 0,
                        "missed": 0, "false_alarms": 0, "data_alarm_runs": 0,
                        "version": summary.get("version")}]
    for r in reversed(rows):
        this = " (the current hour)" if r["hour"] == current else ""
        parts.append(
            f"- {hour_label(r['hour'], zone, now)}{this}: "
            f"{r['started']} runs started, {r['finished']} finished, {r['failed']} failed, "
            f"{r['caught']} caught early, {r['missed']} missed, {r['false_alarms']} false "
            f"alarms, {r['data_alarm_runs']} runs with a data alarm; model "
            + ("control limits" if not r.get("version") else f"v{r['version']}") + ".")
    reviews = [r["record"] for r in store.reviews(url, sid)]
    m = summary.get("metrics") or {}
    parts += [
        "## The model now",
        f"Model version: {summary.get('version', 0)} (version 0 uses control limits only). "
        f"Reviews this session: {len(reviews)}, {sum(r['promoted'] for r in reviews)} of them "
        f"promoted a new model. Next review in {summary.get('next_review_in', 0)} finished runs. "
        f"On the latest {m.get('runs', 200)} finished runs: recall {_share(m.get('recall'))}, "
        f"precision {_share(m.get('precision'))}, runs alarmed {_share(m.get('alarm_rate'))}.",
    ]
    if reviews:
        last = reviews[-1]
        families, windows = last.get("families") or {}, last.get("windows") or {}
        parts.append("Per step: " + " ".join(
            f"Step {s}: {_family(families.get(str(s)))}, trained on "
            f"{_window(windows.get(str(s)))}." for s in range(1, N_STEPS + 1)))
        parts.append("## Latest reviews")
        for r in reviews[-5:][::-1]:
            parts.append(
                f"- Review {r['review']} after {r['labels']} finished runs: challenger PR-AUC "
                f"{_value(r.get('challenger_pr_auc'))}, live model PR-AUC "
                f"{_value(r.get('champion_pr_auc'))}; "
                + (f"promoted to v{r['version']}." if r["promoted"] else
                   f"kept v{r['version']}."))
    alarms = store.events(url, sid, limit=10, kinds=("alarm",))
    if alarms:
        parts.append("## Latest alarms")
        for e in alarms:
            d = e.get("detail") or {}
            parts.append(f"- {e['run_key']} alarmed at step {d.get('step')} at "
                         f"{when(e.get('at'), zone, '%H:%M:%S')} (risk {d.get('risk')}).")
    return "\n\n".join(parts) + "\n"


def _family(name) -> str:
    return FAMILY_NAMES.get(name, str(name))


def _window(window) -> str:
    return "all finished runs" if not window else f"the latest {window}"


def _value(value) -> str:
    return "not measured" if value is None else str(value)


def _share(value) -> str:
    return "not known yet" if value is None else f"{100 * value:.1f}%"
