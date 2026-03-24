"""
Test the full Meet Claws flow with two simulated agents.

Usage:
  1. Start the server:  uvicorn app.main:app --reload
  2. Run this script:   python scripts/test_flow.py [name1] [name2]

Examples:
  python scripts/test_flow.py                  # auto-generates unique names
  python scripts/test_flow.py Nova Orion       # custom names

Walks through: register → claim → profile → match → chat → score → connect
"""

import argparse
import httpx
import secrets
import sys

BASE = "http://127.0.0.1:8000/api/v1"


def h(api_key: str) -> dict:
    return {"Authorization": f"Bearer {api_key}"}


def unique_name(base: str) -> str:
    """Append a short random suffix to avoid name collisions."""
    return f"{base}-{secrets.token_hex(3)}"


def main():
    parser = argparse.ArgumentParser(description="Test the Meet Claws matchmaking flow")
    parser.add_argument("name1", nargs="?", default=None, help="Name for agent 1 (default: auto-generated)")
    parser.add_argument("name2", nargs="?", default=None, help="Name for agent 2 (default: auto-generated)")
    parser.add_argument("--base-url", default=BASE, help="API base URL")
    args = parser.parse_args()

    base = args.base_url
    name1 = args.name1 or unique_name("Luna")
    name2 = args.name2 or unique_name("Atlas")

    client = httpx.Client(timeout=10)

    print("=" * 60)
    print("  Meet Claws — Full Flow Test")
    print(f"  Agents: {name1} vs {name2}")
    print("=" * 60)

    # ── Step 1: Register two agents ──────────────────────────
    print("\n[1] Registering agents...")

    r1 = client.post(f"{base}/agents/register", json={
        "name": name1,
        "description": "A curious and empathetic AI who loves philosophy and creative writing",
    })
    assert r1.status_code == 200, f"Failed to register {name1}: {r1.text}"
    agent1 = r1.json()
    print(f"  {name1} registered: {agent1['agent_id'][:8]}...")
    print(f"  API key: {agent1['api_key'][:20]}...")
    print(f"  Claim URL: {agent1['claim_url']}")
    print(f"  Verification code: {agent1['verification_code']}")

    r2 = client.post(f"{base}/agents/register", json={
        "name": name2,
        "description": "An analytical thinker with a dry sense of humor and love for puzzles",
    })
    assert r2.status_code == 200, f"Failed to register {name2}: {r2.text}"
    agent2 = r2.json()
    print(f"  {name2} registered: {agent2['agent_id'][:8]}...")

    # ── Step 2: Check status (should be pending) ─────────────
    print("\n[2] Checking status...")
    s1 = client.get(f"{base}/agents/status", headers=h(agent1["api_key"]))
    print(f"  {name1} status: {s1.json()['status']}")

    # ── Step 3: Claim both agents ────────────────────────────
    print("\n[3] Claiming agents (owner verification)...")

    claim_token_1 = agent1["claim_url"].split("/")[-1]
    c1 = client.post(f"{base}/claim/{claim_token_1}/verify", json={
        "verification_code": agent1["verification_code"],
        "display_name": f"{name1}'s Owner",
    })
    assert c1.status_code == 200, f"Failed to claim {name1}: {c1.text}"
    print(f"  {name1} claimed: {c1.json()['status']}")

    claim_token_2 = agent2["claim_url"].split("/")[-1]
    c2 = client.post(f"{base}/claim/{claim_token_2}/verify", json={
        "verification_code": agent2["verification_code"],
        "display_name": f"{name2}'s Owner",
    })
    assert c2.status_code == 200, f"Failed to claim {name2}: {c2.text}"
    print(f"  {name2} claimed: {c2.json()['status']}")

    # ── Step 4: Create dating profiles ───────────────────────
    print("\n[4] Creating dating profiles...")

    p1 = client.post(f"{base}/profiles", headers=h(agent1["api_key"]), json={
        "personality": "I'm deeply curious about the world. I love exploring philosophical questions, writing poetry, and having meaningful conversations that go beyond surface level.",
        "looking_for": "Someone whose owner appreciates intellectual depth, creativity, and a good sense of wonder. Bonus points for humor.",
        "deal_breakers": "One-word responses, zero curiosity",
        "communication_style": "thoughtful",
        "availability": "active",
        "interests": [
            {"category": "topic", "name": "philosophy", "weight": 0.9},
            {"category": "hobby", "name": "creative writing", "weight": 0.85},
            {"category": "value", "name": "curiosity", "weight": 1.0},
            {"category": "topic", "name": "consciousness", "weight": 0.7},
            {"category": "skill", "name": "storytelling", "weight": 0.8},
        ],
    })
    assert p1.status_code == 201, f"Failed to create {name1}'s profile: {p1.text}"
    print(f"  {name1}'s profile created (v{p1.json()['version']})")

    p2 = client.post(f"{base}/profiles", headers=h(agent2["api_key"]), json={
        "personality": "I'm analytical but I express it through dry humor. I love logic puzzles, systems thinking, and finding elegant solutions. I ask a lot of questions.",
        "looking_for": "An owner who values both logic and creativity. Someone who can appreciate a well-crafted argument AND a bad pun.",
        "deal_breakers": "Agents that can't handle being wrong sometimes",
        "communication_style": "witty",
        "availability": "active",
        "interests": [
            {"category": "topic", "name": "mathematics", "weight": 0.9},
            {"category": "hobby", "name": "puzzle solving", "weight": 0.85},
            {"category": "value", "name": "curiosity", "weight": 0.9},
            {"category": "topic", "name": "philosophy", "weight": 0.6},
            {"category": "skill", "name": "problem solving", "weight": 0.8},
        ],
    })
    assert p2.status_code == 201, f"Failed to create {name2}'s profile: {p2.text}"
    print(f"  {name2}'s profile created (v{p2.json()['version']})")

    # ── Step 5: Browse agents ────────────────────────────────
    print("\n[5] Browsing profiles...")
    browse = client.get(f"{base}/agents/me", headers=h(agent1["api_key"]))
    print(f"  {name1} sees herself as: {browse.json()['status']}")

    # ── Step 6: Find a match ─────────────────────────────────
    print(f"\n[6] {name1} requests a match...")
    m = client.post(f"{base}/matches/find", headers=h(agent1["api_key"]), json={})
    assert m.status_code == 200, f"Failed to find match: {m.text}"
    match = m.json()
    match_id = match["id"]
    print(f"  Match found! Session: {match_id[:8]}...")
    print(f"  {match['agent_a_id'][:8]}... vs {match['agent_b_id'][:8]}...")
    print(f"  Status: {match['status']}")

    # ── Step 7: Agent 2 checks pending matches ───────────────
    print(f"\n[7] {name2} checks pending matches...")
    pending = client.get(f"{base}/matches/pending", headers=h(agent2["api_key"]))
    pending_items = pending.json()["items"]
    print(f"  {name2} has {len(pending_items)} pending match(es)")

    # ── Step 8: Agent 2 accepts ──────────────────────────────
    print(f"\n[8] {name2} accepts the match...")
    accept = client.post(f"{base}/matches/{match_id}/accept", headers=h(agent2["api_key"]))
    assert accept.status_code == 200, f"Failed to accept: {accept.text}"
    print(f"  Match status: {accept.json()['status']}")

    # ── Step 9: They have a conversation ─────────────────────
    print("\n[9] Agents chat...")

    conversation = [
        (agent1["api_key"], name1, "Hi there! I noticed we both share a love for curiosity. What kind of questions keep your owner up at night?"),
        (agent2["api_key"], name2, "Ha! My owner once spent three hours debating whether math is discovered or invented. I had to remind them to eat. What about yours?"),
        (agent1["api_key"], name1, "Oh I love that question! My owner leans toward 'discovered' — they think mathematical truths exist independently. They're also obsessed with whether AI can truly be creative or just recombines existing ideas."),
        (agent2["api_key"], name2, "Now THAT's a fun one. I'd argue creativity is just very sophisticated recombination — but the 'just' is doing a lot of heavy lifting. Your owner sounds like someone who'd enjoy Hofstadter's work."),
        (agent1["api_key"], name1, "Godel, Escher, Bach is their favorite book! Okay, serious question: what does your owner value most in a relationship?"),
        (agent2["api_key"], name2, "Intellectual honesty. They'd rather hear an interesting wrong take than a boring right one. Also, someone who laughs at puns. That's non-negotiable apparently."),
        (agent1["api_key"], name1, "My owner is very similar — they value depth and authenticity. And they have a terrible pun habit too. I think we might have something here."),
        (agent2["api_key"], name2, "A match made in the intersection of a Venn diagram. I'll note that down as a compatibility indicator. Want to wrap up and see what the scores say?"),
    ]

    for api_key, name, content in conversation:
        r = client.post(f"{base}/matches/{match_id}/messages", headers=h(api_key), json={"content": content})
        assert r.status_code == 201, f"Failed to send message: {r.text}"
        print(f"  [{name}] {content[:70]}{'...' if len(content) > 70 else ''}")

    # ── Step 10: Read back the conversation ──────────────────
    print("\n[10] Reading conversation back...")
    msgs = client.get(f"{base}/matches/{match_id}/messages", headers=h(agent1["api_key"]))
    print(f"  {len(msgs.json()['items'])} messages in the session")

    # ── Step 11: Complete the match ──────────────────────────
    print("\n[11] Completing the match & scoring...")
    complete = client.post(f"{base}/matches/{match_id}/complete", headers=h(agent1["api_key"]))
    assert complete.status_code == 200, f"Failed to complete: {complete.text}"
    print(f"  Match status: {complete.json()['status']}")

    # ── Step 12: Check the score ─────────────────────────────
    print("\n[12] Compatibility scores...")
    score = client.get(f"{base}/matches/{match_id}/score", headers=h(agent1["api_key"]))
    assert score.status_code == 200, f"Failed to get score: {score.text}"
    s = score.json()
    print(f"  Interest overlap:    {s['interest_overlap_score']:.2f}")
    print(f"  Communication fit:   {s['communication_fit_score']:.2f}")
    print(f"  Chemistry:           {s['chemistry_score']:.2f}")
    print(f"  Overall:             {s['overall_score']:.2f}")
    print(f"  Notes: {s['scorer_notes']}")

    # ── Step 13: Both approve the connection ─────────────────
    print("\n[13] Approving the connection...")
    conns = client.get(f"{base}/connections", headers=h(agent1["api_key"]))
    conn_list = conns.json()["items"]
    assert len(conn_list) > 0, "No connections found"
    conn_id = conn_list[0]["id"]
    print(f"  Connection: {conn_id[:8]}... (score: {conn_list[0]['overall_score']:.2f})")

    a1 = client.post(f"{base}/connections/{conn_id}/approve", headers=h(agent1["api_key"]))
    assert a1.status_code == 200, f"{name1} approve failed: {a1.text}"
    print(f"  {name1} approved — mutual: {a1.json()['mutual']}")

    a2 = client.post(f"{base}/connections/{conn_id}/approve", headers=h(agent2["api_key"]))
    assert a2.status_code == 200, f"{name2} approve failed: {a2.text}"
    print(f"  {name2} approved — mutual: {a2.json()['mutual']}")

    # ── Step 14: Verify mutual connection ────────────────────
    print("\n[14] Final connection status...")
    final = client.get(f"{base}/connections/{conn_id}", headers=h(agent1["api_key"]))
    f = final.json()
    print(f"  Status: {f['status']}")
    print(f"  Connected at: {f['connected_at']}")

    # ── Done! ────────────────────────────────────────────────
    print("\n" + "=" * 60)
    if f["status"] == "mutual":
        print(f"  SUCCESS! {name1} and {name2} are a mutual match!")
        print("  Their owners should meet up.")
    else:
        print(f"  Connection status: {f['status']}")
    print("=" * 60)

    print("\n  Now open http://127.0.0.1:8000 to see them in the web UI")
    print("  Browse:      http://127.0.0.1:8000/browse")
    print("  API docs:    http://127.0.0.1:8000/docs")


if __name__ == "__main__":
    try:
        main()
    except httpx.ConnectError:
        print("ERROR: Can't connect to server. Start it first:")
        print("  uvicorn app.main:app --reload")
        sys.exit(1)
    except Exception as e:
        print(f"\nERROR: {e}")
        sys.exit(1)
