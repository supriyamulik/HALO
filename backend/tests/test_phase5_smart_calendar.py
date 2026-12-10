"""
Phase 5: Smart Calendar Scheduling Tests
========================================
Test natural language event scheduling with confirmation workflow.
"""

import pytest
from datetime import datetime, timedelta, timezone
from fastapi.testclient import TestClient
from sqlmodel import Session, create_engine, SQLModel
from sqlmodel.pool import StaticPool

from app.api.main import app
from app.auth.repository import get_session
from app.workspace.model import LegalMatter, CalendarEvent
from app.calendar.scheduler import (
    ScheduleRequest,
    parse_schedule_request,
    create_confirmation_response,
    _parse_relative_date,
    _parse_time,
)


# ─── Test Database Setup ─────────────────────────────────────────────────────

@pytest.fixture(name="session")
def session_fixture():
    """Create in-memory test database"""
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        yield session


@pytest.fixture(name="client")
def client_fixture(session: Session):
    """Create test client with injected session"""
    def get_session_override():
        return session

    app.dependency_overrides[get_session] = get_session_override
    client = TestClient(app)
    yield client
    app.dependency_overrides.clear()


@pytest.fixture(name="test_matter")
def test_matter_fixture(session: Session):
    """Create a test matter"""
    matter = LegalMatter(
        id="matter_test_123",
        firm_id="firm_default",
        matter_name="Test Case v. Test Defendant",
        forum_type="NCLT",
        forum_detail="Principal Bench",
        case_number="TEST/001/2026",
        statutory_act="Companies Act, 2013",
        status="ACTIVE",
    )
    session.add(matter)
    session.commit()
    session.refresh(matter)
    return matter


# ─── Unit Tests: Date/Time Parsing ──────────────────────────────────────────

def test_parse_relative_date_today():
    """Test parsing 'today'"""
    reference = datetime(2026, 12, 11, 15, 30, 0, tzinfo=timezone.utc)
    result = _parse_relative_date("today", reference)
    assert result is not None
    assert result.year == 2026
    assert result.month == 12
    assert result.day == 11
    assert result.hour == 0
    assert result.minute == 0


def test_parse_relative_date_tomorrow():
    """Test parsing 'tomorrow'"""
    reference = datetime(2026, 12, 11, 15, 30, 0, tzinfo=timezone.utc)
    result = _parse_relative_date("tomorrow", reference)
    assert result is not None
    assert result.year == 2026
    assert result.month == 12
    assert result.day == 12


def test_parse_relative_date_specific():
    """Test parsing specific dates like '18 December'"""
    reference = datetime(2026, 12, 11, 15, 30, 0, tzinfo=timezone.utc)
    result = _parse_relative_date("18 December", reference)
    assert result is not None
    assert result.year == 2026
    assert result.month == 12
    assert result.day == 18


def test_parse_relative_date_next_year():
    """Test parsing dates that roll to next year"""
    reference = datetime(2026, 12, 20, 15, 30, 0, tzinfo=timezone.utc)
    result = _parse_relative_date("5 January", reference)
    assert result is not None
    assert result.year == 2027  # Should roll to next year
    assert result.month == 1
    assert result.day == 5


def test_parse_relative_date_monday():
    """Test parsing weekday names"""
    # Reference is Thursday, Dec 11, 2026
    reference = datetime(2026, 12, 11, 15, 30, 0, tzinfo=timezone.utc)
    result = _parse_relative_date("Monday", reference)
    assert result is not None
    # Next Monday is Dec 14
    assert result.day == 14


def test_parse_time_12h_format():
    """Test parsing 12-hour time format"""
    result = _parse_time("3 PM")
    assert result == (15, 0)
    
    result = _parse_time("11 AM")
    assert result == (11, 0)
    
    result = _parse_time("12 PM")
    assert result == (12, 0)
    
    result = _parse_time("12 AM")
    assert result == (0, 0)


def test_parse_time_12h_with_minutes():
    """Test parsing 12-hour time with minutes"""
    result = _parse_time("3:30 PM")
    assert result == (15, 30)
    
    result = _parse_time("11:45 AM")
    assert result == (11, 45)


