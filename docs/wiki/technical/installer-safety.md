# Installer safety

## The install manifest is untrusted input

With `--home <repo>` the manifest can come from someone else's repository, and uninstall deletes what it
lists. Entries that are not plain relative paths are dropped when it is loaded. (src: agents/installer_core.py:107-124 `load_existing_install_manifest`)

An absolute or linked path can make the template and the installed file the same file, which always
"matches", so uninstall also compares file identity before it deletes. (src: agents/installer_core.py:233-245 `uninstall_unchanged_file`)

## Deleting needs proof

A file may be deleted only when its text matches the current template, the hash recorded at install time,
or a released hash in the kit manifest's `retired_files`. Installs from v1.3.2 and earlier recorded no
hashes, which is why those released hashes exist. (src: agents/installer_core.py:248-265 `is_unmodified`)

A file under a symlinked directory that leads out of the config directory is never treated as ours. (src: agents/installer_core.py:248-265 `is_unmodified`)

## Dropping a file from a kit

Dropped files keep loading in the user's agent until an installer removes them, so list the released
hashes of a dropped file under `retired_files`. Without them, a copy installed by v1.3.2 or earlier cannot be verified, so
it is kept and the user is told that the agent may still load it. (src: agents/installer_core.py:279-288 `RetiredFile`)

Names are compared without case, because on macOS and Windows a case-only rename is the same file. (src: agents/installer_core.py:291-306 `find_retired_files`)

A retired file that cannot be deleted must not fail the install: it stays tracked and the next install
retries. (src: agents/installer_core.py:309-323 `remove_retired_files`)

## Writing

The backup is taken from what is on disk at write time, not from what the plan saw, because a file can
appear while the user is confirming. (src: agents/installer_core.py:206-215 `apply_copy_plan`)
