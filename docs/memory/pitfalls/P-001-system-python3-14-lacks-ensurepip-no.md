---
id: P-001
type: pitfall
title: System python3.14 lacks ensurepip; no conda installed
date: '2026-12-11'
stage: established
source: observed
confidence: high
tags: [area/env]
warrant: 'ran: /usr/bin/python3 -m venv .harness/envs/gutensearch; python3 -c "import ensurepip"; which conda'
applies_when: 'creating the project Python env'
supersedes: []
---
# System python3.14 lacks ensurepip; no conda installed

## Symptom

`/usr/bin/python3 -m venv .harness/envs/gutensearch` fails with "ensurepip is not available"
and leaves a venv that has no pip. The goal text mentions a conda env `gutensearch`, but conda
is not installed.

## Cause

On Debian/Ubuntu, ensurepip ships in the separate `python3.14-venv` package, which is not
installed here.

## Fix

Owner chose option (b) on 2026-12-11, and the rule holds for every task. Create the env with
`~/.local/bin/uv venv --python /usr/bin/python3 .harness/envs/gutensearch` and install with
`~/.local/bin/uv pip install --python .harness/envs/gutensearch/bin/python ...`. Pin with
`~/.local/bin/uv pip freeze --python .harness/envs/gutensearch/bin/python --exclude-editable 2>/dev/null`:
without `2>/dev/null`, uv's "Using Python ..." stderr line ends up inside requirements.txt.
No sudo, no conda, no `bin/pip` (the venv has none).
