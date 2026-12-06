"""Pure reconciliation of one archived fixture with one OpenLigaDB match."""

from datetime import datetime, timedelta


def _utc_datetime(value):
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.utcoffset() != timedelta(0):
        return None
    return parsed


def _match_id(value):
    if type(value) is int and value > 0:
        return str(value)
    if isinstance(value, str) and value.isascii() and value.isdecimal() and value[0] != "0":
        return value
    return None


def reconcile(record, source_match):
    """Return missing, conflict, rescheduled, pending, or resolved.

    A resolved response alone contains home_score and away_score. Both input
    mappings are left untouched. The source schema has no league field, so
    league is validated on the archive record but cannot be cross-checked.
    """
    if not isinstance(record, dict):
        return {"status": "conflict"}
    if source_match is None:
        return {"status": "missing"}
    if not isinstance(source_match, dict):
        return {"status": "conflict"}

    record_id = _match_id(record.get("match_id"))
    source_id = _match_id(source_match.get("matchID"))
    league = record.get("league")
    home = record.get("home")
    away = record.get("away")
    team1 = source_match.get("team1")
    team2 = source_match.get("team2")
    if (
        record_id is None
        or source_id is None
        or record_id != source_id
        or not isinstance(league, str)
        or not league
        or not isinstance(home, str)
        or not home
        or not isinstance(away, str)
        or not away
        or not isinstance(team1, dict)
        or not isinstance(team2, dict)
        or home != team1.get("teamName")
        or away != team2.get("teamName")
    ):
        return {"status": "conflict"}

    record_time = _utc_datetime(record.get("kickoff_utc"))
    source_time = _utc_datetime(source_match.get("matchDateTimeUTC"))
    if record_time is None or source_time is None:
        return {"status": "conflict"}
    if record_time != source_time:
        return {"status": "rescheduled"}

    finished = source_match.get("matchIsFinished")
    results = source_match.get("matchResults")
    if type(finished) is not bool or not isinstance(results, list):
        return {"status": "conflict"}
    if not finished:
        return {"status": "pending"}

    if any(not isinstance(result, dict) for result in results):
        return {"status": "conflict"}
    finals = [result for result in results if result.get("resultTypeKind") == "After90Minutes"]
    if len(finals) != 1:
        return {"status": "conflict"}
    home_score = finals[0].get("pointsTeam1")
    away_score = finals[0].get("pointsTeam2")
    if any(type(score) is not int or score < 0 for score in (home_score, away_score)):
        return {"status": "conflict"}
    return {"status": "resolved", "home_score": home_score, "away_score": away_score}
