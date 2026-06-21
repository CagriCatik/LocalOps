import asyncio
import os
import sys

from agent.banner import render_banner
from agent.adapters.outbound.mcp_client import McpToolClient
from agent.adapters.outbound.ollama_client import OllamaClient
from agent.mcp_env import build_mcp_env
from agent.tool_loop import run_agent_turn


async def main() -> None:
    # Windows consoles often default to a non-UTF-8 code page (cp1252/cp437),
    # and that default applies even more strictly when stdout/stderr aren't a
    # real interactive console (piped or redirected). Without this, a model
    # reply containing an emoji or other char outside that code page crashes
    # with UnicodeEncodeError instead of printing the answer.
    sys.stdout.reconfigure(errors="replace")
    sys.stderr.reconfigure(errors="replace")

    model = os.environ.get("OLLAMA_MODEL", "qwen3.5:9b")
    ollama_host = os.environ.get("OLLAMA_HOST", "http://localhost:11434")
    if os.environ.get("LOCALOPS_NO_BANNER") != "1":
        print(render_banner(), file=sys.stderr)
        print(f"Model: {model} | Ollama: {ollama_host}", file=sys.stderr)
        print(file=sys.stderr)

    ollama_client = OllamaClient(model=model, host=ollama_host)
    mcp_client = McpToolClient(
        command=sys.executable,
        args=["-m", "mcp_server.adapters.inbound.server"],
        env=build_mcp_env(),
    )

    user_message = " ".join(sys.argv[1:]) or "What should I work on next?"

    async with mcp_client:
        result = await run_agent_turn(user_message, ollama_client, mcp_client)

    print(result.final_answer)


if __name__ == "__main__":
    from config_loader import load_config_into_env

    load_config_into_env()
    asyncio.run(main())
