"""
Phase 5: Smart Calendar Scheduling via Natural Language
========================================================
Extracts calendar event details from natural language requests and
provides a confirmation workflow before creating events.
"""

from datetime import datetime, timedelta, timezone
from typing import Optional, Dict, Any
from pydantic import BaseModel
import json
import re

from app.generation.service import call_groq


class ScheduleRequest(BaseModel):
    """User's natural language scheduling request"""
    natural_language: str
    matter_id: Optional[str] = None
    current_datetime_iso: Optional[str] = None  # For testing relative dates


class ParsedEventDetails(BaseModel):
    """Extracted event details from NL"""
    event_title: str
    event_type: str  # HEARING | FILING_DEADLINE | CLIENT_MEETING | COMPLIANCE | OTHER
    starts_at: Optional[str] = None  # ISO format or None if ambiguous
    ends_at: Optional[str] = None  # ISO format or None
    all_day: bool = False
    priority: int = 3
    notes: Optional[str] = None
    confidence: str  # HIGH | MEDIUM | LOW
    missing_fields: list[str] = []  # Fields that need clarification
    ambiguities: list[str] = []  # Ambiguous interpretations


class ScheduleConfirmation(BaseModel):
    """Confirmation response before creating event"""
    success: bool
    parsed_details: Optional[ParsedEventDetails] = None
    confirmation_message: str
    requires_user_input: bool = False
    missing_fields: list[str] = []


def _get_current_datetime(override_iso: Optional[str] = None) -> datetime:
    """Get current datetime (supports override for testing)"""
    if override_iso:
        return datetime.fromisoformat(override_iso.replace('Z', '+00:00'))
    return datetime.now(timezone.utc)


