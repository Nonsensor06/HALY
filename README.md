# HALY

**HALY** is a personal AI assistant for Windows that runs locally. It talks to you in Polish and can also control your computer: it opens programs and websites, switches windows, types text, presses keys and clicks on-screen elements that you describe in words.

All AI models run on your own machine through [Ollama](https://ollama.com). No cloud API is needed.

> The assistant's prompts and console messages are in Polish. You type commands in Polish too (for example `otwórz notatnik`, which means "open Notepad").

---

## Features

- **Conversation first.** Questions, explanations, writing and maths get a normal text answer. HALY uses its tools only when you ask for an action on the computer.
- **Desktop control** through a small set of tool commands (see [Tool commands](#tool-commands)).
- **Context awareness.** Each request goes to the model with a `[STAN KOMPUTERA]` block: the active window, the list of open windows and the last program used. That lets short or vague commands such as `plik`, `enter` or `jeszcze raz` resolve correctly.
- **Clicking by description (`CLICK_TARGET`).** A two-stage visual grounding pipeline finds the element (see [How clicking works](#how-clicking-works)).
- **Screen description.** A vision model describes what is currently on screen.
- **Multi-step plans with conditions.** The model can return several commands, and a step can depend on an earlier one succeeding (`IF_STEP_1_STATUS=success :: ...`). Plans stop at the first failure (fail fast).
- **Confirmation before clicking.** Any plan that contains a click is shown to you first and runs only after you answer `tak` ("yes").
- **Command queue.** Separate several commands with `;` and HALY runs them in order. If one fails, the rest of the queue is dropped.
- **Recovery proposals.** When a plan fails, HALY diagnoses the error and suggests another approach. For now these proposals are **only displayed, never executed**.
- **Asks when unsure.** If a request could mean two different actions, HALY asks one short clarifying question instead of guessing.
- **Skills (plugins).** Drop a `.py` file into `skills/` and HALY picks up its commands at startup (see [Skills](#skills)).
- **Action log.** Every request, model answer, plan step and confirmation is written to `logs/haly.log`.

---

## Requirements

- **Windows**. HALY uses `pygetwindow`, the Win32 window APIs and Windows executables such as `notepad.exe` and `calc.exe`.
- **Python 3.10+**
- **[Ollama](https://ollama.com)** installed and running
- A GPU is strongly recommended for running the vision models

### Ollama models

| Purpose | Model |
|---|---|
| Main chat and planning model (`MODEL`) | `qwen3:8b` |
| Screen description (`SCREENSHOT_ANALYZE`) | `qwen3-vl:8b` |
| UI element grounding (`CLICK_TARGET`) | `ahmadwaqar/mai-ui:2b` |

Download them with:

```bash
ollama pull qwen3:8b
```

```bash
ollama pull qwen3-vl:8b
```

```bash
ollama pull ahmadwaqar/mai-ui:2b
```

### Python packages

```bash
pip install ollama pyautogui psutil pygetwindow pillow pyperclip pywin32
```

---

## Running

```bash
python haly.py
```

HALY then waits for input at the `TY:` prompt. Type `exit` to quit. On Windows you can also double-click `start_haly.bat`, which activates `.venv` and starts HALY.

### Running the tests

From the project folder:

```bash
python -m unittest
```

The tests are deterministic and mock everything external: they never click, type, open programs or call Ollama.

---

## Usage examples

| You type | What HALY does |
|---|---|
| `otwórz notatnik` (open Notepad) | `OPEN_PROGRAM:notepad` |
| `youtube` | `OPEN_WEBSITE:https://www.youtube.com` |
| `otwórz notatnik i wpisz HALY działa` (open Notepad and type "HALY działa") | opens Notepad, then types the text only if that step succeeded |
| `kliknij menu Plik` (click the File menu) | finds the "Plik" menu on screen and clicks it |
| `co widzisz na ekranie` (what do you see on the screen) | describes the screen with the vision model |
| `otwórz kalkulator; otwórz paint` (open Calculator; open Paint) | runs both commands in turn from the queue |
| `co to jest teoria symetrii?` (what is symmetry theory?) | answers in text and runs no tools |

You can also type a tool command directly (for example `PRESS_KEY:enter`). It then runs straight away, without going through the model.

---

## Tool commands

| Command | Description |
|---|---|
| `OPEN_PROGRAM:name` | Starts a program, or brings its window forward if it is already open. Known aliases are in the `PROGRAMS` dictionary. |
| `OPEN_WEBSITE:url` | Opens a URL in the default browser (`http`/`https` only). |
| `FOCUS_WINDOW:name` | Activates an existing window. |
| `TYPE_TEXT:text` | Activates the last used program and types the text into it. |
| `PRESS_KEY:key` | Presses an allowed key: `enter`, `esc`, `space`, `tab`, `backspace`, the arrow keys, `delete`, `home`, `end`, `pageup`, `pagedown`. |
| `CLICK_TARGET:description` | Finds a visible UI element from its description and clicks it. |
| `CLICK:x,y` | Clicks at absolute screen coordinates. This is for direct use only; the model is told never to output coordinates. |
| `SCREENSHOT_ANALYZE` | Describes the current screen. |
| `GET_TIME`, `GET_DATE` | Current time and date (from the `time_skill` skill). |

---

## Skills

A skill is a Python file in `skills/` with a class that subclasses `Skill` (see `skills/_base.py` for a commented example). Each skill declares its commands: a name in `UPPER_CASE` with at least one underscore, a short description for the model, an optional argument and whether the command needs your confirmation.

At startup HALY:

- loads every `skills/*.py` file except those starting with `_`,
- rejects commands that clash with built-in or already loaded ones,
- adds the new commands to the command grammar and to the system prompt.

A broken skill doesn't stop HALY. You get a warning at startup and the details go to the log.

---

## How clicking works

`CLICK_TARGET` uses a coarse-to-fine approach:

1. **Screenshot.** HALY captures the screen and paints over its own console window, so the model can't match text inside it.
2. **Stage 1.** `mai-ui:2b` finds a rough bounding box for the target on the full screenshot. The model returns coordinates on a 0–999 scale, which HALY converts to pixels.
3. **Stage 2.** HALY crops the region around that box with a 100 px margin and asks the model again for a precise box inside the crop.
4. **Click.** HALY maps the result back to screen coordinates and clicks the centre of the box. It saves a diagnostic image, `debug/debug_bbox_stage2.png`.

---

## Configuration

These settings are at the top of `haly.py` or close to where they are used:

- `MODEL`: the main LLM (default `qwen3:8b`)
- `PROGRAMS`: maps program names and aliases to executables. Add your own programs here.
- `ALLOWED_KEYS`: the keys `PRESS_KEY` is allowed to press
- `LLM_OPTIONS`: Ollama options for the main model (default `num_ctx: 8192`)
- `MAX_CONVERSATION_MESSAGES`: how many messages of history are kept (default 20)
- `CONFIRM_REQUIRED_COMMANDS`: commands that need your confirmation before they run (`CLICK_TARGET`, `CLICK`, plus skill commands marked as needing confirmation)

---

## Repository layout

```
haly.py              # the assistant: main loop, built-in commands, planner
start_haly.bat       # Windows launcher (activates .venv, runs haly.py)
skills/              # skills loaded automatically at startup
  _base.py           #   Skill base class and an example
  _registry.py       #   discovery, validation and dispatch of skill commands
  time_skill.py      #   GET_TIME, GET_DATE
tests/               # unit tests (python -m unittest)
```

Created locally and not committed: `.env`, `.venv/`, `logs/` (action log), `debug/` (diagnostic screenshots) and `backups/` (local snapshots).

---

## Safety notes

HALY controls your real mouse and keyboard. To keep that safe:

- Window titles in the desktop state are treated as **data, not instructions**, which guards against prompt injection through window titles.
- A command name only counts when it starts the line, so text passed to `TYPE_TEXT` can't trigger another command.
- Plans that contain clicks always need your confirmation. So do skill commands marked as dangerous, even when you type them directly.
- Recovery plans are only shown to you and are never run automatically.
- PyAutoGUI's failsafe works as usual: move the mouse into a corner of the screen to abort.

---

## Roadmap

- Voice input and output (the prompts are already written with spoken commands in mind)
- Running recovery plans after you confirm them
