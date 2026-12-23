"""What policy is about, and how it connects.

Taxonomy: the categories in taxonomy.json (loans, vehicles, borrowers, topics, papers, approvers) and their other names.
Ontology:  facts that join them, such as (circular rule) limits (loan to value). Each rule's facts are read from the
           reply SF Intelligence already gives, so this works the same with practice circulars and the real service.

It only explains. Limits, approvals and signatures are decided elsewhere, and nothing there reads this module."""
from __future__ import annotations

import json
import re
from pathlib import Path

from rl_core.policy_mask import merge_caps

SCOPE = ("product", "vehicle", "borrower")  # the branches that say who or what a rule is for
_SIGN_OFF = re.compile(r"approv|deviation|sanction|sign", re.I)


def branch(cid: str) -> str:
    return cid.split(".")[0]


def _pattern(name: str) -> re.Pattern:
    words = r"[\s-]+".join(re.escape(w) for w in re.split(r"[\s-]+", name))
    code = name.isupper() and len(name) > 1  # HO, BM and LTV are codes; "ho" and "bm" are not
    return re.compile(rf"(?<!\w){words}(?:s|es)?(?!\w)", 0 if code else re.I)


class Ontology:
    def __init__(self, data: dict):
        self.branches, self.relations = data["branches"], data["relations"]
        self.concepts = {c["id"]: c for c in data["concepts"]}
        self.facts = [tuple(f) for f in data["facts"]]
        self._check(data)
        self.limit_of = {k: (c["id"], unit) for c in data["concepts"] for k, unit in c.get("limits", {}).items()}
        names = [(n, c["id"]) for c in data["concepts"] if branch(c["id"]) != "detail" for n in [c["label"], *c.get("names", [])]]
        self._names = [(_pattern(n), cid) for n, cid in names]

    def _check(self, data: dict) -> None:
        """Stops a wrong edit to taxonomy.json when Saarathi starts, and says what to fix."""
        if len(self.concepts) != len(data["concepts"]):
            raise ValueError("taxonomy.json: two concepts share an id")
        seen: dict[str, str] = {}
        for cid, c in self.concepts.items():
            if branch(cid) not in self.branches:
                raise ValueError(f"taxonomy.json: {cid} is in an unknown branch")
            path, up = {cid}, c.get("parent")
            while up:
                if up not in self.concepts or branch(up) != branch(cid) or up in path:
                    raise ValueError(f"taxonomy.json: {cid} has a wrong parent ({up})")
                path.add(up)
                up = self.concepts[up].get("parent")
            if branch(cid) != "detail":
                for n in {n.lower() for n in [c["label"], *c.get("names", [])]}:
                    if seen.setdefault(n, cid) != cid:
                        raise ValueError(f"taxonomy.json: '{n}' names both {seen[n]} and {cid}")
        for a, rel, b in self.facts:
            r = self.relations.get(rel)
            if not r or a not in self.concepts or b not in self.concepts or branch(a) not in r["from"] or branch(b) not in r["to"]:
                raise ValueError(f"taxonomy.json: this fact doesn't fit: {a} {rel} {b}")

    # ------------------------------------------------------------ taxonomy
    def label(self, cid: str) -> str:
        return self.concepts[cid]["label"]

    def up(self, cid: str) -> list[str]:
        """The concept, then its parents."""
        out = [cid]
        while p := self.concepts[out[-1]].get("parent"):
            out.append(p)
        return out

    def find(self, text: str) -> list[str]:
        """Concepts named in the text. A name inside a longer one is ignored, so 'mini truck' is not also 'truck'."""
        spans = [(m.start(), m.end(), cid) for rx, cid in self._names for m in rx.finditer(text)]
        found = list(dict.fromkeys(c for a, b, c in sorted(spans) if not any(x <= a and b <= y and y - x > b - a for x, y, _ in spans)))
        return [c for c in found if not any(c != o and c in self.up(o) for o in found)]  # keep the most exact

    # ------------------------------------------------------------ rules become facts
    def rules(self, policy: dict) -> list[dict]:
        out = []
        for kind, p in [("against", p) for p in policy["policies_against"]] + [("for", p) for p in policy["policies_for"]]:
            text = p.get("rule", "")
            here, title = self.find(text), self.find(p.get("title", ""))
            pick = lambda *b: [c for c in here if branch(c) in b] or [c for c in title if branch(c) in b]
            limits = []
            for k, v in merge_caps([p])[0].items():
                if k in self.limit_of:
                    cid, unit = self.limit_of[k]
                    word = "" if k == "max_processing_fee_pct" else "at most " if k.startswith("max_") else "at least " if k.startswith("min_") else "after "
                    shown = f"{word}{v:g}{unit}"
                    if not any(x["topic"] == cid and x["text"] == shown for x in limits):  # one number can be read as two kinds of LTV limit
                        limits.append({"key": k, "topic": cid, "value": v, "text": shown})
            topics = list(dict.fromkeys([x["topic"] for x in limits] or pick("topic", "paper")))
            who = list(dict.fromkeys(self.find(p.get("deviation_authority") or "") + here))
            out.append({"circular": p.get("circular_id", ""), "title": p.get("title", ""), "text": text, "topics": topics, "limits": limits,
                        "scope": [c for b in SCOPE for c in pick(b)], "approvers": [c for c in who if branch(c) == "authority"],
                        "approver_link": "needs_approval_from" if _SIGN_OFF.search(text) else "handled_by",
                        "kind": "limits" if limits else "allows" if kind == "for" else "sets_condition_on",
                        "counted": bool(p.get("enforces")) or p.get("circular_id") == "FALLBACK/LOCAL/BASELINE", "replaced_by": p.get("superseded_by", "")})
        # "A higher amount needs approval from the ZCM" belongs to the limit stated just before it in the same circular.
        kept = []
        for r in out:
            home = next((x for x in out if x is not r and x["limits"] and r["circular"] and x["circular"] == r["circular"] and set(x["topics"]) & set(r["topics"])), None)
            if home and not r["limits"] and r["approvers"] and r["kind"] != "allows":
                home["approvers"] = list(dict.fromkeys(home["approvers"] + r["approvers"]))
                home["approver_link"] = r["approver_link"]
                home["text"] += " " + r["text"]
            else:
                kept.append(r)
        for i, r in enumerate(kept, 1):
            r["id"] = f"rule.{i}"
            r["sorted"] = bool(r["topics"])
        return kept

    def rule_facts(self, rules: list[dict]) -> list[tuple]:
        out = []
        for r in rules:
            out += [(r["id"], "applies_to", c) for c in r["scope"]] + [(r["id"], r["kind"], c) for c in r["topics"]]
            out += [(r["id"], r["approver_link"], c) for c in r["approvers"]]
        return out

    # ------------------------------------------------------------ reasoning
    def fits(self, rule: dict, have: dict[str, str]) -> bool | None:
        """Is the rule for this loan? None when a missing detail decides it. `have` is the known concept in each branch."""
        answer: bool | None = True
        for b in SCOPE:
            named = [c for c in rule["scope"] if branch(c) == b]
            if not named:
                continue
            known = self.up(have[b]) if have.get(b) else []
            if any(c in known for c in named):
                continue
            if not known or any(have[b] in self.up(c) for c in named):
                answer = None
            else:
                return False
        return answer

    def loan(self, attrs: dict, vehicle: str | None, product: str = "product.used_cv") -> dict[str, str]:
        have = {"product": product}
        if "product.cv" in self.up(product):
            have["borrower"] = "borrower.operator"
        if v := next((c for c in self.concepts if branch(c) == "vehicle" and self.label(c) == vehicle), None):
            have["vehicle"] = v
        for cid, c in self.concepts.items():
            for key, (low, high) in (c.get("when", {}) if branch(cid) != "borrower" or "borrower" in have else {}).items():
                x = attrs.get(key)
                if x is not None and (low is None or x >= low) and (high is None or x < high):
                    have[branch(cid)] = cid
        return have

    def explain(self, policy: dict, attrs: dict, vehicle: str | None, product: str = "product.used_cv") -> dict:
        """Why each rule does or doesn't apply to one loan. Uses loan figures only, never names or numbers of people."""
        have, ref = self.loan(attrs, vehicle, product), lambda c, extra="": {"id": c, "label": self.label(c) + extra}
        out: dict[str, list] = {"apply": [], "unsure": [], "other": [], "unsorted": []}
        for r in self.rules(policy):
            row = {k: r[k] for k in ("circular", "title", "text", "counted", "replaced_by")} | {"path": [], "checks": []}
            if not r["sorted"]:
                out["unsorted"].append(row)
                continue
            fits = False if r["replaced_by"] else self.fits(r, have)
            first = [have["vehicle"]] if have.get("vehicle") else []
            limit = {x["topic"]: x["text"] for x in r["limits"]}
            row["path"] = [ref(c) for c in dict.fromkeys((first if fits else []) + r["scope"])] + [ref(t, f", {limit[t]}" if t in limit else "") for t in r["topics"]] + [ref(a) for a in r["approvers"]]
            for x in r["limits"]:
                field = self.concepts[x["topic"]].get("value")
                if fits and field and attrs.get(field) is not None:
                    row["checks"].append({"label": self.label(x["topic"]), "actual": f"{attrs[field]:g}{self.limit_of[x['key']][1]}",
                                          "ok": attrs[field] <= x["value"] if x["key"].startswith("max_") else attrs[field] >= x["value"]})
            out["apply" if fits else "unsure" if fits is None else "other"].append(row)
        return out

    def map(self, policies: list[dict]) -> dict:
        """Everything the Policy map page shows: categories, connections and the rules under each category."""
        joined: dict[str, list] = {"policies_for": [], "policies_against": []}
        for side, rows in joined.items():
            seen = set()
            for p in (p for policy in policies for p in policy[side]):
                if (k := (p.get("circular_id"), p.get("rule"))) not in seen:
                    seen.add(k)
                    rows.append(p)
        rules = self.rules(joined)
        facts = self.facts + self.rule_facts(rules)
        concepts = []
        for cid, c in self.concepts.items():
            b = branch(cid)
            if b in SCOPE:  # a rule for all commercial vehicle loans also covers used ones
                mine = [r["id"] for r in rules if r["sorted"] and not r["replaced_by"] and self.fits({"scope": [x for x in r["scope"] if branch(x) == b]}, {b: cid}) is not False]
            else:
                mine = [r["id"] for r in rules if any(cid in self.up(x) for x in r["topics"] + r["approvers"])]
            concepts.append({"id": cid, "label": c["label"], "branch": b, "parent": c.get("parent"), "names": c.get("names", []), "about": c.get("about", ""), "path": [self.label(x) for x in reversed(self.up(cid))], "rules": mine})
        return {"branches": self.branches, "relations": self.relations, "concepts": concepts, "facts": facts,
                "rules": [{k: r[k] for k in ("id", "circular", "title", "text", "sorted", "replaced_by")} for r in rules]}


ONTOLOGY = Ontology(json.loads((Path(__file__).parent / "taxonomy.json").read_text(encoding="utf-8")))
