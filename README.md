# Autostart Editor

An Omarchy bar widget for Hyprland: an editor for the one Hyprland file that
decides which programs your session starts.

![The Autostart Editor panel, showing the entries of an autostart.lua](preview.png)

## Screenshots

These screenshots come from the installed plugin running in Omarchy. They use
a temporary neutral `autostart.lua` fixture; no personal command lines or
desktop content are included.

### Search installed applications

The application picker filters by both application name and the cleaned
desktop-file command. Its result popup is bounded and virtualized, so opening
it does not instantiate every installed application at once.

![Searching installed applications from the add row](screenshots/application-search.png)

### Edit a command and its delay

Changing an entry opens its command and delay in place. **Save** is explicit;
saving unchanged values is a no-op and never starts the writer.

![Editing an existing autostart entry and its delay](screenshots/edit-entry.png)

## What it is

One file, one panel:

```
~/.config/hypr/autostart.lua
```

This plugin shows what is in that file, and adds, changes and removes entries
in it. That is all it is. There is no configuration of its own, nothing is
applied to the running compositor, nothing is started and nothing is reloaded
-- your entries take effect at your next login, exactly as they did before
this plugin existed, because starting them was never this plugin's doing. It
is Hyprland's.

An earlier version kept a list of its own in
`~/.config/omarchy/autostart-layout.json` and applied it at login through
`hyprctl eval`, with window rules, a workspace-to-monitor table, a placement
model, a launch route and a start marker. That was a second source of truth
for a fact Hyprland already owned, and it is gone -- code, tests and all. If
you used it, the JSON file is still on disk and nothing reads it; delete it
when you like.

## What it does

Opens a panel behind a bar button and lists every entry of your
`autostart.lua`, one under another. `o.launch_on_start` and `o.exec_on_start`
are read, and
`o.exec_on_start(o.launch(...))` is shown identically to
`o.launch_on_start(...)`, because
`/usr/share/omarchy/default/hypr/helpers.lua` defines them to be the same
thing.

From the panel you can:

- **add** a command -- typed by hand, or picked from your installed
  applications. The application popup is searchable by name and command, and
  its bounded `ListView` creates only visible rows even when the system has
  thousands of desktop entries. Picking one **fills the field**; it does not
  write. The line that goes into a file which runs at every login is one you
  have read first.
- **change** one entry -- exactly the line you picked, no other.
- **delay** a start by 0–3600 whole seconds using **Start delay (seconds)**
  in the add or change form. Zero starts immediately. The delay is stored in
  `autostart.lua`, not a separate file, and is shown in the entry list.
  Delayed entries remain editable; their command and delay are shown separately.
  Each delay runs independently and does not hold up other autostarts.
- **remove** one entry -- exactly the line you picked, no other.

The panel is keyboard-operable: `Up`/`Down` or `k`/`j` move between entries,
`Left`/`Right` or `h`/`l` move between actions, and `Enter` or `Space`
activates the highlighted control. `Delete`/`x` only highlights **Remove**;
activation is still a separate confirmation. Press `/` to open application
search, `a` to focus the add command, and `r` to reread the file. `Escape`
backs out of a field, editor, or subview before closing the panel.

A line that calls one of those helpers in a form the reader cannot take apart
-- a nested helper such as
`o.exec_on_start(o.launch_webapp_sole("Chat", "..."))` -- is shown **as it
stands**, marked *not editable*, with the reason in plain words. An entry that
runs through `o.exec_on_start` rather than the `uwsm-app` launcher is marked
`(shell)`, because that is the one thing about an entry you cannot see from the
command itself. It is never
guessed at and never silently left out, and it can be neither changed nor
removed: for those, edit the file by hand. That is a real limitation and it is
named on screen rather than hidden. A line that calls none of those helpers is
not an entry at all; it belongs to your file.

The build is in the bottom right of the panel -- `v1.1.0` for this release --
so two machines running different builds can be told apart at a glance. It is
not written into the panel: it comes from one constant that a test pins to
`manifest.json` in both directions, so the number shown is the number the
build actually is.

Nothing here needs elevated rights. There is no system-wide tier, no elevation
helper, no package installation and no rule file of any kind. Everything the
plugin does, it does as you, in your own configuration directory.

### What writing `autostart.lua` means, precisely

