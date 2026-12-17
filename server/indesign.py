"""Run primitives.jsx in InDesign over COM. One call, one COM session, no document handles kept."""
import json
from pathlib import Path

import pythoncom
import win32com.client
from mcp.server.mcpserver.exceptions import ToolError

JSX = Path(__file__).with_name("primitives.jsx").read_text(encoding="ascii")
JAVASCRIPT = 1246973031


class InDesignError(ToolError):
    """Only a ToolError message reaches the agent. Other exceptions arrive without their text."""


def call(action, **args):
    args["action"] = action
    source = "var ARGS = " + json.dumps(args, ensure_ascii=True) + ";\n" + JSX
    pythoncom.CoInitialize()
    try:
        app = win32com.client.Dispatch("InDesign.Application")
        raw = app.DoScript(source, JAVASCRIPT)
    except pythoncom.com_error as e:
        raise InDesignError(f"InDesign did not answer: {e}") from e
    finally:
        pythoncom.CoUninitialize()
    reply = json.loads(raw)
    if not reply["ok"]:
        raise InDesignError(reply["error"])
    return reply["data"]
