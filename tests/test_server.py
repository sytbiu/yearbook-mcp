import json
import subprocess
import sys

import anyio
import pytest
from mcp import Client

from yearbook_mcp.samples import write_samples
from yearbook_mcp.server import server

TOOLS = {"scan_exports", "year_in_review", "top_items", "activity_over_time", "what_happened_on", "build_report",
         "export_guide"}


@pytest.fixture(scope="module")
def paths(tmp_path_factory):
    return [str(p) for p in write_samples(tmp_path_factory.mktemp("s"))]


async def _call(name, args):
    async with Client(server) as c:
        return await c.call_tool(name, args)


def call(name, args):
    return anyio.run(_call, name, args)


def test_tools_listed():
    async def go():
        async with Client(server) as c:
            return (await c.list_tools()).tools

    tools = {t.name: t for t in anyio.run(go)}
    assert set(tools) == TOOLS
    for name, t in tools.items():
        assert t.annotations.read_only_hint is (name != "build_report")
        assert not t.annotations.open_world_hint


def test_tools_through_mcp(paths, tmp_path):
    r = call("scan_exports", {"paths": paths, "timezone": "America/New_York"})
    assert not r.is_error, r.content
    r = call("year_in_review", {"paths": paths[0], "year": 2026, "timezone": "America/New_York"})
    assert not r.is_error and r.structured_content["period"] == "2026"
    r = call("top_items", {"paths": paths, "list_name": "channels", "year": 2026, "hour_from": 22, "hour_to": 2,
                           "timezone": "America/New_York", "limit": 3})
    assert not r.is_error and len(r.structured_content["rows"]) == 3
    r = call("activity_over_time", {"paths": paths, "platform": "apple_health", "by": "weekday", "year": 2026})
    assert not r.is_error and len(r.structured_content["points"]) == 7
    r = call("what_happened_on", {"paths": paths, "date": "2026-03-08", "timezone": "America/New_York"})
    assert not r.is_error and r.structured_content["items"] > 0
    out = tmp_path / "y.html"
    r = call("build_report", {"paths": paths, "output_path": str(out), "year": 2026, "lang": "zh"})
    assert not r.is_error and out.exists()
    r = call("export_guide", {"platform": "spotify", "lang": "zh"})
    assert not r.is_error
    json.dumps(r.structured_content, ensure_ascii=False)


def test_errors_come_back_readable(paths):
    r = call("year_in_review", {"paths": paths, "year": 1999})
    assert r.is_error and "Years with data" in r.content[0].text
    r = call("year_in_review", {"paths": "/no/such/folder"})
    assert r.is_error and "Path not found" in r.content[0].text
    r = call("top_items", {"paths": paths, "list_name": "artists", "timezone": "Mars/Base"})
    assert r.is_error and "Unknown timezone" in r.content[0].text


def test_cli(paths, tmp_path):
    out = subprocess.run([sys.executable, "-m", "yearbook_mcp", "scan", *paths, "--tz", "UTC"], capture_output=True, text=True, encoding="utf-8")
    assert out.returncode == 0, out.stderr
    assert "Spotify" in json.loads(out.stdout)["platforms"]
    html = tmp_path / "cli.html"
    out = subprocess.run([sys.executable, "-m", "yearbook_mcp", "report", *paths, "--year", "2026", "-o", str(html)],
                         capture_output=True, text=True, encoding="utf-8")
    assert out.returncode == 0 and html.exists(), out.stderr
    out = subprocess.run([sys.executable, "-m", "yearbook_mcp", "summary", "/nope"], capture_output=True, text=True, encoding="utf-8")
    assert out.returncode == 2 and "Path not found" in out.stderr
    out = subprocess.run([sys.executable, "-m", "yearbook_mcp", "guide", "netflix"], capture_output=True, text=True, encoding="utf-8")
    assert out.returncode == 0 and "getmyinfo" in out.stdout
