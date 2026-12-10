"""
Security, Multi-Tenancy, Hash-Chained Audit, Deadline Golden-Date,
and Conversational Agent Tests.
"""

import json
from unittest.mock import patch
import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, SQLModel, create_engine
from sqlmodel.pool import StaticPool

from app.api.main import app
from app.auth.repository import get_session
from app.calendar.deadline_engine import compute_statutory_deadline
from app.telegram.service import TelegramGatewayService
from halo.audit.logger import AuditLogger

test_engine = create_engine(
    "sqlite:///:memory:",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)


def get_test_session():
    with Session(test_engine, expire_on_commit=False) as session:
        yield session


@pytest.fixture(name="client", autouse=True)
def client_fixture():
    SQLModel.metadata.create_all(test_engine)
    app.dependency_overrides[get_session] = get_test_session
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()
    SQLModel.metadata.drop_all(test_engine)


def _auth_headers(client: TestClient, email: str, firm_id: str = "firm_default", role: str = "LAWYER") -> dict:
    client.post("/api/v1/auth/register", json={
        "email": email,
        "password": "Password123!",
        "role": role,
        "firm_id": firm_id,
    })
    res = client.post("/api/v1/auth/login", json={"email": email, "password": "Password123!"})
    assert res.status_code == 200
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def test_unauthenticated_domain_routes_return_401(client: TestClient):
    """Every confidential domain endpoint must fail closed with 401 without JWT."""
    protected_gets = [
        "/api/v1/clients",
        "/api/v1/matters",
        "/api/v1/deadlines/rules",
        "/api/v1/events",
        "/api/v1/dashboard/summary",
        "/api/v1/calendar.ics",
        "/api/v1/templates",
        "/api/v1/drafts",
        "/api/v1/exports/download/nonexistent.pdf",
        "/api/v1/research/history",
        "/api/v1/audit/logs",
        "/api/v1/news/legal",
        "/api/v1/telegram/status",
    ]
    for path in protected_gets:
        r = client.get(path)
        assert r.status_code == 401, f"GET {path} should return 401, got {r.status_code}"

    protected_posts = [
        ("/api/v1/clients", {"client_name": "X"}),
        ("/api/v1/matters", {"matter_name": "X"}),
        ("/api/v1/deadlines/compute", {"rule_id": "MGT14_FILING_30D", "anchor_date": "2026-11-01"}),
        ("/api/v1/drafts", {"template_id": "BOARD_RES_DIR_APPT_V1"}),
        ("/api/v1/research/query", {"query_text": "CSR rules"}),
        ("/api/query", {"query": "CSR rules"}),
        ("/api/v1/telegram/pairing-codes", {}),
    ]
    for path, body in protected_posts:
        r = client.post(path, json=body)
        assert r.status_code == 401, f"POST {path} should return 401, got {r.status_code}"


def test_hash_chained_audit_ledger_and_tamper_detection(tmp_path, client: TestClient):
    log_file = tmp_path / "chained_audit.jsonl"
    logger = AuditLogger(log_path=str(log_file))

    r1 = logger.log_verification(
        query="Query 1",
        raw_answer="Answer 1",
        claims=[],
        verifications=[],
        confidence={"overall_confidence": 0.9},
        verdict={"fail_closed": False, "is_accepted": True},
    )
    r2 = logger.log_verification(
        query="Query 2",
        raw_answer="Answer 2",
        claims=[],
        verifications=[],
        confidence={"overall_confidence": 0.85},
        verdict={"fail_closed": False, "is_accepted": True},
    )

    assert r1.prev_hash == "GENESIS"
    assert r2.prev_hash == r1.content_hash

    from app.audit.controller import _annotate_chain_validity
    rows = [json.loads(line) for line in log_file.read_text(encoding="utf-8").splitlines() if line.strip()]
    newest_first = list(reversed(rows))
    assert _annotate_chain_validity(newest_first) is True

    # Tamper with record 1's query without updating record 2 -> chain must fail
    rows[0]["query"] = "Tampered Query 1"
    newest_first_tampered = list(reversed(rows))
    assert _annotate_chain_validity(newest_first_tampered) is False


def test_deadline_golden_dates_and_holiday_rollover():
    # 1. Independence Day (Sat 2026-08-15) + Sunday (2026-08-16) -> rolls to Monday 2026-08-17
    aug15 = compute_statutory_deadline("MGT14_FILING_30D", "2026-07-16")
    assert aug15.raw_due_date == "2026-08-15"
    assert aug15.due_date == "2026-08-17"
    assert aug15.holiday_adjusted is True
    assert "Independence Day" in (aug15.adjustment_reason or "")
    assert aug15.requires_advocate_verification is True

    # 2. Gandhi Jayanti (Fri 2026-10-02) -> rolls to Saturday 2026-10-03
    oct2 = compute_statutory_deadline("MGT14_FILING_30D", "2026-09-02")
    assert oct2.raw_due_date == "2026-10-02"
    assert oct2.due_date == "2026-10-03"
    assert oct2.holiday_adjusted is True

    # 3. Republic Day (Mon 2026-01-26) -> rolls to Tuesday 2026-01-27
    jan26 = compute_statutory_deadline("NI138_NOTICE_30D", "2025-12-27")
    assert jan26.raw_due_date == "2026-01-26"
    assert jan26.due_date == "2026-01-27"
    assert jan26.holiday_adjusted is True

    # 4. Leap Year exact day arithmetic: 2024-01-30 + 30 days = Thursday 2024-02-29
    leap = compute_statutory_deadline("MGT14_FILING_30D", "2024-01-30")
    assert leap.raw_due_date == "2024-02-29"
    assert leap.due_date == "2024-02-29"
    assert leap.holiday_adjusted is False


@patch("app.research.controller.generate_answer", return_value="Under Section 135(5) of the Companies Act, 2013, qualifying companies must spend 2% on CSR.")
def test_research_effective_text_and_sqlite_firm_isolation(mock_gen, client: TestClient):
    headers_a = _auth_headers(client, "res_a@firma.in", firm_id="firm_alpha", role="RESEARCHER")
    headers_b = _auth_headers(client, "res_b@firmb.in", firm_id="firm_beta", role="RESEARCHER")

    # Submit using universal `query` field (instead of `query_text`) via /api/query
    resp = client.post("/api/query", json={"query": "What is CSR spending under Section 135?"}, headers=headers_a)
    assert resp.status_code == 200
    qid = resp.json()["query_id"]
    assert resp.json()["result"]["query_text"] == "What is CSR spending under Section 135?"

    # Firm A sees persisted record in history and result lookup
    hist_a = client.get("/api/v1/research/history", headers=headers_a)
    assert hist_a.status_code == 200
    assert any(h["query_id"] == qid for h in hist_a.json())

    # Firm B cannot access Firm A's persisted query result
    res_b = client.get(f"/api/v1/research/result/{qid}", headers=headers_b)
    assert res_b.status_code == 404


def test_telegram_greeting_nl_routing_and_non_useful_rejection():
    with Session(test_engine) as session:
        greet = TelegramGatewayService.handle_command(session, telegram_user_id=777, text="Hi", username="adv_test")
        assert "Hello! How may I help you today?" in greet

        rejected = TelegramGatewayService.handle_command(
            session,
            telegram_user_id=777,
            text="Give me a recipe for chocolate cake",
            username="adv_test",
        )
        assert "Out of Scope" in rejected

        nl_agenda = TelegramGatewayService.handle_command(
            session,
            telegram_user_id=777,
            text="show my today's agenda",
            username="adv_test",
        )
        assert "not paired" in nl_agenda.lower()

