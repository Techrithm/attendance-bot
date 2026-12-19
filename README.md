# Attendance Tracker Telegram Bot

> An automated, modular Telegram bot that helps college students manage weekly timetables, log lecture attendance via timed prompts, calculate subject-wise recovery targets, and export CSV/Excel reports and visual charts.

[![Project](https://img.shields.io/badge/Project-Smart%20Attendance%20Bot-blue)](https://github.com/Techrithm/smart-attendance-bot)
[![Python](https://img.shields.io/badge/Python-3.10+-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![Telegram Bot API](https://img.shields.io/badge/Telegram-Bot%20API-26A5E4?logo=telegram&logoColor=white)](https://core.telegram.org/bots/api)
[![SQLite](https://img.shields.io/badge/SQLite-Database-003B57?logo=sqlite&logoColor=white)](https://www.sqlite.org/)
[![Pandas](https://img.shields.io/badge/Pandas-Data%20Export-150458?logo=pandas&logoColor=white)](https://pandas.pydata.org/)
[![Matplotlib](https://img.shields.io/badge/Matplotlib-Visualizations-11557C?logo=python&logoColor=white)](https://matplotlib.org/)
[![OpenPyXL](https://img.shields.io/badge/OpenPyXL-Excel%20Engine-217346)](https://openpyxl.readthedocs.io/)

---

## Table of Contents

- [About the Project](#about-the-project)
- [Technology Stack](#technology-stack)
- [System Architecture](#system-architecture)
- [Database Design](#database-design)
- [Project Structure](#project-structure)
- [Bot Commands](#bot-commands)
- [Installation and Setup](#installation-and-setup)
- [Running the Project](#running-the-project)
- [Running Tests](#running-tests)

---

## About the Project

**Smart Attendance Tracker Bot** is a Python-based Telegram bot designed to automate personal attendance tracking for college students. Instead of manually updating spreadsheets or guessing whether you meet a 75% attendance requirement, the bot stores your weekly timetable in SQLite, automatically prompts you with **Present / Absent** buttons when each lecture ends, and computes real-time subject-wise analytics.

The project follows a modular **Handler -> Service -> Database** architecture with clean separation of concerns, automated unit tests, and multi-user database support.

---

## Technology Stack

| Layer | Technology | Purpose |
| :--- | :--- | :--- |
| **Language** | Python 3.10+ | Core application logic (`async`/`await`) |
| **Bot Framework** | `python-telegram-bot` (v22+) | Telegram Bot API integration, handlers, and inline keyboards |
| **Scheduler** | `JobQueue` (`APScheduler`) | Repeating prompt checks, one-shot deadline timers, and daily summaries |
| **Database** | SQLite (`sqlite3`) | Lightweight, file-based persistent storage with foreign keys |
| **Data Export** | `pandas` & `openpyxl` | Structured `.csv` and multi-sheet `.xlsx` report generation |
| **Visualization** | `matplotlib` (`Agg` backend) | Headless PNG bar chart generation |
| **Config & Testing** | `python-dotenv`, `unittest` | Secure `.env` token loading and isolated backend test suite |

---

## System Architecture

```text
          Student (Telegram App)
                    |
                    v
            Telegram Bot API
          (Polling & Callbacks)
                    |
                    v
           Bot Handlers Layer
             (bot/handlers/)
     Commands, Conversations & Buttons
                    |
          +---------+---------+
          |                   |
          v                   v
    Service Layer      Background Scheduler
   (bot/services/)       (bot/scheduler/)
  Timetable, Attendance,  30s Prompt Checker,
  Analytics & Exports    Auto-Absent & 9 PM Job
          |                   |
          +---------+---------+
                    |
                    v
             SQLite Database
         (database/attendance.db)
        users, lectures, attendance
                    |
                    v
         Exports & Charts Engine
       (Pandas / OpenPyXL / Matplotlib)
        Temporary CSV, XLSX & PNG Files
```

---

## Database Design

The SQLite database (`database/attendance.db`) initializes automatically on startup with foreign key enforcement (`PRAGMA foreign_keys = ON`) across three relational tables:

- **`users`**: Stores `user_id` (Primary Key), `chat_id`, `first_name`, `deadline_minutes` (default `30`), and `target_percentage` (default `75.0`).
- **`lectures`**: Stores weekly timetable slots (`id`, `user_id`, `day`, `subject_name`, `subject_code`, `start_time`, `end_time`) linked to `users` via `ON DELETE CASCADE`.
- **`attendance`**: Stores daily logs (`id`, `user_id`, `lecture_id`, `lecture_date`, `subject_name`, `subject_code`, `status`, `marked_by`, `marked_at`).
  - Uses **`UNIQUE(user_id, lecture_id, lecture_date)`** to prevent duplicate attendance rows at the database level.
  - Uses **`ON DELETE SET NULL`** on `lecture_id` so modifying or deleting a timetable slot never erases historical attendance records.

---

## Project Structure

```text
smart-attendance-bot/
├── main.py                              # Entry point, handler wiring & JobQueue setup
├── requirements.txt                     # Python dependencies
├── .env.example                         # Environment variable template
├── bot/
│   ├── handlers/
│   │   ├── basic.py                     # /start, /help, /status, unknown command fallback
│   │   ├── timetable.py                 # /timetable, /addlecture, /editlecture, /deletelecture
│   │   ├── attendance.py                # /today, /mark, /history, /editattendance, /holiday, /setdeadline
│   │   └── analytics.py                 # /report, /monthly, /settarget, /chart, /exportcsv, /exportexcel
│   ├── services/
│   │   ├── timetable_service.py         # Timetable CRUD & overlap validation
│   │   ├── attendance_service.py        # Attendance logging, UPSERTs, history & holiday logic
│   │   ├── analytics_service.py         # Percentage, safe-miss & recovery calculations
│   │   └── export_service.py            # Pandas CSV/Excel exports & Matplotlib chart generation
│   └── scheduler/
│       └── attendance_scheduler.py      # Repeating prompt checker, auto-absent timers & daily summary
├── database/
│   └── db.py                            # SQLite connection helper, schema init & user settings
├── exports/                             # Temporary directory for generated files (auto-cleaned)
└── tests/
    └── test_bot_services.py             # Isolated unittest suite for services, DB & exports
```

---

## Bot Commands

| Category | Command | Description |
| :--- | :--- | :--- |
| **General** | `/start` | Register your account and view your Telegram ID |
| | `/help` | Display all available commands |
| | `/status` | Verify bot uptime and local clock |
| **Timetable** | `/timetable` | View your weekly schedule |
| | `/addlecture` | Add a new lecture step by step |
| | `/editlecture` | Edit an existing lecture |
| | `/deletelecture` | Remove a lecture from your timetable |
| | `/cancel` | Cancel an ongoing add/edit conversation |
| **Attendance** | `/today` | View today's lectures and their attendance status |
| | `/mark [YYYY-MM-DD]` | Manually mark attendance for today or a past date |
| | `/history [limit]` | View recent attendance records (default `10`, max `50`) |
| | `/editattendance` | Update status or delete a past attendance record |
| | `/holiday [YYYY-MM-DD]` | Mark all lectures on a date as `Cancelled` |
| | `/setdeadline <min>` | Set auto-absent response deadline (`1–240` minutes) |
| **Analytics & Exports** | `/report` | Overall & subject-wise percentages, warnings, and guidance |
| | `/monthly [YYYY-MM]` | Monthly attendance summary |
| | `/settarget <pct>` | Set required attendance percentage (default `75%`) |
| | `/chart` | Generate a visual subject-wise attendance bar chart |
| | `/exportcsv` | Download attendance history as a `.csv` file |
| | `/exportexcel` | Download a two-sheet `.xlsx` report |

---

## Installation and Setup

1. **Clone the repository:**
   ```bash
   git clone git clone https://github.com/Techrithm/attendance-bot.git smart-attendance-bot
   cd smart-attendance-bot
   ```

2. **Create and activate a virtual environment:**
   ```powershell
   python -m venv venv
   .\venv\Scripts\Activate.ps1
   ```
   *(On macOS/Linux: `source venv/bin/activate`)*

3. **Install dependencies:**
   ```bash
   pip install -r requirements.txt
   ```

4. **Configure environment variables:**
   - Copy `.env.example` to `.env`.
   - Create a bot via `@BotFather` on Telegram and add your token to `.env`:
     ```env
     BOT_TOKEN=your_actual_telegram_bot_token
     ```

---

## Running the Project

Start the bot locally with:

```bash
python main.py
```

On first launch, SQLite automatically creates `database/attendance.db`, initializes all tables, registers the `/` command menu in Telegram, and starts the background scheduler. Open your bot in Telegram and send `/start` to begin.

---

## Running Tests

Run the automated `unittest` suite from the project root:

```bash
python -m unittest discover -s tests -v
```

Every test executes against an isolated temporary SQLite database and cleans up after itself, leaving your real `database/attendance.db` untouched.

---
