# Phase 2 Implementation Plan: Claude Code Context Manager

## Overview

Phase 2 extends the MVP with session detail viewing, LLM-powered summaries, and project filtering (UI-focused).

## New Features

| Feature | Description |
|---------|-------------|
| Session Detail View | Click a session to see full conversation |
| LLM Summaries | Generate 2-3 sentence summaries via OpenAI/Claude |
| Project Filter | Dropdown to filter sessions by project |

---

## New Files

```
src/claude_ctx/
├── parsers/
│   ├── session.py      # NEW: Parse session JSONL files
│   └── projects.py     # NEW: Parse projects directory
└── llm.py              # NEW: LLM summary generation
```

---

## New API Endpoints

| Method | Path | Description |
|--------|------|-------------|
| GET | `/api/sessions/{id}` | Full conversation for a session |
| POST | `/api/sessions/{id}/summary` | Generate LLM summary (cached) |
| GET | `/api/projects` | List projects with session counts |

---

## Data Format

### Session JSONL Structure (`~/.claude/projects/<path>/*.jsonl`)

**User Message:**
```json
{
  "type": "user",
  "uuid": "...",
  "sessionId": "...",
  "timestamp": "2025-12-24T16:23:00.338Z",
  "message": {"role": "user", "content": "user text"},
  "isMeta": false,
  "slug": "session-name"
}
```

**Assistant Message:**
```json
{
  "type": "assistant",
  "uuid": "...",
  "timestamp": "...",
  "message": {
    "role": "assistant",
    "model": "claude-opus-4-5-20251101",
    "content": [
      {"type": "thinking", "thinking": "..."},
      {"type": "text", "text": "response"},
      {"type": "tool_use", "name": "Bash", "input": {...}}
    ]
  }
}
```

---

## New Pydantic Models

```python
class ToolCall(BaseModel):
    tool_name: str
    tool_id: str
    input: dict

class Message(BaseModel):
    role: Literal["user", "assistant"]
    content: str
    timestamp: datetime
    uuid: str
    tool_calls: list[ToolCall] = []
    model: Optional[str] = None
    has_thinking: bool = False

class SessionDetail(BaseModel):
    session_id: str
    project: str
    slug: Optional[str] = None
    messages: list[Message]
    created_at: datetime
    updated_at: datetime
    message_count: int

class Project(BaseModel):
    path: str
    display_name: str
    session_count: int
    last_activity: datetime
    total_messages: int
```

---

## Frontend Updates

### Modal for Session Detail
- Click session row → opens modal
- Shows: project, message count, timestamps
- Conversation with user/assistant messages
- Tool calls displayed
- Summary section with "Generate Summary" button

### Project Filter Dropdown
- Populates from `/api/projects`
- Filters session list
- Works with search

---

## LLM Summary Integration

**Providers supported:**
- OpenAI (gpt-4o-mini) - default
- Anthropic (claude-3-haiku) - alternative

**Caching:**
- Summaries cached in `~/.claude/ctx-summaries.json`
- Force regenerate with `force_regenerate: true`

**Environment variables:**
- `OPENAI_API_KEY` - for OpenAI
- `ANTHROPIC_API_KEY` - for Anthropic

---

## Implementation Order

### Phase 1: Core Backend
1. `parsers/session.py` - Session JSONL parser
2. `parsers/projects.py` - Projects directory parser
3. New models in `models.py`
4. `GET /api/sessions/{id}` endpoint
5. `GET /api/projects` endpoint

### Phase 2: LLM Integration
6. `llm.py` - OpenAI/Anthropic integration
7. `POST /api/sessions/{id}/summary` endpoint

### Phase 3: Frontend
8. Modal HTML structure
9. Modal CSS styles
10. Session detail JS logic
11. Summary generation JS
12. Project filter dropdown

---

## Dependencies to Add

```toml
dependencies = [
    "httpx>=0.27.0",  # For LLM API calls
]
```

---

## Testing Checklist

- [x] Session parsing extracts user/assistant messages
- [x] Tool calls properly extracted
- [x] Meta messages filtered out
- [x] Projects endpoint returns all projects
- [x] Session detail endpoint works
- [x] Summary generation works with OpenAI
- [x] Summary caching works
- [x] Modal opens/closes
- [x] Project filter works
- [x] Search + filter work together

## Status: COMPLETE (Dec 2024)