It is **line surgery**. Your comments, your blank lines and every form the
reader cannot represent stay byte for byte as you wrote them; **add** appends
one line as the last line, in the style the file already uses, and is not
sorted into a "matching" comment section, because guessing which of your
section comments a program belongs under is exactly the surprise this design
avoids.

Saving an entry without changing its command or delay is a no-op: the panel
says there is nothing to save and does not start the writer, create a backup,
or change the file's timestamp.

Keyboard actions use a fresh Enter/Space press-and-release pair; holding the
key does not repeat a removal. Changing the selected entry or action, refreshing
the list, losing keyboard focus or starting a write cancels a pending activation.
A refreshed list resets the row action to Change instead of keeping Remove
selected on the next entry.

Pointer removal is bound to the generation, hash and raw entry captured when
the pointer is pressed, not whichever row happens to occupy that position on
release. Reader requests are serialized and coalesced; superseded results and
errors never replace the displayed snapshot.

Every configuration reread also closes the inline editor and discards its
command/delay draft before the reader starts, even if the read later fails.
Save additionally requires the draft's original read generation, file
fingerprint and raw entry at the same line. A refreshed snapshot cannot
silently retarget an old draft to a different startup command.

An older write completion never clears a newer Add draft or interrupts a
picker opened meanwhile. In that case the draft stays in place and the panel
asks for an explicit refresh before another write. Failed outer process starts
release pending/busy state even when no exit or collector signal is delivered.

The reader refuses a snapshot that cannot round-trip through its JSON string
without changing a byte (invalid UTF-8, including a character split by the
64 KiB read cap). It reports an unreadable-file error and changes nothing.
Save non-UTF-8 files as UTF-8 in your editor before using the panel; valid
Unicode, including literal replacement characters, is preserved.

Four things stand between a change and your next login:

1. The new file content is produced by a **pure function** in `Model.js` -- old
   text plus one operation gives new text, no file I/O -- so every case is a
   unit test with a byte-exact expected result, plus the assertion that old and
   new differ in exactly one line.
2. A command that cannot be written as a readable Lua string literal -- a line
   break, a control character, a NUL -- is **refused**, with a sentence saying
   why, rather than encoded into something unreadable.
3. The candidate is compiled with `luac5.1 -p` **before** anything is renamed
   into place. `-p` parses without executing. A file that would not compile is
   never published, and the original is left byte for byte as it was.
4. **Every write requires a dated backup of its validated state** and the file
   is replaced by an atomic exchange. An identical state with identical access
   metadata may reuse an existing backup. After successful publication the
   newest five are kept and older ones pruned:

   ```
   autostart.lua.smartalb-autostart.20260903-101810.bak
   ```

   The name says who wrote it, so you can tell this plugin's backups from
   Omarchy's own `autostart.lua.pre-apply.*.bak` and from anything you keep
   there yourself -- and nothing but that exact pattern is ever pruned. If a
   backup cannot be taken, the write is refused rather than done without one.
   The reader attaches a SHA-256 fingerprint of the exact bytes delivered to
   the panel. The writer compares both that fingerprint and the modification
   time with the file descriptor it opened, and refuses the write if either
   differs. This catches hand edits even when they happen within the same
   whole second: a line number from a stale read may name a different line.
   The panel always supplies this fingerprint. The low-level writer CLI keeps
   `--expect-sha256` optional only for compatibility with older developer test
   calls; it is not the production panel contract.

Backups and rescued copies are published with an atomic non-replacing hard
link; a colliding name is retried and never overwritten. Collision suffixes
are ordered numerically and are not recycled while higher suffixes remain.
Failed saves never prune existing history. Retries reuse an identical state
instead of filling the history with duplicates; distinct failed snapshots may
temporarily leave more than five backups until the next successful save.
The persistent `.smartalb-autostart-write.lock` serializes plugin writers and
retention, but does not lock external editors. It is intentionally not deleted.

The writer checks a displaced original's content hash, access metadata, inode
and modification time. Even a matching original is retained under
`autostart.lua.smartalb-autostart-displaced.*.bak`, because an editor may still
write through an already-open descriptor after the check. These displaced inode
copies, like rescued versions, are **not automatically pruned**. They cost one
additional retained original per successful save; remove them manually only
when no editor or other writer can still be using those versions.

