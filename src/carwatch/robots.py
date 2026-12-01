"""Un parser mic de robots.txt, cu suport pentru wildcard-uri.

De ce nu `urllib.robotparser` din biblioteca standard? Pentru că acela
compară doar prefixe și NU înțelege `*` și `$`. Autovit folosește exact
reguli de tipul `Disallow: *_price*`, pe care robotparser le-ar ignora
în tăcere, și am crede că avem voie când de fapt nu avem.

Implementăm regulile din RFC 9309 (standardul robots.txt):
  * alegem grupul cu cel mai specific User-agent care ne potrivește, altfel `*`;
  * dintre regulile care se potrivesc cu calea, câștigă cea mai LUNGĂ;
  * la egalitate de lungime, câștigă Allow;
  * `*` = orice secvență de caractere, `$` la final = sfârșitul URL-ului.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from urllib.parse import urlparse


@dataclass
class _Group:
    agents: list[str] = field(default_factory=list)
    rules: list[tuple[bool, str]] = field(default_factory=list)  # (allow?, pattern)


def _pattern_to_regex(pattern: str) -> re.Pattern[str]:
    anchored = pattern.endswith("$")
    if anchored:
        pattern = pattern[:-1]
    # re.escape protejează caractere precum `.` sau `?`, apoi refacem `*`.
    body = re.escape(pattern).replace(r"\*", ".*")
    return re.compile("^" + body + ("$" if anchored else ""))


class RobotsRules:
    def __init__(self, text: str):
        self.groups: list[_Group] = []
        current: _Group | None = None
        last_was_agent = False
        for raw_line in text.splitlines():
            line = raw_line.split("#", 1)[0].strip()
            if ":" not in line:
                continue
            key, value = (p.strip() for p in line.split(":", 1))
            key = key.lower()
            if key == "user-agent":
                # Mai multe linii User-agent consecutive formează un singur grup.
                if current is None or not last_was_agent:
                    current = _Group()
                    self.groups.append(current)
                current.agents.append(value.lower())
                last_was_agent = True
            elif key in ("allow", "disallow") and current is not None:
                last_was_agent = False
                if value:  # "Disallow:" gol înseamnă „totul permis”
                    current.rules.append((key == "allow", value))
            else:
                last_was_agent = False

    def _group_for(self, user_agent: str) -> list[tuple[bool, str]]:
        token = user_agent.split("/", 1)[0].lower()
        best, best_len = None, -1
        for g in self.groups:
            for a in g.agents:
                # RFC 9309: potrivire exactă pe „product token”, fără majuscule.
                if a != "*" and a == token and len(a) > best_len:
                    best, best_len = g, len(a)
        if best is None:
            rules = [r for g in self.groups if "*" in g.agents for r in g.rules]
            return rules
        return best.rules

    def can_fetch(self, user_agent: str, url: str) -> bool:
        parsed = urlparse(url)
        path = (parsed.path or "/") + (f"?{parsed.query}" if parsed.query else "")
        verdict, match_len = True, -1
        for allow, pattern in self._group_for(user_agent):
            if _pattern_to_regex(pattern).match(path):
                length = len(pattern)
                if length > match_len or (length == match_len and allow):
                    verdict, match_len = allow, length
        return verdict
