"""Formula One MCP Server - Provides F1 data via the OpenF1 API."""

from typing import Any

import requests
from mcp.server import FastMCP
from mcp.types import TextContent

OPENF1_BASE_URL = "https://api.openf1.org/v1"
OPENF1_HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; FormulaOneMCP/1.0)"}

server = FastMCP("formula-one-mcp")


def fetch_openf1_json(paths: list[str]) -> Any:
    """Try OpenF1 candidate endpoints until one returns valid JSON."""
    last_exception = None

    for path in paths:
        url = f"{OPENF1_BASE_URL}/{path.lstrip('/')}"
        try:
            response = requests.get(url, headers=OPENF1_HEADERS, timeout=10)
            response.raise_for_status()
            return response.json()
        except (requests.RequestException, ValueError) as exc:
            last_exception = exc

    raise requests.RequestException(
        f"Unable to fetch OpenF1 data. Tried {paths}. Last error: {last_exception}"
    )


def first_matching_value(item: Any, keys: list[str]) -> Any:
    if isinstance(item, dict):
        for key in keys:
            if key in item and item[key] not in (None, ""):
                return item[key]
    return None


def find_list_by_keys(data: Any, keys: list[str]) -> list[Any] | None:
    if isinstance(data, list) and data:
        return data

    if isinstance(data, dict):
        for key in keys:
            value = data.get(key)
            if isinstance(value, list) and value:
                return value

        for value in data.values():
            if isinstance(value, (dict, list)):
                nested = find_list_by_keys(value, keys)
                if nested:
                    return nested

    return None


def find_value(item: Any, keys: list[str]) -> Any:
    if isinstance(item, dict):
        for key in keys:
            if key in item:
                value = item[key]
                if value not in (None, ""):
                    return value
        for value in item.values():
            if isinstance(value, (dict, list)):
                nested = find_value(value, keys)
                if nested is not None:
                    return nested

    if isinstance(item, list):
        for value in item:
            nested = find_value(value, keys)
            if nested is not None:
                return nested

    return None


def format_name(value: Any) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, dict):
        name = first_matching_value(value, ["fullName", "name", "driverName", "displayName"])
        if isinstance(name, str):
            return name
        first = first_matching_value(value, ["givenName", "firstName"])
        last = first_matching_value(value, ["familyName", "lastName"])
        if first and last:
            return f"{first} {last}"
        if first:
            return str(first)
        if last:
            return str(last)
    return str(value) if value is not None else ""


def format_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, (int, float)):
        return str(value)
    if isinstance(value, str):
        return value
    return str(value)


@server.tool(
    title="Get Driver Standings",
    description="Get current Formula 1 driver championship standings",
)
async def get_driver_standings() -> list[TextContent]:
    try:
        data = fetch_openf1_json(["championship_drivers"])

        rows = find_list_by_keys(data, ["drivers", "driver_standings", "standings"])
        if not rows:
            return [TextContent(type="text", text="No driver standings available.")]

        results = ["## Current Driver Standings\n"]
        results.append(f"{'Pos':<4} {'Driver':<20} {'Team':<20} {'Points':<8}")
        results.append("-" * 56)

        for entry in rows:
            if not isinstance(entry, dict):
                continue
            position = format_text(first_matching_value(entry, ["position", "pos", "rank"]))
            driver = format_name(first_matching_value(entry, ["full_name", "fullName", "name", "driver_name", "driverName"]))
            if not driver:
                driver = format_name(find_value(entry, ["driver", "name", "full_name"]))
            team = format_text(first_matching_value(entry, ["team_name", "teamName", "team", "constructor_name", "constructorName"]))
            points = format_text(first_matching_value(entry, ["points", "pts"]))
            results.append(f"{position:<4} {driver:<20} {team:<20} {points:<8}")

        return [TextContent(type="text", text="\n".join(results))]
    except requests.RequestException as e:
        return [TextContent(type="text", text=f"Error fetching driver standings: {str(e)}")]


