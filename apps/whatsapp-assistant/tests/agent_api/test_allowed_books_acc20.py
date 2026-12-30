"""ACC-20: the books on WhatsApp are the dashboard's own reads (/accounts/...): never a write, in the payments area,
each with its page."""

from __future__ import annotations

import pytest

from agent_api.app import build_api_app
from agent_api.links import PAGES
from agent_api.tool_areas import AREAS
from agent_api.tools import ALLOWED, build_tools

READS = {"money_today": "/accounts/home", "profit_and_loss": "/accounts/pl", "cash_book": "/accounts/cash-bank",
         "gst_summary": "/accounts/gst"}


@pytest.fixture(scope="module")
def tools():  # noqa: ANN201
    return build_tools(build_api_app(None).openapi(), tuple(a for a in ALLOWED if a.name in READS))


@pytest.mark.parametrize(("name", "path"), READS.items())
def test_the_books_are_read_only_tools(tools, name: str, path: str) -> None:  # noqa: ANN001
    assert (tools[name].method, tools[name].path, tools[name].is_write) == ("GET", path, False)
    assert name in AREAS["payments"].tools and name in PAGES


def test_the_options_the_descriptions_name_are_there(tools) -> None:  # noqa: ANN001
    assert {"date_from", "date_to", "project_id", "compare"} <= set(tools["profit_and_loss"].query_params)
    assert "totals_only" in tools["gst_summary"].query_params and "project_id" in tools["money_today"].query_params