def _parse_relative_date(text: str, reference_dt: datetime) -> Optional[datetime]:
    """
    Parse relative date expressions like 'tomorrow', 'next monday', '18 December'
    Returns datetime in UTC
    """
    text_lower = text.lower().strip()
    
    # Today
    if 'today' in text_lower:
        return reference_dt.replace(hour=0, minute=0, second=0, microsecond=0)
    
    # Tomorrow
    if 'tomorrow' in text_lower:
        return (reference_dt + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    
    # Day after tomorrow
    if 'day after tomorrow' in text_lower:
        return (reference_dt + timedelta(days=2)).replace(hour=0, minute=0, second=0, microsecond=0)
    
    # Next week
    if 'next week' in text_lower:
        days_ahead = 7 - reference_dt.weekday()
        return (reference_dt + timedelta(days=days_ahead)).replace(hour=0, minute=0, second=0, microsecond=0)
    
    # Weekday names
    weekdays = {
        'monday': 0, 'tuesday': 1, 'wednesday': 2, 'thursday': 3,
        'friday': 4, 'saturday': 5, 'sunday': 6
    }
    for day_name, day_num in weekdays.items():
        if day_name in text_lower:
            current_weekday = reference_dt.weekday()
            days_ahead = (day_num - current_weekday) % 7
            if days_ahead == 0:  # Same day
                days_ahead = 7 if 'next' in text_lower else 0
            target_date = reference_dt + timedelta(days=days_ahead)
            return target_date.replace(hour=0, minute=0, second=0, microsecond=0)
    
    # Specific date patterns: "18 December", "December 18", "18 Dec 2024"
    date_patterns = [
        r'(\d{1,2})\s+(january|february|march|april|may|june|july|august|september|october|november|december)',
        r'(january|february|march|april|may|june|july|august|september|october|november|december)\s+(\d{1,2})',
        r'(\d{1,2})[-/](\d{1,2})[-/](\d{4})',  # DD-MM-YYYY or DD/MM/YYYY
        r'(\d{4})[-/](\d{1,2})[-/](\d{1,2})',  # YYYY-MM-DD
    ]
    
    months = {
        'january': 1, 'february': 2, 'march': 3, 'april': 4, 'may': 5, 'june': 6,
        'july': 7, 'august': 8, 'september': 9, 'october': 10, 'november': 11, 'december': 12
    }
    
    for pattern in date_patterns[:2]:  # Month name patterns
        match = re.search(pattern, text_lower)
        if match:
            groups = match.groups()
            if groups[0].isdigit():
                day, month_name = int(groups[0]), groups[1]
            else:
                month_name, day = groups[0], int(groups[1])
            
            month = months.get(month_name)
            if month:
                year = reference_dt.year
                # If the date is in the past, assume next year
                try:
                    target_date = datetime(year, month, day, 0, 0, 0, tzinfo=timezone.utc)
                    if target_date < reference_dt:
                        target_date = datetime(year + 1, month, day, 0, 0, 0, tzinfo=timezone.utc)
                    return target_date
                except ValueError:
                    pass  # Invalid date
    
    # Numeric date patterns
    for pattern in date_patterns[2:]:
        match = re.search(pattern, text_lower)
        if match:
            groups = match.groups()
            try:
                if len(groups) == 3:
                    if len(groups[0]) == 4:  # YYYY-MM-DD
                        year, month, day = int(groups[0]), int(groups[1]), int(groups[2])
                    else:  # DD-MM-YYYY or DD/MM/YYYY
                        day, month, year = int(groups[0]), int(groups[1]), int(groups[2])
                    return datetime(year, month, day, 0, 0, 0, tzinfo=timezone.utc)
            except ValueError:
                pass
    
    return None


def _parse_time(text: str) -> Optional[tuple[int, int]]:
    """
    Parse time expressions like '3 PM', '15:00', '11 AM'
    Returns (hour, minute) tuple
    """
    text_lower = text.lower().strip()
    
    # 12-hour format with AM/PM - more specific patterns first
    patterns_12h = [
        r'(\d{1,2}):(\d{2})\s*(am|pm)',  # 3:30 PM
        r'(\d{1,2})\.(\d{2})\s*(am|pm)',  # 3.30 PM
        r'(\d{1,2})\s*(am|pm)',           # 3 PM
    ]
    
    for pattern in patterns_12h:
        match = re.search(pattern, text_lower)
        if match:
            groups = match.groups()
            hour = int(groups[0])
            # Check if second group is digits (minute) or meridiem
            if len(groups) >= 3 and groups[1].isdigit():
                minute = int(groups[1])
                meridiem = groups[2]
            else:
                minute = 0
                meridiem = groups[1]
            
            if meridiem == 'pm' and hour != 12:
                hour += 12
            elif meridiem == 'am' and hour == 12:
                hour = 0
            
            return (hour, minute)
    
    # 24-hour format
    patterns_24h = [
        r'(\d{1,2}):(\d{2})',
        r'(\d{4})',  # HHMM
    ]
    
    for pattern in patterns_24h:
        match = re.search(pattern, text_lower)
        if match:
            groups = match.groups()
            if len(groups) == 2:
                hour, minute = int(groups[0]), int(groups[1])
            else:  # HHMM
                time_str = groups[0]
                hour, minute = int(time_str[:2]), int(time_str[2:])
            
            if 0 <= hour <= 23 and 0 <= minute <= 59:
                return (hour, minute)
    
    return None


def parse_schedule_request(
    request: ScheduleRequest,
    firm_id: str = "firm_default"
) -> ParsedEventDetails:
    """
    Parse natural language scheduling request into structured event details.
    Uses Groq LLM to extract intent and details.
    """
    nl_text = request.natural_language
    current_dt = _get_current_datetime(request.current_datetime_iso)
    
    # First pass: Extract date and time using pattern matching
    date_dt = _parse_relative_date(nl_text, current_dt)
    time_tuple = _parse_time(nl_text)
    
    # Build system prompt for Groq
    system_prompt = f"""You are a legal calendar event parser. Extract event details from natural language.

Current date/time: {current_dt.strftime('%Y-%m-%d %H:%M UTC')} ({current_dt.strftime('%A')})

Extract:
1. event_title: Clear title for the event
2. event_type: One of: HEARING, FILING_DEADLINE, CLIENT_MEETING, COMPLIANCE, OTHER
3. starts_at: ISO 8601 datetime (YYYY-MM-DDTHH:MM:SSZ) - use UTC timezone
4. ends_at: ISO 8601 datetime or null if not specified
5. all_day: true if no specific time mentioned
6. priority: 1-5 (1=Supreme Court, 2=High Court/NCLAT, 3=NCLT, 4=Lower, 5=Routine)
7. notes: Any additional context
8. confidence: HIGH, MEDIUM, or LOW
9. missing_fields: List of required fields that are ambiguous or missing
10. ambiguities: List of interpretations that need clarification

Rules:
- If date/time is ambiguous, set confidence to LOW and list in missing_fields
- If event type is unclear, default to OTHER
- For relative dates (tomorrow, next Monday), calculate from current date
- If only date is given, set all_day=true
- Extract priority based on forum type keywords (Supreme Court=1, High Court/NCLAT=2, NCLT=3)

Respond ONLY with valid JSON matching this schema:
{{
  "event_title": "string",
  "event_type": "HEARING|FILING_DEADLINE|CLIENT_MEETING|COMPLIANCE|OTHER",
  "starts_at": "ISO8601 or null",
  "ends_at": "ISO8601 or null",
  "all_day": boolean,
  "priority": 1-5,
  "notes": "string or null",
  "confidence": "HIGH|MEDIUM|LOW",
  "missing_fields": ["field names"],
  "ambiguities": ["descriptions"]
}}"""

    user_prompt = f"Parse this scheduling request:\n\n{nl_text}"
    
    try:
        # Call Groq LLM
        llm_response = call_groq(
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            max_tokens=500
        )
        
        # Clean response (remove markdown code blocks if present)
        cleaned_response = llm_response.strip()
        if cleaned_response.startswith("```json"):
            cleaned_response = cleaned_response[7:]
        if cleaned_response.startswith("```"):
            cleaned_response = cleaned_response[3:]
        if cleaned_response.endswith("```"):
            cleaned_response = cleaned_response[:-3]
        cleaned_response = cleaned_response.strip()
        
        # Parse JSON response
        if not cleaned_response:
            raise ValueError("Empty response from LLM")
        
        parsed = json.loads(cleaned_response)
        
        # Override with pattern-matched date/time if more reliable
        if date_dt and time_tuple:
            hour, minute = time_tuple
            combined_dt = date_dt.replace(hour=hour, minute=minute)
            parsed['starts_at'] = combined_dt.isoformat().replace('+00:00', 'Z')
            parsed['all_day'] = False
            if 'starts_at' in parsed.get('missing_fields', []):
                parsed['missing_fields'].remove('starts_at')
        elif date_dt and not time_tuple:
            parsed['starts_at'] = date_dt.isoformat().replace('+00:00', 'Z')
            parsed['all_day'] = True
        
        # Create ParsedEventDetails
        return ParsedEventDetails(**parsed)
        
    except (json.JSONDecodeError, KeyError, ValueError) as e:
        # Fallback: Use pattern matching results if available
        if date_dt and time_tuple:
            hour, minute = time_tuple
            combined_dt = date_dt.replace(hour=hour, minute=minute)
            # Infer event type from keywords
            event_type = "OTHER"
            if "hearing" in nl_text.lower() or "court" in nl_text.lower():
                event_type = "HEARING"
            elif "meeting" in nl_text.lower():
                event_type = "CLIENT_MEETING"
            elif "deadline" in nl_text.lower() or "filing" in nl_text.lower():
                event_type = "FILING_DEADLINE"
            
            # Extract title
            event_title = nl_text[:50].strip()
            
            return ParsedEventDetails(
                event_title=event_title,
                event_type=event_type,
                starts_at=combined_dt.isoformat().replace('+00:00', 'Z'),
                ends_at=None,
                all_day=False,
                priority=3,
                notes=None,
                confidence="MEDIUM",
                missing_fields=[],
                ambiguities=[]
            )
        elif date_dt and not time_tuple:
            # Date only - all day event
            event_type = "OTHER"
            if "hearing" in nl_text.lower():
                event_type = "HEARING"
            elif "meeting" in nl_text.lower():
                event_type = "CLIENT_MEETING"
            
            event_title = nl_text[:50].strip()
            
            return ParsedEventDetails(
                event_title=event_title,
                event_type=event_type,
                starts_at=date_dt.isoformat().replace('+00:00', 'Z'),
                ends_at=None,
                all_day=True,
                priority=3,
                notes=None,
                confidence="MEDIUM",
                missing_fields=[],
                ambiguities=["No specific time provided - set as all-day event"]
            )
        
        # Complete fallback: return low confidence with errors
        return ParsedEventDetails(
            event_title=nl_text[:50],
            event_type="OTHER",
            starts_at=None,
            ends_at=None,
            all_day=False,
            priority=3,
            notes=None,
            confidence="LOW",
            missing_fields=["event_title", "starts_at", "event_type"],
            ambiguities=[f"Parsing error: {str(e)}"]
        )


def create_confirmation_response(parsed: ParsedEventDetails) -> ScheduleConfirmation:
    """
    Generate a confirmation response based on parsed event details.
    Returns a response indicating if user confirmation is needed.
    """
    # Check if critical fields are missing
    critical_missing = []
    if not parsed.event_title or len(parsed.event_title.strip()) < 3:
        critical_missing.append("event_title")
    if not parsed.starts_at:
        critical_missing.append("starts_at")
    
    # Build confirmation message
    if critical_missing or parsed.confidence == "LOW":
        # Need more information
        message_parts = ["I need more information to schedule this event:"]
        
        if "event_title" in critical_missing:
            message_parts.append("- What should I call this event?")
        if "starts_at" in critical_missing:
            message_parts.append("- When should this event take place? (date and time)")
        
        if parsed.ambiguities:
            message_parts.append("\nAmbiguities:")
            for amb in parsed.ambiguities:
                message_parts.append(f"- {amb}")
        
        return ScheduleConfirmation(
            success=False,
            parsed_details=parsed,
            confirmation_message="\n".join(message_parts),
            requires_user_input=True,
            missing_fields=critical_missing
        )
    
    # All required fields present - ask for confirmation
    try:
        starts_dt = datetime.fromisoformat(parsed.starts_at.replace('Z', '+00:00'))
        date_str = starts_dt.strftime('%A, %B %d, %Y')
        time_str = starts_dt.strftime('%I:%M %p') if not parsed.all_day else "All day"
        
        message = f"""I'll create this calendar event:

📅 **{parsed.event_title}**
📌 Type: {parsed.event_type.replace('_', ' ').title()}
🕐 When: {date_str} at {time_str}
⭐ Priority: {parsed.priority}"""
        
        if parsed.notes:
            message += f"\n📝 Notes: {parsed.notes}"
        
        if parsed.ambiguities:
            message += "\n\n⚠️ **Please note:**"
            for amb in parsed.ambiguities:
                message += f"\n- {amb}"
        
        message += "\n\n**Reply 'confirm' to create this event, or provide corrections.**"
        
        return ScheduleConfirmation(
            success=True,
            parsed_details=parsed,
            confirmation_message=message,
            requires_user_input=True,  # Always require explicit confirmation
            missing_fields=[]
        )
    except (ValueError, AttributeError) as e:
        return ScheduleConfirmation(
            success=False,
            parsed_details=parsed,
            confirmation_message=f"Error formatting event details: {str(e)}",
            requires_user_input=True,
            missing_fields=["starts_at"]
        )
