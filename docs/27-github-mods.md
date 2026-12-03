# GitHub mods

A public GitHub repository can be a mod. Some authors push a new version to GitHub before (or without) updating the Steam Workshop copy. *Add from GitHub* downloads the repository into the game's `mod` folder as a normal local mod and keeps track of where it came from, so the Library can show it, **Check mod updates** can compare it with GitHub, and an **Update** button can fetch the change. For games with a mod folder (Crusader Kings III, Victoria 3, EU4, EU5, HOI4, Stellaris, Imperator and added games of that kind). Bannerlord-style games (Modules folder) are not covered yet.

First use: Tech & Res for Victoria 3 (`https://github.com/mattia2110/tech-and-res`, branch `main`, metadata id `tech.res`).

## What the user sees
- **Add from GitHub…** (next to *Install mod…*): paste `https://github.com/owner/repo` (also `owner/repo` or a `/tree/<branch>` link) and optionally a branch. **Look up** asks `api.github.com` (two requests) and shows the newest commit, the size GitHub reports, the license (or that there is none), and whether git or an archive will be used. **Download** starts the job. A window shows the progress and a Cancel button.
- **Library**: a mod from GitHub has a badge `GitHub · branch · commit · date` (a `· update` suffix once a check found a newer commit). Its details panel has the repository link, the installed commit, **Update from GitHub**, **Undo the last update** and **Stop following GitHub** (the files stay).
- **Check mod updates** (existing button) also asks GitHub for the newest commit of each tracked branch (one request per branch) and lists mods with a newer commit, each with an **Update** button. It runs only when pressed; the daily Steam notice (*Tell me when Workshop mods were updated*) never asks GitHub.
- **A newer version** (a check found a newer commit on the branch) is shown in the updates panel and in the mod's details panel with its date and the first line of its message (cut to 120 characters), and, when the repository has one, its newest release or tag. Three choices: **Update now**, **Skip this version** and **Open on GitHub**. Nothing is installed until *Update now* is pressed. *Skip* remembers that commit: it is not offered again, and the Library badge stops saying "update", until a different newer commit appears (then it is offered again and the old choice is forgotten); the panel lists skipped versions with **Stop skipping** and **Update anyway**. A skipped commit that is later force-pushed away hides nothing, because only the newest commit is ever compared. *Open on GitHub* opens the release page when a release exists (tag checked against a strict pattern), else the page of the newest commit; the address is always `https://github.com/<owner>/<repo>/...`, built from the validated names, never taken from GitHub's answer. A repository with no releases or tags (Tech & Res) shows just the commit. Releases and tags are shown for information; a check calls "new" only a new commit (a release is a commit on some branch; one on another branch is not followed).
- **Update** fetches the change. Files changed by hand in the mod's folder are not overwritten without asking (the page names them and asks). One step of **Undo** is kept; pressing Undo again goes forward again (the two versions are swapped).
- **Replacing a Workshop copy.** When a Workshop mod and a GitHub mod have the same metadata `id` (Tech & Res: `tech.res`) and the playset has the Workshop one, the Library and Load order tabs offer **Use the GitHub copy in this playset**, and the Workshop mod's details panel does too. It swaps the entry in that one playset, at the same position, with the same on/off state; the note on the mod and "this wins" choices follow it; one Undo step puts it back. It is **never done by itself**, and nothing on disk changes: the Steam subscription and its Workshop folder are not moved, changed or deleted.
- **Both copies in one playset** give a warning in Warnings ("'Tech & Res' is in this playset twice (the Steam copy and the GitHub copy)…") with a *Switch off* button.
- Other mods that depend on the mod by name or id find the copy that is in the playset, not the first copy in the library (`order.name_index(prefer=...)`).

## How the files arrive
| | with `git` on the PC | without git |
|---|---|---|
| add | `git clone --depth 1 --single-branch --branch <b>` into the app's staging folder, checked, then moved into `<user dir>/mod/<folder>` | the repository's zipball (`api.github.com/repos/<o>/<r>/zipball/<sha>`, redirected to `codeload.github.com`), streamed to disk (3 GB cap), unpacked with the archive rules, checked, moved |
| update | `git fetch --depth 1`, then `git reset --hard <newest>`; the old commit is kept as `refs/ronin/previous` | the whole branch again; the old folder is kept in the app's `github-backups` folder (only the newest backup per mod is kept) |
| undo | `git reset --hard` to the other commit | swap the folders |
| size | small and incremental (Tech & Res is 1.2 GB of files; an update moves only the changed ones) | the whole branch every time |