**Every newly saved file remains owner-only (`0600`, base ACL only).** The
writer never restores remembered group or named-user read access, even on an
ordinary successful save. This deliberate conservative policy prevents exposure
of new bytes during the exchange, fingerprinting and recovery interval: later
narrowing cannot revoke a descriptor already opened under broader access.
Original access changes still produce a rescue. Other users or services that
previously read this login file no longer receive that access on new saves;
review this tradeoff before using the editor for a shared configuration.
External edits are not serialized into an atomic ACL transaction.

If interrupted during the exchange, cleanup
only deletes a staged object still proven to be its own candidate; an ambiguous
displaced version is retained and its path is printed instead.

The published backup preserves the original owner, group, mode and access ACL.
The replacement deliberately does not preserve broader access. Original bytes
are first captured in an owner-only private
snapshot, checked against the validated fingerprint, access metadata and
nanosecond change/modification times, then sealed read-only. Backup content is
copied only from this snapshot, never by rereading the mutable original inode.
A concurrent restriction plus private edit during capture is refused without
publishing those bytes; a later edit cannot enter the already captured backup.
The private snapshot is removed on exit.

The pending replacement is created inside a verified owner-only `0700`
directory on the destination filesystem. Its access ACL is exactly owner
read/write (`0600`, no named entries) while stdin is read and syntax checked.
The directory has no default ACL, and remains private throughout preparation.
The populated candidate never receives the original broader ACL. After content
validation and a fresh original-access check, atomic exchange moves this same
owner-private inode into the target name. There is no temporary public-read
phase or later ACL restoration. Pending bytes also remain behind the
untraversable directory if the write is refused.
Cleanup removes only an empty staging directory, never recursively deletes a
potentially displaced original after an interrupted exchange.

The empty backup scratch file still receives verified original group/access
permissions before the sealed snapshot is copied. If the original group cannot be
assigned (for example, you no longer belong to it), ACL tools fail, or the
verified permissions differ, the write is refused rather than widening access.
The backup's original modification time is preserved too.

A change takes effect **at your next login.** The plugin starts nothing and
reloads nothing.

### Installed application commands and clipboard

Desktop `Exec` values are parsed using Desktop Entry string escaping followed
by Exec argument quoting, **not shell syntax**. Each resulting argument,
including the executable, is shell-single-quoted before it enters the login
command. `$`, backticks and operators in literal arguments cannot become
outer-shell expansions. Explicit interpreter applications (`sh -c ...`) still
run the interpreter that their entry declares; this is not a sandbox.
Malformed/partial quoting, unknown field codes, embedded or multiple file
placeholders, and context-dependent `%c/%k/%i` are conservatively excluded
instead of guessed. Standalone file placeholders and deprecated fields are
removed; `%%` remains a literal percent. Manual command fields remain shell
commands by design.

Command, delay and picker-search fields intercept Ctrl+V, Shift+Insert and
middle-button primary paste. They use an asynchronous `wl-paste` helper, not
Qt's synchronous clipboard transfer: maximum **8192 UTF-8 bytes**, a **2-second
total producer deadline**, and a **3-second outer process deadline**. Excess,
invalid UTF-8, NUL, failed and timed-out transfers are refused, not truncated
into commands. Single-line fields also refuse multiline clipboard text rather
than silently dropping line breaks. Changed text, selection, cursor, focus or field lifetime
invalidates pending results. Native context-menu paste is disabled; errors are
shown on the focused field. `wl-paste` (package `wl-clipboard`) and `iconv` are
needed for paste; if unavailable, typing and the remaining editor still work.

### What it needs

- Hyprland with Omarchy's Quickshell-based shell (this is a `bar-widget`
  plugin, schema version 1).
- **`jq`** for every JSON envelope the helper scripts answer with, and
  **`luac5.1`** for the syntax gate that refuses a candidate `autostart.lua`
  before it is written. `luac5.1` ships with `lua51`; `/usr/bin/luac` and
  `/usr/bin/luac5.4` are accepted as fallbacks, each verified by running it
  rather than by trusting its name.
- **`cmp`** for the reader's byte-exact UTF-8 round-trip check, and **`flock`**
  for serializing developer install/uninstall and plugin writer operations.
