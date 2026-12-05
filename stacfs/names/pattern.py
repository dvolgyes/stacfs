"""Plain names: usable as file names and in request paths without encoding."""

import re

PLAIN = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,254}")
