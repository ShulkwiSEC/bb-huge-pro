# Method scripts

## Purpose

Contain the smallest reusable executable helpers for this method.

## Use cases

Run a helper only after the parent method README establishes that its inputs and
side effects match the current authorized target.

## Required context

Document each script's interpreter, installed dependencies, environment variables,
safe defaults, expected output, and one non-destructive self-check. Keep secrets in
the active program workspace, never in this repository.