- **`getfacl` and `setfacl`** for preserving and checking access ACLs, plus
  **`chgrp`** for the original owning group. The ACL tools are supplied by
  Arch's `acl` package, normally already installed as a systemd dependency.
- **`realpath`**, and it is worth naming on its own because it is
  load-bearing for a refusal rather than a convenience: `install` and
  `uninstall` resolve a path with `realpath -m` and then require the result to
  be where it claims to be *before* anything is deleted. Without it both
  would be running `rm -rf` against a path assembled from variables, which is
  the shape that once became `rm -rf /` in this project's own test sandbox.
  (The backup pruner refuses by a different route -- an anchored match on the
  file name -- and needs no external command for it.)
- **`bash`, `timeout`, and the usual coreutils** -- `awk`, `chmod`, `cp`,
   `date`, `env`, `find`, `grep`, `head`, `ln`, `mktemp`, `mv`, `rm`, `sed`, `sleep`,
    `sha256sum`, `sort`, `stat`, `touch`, `tr`, `wc`. All present on any Omarchy install; none of them
  is optional and none is fetched. Every one of them is invoked by an
  **absolute path** from a block at the top of each script, and each script
  runs with `PATH` set to nothing, so none of these is resolved through the
  environment.
- **`mv --exchange`, and therefore coreutils 9.5 or newer, is REQUIRED to
  save.** This is the one hard platform requirement this plugin adds, so it is
  spelled out rather than left in a commit message.

  The publish of `autostart.lua` is an atomic *exchange* (`RENAME_EXCHANGE`)
  rather than a one-way rename. That is not a detail: it is what leaves the
  writer holding whatever was actually replaced, so a version of the file that
  appeared while the writer was working can be recognised and **preserved**
  instead of silently overwritten. `--exchange` arrived in coreutils 9.5
  (2024), and the filesystem has to support the call -- ext4, btrfs, xfs and
  tmpfs all do, which covers `~/.config` on any normal Omarchy install.

  **Where it is unavailable, the panel REFUSES to save and says so** (a worded
  message; the envelope code is `no-atomic-exchange`). It does not fall back to
  a plain rename. That fallback existed during development and was removed on
  purpose: it publishes with exactly the defect the exchange exists to close --
  an intervening version overwritten with nothing said -- and a plugin may
  refuse to write a login file, but it may not write one unsafely and file a
  note about it. A refusal costs nothing that matters: the backup is taken
  before the publish, so the validated state is still on disk, and your own
  file is untouched. Reading `autostart.lua` needs none of this; only saving
  does. Nothing is fetched or installed either way.
- **`hyprctl`** only for the running-programs picker, which reads
  `hyprctl -j clients`. That picker is switched off in this release, so
  nothing in this plugin currently calls `hyprctl` at all -- the script that
  would is still shipped, and would need it.

**Nothing is fetched at runtime and the plugin makes no network connection at
all.** Every command above is expected to be on the system already; none is
downloaded, installed or updated by this plugin.

### When something else is a better fit

Your editor. `autostart.lua` is a small hand-written file and `nvim` can do
anything to it that this panel can, faster. What the panel offers is the
overview: your entries in one list, the forms it will not touch marked apart,
and the installed-applications picker to save you typing a command out.

## Known limits

- A line the reader cannot take apart can be neither changed nor removed. It
  is shown as it stands, with the reason.
- A command may be at most 500 characters, and must be writable as a readable
  Lua string literal.
- Decimal Lua escapes are decoded as bytes and then strictly as UTF-8, including
  multi-byte characters. Non-UTF-8 values and version-specific `\x` escapes are
  shown as non-editable rather than guessing their meaning across Lua engines.
- The panel edits `autostart.lua` and nothing else. It is not a window-rule
  editor and it does not pin workspaces to monitors -- for those, edit
  `windowrules.lua` and `workspaces.lua` by hand. It does not read them
  either.
- The panel cannot tell you whether an entry actually starts. Hyprland starts
  them at login, detached, and a misspelled command, a missing binary and a
  program that exits immediately all look the same from here.
- A file larger than 64 KiB is shown as far as it was read, marked as cut
  short, and is not writable: line surgery against a partial read would target
  line numbers the file does not have.
