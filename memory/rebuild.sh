#!/usr/bin/env bash
# Rebuild the bbhunt knowledge graph after adding/editing notes under memory/.
# No LLM/API key needed (code-extraction backend resolves [[wikilinks]]).
set -e
cd "$(dirname "$0")/.."
graphify update memory --no-cluster --force
echo "Graph: memory/graphify-out/graph.json"
echo "Query: graphify query \"<question>\" --graph memory/graphify-out/graph.json"
