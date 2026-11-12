# Multimodal AI Assistant — Telegram Bot (Make.com)

A Telegram bot that understands **text, voice notes and images** and turns them into actions: it creates Google Calendar reminders, logs expenses to Google Sheets, archives receipt photos in Google Drive, answers questions about the stored data and solves math problems from a photo.

Built as the final project for the *Artificial Intelligence* course at the Facultad de Ingeniería, UNAM (semester 2026-2), by a 3-person team.

**Stack:** Make.com · OpenAI API (GPT, Whisper, Vision) · Telegram Bot API · Google Calendar · Google Sheets · Google Drive

## What it does

| Input | Intent detected | Action |
|---|---|---|
| Text / voice | **Reminder** | Extracts date, time and subject, then creates a Google Calendar event |
| Text / voice | **Query** | Searches the expense sheet and answers in natural language |
| Text / voice | **Expense** | Extracts the expense, checks for duplicates, then adds a row to Google Sheets |
| Text / voice | **Conversation** | Replies with GPT |
| Image | **Receipt** | Reads the receipt with Vision (date, time, store, description, total, category), uploads the photo to Drive, checks for duplicates and logs it to Sheets |
| Image | **Math operation** | Reads the problem from the image and returns the solution |
| Image | **Other** | Generic fallback reply |

Voice notes are transcribed with Whisper and then follow exactly the same path as text messages.

## How it works

```mermaid
flowchart LR
    T[Telegram: Watch updates] --> R{Router: message type}
    R -->|text| C1[GPT: classify intent]
    R -->|voice| W[Download audio] --> WH[Whisper: transcribe] --> C1
    R -->|image| D[Download image] --> V[Vision: read image] --> C2[GPT: classify image]
    C1 --> RT{Router: intent}
    RT --> REM[Reminder → Google Calendar]
    RT --> QRY[Query → Sheets search → GPT answer]
    RT --> EXP[Expense → dedupe → Sheets row]
    RT --> CHAT[Conversation → GPT reply]
    C2 --> RI{Router: image type}
    RI --> REC[Receipt → Drive upload → dedupe → Sheets row]
    RI --> OP[Math → GPT solution]
    RI --> RND[Other → generic reply]
    REM & QRY & EXP & CHAT & REC & OP & RND --> OUT[Telegram reply]
```

The scenario has 61 modules: 8 routers, 19 OpenAI calls (intent classification, structured data extraction, Vision, Whisper and responses), 14 Google Sheets / Calendar / Drive operations and 15 Telegram replies.

## Repository layout

```
make/gastos-telegram.blueprint.json   Make.com scenario export (credentials removed)
```

## Run it yourself

1. Create a bot with [@BotFather](https://t.me/BotFather) and keep its token.
2. Create a Google Sheet with a sheet named `GastosDB` and these columns: `fecha`, `hora`, `tienda`, `descripcion`, `total`, `categoria`.
3. Create a Google Drive folder for the receipt images.
4. In Make.com: **Scenarios → Create a new scenario → ⋯ → Import Blueprint** and select `make/gastos-telegram.blueprint.json`.
5. Re-create the connections (Telegram, OpenAI, Google) and replace the placeholders:
   - `YOUR_SPREADSHEET_ID` → your sheet ID
   - `YOUR_DRIVE_FOLDER_ID` → your Drive folder ID
   - `YOUR_CALENDAR_ID` → your calendar (for example, your Gmail address)
6. Turn the scenario on and message your bot.

## Limitations

- Telegram does not render LaTeX, so answers to complex math problems are correct but hard to read.
- Duplicate detection compares the extracted fields, so the same receipt photographed differently can still be detected as new if the model reads it differently.

## Team

- **Yasser Vladimir Cruz Miranda** — [GitHub](https://github.com/VvyasservV) · [LinkedIn](https://www.linkedin.com/in/yasservladimircruzmiranda/)
- Aldo Axel Estrada Zacarías
- José Manuel Ferrer Cordero