A git copy holds a `.git` folder in the mod folder (as every modder's own copy does; the scanner ignores `.git`, `.gitignore` and `.gitattributes`). Disk use is about twice the mod's size.

Checks before anything is put in place (both ways, and again after an update; a failed check leaves nothing behind, and an update that brings a script is undone at once):
- the top level must be a mod (`.metadata/metadata.json` or `descriptor.mod`);
- no program or script files (`install.BLOCKED_EXT`: `.exe`, `.dll`, `.bat`, `.js`, `.py`, ...), the same rule as every archive;
- at most 100 000 files;
- the folder name may not exist yet (nothing is overwritten) and must match the usual folder-name rule.

## The record
`github-mods.json` in the game's data folder (`%APPDATA%\Ronin Mod Manager\<game>\`), keyed by the mod folder name (the mod's id in the app is `local:<folder>`):
`{owner, repo, branch, method: "git"|"zip", commit, date, message, added, checked, latest: {commit, date, message, release}|null, skipped: {commit, date, message}|null, previous: {commit, date, message, backup?}|null, meta_id}`.
A record is used only if its fields look like what this module writes (names, a 40-hex commit); a hand-edited record that does not is ignored. Uninstalling the mod forgets its record. The file is not part of the app backup (Settings -> App) yet: after a restore the mods are still there, as plain local mods.

## Safety (see docs/07-security.md)
- Network only on a button: Look up, Download, Check mod updates (per tracked repository: its newest commit, its newest release and, when it has none, its newest tag: two or three requests), Update. HTTPS only. API calls go to `api.github.com`; an optional `MODMANAGER_GITHUB_TOKEN` from the environment is sent there only and never to the redirect host, never stored. Git talks to `github.com`. `codeload.github.com` is allowed for this feature's zipball redirect and for nothing else; any other redirect target is refused.
- Input: the address is parsed strictly (`github.com` only, `[A-Za-z0-9._-]` names, branch names without `..`, spaces, a leading `-`, `@{`); the clone address is built from the parsed names, never taken from the page.
- Git is started from an argument list, never a shell, with: credential helpers off, no prompts, every protocol but https refused, symlinks off, no hooks (a clone does not bring any), submodules ignored. Its output is read for progress only.
- Only public repositories (a private one is refused).
- Licensing: the Tech & Res repository has no license. Its files are downloaded to the user's own PC only; they are never bundled with the app, put in an export or a shared playset, or committed to this repository. The lookup says so when a repository has no license.
- Workshop folders are never moved, written to or deleted.

## Not done / limits
- Bannerlord-style (Modules) games.
- Very long paths: git is told to allow them, but the move into the mod folder uses Python's own file calls (a mod deeper than Windows' 260-character limit may fail with a clear error; nothing is left behind).
- A repository whose mod is in a subfolder.
- Private repositories, submodules, Git LFS.
- Following a branch of a fork under a new name; changing the branch of a tracked mod (add it again under another folder name).
- Not verified on a real PC: that the real game and the Paradox launcher accept a `.git` folder inside a mod folder (usual practice for modders), and Play for Victoria 3 itself (docs/13).

## Tests
`tests/test_githubmods.py`: address parsing, new-version rows (message cut, release/tag, open address, skip and un-skip, a force-pushed skipped commit, a failing release lookup), the lookup against fake API answers, a temporary local git repository as the "remote" (add, check, update, undo both ways, files changed by hand, scripts refused and rolled back, bad repositories leave nothing behind, https-only, hand-edited records), the archive path with a fake download (add, update, undo, scripts and `..` names refused, nothing new), the download's host/redirect/size rules, dependency resolution and the same-id warning, and the routes (add, check, daily check never asks GitHub, update, undo, playset swap with one Undo step and the Workshop folder untouched, errors, uninstall).
