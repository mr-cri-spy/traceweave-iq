"""Build a network-disabled, fictional-data-only public dashboard from its template."""

import base64
import hashlib
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def build() -> str:
    html = (ROOT / "src/agentrellis/dashboard.html").read_text(encoding="utf-8")
    # Keep hidden controls in the DOM for the sample view's existing event handlers,
    # but make credential entry and API calls impossible in the published page.
    html = html.replace('<form id="auth">', '<form id="auth" hidden inert>')
    html = html.replace('type="password"', 'type="password" disabled')
    html = html.replace(
        "<small>Use a viewer key for read-only access, or an agent API key. Disconnect or reload to clear it.</small>",
        "<small>Public sample only. No live data or credentials.</small>",
    )
    html = html.replace(
        '<span id="identity"></span>',
        '<span id="identity"></span><a href="connectors.json" target="_blank" rel="noopener" aria-label="Public connector catalog">Connector catalog</a>',
    )
    html = html.replace(
        '<button id="exit" hidden>Disconnect</button>',
        '<button id="exit" hidden>Restart sample</button>',
    )
    html, count = re.subn(
        r"      async function api\(.*?\n      function sampleData\(",
        '      async function api() { throw Error("Public sample has no API access."); }\n      function sampleData(',
        html,
        flags=re.S,
    )
    if count != 1 or "fetch(" in html:
        raise ValueError("Unexpected dashboard API implementation")
    hook = 'window.addEventListener("pagehide", () => reset());'
    if hook not in html:
        raise ValueError("Dashboard startup hook changed")
    html = html.replace(hook, 'window.addEventListener("pageshow", () => $("sample").click());')
    html = html.replace(' nonce="__NONCE__"', "")
    html = html.replace("</style>", ".top a{color:#94f6d8;text-underline-offset:3px}</style>", 1)

    def digest(tag):
        value = re.search(rf"<{tag}>(.*?)</{tag}>", html, re.S).group(1)
        return base64.b64encode(hashlib.sha256(value.encode("utf-8")).digest()).decode()

    policy = (
        "default-src 'none'; connect-src 'none'; base-uri 'none'; form-action 'none'; "
        f"script-src 'sha256-{digest('script')}'; style-src 'sha256-{digest('style')}'"
    )
    return html.replace(
        "<head>", f'<head><meta http-equiv="Content-Security-Policy" content="{policy}">', 1
    )


if __name__ == "__main__":
    dest = ROOT / "dist/preview/index.html"
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(build(), encoding="utf-8")
    (dest.parent / "connectors.json").write_bytes((ROOT / "connectors/catalog.json").read_bytes())
    print(dest)