- A symlinked `~/.config/hypr` directory is readable but not writable from the
  panel. Safely writing through a directory link would require descriptor-
  relative filesystem operations that the Bash writer cannot provide. A
  symlinked `autostart.lua` is refused separately for the same fail-closed
  reason. Use a real Hyprland configuration directory or edit the linked file
  by hand.

## Install

Omarchy installs plugins itself, and that is the way to do it:

```bash
omarchy plugin add https://github.com/SmartALB/omarchy-autostart-editor.git --enable
```

That clones into `~/.config/omarchy/plugins/smartalb.autostart/` and `--enable`
places the widget in your bar for you -- it asks which section and falls back
to the plugin's own default, which is `right`. **There is nothing to edit in
`shell.json` by hand.**

Two things worth knowing before you run it somewhere unusual:

- **Over SSH, add `--yes`.** `--enable` asks for the bar section
  interactively; with no terminal attached it needs `--yes` to take the
  default instead.
- **`omarchy plugin list` and `omarchy plugin enable` need a graphical
  session.** Outside one they fail with `OMARCHY_PATH is not set`. Installing
  over SSH works; verifying it there does not.

The sibling commands are the rest of the lifecycle:

```bash
omarchy plugin list                     # what is installed, and whether it is enabled
omarchy plugin update                   # pull the newest version of every plugin
omarchy plugin enable smartalb.autostart
omarchy plugin disable smartalb.autostart
omarchy plugin remove smartalb.autostart
```

After installing, restart the shell so the widget appears:

```bash
omarchy restart shell
```

To check it took:

```bash
omarchy plugin list | grep smartalb.autostart
```

The row should read `enabled` and list `bar-widget`.

### Installing from a clone, for development

`./install` and `./uninstall` are the **developer** path -- what you use when
you are changing the plugin, not what a user needs:

```bash
git clone https://github.com/SmartALB/omarchy-autostart-editor.git
cd omarchy-autostart-editor
./install
omarchy restart shell
```

`./install` puts the plugin at `~/.config/omarchy/plugins/smartalb.autostart/`
and prints what to do next. It refuses to run as the root user, because it
installs into a per-user configuration directory. It does **not** place the
widget in your bar -- `omarchy plugin enable smartalb.autostart` does that, or
Omarchy's own plugin screen.

**An upgrade replaces that directory rather than copying into it**, so a file
this plugin no longer ships cannot survive in your installed copy. The new
content is built in a scratch directory beside the target and renamed into
place. The developer install and uninstall scripts share a persistent lock,
and renames refuse an occupied destination rather than nesting or overwriting.
If publication fails, the installer tries to put the previous version back.
If restoration also fails or the destination is occupied, it retains the
previous installation under `.smartalb.autostart.old.*/previous` beside the
target and prints its exact recovery path. It does not delete that copy.
Required source files, the helper directory and helpers must be real files or
directories, not symlinks. The staged required files are checked again before
replacement, and executable bits are applied only to staged real helpers.

### Removal

```bash
omarchy plugin remove smartalb.autostart
```

From a clone, `./uninstall` does the same for the directory: it removes the
plugin and nothing else -- it refuses to delete anything that does not resolve
to exactly that directory -- and leaves the bar entry for
`omarchy plugin disable` or the plugin screen to clear. Your autostart entries
are in your own `autostart.lua` and keep working without the plugin; the
backups it took, if any, are beside it as
`autostart.lua.smartalb-autostart.*.bak` and are left for you to keep or
delete. The developer uninstaller also leaves installer scratch/recovery
directories alone: a matching name does not prove a directory is disposable.
The shared `.smartalb-autostart-install.lock` file is retained intentionally;
removing it while an operation is running would break serialization. These
locks coordinate these developer scripts, not Omarchy's own plugin manager.

## Where your data lives

Your Hyprland configuration lives where it always did, and this plugin has one
file in it:

```
~/.config/hypr/autostart.lua        read, and written one line at a time
~/.config/hypr/autostart.lua.smartalb-autostart.<date>-<time>.bak
                                    validated states; newest five after success
```

That file holds **command lines that are run as you when your session
starts**, which is worth remembering before pasting a command into it -- from
this panel or from anywhere else.

Two consequences, both deliberate:

- The plugin **refuses to write** `autostart.lua` if it can be written by
  someone else, if it is a symlink, or if it changed on disk since the panel
  read it. It says which of those it was, in plain words, and changes nothing.