@server.tool(
    title="Get Latest Race Results",
    description="Get results from the most recent F1 race weekend",
)
async def get_latest_race_results() -> list[TextContent]:
    try:
        # Get current year sessions and find the latest race
        import datetime
        year = datetime.datetime.now().year

        # Get meetings to find the latest race
        meetings = fetch_openf1_json([f"meetings?year={year}"])

        # Find the latest meeting that has a race (session_type = R)
        latest_race_meeting = None
        meetings_list = find_list_by_keys(meetings, ["meetings"]) or (meetings if isinstance(meetings, list) else None)

        if meetings_list:
            for meeting in reversed(meetings_list):
                if isinstance(meeting, dict):
                    sessions = meeting.get("sessions", [])
                    for session in sessions:
                        if session.get("session_type") == "R" or session.get("session_name") == "Race":
                            latest_race_meeting = meeting
                            latest_session = session
                            break
                if latest_race_meeting:
                    break

        if not latest_race_meeting:
            return [TextContent(type="text", text="No recent race data available.")]

        # Get session results
        meeting_key = latest_race_meeting.get("meeting_key")
        session_key = latest_session.get("session_key")

        race_results = fetch_openf1_json([f"session_result?meeting_key={meeting_key}&session_key={session_key}"])

        rows = find_list_by_keys(race_results, ["session_result", "results"]) or (race_results if isinstance(race_results, list) else None)
        if not rows:
            return [TextContent(type="text", text="No recent race data available.")]

        race_name = latest_race_meeting.get("meeting_name", "Latest Race")
        date = latest_session.get("date_start", "Unknown")[:10] if latest_session.get("date_start") else "Unknown"
        circuit = latest_race_meeting.get("location", {}).get("country", "Unknown") if isinstance(latest_race_meeting.get("location"), dict) else latest_race_meeting.get("country", "Unknown")

        results = [f"## {race_name} - {date}\n"]
        results.append(f"Circuit: {circuit}\n\n")
        results.append(f"{'Pos':<4} {'Driver':<20} {'Team':<20} {'Time':<12}")
        results.append("-" * 56)

        for entry in rows[:20]:  # Top 20
            if not isinstance(entry, dict):
                continue
            position = format_text(first_matching_value(entry, ["position", "pos"]))
            driver = format_name(first_matching_value(entry, ["full_name", "name"]))
            team = format_text(first_matching_value(entry, ["team_name", "team"]))
            time = format_text(first_matching_value(entry, ["time", "gap"]))
            results.append(f"{position:<4} {driver:<20} {team:<20} {time:<12}")

        return [TextContent(type="text", text="\n".join(results))]
    except requests.RequestException as e:
        return [TextContent(type="text", text=f"Error fetching race results: {str(e)}")]


@server.tool(
    title="Get Constructor Standings",
    description="Get current Formula 1 constructor/team championship standings",
)
async def get_constructor_standings() -> list[TextContent]:
    try:
        data = fetch_openf1_json(["championship_teams"])

        rows = find_list_by_keys(data, ["team_standings", "standings"])
        if not rows:
            return [TextContent(type="text", text="No constructor standings available.")]

        results = ["## Current Constructor Standings\n"]
        results.append(f"{'Pos':<4} {'Team':<20} {'Points':<8} {'Wins':<6}")
        results.append("-" * 42)

        for entry in rows:
            if not isinstance(entry, dict):
                continue
            position = format_text(first_matching_value(entry, ["position", "pos", "rank"]))
            team = format_text(first_matching_value(entry, ["team_name", "teamName", "name"]))
            points = format_text(first_matching_value(entry, ["points", "pts"]))
            wins = format_text(first_matching_value(entry, ["wins", "win"]))
            results.append(f"{position:<4} {team:<20} {points:<8} {wins:<6}")

        return [TextContent(type="text", text="\n".join(results))]
    except requests.RequestException as e:
        return [TextContent(type="text", text=f"Error fetching constructor standings: {str(e)}")]


@server.tool(
    title="Get Race Schedule",
    description="Get the F1 race schedule for the current season",
)
async def get_race_schedule() -> list[TextContent]:
    try:
        import datetime
        year = datetime.datetime.now().year
        data = fetch_openf1_json([f"meetings?year={year}"])

        rows = find_list_by_keys(data, ["meetings"])
        if not rows:
            rows = data if isinstance(data, list) else None
        if not rows:
            return [TextContent(type="text", text="No race schedule available.")]

        results = ["## F1 Season Race Schedule\n"]
        results.append(f"{'Round':<6} {'Race':<30} {'Date':<12} {'Circuit':<25}")
        results.append("-" * 78)

        for entry in rows:
            if not isinstance(entry, dict):
                continue
            round_num = format_text(first_matching_value(entry, ["round_number", "round", "meeting_number"]))
            race_name = format_text(first_matching_value(entry, ["meeting_name", "name", "event"]))
            date = format_text(first_matching_value(entry, ["date_start", "date"]))[:10] if entry.get("date_start") else ""
            location = entry.get("location", {})
            if isinstance(location, dict):
                circuit = format_text(first_matching_value(location, ["country", "circuit", "venue"]))
            else:
                circuit = format_text(first_matching_value(entry, ["country", "circuit", "venue"]))
            results.append(f"{round_num:<6} {race_name:<30} {date:<12} {circuit:<25}")

        return [TextContent(type="text", text="\n".join(results))]
    except requests.RequestException as e:
        return [TextContent(type="text", text=f"Error fetching race schedule: {str(e)}")]


def main():
    """Run the MCP server."""
    server.run("stdio")


if __name__ == "__main__":
    main()
