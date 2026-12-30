# Wikify drift decisions

## What the verdict means

The check is structural. It compares hashes of the cited lines, so it cannot tell whether a sentence is
true, and it does not notice a change in a function that the cited code calls. (src: agents/wikify/drift.py:22-25 `range_hash`)

Any edit inside a cited range counts as `changed`, comments and whitespace included. (src: agents/wikify/drift.py:188-208 `map_range`)

Any internal error is a failing verdict, because the result gates pushes. (src: agents/wikify/check_cmd.py:49-54 `run_check`)

A wiki that cites nothing passes, but the output never calls that `ok`. (src: agents/wikify/check_cmd.py:131-131 `NOTHING_CHECKED`)

## Moved or changed

Git's diff since the recorded commit decides first. After a squash or rebase that commit may be gone, so
the hash search takes over, and an ambiguous match stays `changed` rather than being guessed. (src: agents/wikify/drift.py:211-251 `_classify_one`)

A plain `mark` keeps the old hash of a citation that only moved, so it cannot bless wrong line numbers. (src: agents/wikify/drift.py:121-129 `moved_hashes`)

## Dead names

A name in an imported page is reported as dead only when git shows that the code once had it at a commit
that touched the page. A name the code never had usually belongs to another tool, so it is only counted.
(src: agents/wikify/imported_refs.py:107-125 `_split_dead`)

The number of commits searched is capped, because the push hook has a deadline. (src: agents/wikify/imported_refs.py:23-23 `MAX_TREES`)