- The plugin touches no other configuration. It does not write to
  `hyprland.conf`, to any other `.lua` under `~/.config/hypr/`, or to your
  `shell.json`, and it writes nothing at all until you ask it to.

## Development

Three traps, each with the symptom you will recognise it by:

- **Run `omarchy restart shell` after every QML change.** The develop guide
  says saved changes reload automatically; for bar widgets that is not true.
  *Symptom:* the journal writes `Local plugin changed, reloading`, and the
  widget still behaves like the previous version -- diagnostic output you just
  added does not fire at all.
- **After touching a plugin file, wait about 8 seconds before measuring
  anything.** The inotify watcher reloads the shell and takes running
  `Process` objects down with it. *Symptom in the journal:*
  `another handler is registered for target`.
- **Use `/usr/lib/qt6/bin/qml` for the test suite.** `/usr/bin/qml` on Arch is
  Qt 5.15, does not load the harness at all, and exits 2 -- which collides
  with the runner's own "cannot run". The tool that fails with **no output
  whatsoever** and status 1 is `/usr/bin/qmltestrunner`, which is why it is
  not used here. The runner's five exit codes: `0` green, `1` a test failed,
  `2` cannot run, `3` the harness itself broke, `4` the assertion-count guard
  failed.

`CHECKLIST.md` lists everything no automated test in this repository can
settle -- every claim that needs a running Hyprland session to confirm.

## Tests

Run all sixteen functional suites through one entry point; add the complete
mutation gate for release verification:

```bash
./test/run-all.sh
./test/run-all.sh --mutations
# Parallel aggregate gate (isolated copies, full disjoint coverage):
python3 -B test/run-mutations-parallel.py
```

The parallel runner prints a unique private log directory and never reuses or
truncates shared output names. `MUTATION_LOG_DIR`, if set, must be an existing
safe **parent** for a new random `0700` run directory. Symlink parent components
and unsafe writable parents are refused; shard logs and summary are created
exclusively relative to a held directory descriptor. Keep the printed log path
for review; no fixed `summary.json` location is assumed.

```bash
./test/run-tests.sh        # the bin/ scripts, the manifest, install/uninstall
./test/run-qml-tests.sh    # Model.js, headless, in the Qt6 engine
./test/qml-structure.sh    # structural checks over the QML files
./test/runners-shape.sh    # runnerOut/runnerErr, run through a real bash
./test/write-argv.sh       # the write's argv, against a real /proc/<pid>/cmdline
python3 -B test/test-install-recovery.py  # isolated rollback/concurrency faults
python3 -B test/run-activation-tests.py   # Qt Quick keys + shipped Omarchy dispatcher
python3 -B test/run-draft-tests.py        # actual panel draft/read/save functions, I/O stubbed
python3 -B test/test-write-access.py      # isolated group/ACL and failure-injection tests
python3 -B test/test-recovery-integrity.py # signals, collisions, distinct history and suffix ordering
python3 -B test/test-clipboard.py          # hostile producers: bytes, UTF-8 and total deadline
python3 -B test/test-native-paste.py       # real keys, primary paste, picker and draft invalidation
python3 -B test/test-mutation-output.py    # symlink/path replacement and exclusive log creation
python3 -B test/test-desktop-exec.py       # actual shell argv through all immediate/delayed launchers
./test/run-ui-tests.sh                   # actual serialized read/write/failure lifecycle functions
python3 -B test/qml-bindings.py           # complete QML files: syntax/duplicate-binding gate
./test/mutations.sh        # every test above, checked against its own mutation
```

`mutations.sh` is the one worth explaining: it breaks a guarded property on
purpose, one at a time, and fails if the suite stays green. A test that
survives the removal of the thing it tests was never testing it.

## Support & Zaps

If you find this project useful, sats and Nostr zaps are always appreciated:

- **Lightning / BIP-353:** `₿kiwiappeal50@phoenixwallet.me`
- **Nostr:** [`npub1lg7fsn24xm47yx7yr7xl2wgwjw2wcn06daxtverq068dtgwkd98sf6ge63`](https://njump.me/npub1lg7fsn24xm47yx7yr7xl2wgwjw2wcn06daxtverq068dtgwkd98sf6ge63)

## License

MIT. See `LICENSE`.
