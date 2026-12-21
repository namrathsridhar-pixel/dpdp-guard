"""Tests run in open mode without the local sign-in screen unless a test turns it on."""

import os

os.environ.setdefault("DPDP_LOCAL_LOGIN", "0")
