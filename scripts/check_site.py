"""Load the assembled viewer over HTTP and check that the browser renders every card."""

import json
import subprocess
import sys
from functools import partial
from html.parser import HTMLParser
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread


class CardParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids = []

    def handle_starttag(self, tag, attrs):
        if tag == "article":
            attributes = dict(attrs)
            if "card" in attributes.get("class", "").split():
                self.ids.append(attributes.get("id"))


def check_site(directory, browser):
    bundle = json.loads((directory / "biographies.json").read_bytes())
    expected = [entry["id"] for entry in bundle["entries"]]
    if not expected or not all(isinstance(key, str) and key for key in expected) or len(set(expected)) != len(expected):
        raise ValueError("The bundle must have nonempty entries with distinct card IDs")

    handler = partial(SimpleHTTPRequestHandler, directory=directory)
    with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server, TemporaryDirectory() as profile:
        Thread(target=server.serve_forever, daemon=True).start()
        try:
            result = subprocess.run([
                browser, "--headless", "--disable-gpu", "--disable-background-networking",
                "--no-first-run", "--no-proxy-server",
                "--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1",
                f"--user-data-dir={profile}", "--virtual-time-budget=10000", "--dump-dom",
                f"http://127.0.0.1:{server.server_port}/",
            ], check=True, stdout=subprocess.PIPE, timeout=120)
        finally:
            server.shutdown()

    cards = CardParser()
    cards.feed(result.stdout.decode("utf-8"))
    cards.close()
    if cards.ids != expected:
        raise ValueError(
            f"Rendered IDs differ from the bundle ({len(cards.ids)} cards displayed, {len(expected)} expected)"
        )
    print(f"Verified {len(expected)} biography cards in the browser")


if __name__ == "__main__":
    check_site(Path(sys.argv[1]), sys.argv[2])
