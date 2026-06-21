import asyncio

from agent import cli
from agent.banner import render_banner


def test_render_banner_contains_app_name() -> None:
    banner = render_banner()

    assert banner
    assert "LocalOps" in banner.replace(" ", "")


def test_cli_banner_can_be_disabled(monkeypatch, capsys) -> None:
    class FakeMcpClient:
        def __init__(self, *args, **kwargs) -> None:
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb) -> None:
            return None

    class FakeOllamaClient:
        def __init__(self, *args, **kwargs) -> None:
            pass

    class FakeResult:
        final_answer = "done"

    async def fake_run_agent_turn(*args, **kwargs):
        return FakeResult()

    monkeypatch.setenv("LOCALOPS_NO_BANNER", "1")
    monkeypatch.setattr(cli, "McpToolClient", FakeMcpClient)
    monkeypatch.setattr(cli, "OllamaClient", FakeOllamaClient)
    monkeypatch.setattr(cli, "run_agent_turn", fake_run_agent_turn)
    monkeypatch.setattr(cli.sys, "argv", ["agent.cli", "hello"])

    asyncio.run(cli.main())

    captured = capsys.readouterr()
    assert captured.out == "done\n"
    assert captured.err == ""
