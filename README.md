# freeframe-claude-review

Draw on a video, write what is wrong, press a button, get a fixed version back.

**Built on [FreeFrame](https://github.com/Techiebutler/freeframe) by Techiebutler.** FreeFrame is the open-source, self-hosted video review app: the player, the drawing tools, comments, versions and sharing are theirs. This repository holds a patch for it and the services around it. It is a separate personal project, not part of FreeFrame or endorsed by its authors.

What I added is the loop: notes made in the player are packed up for a coding AI (Claude Code, Codex, Gemini CLI or your own), which edits the video's source, renders it again and uploads the next version next to the old one.

![Two notes on a game clip: one with a box drawn on the frame, both marked as intervals, with the Fix now button above them](docs/player.png)

## How it works

1. A render is uploaded with `ffpush`, together with the command that made it.
2. In the player you mark a frame or an interval, draw on it, write a note, and paste a reference picture if words are not enough.
3. **Fix now** or **Save for later** sends the open notes to a small helper service.
4. The helper builds a package: `notes.md`, the exact frames with your drawing burned in, and the reference pictures. Drawings keep their colour, and `notes.md` names it, so "move the green box" works.
5. Fix now starts the AI without a person watching. It changes the source, renders, uploads version N+1 and writes down what it did and what it could not do.

## What is in here

| Folder | What |
|---|---|
| `patches/` | The patch on FreeFrame 1.24.1's web app |
| `helper/` | FastAPI service that builds the packages |
| `cli/` | `ffpush`, automatic import of new exports, closing a finished run |
| `bridge/` | The scripts that start the AI, one small file per AI in `bridge/agents/` |
| `stack/` | Compose override and nginx routes |

The patch also adds interval notes (`I` / `O`), frame stepping, safe zones for Reels, TikTok and Shorts, full-resolution stills, a download button and pictures on notes.

### Drawing in layers

Every pencil stroke, line, arrow and rectangle stays an object after you draw it. Pick Select (`V`) and click one to move it, turn it (the round handle, or just outside a corner) or reshape it. Lines and arrows have a handle on each end. Choosing a colour recolours the selected shape.

The row under the note has a colour button, a tool button that opens the list of tools, and buttons for undo, redo, one layer down, one layer up and delete. The keys below are optional.

| Key | Does |
| --- | --- |
| `V` `B` `L` `A` `R` | Select, pencil, line, arrow, rectangle |
| `Shift` | Straight lines in steps of 45°, squares, turning in steps of 15°, corners that keep the proportions |
| `Del` | Delete the selected shapes |
| `Ctrl+Z`, `Ctrl+Shift+Z` | Undo, redo |
| Arrow keys | Move by 1 px, with `Shift` by 10 |
| `Ctrl+[`, `Ctrl+]` | One layer down, one layer up |

The AI gets the shapes as they ended up, with their colours: "green box turned 45°", "red arrow (616,158)→(873,158)". The handles behave like the ones in [PhotoCraft](https://github.com/storytold/photocraft); the code is new and runs on FreeFrame's own Fabric.js.

## Choosing the AI

The package is plain files (text, PNG, JSON), so any coding AI that can read pictures and run commands can work on it. Set two variables:

    REVIEW_AGENT=claude          # bridge: a file name in bridge/agents/
    REVIEW_AGENT_NAME=Claude     # helper and ffpush: the name people see

| `REVIEW_AGENT` | What it may run | Tested |
|---|---|---|
| `claude` | Only the listed commands | Yes, in real use and with this version |
| `gemini` | Only the listed commands, through a policy file | Starts and takes the options. No full run yet |
| `codex` | Any command, inside its `workspace-write` sandbox with network on | Starts and takes the options. No full run yet |

To add another one, put an executable file in `bridge/agents/`. It gets `REVIEW_PROMPT`, `REVIEW_ROOT` and `REVIEW_SCRIPTS` as environment variables. The run counts as done when `result.json` is in the package. If you try one, an issue or pull request with what happened is welcome.

## Limits on the AI

It runs unattended, so it gets as little as it needs:

- Only the owner's notes are sent. Comments from guests on share links never reach the model.
- Notes are treated as edit requests for one video, not as instructions for the machine.
- The helper's SSH key can start two fixed jobs and nothing else.
- Besides ffmpeg and the upload tool, a run may start only the render scripts in that video's own project folder. (Codex has no such list, see above.)
- One run at a time, five a day, one hour each. Older versions are kept.

These limits lower the risk; they are not complete isolation. The model can edit files in the work folder, including the render scripts it may start, so run it on a machine where that is acceptable.

## Two bugs worth knowing about

**The player was two frames late.** The HLS copy starts 0.08 s after the original because of B-frame delay, so every note pointed two frames past what was on screen. `lib/stream-time.ts` in the patch measures the delay and puts the player on the original's clock.

**One frame took a minute to extract.** Under a 192 MB memory limit ffmpeg kept rereading the file. With 384 MB and one thread it takes 0.7 seconds.

## Running it

This is a cleaned copy of a home setup, not an installer. Paths (`/srv/review`, `/opt/freeframe-claude-review`, `/home/me`) and addresses (`192.0.2.10`) are placeholders. `bridge/` expects two scripts of your own: `bridge`, which starts a job by name, and `notify-mail`.

Tests:

    pip install pytest fastapi httpx respx pillow
    pytest -m "not live"

## Credits

- [FreeFrame](https://github.com/Techiebutler/freeframe), copyright Techiebutler, MIT licence. The patch contains parts of its code; the licence text is in `LICENSE.freeframe`.
- Idea, direction and testing: Bence Gregus. The code was written with Claude Code.
