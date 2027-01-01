# Multimodal AI Assistant — Telegram Bot (Make.com)

A Telegram bot that understands **text, voice notes and images** and turns them into actions: it creates Google Calendar reminders, logs expenses to Google Sheets, archives receipt photos in Google Drive, answers questions about them and solves exercises from a photo.

Built as the final project for the *Artificial Intelligence* course at the Facultad de Ingeniería, UNAM (semester 2026-2), by a 3-person team. The course version used OpenAI models; this one runs on the free tier of the Gemini API.

**Stack:** Make.com · Gemini API (text, vision, audio) · Telegram Bot API · Google Calendar · Google Sheets · Google Drive

## What it does

| Message | Action |
|---|---|
| "I spent 45 on coffee" (text, voice or receipt photo) | Checks for duplicates, adds a row to Google Sheets and replies with the expense number. Receipt photos are archived in Drive |
| "fix T123, it was 54" / "delete T123" | Changes only what was asked, or voids the expense |
| "How much did I spend on food this month?" | Adds up the expenses of a day, month or year in Make and lets the model word the answer |
| "Remind me of the dentist tomorrow at 9" | Creates a Google Calendar event |
| "What do I have on Friday?" | Lists the calendar events |
| Photo of an exercise, or any other photo | Solves or describes it |
| Anything else | Answers, or lists what it can do |

The bot speaks Spanish; the examples above are translated.

Voice notes are transcribed in Spanish and then handled like text messages. Only the owner gets an answer: the scenario ignores other accounts and group chats.

## How it works

```mermaid
flowchart LR
    T[Telegram message] --> A{Owner, private chat?}
    A -->|no| X[Ignored]
    A -->|text| G
    A -->|voice| V[Gemini: transcribe] --> G
    A -->|photo| P[Gemini: read photo]
    P -->|receipt| D[Drive upload] --> G
    P -->|other| OUT[Telegram reply]
    G[Gemini: action and fields] --> R{Router: action}
    R --> E[Expense: add, fix, delete] --> OUT
    R --> Q[Question: Make adds up, Gemini words it] --> OUT
    R --> C[Calendar: create, list] --> OUT
    R --> H[Help and conversation] --> OUT
```

Text, voice and receipts end up as text in one scenario variable, so each action exists once. The main flow has 47 modules, and every one that calls an external service has an error handler: Make turns off an instant scenario at the first unhandled error.

Design choices:

- **The model never does the arithmetic.** It extracts the period and category; Make adds up the rows.
- **Fixes and deletions need an expense number.** The bot doesn't guess which row to change. Deleting marks the row as `BORRADO` and sets its total to 0, so it can be recovered.
- **One Gemini call per text message,** two for a voice note, a receipt or a question. A text expense uses 7 Make credits; a receipt, 12.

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
5. Re-create the connections (Telegram, Google, and Gemini with a free [AI Studio](https://aistudio.google.com/apikey) key) and replace the placeholders:
   - `YOUR_SPREADSHEET_ID` → your sheet ID
   - `YOUR_DRIVE_FOLDER_ID` → your Drive folder ID
   - `YOUR_CALENDAR_ID` → your calendar (for example, your Gmail address)
   - `YOUR_TELEGRAM_USER_ID` → your numeric Telegram ID, in the filter of the second module. Until you set it, the bot ignores everyone.
6. Turn the scenario on and message your bot.

If you already have the scenario running, add a Gemini connection to any module, export it and let the tool copy your connections and IDs into the new version:

```bash
python herramientas/plano.py preparar MY_SCENARIO.json make/gastos-telegram.blueprint.json gastos.privado.json MY_TELEGRAM_ID
```

## Tests

The tests read the real blueprint and run its filters with fixed model outputs. They don't need Make, Telegram, Gemini or Google accounts.

```bash
uv run pytest
uv run python herramientas/plano.py revisar make/gastos-telegram.blueprint.json
```

The check fails if the export contains private data, a model outside the free list, a hard-coded year, a route without a filter or a module without an error handler. CI runs both commands.

## Limitations

- On the free tier, Google may use the messages, voice notes and photos to improve its products, and people may review them. Use a paid key for anything you would not share.
- The free tier has request limits. When they run out, the bot asks you to try again later.
- Totals cover a day, a month or a year, not a week.
- Math solutions are sent as plain text, so long formulas are hard to read.
- It is built for one person: everything goes to the same sheet and calendar.
- The simulator checks routing, sums and storage. It does not measure how well the model reads a receipt or a voice note.
- Duplicate detection compares the extracted fields, so the same receipt photographed differently can still be detected as new if the model reads it differently.

## Team

- **Yasser Vladimir Cruz Miranda** — [GitHub](https://github.com/VvyasservV) · [LinkedIn](https://www.linkedin.com/in/yasservladimircruzmiranda/)
- Aldo Axel Estrada Zacarías
- José Manuel Ferrer Cordero
