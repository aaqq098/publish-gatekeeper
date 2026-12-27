#!/usr/bin/env python3
"""Publish Gatekeeper — a Sprite-ready personal agent core (built 2026-12-27).

Watches an inbox folder (the Box connector drops drafts here), checks each
draft before anything is published, and turns it into an exact approval
packet. Nothing is released without an explicit approve. Every decision is
written to an append-only audit log that can be replayed.

Fail-closed: if the audit log cannot be written, the draft is blocked.

Stdlib only, so it runs unchanged on a Fly Sprite or locally for the demo.
"""
from __future__ import annotations

import hashlib
import json
import re
import sys
from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone
from pathlib import Path

# Rules learned from real publishing incidents, kept platform-scoped.
PLATFORM_RULES = {
    "binance_square": {
        "forbidden": [r"ref=[A-Z0-9]{6,}", r"邀请码\s*[:：]?\s*[A-Z0-9]{6,}"],
        "reason": "Square posts must not carry a referral code/link (affiliate disclosure only).",
    },
    "quora": {
        "forbidden": [r"https?://\S*ref=", r"邀请码"],
        "reason": "Quora answers: no affiliate links/codes, disclosure only.",
    },
}
GENERIC_FORBIDDEN = [r"保证收益", r"稳赚", r"guaranteed profit"]


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def fingerprint(text: str) -> str:
    normalized = re.sub(r"\s+", " ", text.strip().lower())
    return hashlib.sha256(normalized.encode()).hexdigest()[:16]


@dataclass
class Packet:
    id: str
    title: str
    platform: str
    fingerprint: str
    verdict: str  # "awaiting_approval" | "blocked"
    findings: list = field(default_factory=list)
    exact_action: str = ""
    title_alternatives: list = field(default_factory=list)
    created_at: str = field(default_factory=now)


class Gatekeeper:
    def __init__(self, state_dir: Path):
        self.state_dir = state_dir
        self.state_dir.mkdir(parents=True, exist_ok=True)
        self.audit_path = self.state_dir / "audit.jsonl"
        self.ledger_path = self.state_dir / "published.json"
        self.packets_path = self.state_dir / "packets.json"

    # -- audit (fail-closed) -------------------------------------------------
    def audit(self, event: str, **data) -> bool:
        try:
            with self.audit_path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps({"at": now(), "event": event, **data},
                                    ensure_ascii=False) + "\n")
            return True
        except OSError:
            return False

    def _load(self, path: Path, default):
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return default

    def _save(self, path: Path, data) -> None:
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2),
                        encoding="utf-8")

    # -- checks ---------------------------------------------------------------
    def check(self, title: str, body: str, platform: str) -> Packet:
        fp = fingerprint(title + "\n" + body)
        findings = []

        published = self._load(self.ledger_path, {})
        if fp in published:
            findings.append(
                f"DUPLICATE: identical draft already released as "
                f"{published[fp]['packet_id']} at {published[fp]['at']}.")

        rules = PLATFORM_RULES.get(platform, {})
        for pattern in rules.get("forbidden", []):
            if re.search(pattern, body, re.IGNORECASE):
                findings.append(f"PLATFORM RULE ({platform}): {rules['reason']}")
                break
        for pattern in GENERIC_FORBIDDEN:
            if re.search(pattern, body, re.IGNORECASE):
                findings.append(f"CLAIM: forbidden promise matched /{pattern}/.")

        if not body.strip():
            findings.append("EMPTY: draft has no body.")

        packet = Packet(
            id=f"pkt-{fp[:8]}",
            title=title, platform=platform, fingerprint=fp,
            verdict="blocked" if findings else "awaiting_approval",
            findings=findings,
            exact_action=(f"Publish to {platform}: \"{title}\" "
                          f"({len(body)} chars, fingerprint {fp})"),
            title_alternatives=self._title_alternatives(title),
        )
        if not self.audit("checked", packet=asdict(packet)):
            packet.verdict = "blocked"
            packet.findings.append("FAIL-CLOSED: audit log unwritable.")
            return packet

        packets = self._load(self.packets_path, {})
        packets[packet.id] = asdict(packet)
        self._save(self.packets_path, packets)
        return packet

    @staticmethod
    def _title_alternatives(title: str) -> list:
        base = title.strip().rstrip("。！？!?")
        return [base, f"{base}，先看这笔账", f"{base}？别急着下单"]

    # -- approval -------------------------------------------------------------
    def decide(self, packet_id: str, approve: bool, by: str = "owner") -> dict:
        packets = self._load(self.packets_path, {})
        packet = packets.get(packet_id)
        if packet is None:
            return {"ok": False, "error": f"unknown packet {packet_id}"}
        if packet["verdict"] == "blocked":
            return {"ok": False, "error": "blocked packets cannot be approved",
                    "findings": packet["findings"]}
        if packet["verdict"] != "awaiting_approval":
            return {"ok": False, "error": f"already {packet['verdict']}"}

        verdict = "approved_released" if approve else "rejected"
        if not self.audit("decision", packet_id=packet_id,
                          verdict=verdict, by=by):
            return {"ok": False, "error": "FAIL-CLOSED: audit log unwritable"}
        packet["verdict"] = verdict
        packets[packet_id] = packet
        self._save(self.packets_path, packets)
        if approve:
            published = self._load(self.ledger_path, {})
            published[packet["fingerprint"]] = {
                "packet_id": packet_id, "at": now(), "title": packet["title"]}
            self._save(self.ledger_path, published)
        return {"ok": True, "packet_id": packet_id, "verdict": verdict,
                "exact_action": packet["exact_action"]}

    def replay(self) -> list:
        """Rebuild the decision history from the audit log alone."""
        events = []
        if self.audit_path.exists():
            for line in self.audit_path.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    events.append(json.loads(line))
        return events

    # -- inbox (Box connector drop point) -------------------------------------
    def scan_inbox(self, inbox: Path) -> list:
        """Each .md draft: first line '# title', optional 'platform: x' line."""
        results = []
        for path in sorted(inbox.glob("*.md")):
            text = path.read_text(encoding="utf-8")
            lines = text.splitlines()
            title = lines[0].lstrip("# ").strip() if lines else path.stem
            platform = "generic"
            body_lines = []
            for line in lines[1:]:
                if line.lower().startswith("platform:"):
                    platform = line.split(":", 1)[1].strip()
                else:
                    body_lines.append(line)
            results.append(self.check(title, "\n".join(body_lines).strip(),
                                      platform))
        return results


def main(argv: list) -> int:
    here = Path(__file__).resolve().parent
    gk = Gatekeeper(here / "state")
    cmd = argv[1] if len(argv) > 1 else "demo"
    if cmd == "scan":
        for p in gk.scan_inbox(here / "inbox"):
            print(json.dumps(asdict(p), ensure_ascii=False))
    elif cmd in ("approve", "reject") and len(argv) > 2:
        print(json.dumps(gk.decide(argv[2], cmd == "approve"),
                         ensure_ascii=False))
    elif cmd == "replay":
        for e in gk.replay():
            print(json.dumps(e, ensure_ascii=False))
    else:
        print(__doc__)
        print("usage: gatekeeper.py scan | approve <id> | reject <id> | replay")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