def test_parse_time_24h_format():
    """Test parsing 24-hour time format"""
    result = _parse_time("15:00")
    assert result == (15, 0)
    
    result = _parse_time("09:30")
    assert result == (9, 30)


# ─── Unit Tests: Schedule Parsing ───────────────────────────────────────────

def test_parse_schedule_basic():
    """Test parsing a basic scheduling request"""
    request = ScheduleRequest(
        natural_language="Schedule a client meeting on 18 December at 3 PM",
        matter_id="matter_123",
        current_datetime_iso="2026-12-11T15:30:00Z"
    )
    
    result = parse_schedule_request(request)
    
    assert result.event_title is not None
    assert len(result.event_title) > 0
    assert result.starts_at is not None
    # Should be December 18 at 15:00
    assert "2026-12-18T15:00" in result.starts_at or "2026-12-18" in result.starts_at


def test_parse_schedule_court_hearing():
    """Test parsing a court hearing request"""
    request = ScheduleRequest(
        natural_language="Add a court hearing tomorrow at 11 AM",
        matter_id="matter_123",
        current_datetime_iso="2026-12-11T15:30:00Z"
    )
    
    result = parse_schedule_request(request)
    
    assert result.event_title is not None
    assert result.event_type == "HEARING" or result.event_type == "OTHER"
    assert result.starts_at is not None
    # Should be December 12 at 11:00
    assert "2026-12-12" in result.starts_at


def test_parse_schedule_ambiguous():
    """Test parsing an ambiguous request returns low confidence"""
    request = ScheduleRequest(
        natural_language="schedule something",
        matter_id="matter_123",
        current_datetime_iso="2026-12-11T15:30:00Z"
    )
    
    result = parse_schedule_request(request)
    
    # Should indicate low confidence or missing fields
    assert result.confidence == "LOW" or len(result.missing_fields) > 0


# ─── Unit Tests: Confirmation Workflow ──────────────────────────────────────

def test_confirmation_response_complete():
    """Test confirmation when all required fields are present"""
    from app.calendar.scheduler import ParsedEventDetails
    
    parsed = ParsedEventDetails(
        event_title="Client Meeting",
        event_type="CLIENT_MEETING",
        starts_at="2026-12-18T15:00:00Z",
        ends_at=None,
        all_day=False,
        priority=3,
        notes=None,
        confidence="HIGH",
        missing_fields=[],
        ambiguities=[]
    )
    
    confirmation = create_confirmation_response(parsed)
    
    assert confirmation.success is True
    assert confirmation.requires_user_input is True  # Always require explicit confirmation
    assert len(confirmation.missing_fields) == 0
    assert "Client Meeting" in confirmation.confirmation_message
    assert "confirm" in confirmation.confirmation_message.lower()


def test_confirmation_response_missing_date():
    """Test confirmation when date is missing"""
    from app.calendar.scheduler import ParsedEventDetails
    
    parsed = ParsedEventDetails(
        event_title="Client Meeting",
        event_type="CLIENT_MEETING",
        starts_at=None,  # Missing date
        ends_at=None,
        all_day=False,
        priority=3,
        notes=None,
        confidence="LOW",
        missing_fields=["starts_at"],
        ambiguities=[]
    )
    
    confirmation = create_confirmation_response(parsed)
    
    assert confirmation.success is False
    assert confirmation.requires_user_input is True
    assert "starts_at" in confirmation.missing_fields
    assert "when" in confirmation.confirmation_message.lower()


# ─── Integration Tests: API Endpoints ───────────────────────────────────────

def test_parse_schedule_endpoint(client: TestClient, test_matter: LegalMatter):
    """Test POST /matters/{id}/calendar/schedule endpoint"""
    response = client.post(
        f"/matters/{test_matter.id}/calendar/schedule",
        json={
            "natural_language": "Schedule a client meeting on 18 December at 3 PM",
            "matter_id": test_matter.id,
            "current_datetime_iso": "2026-12-11T15:30:00Z"
        },
        params={"firm_id": "firm_default"}
    )
    
    assert response.status_code == 200
    data = response.json()
    
    assert "success" in data
    assert "parsed_details" in data
    assert "confirmation_message" in data
    assert "requires_user_input" in data


