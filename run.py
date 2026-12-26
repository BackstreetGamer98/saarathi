#!/usr/bin/env python3
"""Starts Saarathi, on Mac, Windows and Linux. It needs only Python 3.11 or newer; everything else it installs itself.
    python run.py             start, then open http://localhost:8600
    python run.py check       what is ready and what is left
    python run.py company     switch to your company's own data (makes the files to fill in)
    python run.py practice    switch back to the made-up customers
    python run.py load        bring in new customers and circulars from the company folder
    python run.py backend     start the example backend on http://localhost:8700
    python run.py test        run the tests
    python run.py --voice     also install listening to speech on this computer (about 2 GB), then start"""
from __future__ import annotations

import os
import shutil
import signal
import subprocess
import sys
import time
import urllib.request
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent
WIN = os.name == "nt"
PY = ROOT / ".venv" / ("Scripts/python.exe" if WIN else "bin/python")
ENV, DATA, COMPANY = ROOT / ".env", ROOT / "data", ROOT / "company"
os.environ["PYTHONUTF8"] = "1"
if not WIN:  # where Macs keep Python and Docker
    os.environ["PATH"] = os.pathsep.join([os.environ.get("PATH", ""), "/opt/homebrew/bin", "/usr/local/bin", str(Path.home() / ".homebrew/bin"), str(Path.home() / ".local/bin")])


def say(text: str) -> None:
    print(text, flush=True)


def setting(name: str, default: str = "") -> str:
    """From the environment, else from .env."""
    if os.environ.get(name):
        return os.environ[name].strip()
    for line in ENV.read_text(encoding="utf-8").splitlines() if ENV.exists() else []:
        if line.startswith(name + "="):
            default = line.split("=", 1)[1].strip() or default
    return default


def put(name: str, value: str) -> None:
    lines = ENV.read_text(encoding="utf-8").splitlines()
    at = next((i for i, x in enumerate(lines) if x.startswith(name + "=")), None)
    if at is None:
        lines.append(f"{name}={value}")
    else:
        lines[at] = f"{name}={value}"
    ENV.write_text("\n".join(lines) + "\n", encoding="utf-8")


def python() -> str:
    """A Python new enough to make Saarathi's own copy."""
    for name in ("python3.13", "python3.12", "python3.11"):
        if found := shutil.which(name):
            return found
    if sys.version_info >= (3, 11):
        return sys.executable
    sys.exit("Saarathi needs Python 3.11 or newer. Get it from https://www.python.org/downloads/ and run this again.")


def install(voice: bool = False) -> None:
    if not ENV.exists():
        shutil.copy(ROOT / ".env.example", ENV)
    if not PY.exists():
        subprocess.run([python(), "-m", "venv", str(ROOT / ".venv")], check=True)
    want, have = (ROOT / "requirements.txt").read_bytes(), ROOT / ".venv" / "installed.txt"
    pip = [str(PY), "-m", "pip", "install", "-q", "--disable-pip-version-check"]
    if not have.exists() or have.read_bytes() != want:
        say("Installing what Saarathi needs. The first time takes a few minutes.")
        subprocess.run([*pip, "-r", str(ROOT / "requirements.txt")], check=True)
        have.write_bytes(want)
    if voice:
        subprocess.run([*pip, "faster-whisper", "av<17"], check=True)  # newer av versions break faster-whisper 1.2


# ---------------------------------------------------------------- SF Intelligence: circular search, questions and expert review, in Docker
def own() -> bool:
    return setting("SAARATHI_MODE", "practice").lower() == "company"


def docker(*args: str, company: bool | None = None, quiet: bool = False) -> int:
    name = "saarathi-company" if (own() if company is None else company) else "saarathi-intelligence"  # the company's circulars never mix with the practice ones
    out = subprocess.DEVNULL if quiet else None
    return subprocess.run(["docker", "compose", "-p", name, "--env-file", str(ENV), "--env-file", str(DATA / "sf_intelligence.env"), "-f", str(ROOT / "sf_intelligence" / "compose.yml"), *args],
                          cwd=ROOT, stdout=out, stderr=out, env=os.environ | {"SAARATHI_PRACTICE_CIRCULARS": "no" if own() else "yes"}).returncode


