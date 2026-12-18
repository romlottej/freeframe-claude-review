# freeframe-claude-review

Draw on a video, write what is wrong, press a button, get a fixed version back.

**Built on [FreeFrame](https://github.com/Techiebutler/freeframe) by Techiebutler.** FreeFrame is the open-source, self-hosted video review app: the player, the drawing tools, comments, versions and sharing are theirs. This repository holds a patch for it and the services around it. It is a separate personal project, not part of FreeFrame or endorsed by its authors.

What I added is the loop: notes made in the player are packed up for Claude Code, which edits the video's source, renders it again and uploads the next version next to the old one.

![The player with a marked interval and safe zones](docs/player.png)

## How it works

1. A render is uploaded with `ffpush`, together with the command that made it.
2. In the player you mark a frame or an interval, draw on it, write a note, and paste a reference picture if words are not enough.
3. **Fix now** or **Save for later** sends the open notes to a small helper service.
4. The helper builds a package: `notes.md`, the exact frames with your drawing burned in, and the reference pictures.
5. Fix now starts Claude Code without a person watching. It changes the source, renders, uploads version N+1 and writes down what it did and what it could not do.

## What is in here

| Folder | What |
|---|---|
| `patches/` | The patch on FreeFrame 1.24.1's web app |
| `helper/` | FastAPI service that builds the packages |
| `cli/` | `ffpush`, automatic import of new exports, closing a finished run |
| `bridge/` | The scripts that start Claude Code, with their limits |
| `stack/` | Compose override and nginx routes |

The patch also adds interval notes (`I` / `O`), frame stepping, safe zones for Reels, TikTok and Shorts, full-resolution stills, a download button and pictures on notes.

## Limits on the AI

It runs unattended, so it gets as little as it needs:

- Only the owner's notes are sent. Comments from guests on share links never reach the model.
- Notes are treated as edit requests for one video, not as instructions for the machine.
- The helper's SSH key can start two fixed jobs and nothing else.
- Besides ffmpeg and the upload tools, a run may start only the render scripts in that video's own project folder.
- One run at a time, five a day, one hour each. Older versions are kept.

These limits lower the risk; they are not a sandbox. The model can edit files in the work folder, including the render scripts it may start, so run it on a machine where that is acceptable.

## Two bugs worth knowing about

**The player was two frames late.** The HLS copy starts 0.08 s after the original because of B-frame delay, so every note pointed two frames past what was on screen. `lib/stream-time.ts` in the patch measures the delay and puts the player on the original's clock.

**One frame took a minute to extract.** Under a 192 MB memory limit ffmpeg kept rereading the file. With 384 MB and one thread it takes 0.7 seconds.

## Running it

This is a cleaned copy of a home setup, not an installer. Paths (`/srv/review`, `/opt/freeframe-claude-review`, `/home/me`) and addresses (`192.0.2.10`) are placeholders. `bridge/` expects two scripts of your own: `bridge`, which starts a job by name, and `notify-mail`.

Tests:

    pip install pytest fastapi httpx pillow
    pytest -m "not live"

## Credits

- [FreeFrame](https://github.com/Techiebutler/freeframe), copyright Techiebutler, MIT licence. The patch contains parts of its code; the licence text is in `LICENSE.freeframe`.
- Idea, direction and testing in daily use: Bence Gregus. The code was written with Claude Code.