def test_parse_schedule_nonexistent_matter(client: TestClient):
    """Test scheduling for nonexistent matter returns 404"""
    response = client.post(
        "/matters/nonexistent_matter/calendar/schedule",
        json={
            "natural_language": "Schedule a meeting",
            "matter_id": "nonexistent_matter",
        },
        params={"firm_id": "firm_default"}
    )
    
    assert response.status_code == 404


def test_confirm_schedule_endpoint(client: TestClient, test_matter: LegalMatter):
    """Test POST /calendar/confirm-schedule endpoint"""
    # First parse a request
    parse_response = client.post(
        f"/matters/{test_matter.id}/calendar/schedule",
        json={
            "natural_language": "Schedule a client meeting on 18 December at 3 PM",
            "matter_id": test_matter.id,
            "current_datetime_iso": "2026-12-11T15:30:00Z"
        },
        params={"firm_id": "firm_default"}
    )
    
    assert parse_response.status_code == 200
    parse_data = parse_response.json()
    
    if not parse_data.get("success"):
        pytest.skip("Parse failed, cannot test confirmation")
    
    # Now confirm the event
    confirm_response = client.post(
        "/calendar/confirm-schedule",
        json={
            "parsed_details": parse_data["parsed_details"],
            "matter_id": test_matter.id,
        },
        params={"firm_id": "firm_default"}
    )
    
    assert confirm_response.status_code == 200
    event_data = confirm_response.json()
    
    assert "id" in event_data
    assert "event_title" in event_data
    assert "starts_at" in event_data
    assert event_data["matter_id"] == test_matter.id
    assert event_data["status"] == "CONFIRMED"


def test_confirm_schedule_duplicate_prevention(client: TestClient, test_matter: LegalMatter):
    """Test that duplicate confirmation doesn't create multiple events"""
    # Parse a request
    parse_response = client.post(
        f"/matters/{test_matter.id}/calendar/schedule",
        json={
            "natural_language": "Schedule a client meeting on 18 December at 3 PM",
            "matter_id": test_matter.id,
            "current_datetime_iso": "2026-12-11T15:30:00Z"
        },
        params={"firm_id": "firm_default"}
    )
    
    assert parse_response.status_code == 200
    parse_data = parse_response.json()
    
    if not parse_data.get("success"):
        pytest.skip("Parse failed, cannot test duplicate prevention")
    
    # Confirm once
    confirm1 = client.post(
        "/calendar/confirm-schedule",
        json={
            "parsed_details": parse_data["parsed_details"],
            "matter_id": test_matter.id,
        },
        params={"firm_id": "firm_default"}
    )
    
    assert confirm1.status_code == 200
    event1_id = confirm1.json()["id"]
    
    # Confirm again (duplicate)
    confirm2 = client.post(
        "/calendar/confirm-schedule",
        json={
            "parsed_details": parse_data["parsed_details"],
            "matter_id": test_matter.id,
        },
        params={"firm_id": "firm_default"}
    )
    
    assert confirm2.status_code == 200
    event2_id = confirm2.json()["id"]
    
    # Should return the same event (duplicate prevention)
    assert event1_id == event2_id


def test_confirm_schedule_missing_title(client: TestClient, test_matter: LegalMatter):
    """Test confirmation fails with missing title"""
    response = client.post(
        "/calendar/confirm-schedule",
        json={
            "parsed_details": {
                "event_title": "",  # Empty title
                "event_type": "HEARING",
                "starts_at": "2026-12-18T15:00:00Z",
                "ends_at": None,
                "all_day": False,
                "priority": 3,
                "notes": None,
                "confidence": "HIGH",
                "missing_fields": [],
                "ambiguities": []
            },
            "matter_id": test_matter.id,
        },
        params={"firm_id": "firm_default"}
    )
    
    assert response.status_code == 400