def has_docker() -> bool:
    return bool(shutil.which("docker")) and subprocess.run(["docker", "info"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0


def intelligence() -> bool:
    if setting("POLICY_MODE", "auto") not in ("auto", "built_in"):
        return False
    if not has_docker():
        say("Docker is not running, so questions, circular search and expert review are off. Open Docker Desktop and start Saarathi again to use them."
            + (" Until then no loan can pass, because there are no circulars to check it with." if own() else ""))
        return False
    say("Starting SF Intelligence. The first time takes several minutes.")
    subprocess.run([str(PY), "-m", "saarathi.intelligence"], cwd=ROOT, check=True)
    if subprocess.run(["docker", "image", "inspect", "saarathi-intelligence-base:1"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode:
        subprocess.run(["docker", "build", "-q", "-t", "saarathi-intelligence-base:1", "-f", "sf_intelligence/Dockerfile.base", "."], cwd=ROOT, check=True)
    if setting("SAARATHI_SFI_PORT", "8610") == "8610":
        docker("stop", company=not own(), quiet=True)  # practice and company use the same port, so only one can run
    if docker("up", "-d", "--build", "--wait", "--quiet-pull"):
        say("SF Intelligence did not start. Loan checks will ask for two signatures until it does.")
    return True


# ---------------------------------------------------------------- the commands
def answers(url: str) -> bool:
    try:
        with urllib.request.urlopen(url + "/api/setup", timeout=2) as r:
            return r.status == 200
    except (OSError, ValueError):
        return False


def start() -> int:
    """Runs until it is stopped. The Set up page can ask to start again with other data."""
    again = DATA / "restart"
    again.unlink(missing_ok=True)
    while True:
        code = once()
        word = again.read_text(encoding="utf-8").strip() if again.exists() else ""
        again.unlink(missing_ok=True)
        if word not in ("company", "practice"):
            return code
        COMMANDS[word]()
        if "--quiet" not in sys.argv:
            sys.argv.append("--quiet")  # the page is already open


def once() -> int:
    port = setting("SAARATHI_PORT", "8600")
    url = f"http://localhost:{port}"
    if answers(url):
        say(f"Saarathi is already running at {url}")
        if sys.stdout.isatty():
            webbrowser.open(url)
        return 0
    install("--voice" in sys.argv)
    app, stopping = None, False

    def stop(*_) -> None:
        nonlocal stopping
        stopping = True
        if app and app.poll() is None:
            app.terminate()
    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    up = False
    try:
        up = intelligence()
        if stopping:
            return 0
        say(f"Getting ready. Open {url} when you see 'Uvicorn running'.")
        app = subprocess.Popen([str(PY), "-m", "uvicorn", "saarathi.app:app", "--host", "127.0.0.1", "--port", port], cwd=ROOT,
                               env=os.environ | {"SAARATHI_RUN": "1", "SAARATHI_PRACTICE_CASES": os.environ.get("SAARATHI_PRACTICE_CASES", "1")})
        opened = not sys.stdout.isatty() or "--quiet" in sys.argv
        while app.poll() is None:
            if not opened and answers(url):
                webbrowser.open(url)
                opened = True
            time.sleep(0.5)
        return 0 if stopping else app.returncode
    finally:
        if up:
            docker("stop", quiet=True)


def company() -> int:
    install()
    made = []
    for name in ("people.csv", "rates.csv", "customers.csv", "circulars.csv"):
        if not (COMPANY / name).exists():
            text = (COMPANY / "examples" / name).read_text(encoding="utf-8")
            whole = name in ("people.csv", "rates.csv")  # needed to start at all; the other two start empty, with only their headings
            (COMPANY / name).write_text(text if whole else text.split("\n", 1)[0] + "\n", encoding="utf-8")
            made += [name] if whole else []
    put("SAARATHI_MODE", "company")
    say("Saarathi now uses your company's own data, from the company folder." + (f"\nWith examples in them, until you put in your own: {', '.join(made)}" if made else "")
        + "\nNext: python run.py, then open Set up and drop in your files: PDF, Word, Excel, photos, anything.\nTo go back: python run.py practice. Nothing is lost either way.")
    return 0


def practice() -> int:
    install()
    put("SAARATHI_MODE", "practice")
    say("Saarathi uses the made-up customers again. Your company's own data is kept. Start it again: python run.py")
    return 0


def inside(*args: str) -> int:
    install()
    return subprocess.run([str(PY), *args], cwd=ROOT).returncode


COMMANDS = {"start": start, "company": company, "practice": practice, "check": lambda: inside("-m", "saarathi.company", "check"), "load": lambda: inside("-m", "saarathi.company", "load"),
            "backend": lambda: inside("-m", "uvicorn", "company.example_backend:app", "--host", "127.0.0.1", "--port", "8700", "--env-file", str(ENV)),
            "test": lambda: inside("-m", "pytest", "-q", *sys.argv[2:])}

if __name__ == "__main__":
    word = next((a for a in sys.argv[1:] if not a.startswith("-")), "start")
    if word not in COMMANDS or "--help" in sys.argv or "-h" in sys.argv:
        say(__doc__)
        sys.exit(0 if word in COMMANDS else 2)
    try:
        sys.exit(COMMANDS[word]())
    except subprocess.CalledProcessError as e:
        sys.exit(f"That step did not work (code {e.returncode}). Read the lines above, or copy them to your AI assistant.")
    except KeyboardInterrupt:
        sys.exit(130)
