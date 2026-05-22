from pathlib import Path

BASE_DIR = Path(__file__).parent

# Model settings
LOCAL_MODEL_ID = "google/gemma-4-E2B-it"

QUANTIZATION = "int4"  # "int4", "int8", or "bf16"
MAX_NEW_TOKENS = 1024
TEMPERATURE = 0.7
TOP_P = 0.9

# Storage
CHROMA_PERSIST_DIR = str(BASE_DIR / "chroma_db")
TASKS_FILE = str(BASE_DIR / "tasks.json")
CONTACTS_FILE = str(BASE_DIR / "contacts.json")
SCHEDULE_FILE = str(BASE_DIR / "schedule.json")
SRS_CARDS_FILE = str(BASE_DIR / "srs_cards.json")
QUIZ_LOG_FILE = str(BASE_DIR / "quiz_log.json")
PRIVACY_LOG_FILE = str(BASE_DIR / "privacy_log.json")
EMBEDDING_MODEL = "all-MiniLM-L6-v2"

# Demo data
DEMO_DATA_DIR = BASE_DIR / "demo_data"
SAMPLE_NOTES_FILE = DEMO_DATA_DIR / "sample_notes.json"
SAMPLE_IMAGES_DIR = DEMO_DATA_DIR / "sample_images"

NOTE_CATEGORIES = [
    "todo",        # general to-do items
    "urgent",      # time-sensitive, must do soon
    "shopping",    # grocery lists, items to buy
    "watchlist",   # movies, series, books, podcasts to consume
    "education",   # study notes, courses, learning material
    "meeting",     # scheduled meetings, calls, appointments
    "contact",     # people, phone numbers, emails
    "idea",        # creative ideas, projects, brainstorming
    "health",      # medical, fitness, diet, wellness
    "finance",     # money, budget, bills, expenses
    "travel",      # trip planning, packing lists, destinations
    "reminder",    # date-based reminders
    "event",       # calendar events with specific date/time
    "reference",   # general reference info, passwords, notes
]

# Human-readable labels for UI display
CATEGORY_LABELS = {
    "todo":       "✅ To-Do",
    "urgent":     "🔴 Urgent",
    "shopping":   "🛒 Shopping",
    "watchlist":  "🎬 Watchlist",
    "education":  "📚 Education",
    "meeting":    "🤝 Meeting",
    "contact":    "👤 Contact",
    "idea":       "💡 Idea",
    "health":     "💊 Health",
    "finance":    "💰 Finance",
    "travel":     "✈️ Travel",
    "reminder":   "🔔 Reminder",
    "event":      "📅 Event",
    "reference":  "📎 Reference",
}

PRIORITY_LEVELS = ["high", "medium", "low"]
