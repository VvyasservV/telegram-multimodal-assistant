# Multimodal AI Assistant — Telegram Bot (Make.com)

A Telegram bot that understands **text, voice notes and images** and turns them into actions: it creates Google Calendar reminders, logs expenses to Google Sheets, archives receipt photos in Google Drive, answers questions about the stored data and solves math problems from a photo.

Built as the final project for the *Artificial Intelligence* course at the Facultad de Ingeniería, UNAM (semester 2026-2), by a 3-person team.

**Stack:** Make.com · OpenAI API (text, vision, transcription) · Telegram Bot API · Google Calendar · Google Sheets · Google Drive

## What it does

| Input | Intent detected | Action |
|---|---|---|
| Text / voice | **Reminder** | Extracts date, time and subject, then creates a Google Calendar event |
| Text / voice | **Query** | Answers a question about the current month's expenses |
| Text / voice | **Expense** | Extracts the expense, checks for duplicates, then adds a row to Google Sheets |
| Text / voice | **Conversation** | Replies with GPT |
| Image | **Receipt** | Reads the receipt with Vision (date, time, store, description, total, category), uploads the photo to Drive, checks for duplicates and logs it to Sheets |
| Image | **Math operation** | Reads the problem from the image and returns the solution |
| Image | **Other** | Describes the image |
| Other files | | Says which formats it can read |

Voice notes are transcribed in Spanish and then handled like text messages. Only the owner gets an answer: the scenario ignores other accounts and group chats.

## How it works

```mermaid
flowchart LR
    T[Telegram: Watch updates] --> A{Owner, private chat?}
    A -->|no| X[Ignored]
    A -->|yes| R{Router: message type}
    R -->|text| C1[GPT: classify intent]
    R -->|voice| W[Download audio] --> WH[Transcribe in Spanish] --> C1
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

The main flow has 60 modules. Every module that calls an external service has its own error handler, because Make turns off an instant scenario at the first unhandled error. If a step fails, the user gets a short message and the bot keeps running.

## Repository layout

```
make/gastos-telegram.blueprint.json   Make.com scenario export (credentials removed)
herramientas/plano.py                 Checks, cleans, prepares and simulates the scenario
pruebas/test_plano.py                 Tests: who gets in, what is saved, what is answered
```

## Run it yourself

1. Create a bot with [@BotFather](https://t.me/BotFather) and keep its token.
2. Create a Google Sheet with a sheet named `GastosDB` and these columns, in this order: `id`, `fecha`, `hora`, `tienda`, `descripcion`, `total`, `categoria`, `enlace`.
3. Create a Google Drive folder for the receipt images.
4. In Make.com: **Scenarios → Create a new scenario → ⋯ → Import Blueprint** and select `make/gastos-telegram.blueprint.json`.
5. Re-create the connections (Telegram, OpenAI, Google) and replace the placeholders:
   - `YOUR_SPREADSHEET_ID` → your sheet ID
   - `YOUR_DRIVE_FOLDER_ID` → your Drive folder ID
   - `YOUR_CALENDAR_ID` → your calendar (for example, your Gmail address)
   - `YOUR_TELEGRAM_USER_ID` → your numeric Telegram ID, in the filter before the first router. Until you set it, the bot ignores everyone.
6. Turn the scenario on and message your bot.

If you already have the scenario running, export it and let the tool copy your connections and IDs into the new version:

```bash
python herramientas/plano.py preparar MY_SCENARIO.json make/gastos-telegram.blueprint.json gastos.privado.json MY_TELEGRAM_ID
```

## Tests

The tests read the real blueprint and run its filters with fixed model outputs. They don't need Make, Telegram, OpenAI or Google accounts.

```bash
uv run pytest
uv run python herramientas/plano.py revisar make/gastos-telegram.blueprint.json
```

The check fails if the export contains private data, a model with an announced shutdown date, a hard-coded year, a route without a filter or a module without an error handler. CI runs both commands.

## Limitations

- Math solutions are sent as plain text, so long formulas are hard to read.
- It is built for one person: everything goes to the same sheet and calendar.
- The model adds up the expenses it is given, up to 100 rows of the current month.
- The simulator checks routing and storage. It does not measure how well the model reads a receipt or a voice note.
- Duplicate detection compares the extracted fields, so the same receipt photographed differently can still be detected as new if the model reads it differently.

## Team

- **Yasser Vladimir Cruz Miranda** — [GitHub](https://github.com/VvyasservV) · [LinkedIn](https://www.linkedin.com/in/yasservladimircruzmiranda/)
- Aldo Axel Estrada Zacarías
- José Manuel Ferrer Cordero
