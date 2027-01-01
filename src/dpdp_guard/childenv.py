"""What a program that we start may know of our settings.

The settings of the app hold passwords and keys: of the database, of the sign-in, of the vault. Git, Gitleaks, the browser and
the processes that read somebody else's files work on things we do not trust, and they need none of it. So they get this short
list, and whoever starts a program names what it needs on top."""

from __future__ import annotations

import os
from pathlib import Path

# What a program needs to start and to find its files, on Windows too
_START = """PATH PATHEXT HOME LANG LANGUAGE LC_ALL LC_CTYPE TZ TMPDIR TEMP TMP USER LOGNAME USERNAME SHELL COMSPEC
SYSTEMROOT SYSTEMDRIVE WINDIR USERPROFILE HOMEDRIVE HOMEPATH APPDATA LOCALAPPDATA PROGRAMDATA PROGRAMFILES PROGRAMFILES(X86)
PROGRAMW6432 COMMONPROGRAMFILES NUMBER_OF_PROCESSORS PROCESSOR_ARCHITECTURE OS
LD_LIBRARY_PATH DYLD_LIBRARY_PATH VIRTUAL_ENV PYTHONHOME PYTHONUSERBASE
DISPLAY XAUTHORITY FONTCONFIG_PATH FONTCONFIG_FILE XDG_RUNTIME_DIR XDG_CONFIG_HOME XDG_CACHE_HOME
DPDP_RULEPACK DPDP_MAX_REPO_MB"""
# Only for a program that goes to the internet. The address of a company proxy can hold a login.
_NETWORK = "HTTP_PROXY HTTPS_PROXY ALL_PROXY NO_PROXY SSL_CERT_FILE SSL_CERT_DIR CURL_CA_BUNDLE REQUESTS_CA_BUNDLE"


def plain(more: dict[str, str] | None = None, network: bool = False) -> dict[str, str]:
    """The short list, and `more` on top. network: for Git when it fetches. It also keeps its own settings (GIT_...), for
    example the protocols or the certificate that the company allows."""
    keep = {*_START.split(), *(_NETWORK.split() if network else ())}
    mine = lambda k: k in keep or network and k.startswith("GIT_")  # noqa: E731
    return {k: v for k, v in os.environ.items() if mine(k.upper())} | (more or {})


def python() -> dict[str, str]:
    """For a Python process of our own: this running copy of the app first, never another installed one."""
    here = str(Path(__file__).resolve().parents[1])
    rest = [x for x in os.environ.get("PYTHONPATH", "").split(os.pathsep) if x and x != here]
    return plain({"PYTHONPATH": os.pathsep.join([here, *rest]), "PYTHONUTF8": "1"})