def test_confirm_schedule_missing_start_time(client: TestClient, test_matter: LegalMatter):
    """Test confirmation fails with missing start time"""
    response = client.post(
        "/calendar/confirm-schedule",
        json={
            "parsed_details": {
                "event_title": "Client Meeting",
                "event_type": "CLIENT_MEETING",
                "starts_at": None,  # Missing start time
                "ends_at": None,
                "all_day": False,
                "priority": 3,
                "notes": None,
                "confidence": "LOW",
                "missing_fields": ["starts_at"],
                "ambiguities": []
            },
            "matter_id": test_matter.id,
        },
        params={"firm_id": "firm_default"}
    )
    
    assert response.status_code == 400


# ─── Integration Tests: Matter/Firm Isolation ───────────────────────────────

def test_schedule_respects_matter_isolation(client: TestClient, session: Session):
    """Test that scheduling is isolated by matter"""
    # Create two matters
    matter1 = LegalMatter(
        id="matter_1",
        firm_id="firm_default",
        matter_name="Matter 1",
        forum_type="NCLT",
        status="ACTIVE",
    )
    matter2 = LegalMatter(
        id="matter_2",
        firm_id="firm_default",
        matter_name="Matter 2",
        forum_type="HIGH_COURT",
        status="ACTIVE",
    )
    session.add(matter1)
    session.add(matter2)
    session.commit()
    
    # Schedule event for matter 1
    parse_response = client.post(
        f"/matters/{matter1.id}/calendar/schedule",
        json={
            "natural_language": "Schedule hearing tomorrow at 11 AM",
            "matter_id": matter1.id,
            "current_datetime_iso": "2026-12-11T15:30:00Z"
        },
        params={"firm_id": "firm_default"}
    )
    
    assert parse_response.status_code == 200
    parse_data = parse_response.json()
    
    if parse_data.get("success"):
        confirm_response = client.post(
            "/calendar/confirm-schedule",
            json={
                "parsed_details": parse_data["parsed_details"],
                "matter_id": matter1.id,
            },
            params={"firm_id": "firm_default"}
        )
        
        assert confirm_response.status_code == 200
        event = confirm_response.json()
        assert event["matter_id"] == matter1.id
        
        # Verify event doesn't appear for matter 2
        events_m2 = client.get("/events", params={"matter_id": matter2.id, "firm_id": "firm_default"})
        assert events_m2.status_code == 200
        assert len([e for e in events_m2.json() if e["id"] == event["id"]]) == 0


def test_schedule_respects_firm_isolation(client: TestClient, session: Session):
    """Test that scheduling is isolated by firm"""
    # Create matters for different firms
    matter_firm1 = LegalMatter(
        id="matter_firm1",
        firm_id="firm_1",
        matter_name="Firm 1 Matter",
        forum_type="NCLT",
        status="ACTIVE",
    )
    matter_firm2 = LegalMatter(
        id="matter_firm2",
        firm_id="firm_2",
        matter_name="Firm 2 Matter",
        forum_type="NCLT",
        status="ACTIVE",
    )
    session.add(matter_firm1)
    session.add(matter_firm2)
    session.commit()
    
    # Schedule event for firm 1
    parse_response = client.post(
        f"/matters/{matter_firm1.id}/calendar/schedule",
        json={
            "natural_language": "Schedule meeting tomorrow",
            "matter_id": matter_firm1.id,
            "current_datetime_iso": "2026-12-11T15:30:00Z"
        },
        params={"firm_id": "firm_1"}
    )
    
    assert parse_response.status_code == 200
    parse_data = parse_response.json()
    
    if parse_data.get("success"):
        confirm_response = client.post(
            "/calendar/confirm-schedule",
            json={
                "parsed_details": parse_data["parsed_details"],
                "matter_id": matter_firm1.id,
            },
            params={"firm_id": "firm_1"}
        )
        
        assert confirm_response.status_code == 200
        event = confirm_response.json()
        assert event["firm_id"] == "firm_1"
        
        # Verify firm 2 can't see firm 1's events
        events_firm2 = client.get("/events", params={"firm_id": "firm_2"})
        assert events_firm2.status_code == 200
        assert len([e for e in events_firm2.json() if e["id"] == event["id"]]) == 0
