#!/usr/bin/env bash
# Rebuild the repo-wide graph after code, docs, skills, or memory change.
# Gitignored private data and .graphifyignore entries are excluded.
set -e
cd "$(dirname "$0")/.."
graphify update . --no-cluster --force
echo "Graph: graphify-out/graph.json"
echo "Query: graphify query \"<question>\" --graph graphify-out/graph.json"
